"""FastAPI 应用入口：中间件、静态资源、路由与错误处理。"""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import auth, db, repo
from .config import settings
from .routes_admin import router as admin_router
from .routes_public import router as public_router
from .templating import render
from .utils import meta_description

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("inkstone")

# 浏览器按 MIME 判断 @font-face 资源；部分 Python 发行版的 mimetypes 表里还没有
# woff/woff2，StaticFiles 会回落成 application/octet-stream，配合 nosniff 可能被
# 严格浏览器拒绝。这里显式登记，保证自托管的 Press Start 2P 返回 font/woff2。
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/woff", ".woff")

BASE_DIR = Path(__file__).resolve().parent
UPLOADS_DIR = Path(settings.db_path).expanduser().resolve().parent / "uploads"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "img-src 'self' data: https:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; "
        "form-action 'self'; "
        "base-uri 'self'; "
        # 防点击劫持：X-Frame-Options: SAMEORIGIN 仍保留给老浏览器，
        # frame-ancestors 是现代等价物（CSP 里的声明优先级更高，且能覆盖仅允许同源嵌入）。
        "frame-ancestors 'self'; "
        "object-src 'none'"
    ),
}

# 静态资源缓存策略：
#   带 ?v=<asset_version> 的 CSS/JS 可以永久缓存（版本号随进程启动变化）；
#   上传目录里的图片允许浏览器缓存一天，便于替换同名文件。
IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
STATIC_CACHE = "public, max-age=86400"
UPLOADS_CACHE = "public, max-age=86400"


class CachedStaticFiles(StaticFiles):
    """给静态文件补 Cache-Control，避免每次导航都重新协商 CSS/JS。"""

    def __init__(self, *args, cache_control: str = STATIC_CACHE, **kwargs):
        super().__init__(*args, **kwargs)
        self.cache_control = cache_control

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            query = scope.get("query_string", b"").decode("latin-1")
            versioned = "v=" in query
            values = [IMMUTABLE_CACHE if versioned else self.cache_control]
            response.headers.setdefault("Cache-Control", ", ".join(values))
        return response


class HeadAsGetMiddleware:
    """把 HEAD 请求按 GET 派发，再按 HTTP 语义只回头部、不回实体。

    为什么需要：FastAPI 的 APIRoute 不像 Starlette 的 Route 那样给 methods=["GET"]
    自动补上 HEAD，于是本站所有页面与订阅源对 HEAD 一律 405。uptime 监控、部分抓取器
    与链接检查器习惯先发 HEAD 探活，405 会被误判成站点故障。

    实现要点：
      * 内层拿到的是 method=GET 的 scope，所以路由、鉴权、缓存策略全部照旧；
      * 丢掉 Accept-Encoding：HEAD 不需要实体，不压缩才能给出与 GET 相同的
        Content-Length（等于解压后的长度），也避免 GZip 中间件输出 chunked；
      * 收齐响应后再发：缺 Content-Length 的按实际长度补上，然后发空实体。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "HEAD":
            await self.app(scope, receive, send)
            return

        get_scope = dict(scope)
        get_scope["method"] = "GET"
        get_scope["headers"] = [
            (key, value)
            for key, value in scope.get("headers", [])
            if key.lower() != b"accept-encoding"
        ]

        status = 200
        headers: list[tuple[bytes, bytes]] = []
        body = bytearray()

        async def capture(message):
            nonlocal status, headers
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                body.extend(message.get("body", b""))

        await self.app(get_scope, receive, capture)

        names = {key.lower() for key, _ in headers}
        # 204/304 按定义没有实体，再补一个 Content-Length: 0 只是噪声
        # （RFC 9110 §8.6：304 无法从 Content-Length 推出实体长度，别让中间设备误解）。
        if (
            status not in (204, 304)
            and b"content-length" not in names
            and b"transfer-encoding" not in names
        ):
            headers.append((b"content-length", str(len(body)).encode("latin-1")))

        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": b"", "more_body": False})


def _weak_etag(body: bytes) -> str:
    """弱 ETag：body 的 sha256 前 16 位十六进制（8 字节摘要，碰撞概率可忽略）。"""
    return 'W/"' + hashlib.sha256(body).hexdigest()[:16] + '"'


def _if_none_match_hits(header_value: str, etag: str) -> bool:
    """If-None-Match 用弱比较（RFC 7232 §3.2.3）：`*` 命中一切，其余逐个去 W/ 后比对。"""
    value = header_value.strip()
    if not value:
        return False
    if value == "*":
        return True
    target = etag[2:] if etag.startswith("W/") else etag
    for candidate in value.split(","):
        candidate = candidate.strip()
        if candidate.startswith("W/"):
            candidate = candidate[2:].strip()
        if candidate and candidate == target:
            return True
    return False


def _request_header(scope, name: bytes) -> str:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin-1")
    return ""


def _etag_candidate(message: dict) -> bool:
    """只有「HTML 页面、200/404、没有自带编码与 no-store」的响应才值得算 ETag。"""
    if message["status"] not in (200, 404):
        return False
    headers = Headers(raw=message["headers"])
    if headers.get("content-type", "").partition(";")[0].strip().lower() != "text/html":
        return False
    if headers.get("content-encoding"):
        return False
    return "no-store" not in (headers.get("cache-control") or "").lower()


class ETagMiddleware:
    """给 HTML 响应加弱 ETag，并按 If-None-Match 直接回 304。

    为什么需要：公共页面发的是 `public, max-age=0, must-revalidate`，
    意思是「每次导航都回源校验」；但校验得先有校验器，否则浏览器只能把整页
    重新下（首页 22 KB / gzip 后 6 KB，每次点开都是这个量）。有了 ETag，
    内容没变的导航只回一行 304，正文不再传输。

    中间件位置：注册在 GZip 内侧（`add_middleware` 后加的在更外层，所以这里要
    在 `GZipMiddleware` 之前注册）。理由：ETag 必须算在**未压缩**的 body 上，
    否则同一个 URL 会因为客户端发不发 `Accept-Encoding` 分裂成两个校验值。
    也正因为 gzip 与 identity 两种编码共用一个校验器，这里用弱校验 `W/"…"`：
    强校验要求两种表示的字节完全一致，弱校验表达的才是「语义等价」。

    只处理 `GET`/`HEAD` 的 `text/html` 200/404、且一次收齐 body 的响应：
      * 后台页面是 `no-store`，给它 ETag 反而会让浏览器以为存着一份可复用副本；
      * 导出 / 备份是流式响应，为了算哈希把几十 MB 攒进内存不值得，直接放行。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"GET", "HEAD"}:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path == "/admin" or path.startswith("/admin/"):
            await self.app(scope, receive, send)
            return

        # 已经决定放行（或已经转发过头）之后，剩下的消息不再拦截。
        buffered: list[dict] = []
        passthrough = False

        async def capture(message):
            nonlocal passthrough
            if passthrough:
                await send(message)
                return
            if message["type"] == "http.response.start":
                if _etag_candidate(message):
                    buffered.append(message)
                else:
                    passthrough = True
                    await send(message)
                return
            streaming = message["type"] != "http.response.body" or (
                not isinstance(message.get("body", b""), bytes)
                or message.get("more_body", False)
            )
            # 流式 / 分片 body，或者根本没收到 start：不碰，原样转发。
            if streaming or not buffered:
                passthrough = True
                for chunk in buffered:
                    await send(chunk)
                buffered.clear()
                await send(message)
                return
            await self._send_with_etag(scope, buffered[0], message, send)
            buffered.clear()

        await self.app(scope, receive, capture)

    async def _send_with_etag(self, scope, start: dict, message: dict, send) -> None:
        body = message.get("body", b"")
        etag = _weak_etag(body)
        headers = MutableHeaders(raw=start["headers"])
        headers["ETag"] = etag

        incoming = _request_header(scope, b"if-none-match")
        if incoming and _if_none_match_hits(incoming, etag):
            if "content-length" in headers:
                del headers["content-length"]
            # 304 不走 GZip 的压缩分支（没有 body），协商用的 Vary 得在这里补。
            headers.setdefault("Vary", "Accept-Encoding")
            start["status"] = 304
            await send(start)
            await send({"type": "http.response.body", "body": b"", "more_body": False})
            return

        await send(start)
        await send(message)


def apply_security_headers(response) -> None:
    for key, value in SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    db.init_db()
    # 默认占位密码只用于启动告警提示，不是真实凭据。
    if settings.admin_password == "admin123":  # nosec B105
        logger.warning(
            "当前管理员仍是默认密码 admin123，请登录后立刻在「设置」中修改。"
        )
    if "localhost" in settings.site_url or "127.0.0.1" in settings.site_url:
        logger.warning(
            "SITE_URL 仍是本地地址（%s）：RSS、sitemap 与分享卡片会带上它，"
            "对外部署前请改成真实域名。",
            settings.site_url,
        )
    # 分享卡是可选功能：Pillow 或字体不在时按已降级运行，不阻塞启动。
    from . import og_card

    if og_card.available():
        logger.info("社交分享卡已启用：字体 %s，缓存 %s", og_card.font_path(), og_card.cache_dir())
    elif settings.og_card_enabled:
        logger.warning(
            "社交分享卡已关闭（缺 Pillow 或字体）：/og/<slug>.png 返回 404，"
            "文章页 og:image 退回正文首图。"
        )
    else:
        logger.info("社交分享卡被 OG_CARD=false 关掉了：/og/<slug>.png 返回 404。")
    logger.info("博客已就绪：数据库 %s", settings.db_path)
    yield


app = FastAPI(
    title="砚边",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# 响应体压缩：HTML / CSS / JS / XML 都能省下 60%~80% 传输量。
# ETag 必须算在压缩前的 body 上（否则同一页会因为客户端发不发 Accept-Encoding
# 得到两个校验值），所以它要注册在 GZip 之前：星标的中间件栈「后加的在更外层」，
# 先注册的贴着路由，正好拿到原样 body。
app.add_middleware(ETagMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=800)
# HEAD 复用 GET 必须比 GZip 更外层（后加的在更外层）；下面的 attach_context
# 再插到最外层，让安全头与缓存头的补写仍按 GET 的结果走。
app.add_middleware(HeadAsGetMiddleware)

app.mount(
    "/static",
    CachedStaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)
app.mount(
    "/uploads",
    CachedStaticFiles(
        directory=str(UPLOADS_DIR), check_dir=False, cache_control=UPLOADS_CACHE
    ),
    name="uploads",
)


@app.middleware("http")
async def attach_context(request: Request, call_next):
    started_at = time.perf_counter()
    path = request.url.path

    # 1) 请求体大小限制：阻挡未认证的巨型表单（防内存 / worker DoS）。
    if request.method in {"POST", "PUT", "PATCH"}:
        raw_length = request.headers.get("content-length", "")
        body_limit = (
            settings.max_import_bytes
            if path in {"/admin/import", "/admin/media"}
            else settings.max_body_bytes
        )
        if raw_length.isdigit() and int(raw_length) > body_limit:
            response = PlainTextResponse("请求体过大", status_code=413)
            apply_security_headers(response)
            return response

    # 2) 静态资源不需要会话校验，避免每个 CSS/JS 请求都查询数据库。
    if path.startswith("/static/") or path.startswith("/uploads/"):
        request.state.user = None
        request.state.csrf = ""
        response = await call_next(request)
        apply_security_headers(response)
        return response

    # 3) 会话校验：签名有效 + 用户存在 + 会话版本匹配（改密后旧会话立即失效）。
    session = auth.load_session(request)
    user = None
    stale_session = False
    if session:
        db_user = repo.get_user_by_id(int(session.get("uid", 0)))
        if db_user is None or int(session.get("sv", 0)) != int(
            db_user["session_version"]
        ):
            stale_session = True
        else:
            user = {
                "id": db_user["id"],
                "username": db_user["username"],
                "must_change_password": bool(db_user["must_change_password"]),
            }
    request.state.user = user
    request.state.csrf = str(session.get("csrf", "")) if (session and user) else ""

    response = await call_next(request)

    if stale_session:
        auth.clear_session_cookie(response)

    apply_security_headers(response)

    # 4) 后台页面禁止缓存：避免共享代理 / 浏览器后退泄露草稿、评论邮箱、CSRF token。
    if path == "/admin" or path.startswith("/admin/"):
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, private"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Vary"] = "Cookie"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    elif response.status_code in (200, 304) and not path.startswith("/api/"):
        # 公共页面允许浏览器缓存，但每次使用前必须回源校验（静态资源另有长缓存策略）。
        # 304 也走这里：ETag 中间件在更内层，它生成 304 时还看不到这一层补的头，
        # 回给浏览器的 304 得带上 200 本该有的 Cache-Control 才算「保留缓存策略」。
        response.headers.setdefault("Cache-Control", "public, max-age=0, must-revalidate")

    # 5) 访问日志：只记页面 / API 请求，带上耗时与状态码，便于排查慢查询。
    if not path.startswith(("/static/", "/uploads/", "/healthz")):
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        logger.info(
            "%s %s -> %s %.1fms",
            request.method,
            path,
            response.status_code,
            elapsed_ms,
        )

    return response


app.include_router(public_router)
app.include_router(admin_router)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        # 404 页给一条退路：顺手列出最近 5 篇，比只有一个「返回首页」有用。
        response = render(
            request,
            "404.html",
            page_title="页面不存在",
            # 404 页的描述要说明「这里没有东西」，而不是复制站点简介；
            # 同一个 handler 也服务 /tag/<不存在> 与 /tag/<不存在>/feed.xml。
            description=meta_description("这个地址没有对应内容，可能文章已删除或链接写错了。"),
            recent_posts=repo.list_published(5, 0),
            status_code=404,
        )
    else:
        response = PlainTextResponse(str(exc.detail), status_code=exc.status_code)
    apply_security_headers(response)
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("未处理的异常：%s %s", request.method, request.url.path)
    response = PlainTextResponse("服务器开小差了，请稍后再试。", status_code=500)
    apply_security_headers(response)
    return response
