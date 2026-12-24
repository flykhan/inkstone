#!/usr/bin/env python3
"""「砚边」博客全站巡检脚本（零第三方依赖，仅用标准库）。

设计目标：在本地验收设计改版——页面能否打开、HTML 结构是否合规、
SEO/元信息是否齐全、RSS 与 sitemap 是否合法、HTTP 缓存与安全头是否到位。

用法：
    .venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099
    .venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 -v
    .venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 --json > report.json
    .venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 --cookie "blog_session=xxx"

约定：
  * 默认 5 秒超时；可用 --timeout 调整。
  * 不自动跟随 3xx（自定义 HTTPRedirectHandler 返回原响应），以便断言 303/301 与 Location。
  * 4xx/5xx 由 HTTPError 捕获后照常检查状态码与响应体。
  * 有失败项时退出码 1；--json 时 JSON 走 stdout，人类可读输出走 stderr。

检查分节：
  1. 页面可达性
  2. HTML 结构
  3. SEO / 元信息
  4. RSS / Sitemap
  5. HTTP 头（含 ETag 条件请求）
  6. Markdown / 数学渲染
"""

from __future__ import annotations

import argparse
import html
import http.cookiejar as cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

# 站内资源校验上限：文章多、卡片重复，去重后再截断，避免巡检过慢。
MAX_LINK_CHECKS = 80

# 站内资源允许的状态码（3xx 未跟随、405 用于只支持 GET 的资源）。
ALLOWED_LINK_STATUS = (200, 301, 302, 304, 405)

# 与 app/utils.py 的 DESCRIPTION_MAX 保持一致：搜索结果摘要的常见上限。
DESCRIPTION_MAX = 155

# 主题皮肤 id 白名单：与 app/templating.py、app/routes_admin.py、app/static/app.js 同步。
SKIN_IDS = ("ink", "nes", "island", "bubbletea")

USER_AGENT = "inkstone-verify-site/1.0 (+stdlib urllib)"

SECTION_REACH = "1. 页面可达性"
SECTION_HTML = "2. HTML 结构"
SECTION_SEO = "3. SEO / 元信息"
SECTION_FEED = "4. RSS / Sitemap"
SECTION_HEAD = "5. HTTP 头"
SECTION_MD = "6. Markdown / 数学渲染"

# 第 6 节的探测上限：文章多时不必全站翻，够找到几篇含公式的就够断言。
MAX_MATH_PROBE_POSTS = 15


# ---------------------------------------------------------------------------
# HTTP 层
# ---------------------------------------------------------------------------


@dataclass
class Response:
    """一次请求的结果；网络层失败时 status 为 None。"""

    url: str
    status: int | None
    headers: dict[str, str]
    body: bytes
    error: str = ""

    @property
    def text(self) -> str:
        """按响应头里的 charset 解码，缺省 utf-8。"""
        charset = "utf-8"
        ctype = self.header("content-type")
        if ctype:
            match = re.search(r"charset=([\w-]+)", ctype, re.I)
            if match:
                charset = match.group(1)
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def header(self, name: str) -> str:
        """大小写不敏感地读取响应头。"""
        lowered = name.lower()
        for key, value in self.headers.items():
            if key.lower() == lowered:
                return value
        return ""

    @property
    def content_type(self) -> str:
        return self.header("content-type").split(";")[0].strip().lower()

    @property
    def location(self) -> str:
        return self.header("location")

    @property
    def is_html(self) -> bool:
        return self.content_type in ("text/html", "")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随 3xx：返回原始响应，方便断言 303/301 的目标地址。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _build_cookie_jar(raw: str, host: str) -> cookiejar.CookieJar:
    """把 `--cookie` 的 "a=1; b=2" 文本装进 CookieJar（仅用于本次访问的主机）。"""
    jar = cookiejar.CookieJar()
    for chunk in raw.split(";"):
        chunk = chunk.strip()
        if not chunk or "=" not in chunk:
            continue
        name, value = chunk.split("=", 1)
        jar.set_cookie(
            cookiejar.Cookie(
                version=0,
                name=name.strip(),
                value=value.strip(),
                port=None,
                port_specified=False,
                domain=host,
                domain_specified=False,
                domain_initial_dot=False,
                path="/",
                path_specified=True,
                secure=False,
                expires=None,
                discard=True,
                comment=None,
                comment_url=None,
                rest={},
                rfc2109=False,
            )
        )
    return jar


class Site:
    """站点访问封装：统一超时、UA、Cookie 与「不跟随重定向」策略。"""

    def __init__(self, base: str, timeout: float = 5.0, cookie: str = "") -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        parsed = urllib.parse.urlsplit(self.base)
        self.host = parsed.netloc
        self.scheme = parsed.scheme
        jar = _build_cookie_jar(cookie, parsed.hostname or "") if cookie else cookiejar.CookieJar()
        self.has_cookie = bool(cookie)
        self._opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPCookieProcessor(jar)
        )
        self._opener.addheaders = [
            ("User-Agent", USER_AGENT),
            ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
            # 避免 gzip 让 body 不可读；标准库不便解压。
            ("Accept-Encoding", "identity"),
        ]

    def resolve(self, path: str) -> str:
        """把站内路径拼成绝对 URL。"""
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return self.base + (path if path.startswith("/") else "/" + path)

    def fetch(
        self, path: str, method: str = "GET", headers: dict[str, str] | None = None
    ) -> Response:
        """发起请求；3xx 不跟随，4xx/5xx 用 HTTPError 捕获后原样返回。

        ``headers`` 用于条件请求（If-None-Match），其余场景沿用默认请求头。
        """
        url = self.resolve(path)
        request = urllib.request.Request(url, method=method)
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with self._opener.open(request, timeout=self.timeout) as resp:
                body = b"" if method == "HEAD" else resp.read()
                return Response(url, resp.status, dict(resp.headers), body)
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = b"" if method == "HEAD" else exc.read()
            except OSError:
                pass
            headers = dict(exc.headers or {})
            return Response(url, exc.code, headers, body)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            return Response(url, None, {}, b"", error=str(reason))

    def probe(self, path: str) -> Response:
        """先 HEAD，遇到 405/501 或方法不支持时退回 GET（README 允许 405）。"""
        resp = self.fetch(path, "HEAD")
        if resp.status is None or resp.status in (405, 501):
            resp = self.fetch(path, "GET")
        return resp


# ---------------------------------------------------------------------------
# HTML 解析
# ---------------------------------------------------------------------------


@dataclass
class Control:
    """一个表单控件（input/textarea/select）的可访问名称线索。"""

    tag: str
    ident: str
    type: str
    aria_label: str
    aria_labelledby: str

    @property
    def is_hidden(self) -> bool:
        """type=hidden 的控件不可感知（如 csrf_token），不要求 label。"""
        return self.tag == "input" and self.type.lower() == "hidden"


class PageScan(HTMLParser):
    """收集单个页面里巡检关心的结构信息。

    只做「够用」的解析：标题、h1 数量、lang、meta、canonical、图片 alt、
    表单控件与其 label、站内 href/src、ld+json 片段。
    """

    #: 计入「站内资源」的标签与属性
    _LINK_ATTRS = {
        "a": ("href",),
        "link": ("href",),
        "script": ("src",),
        "img": ("src",),
        "source": ("src",),
        "video": ("src", "poster"),
        "audio": ("src",),
        "iframe": ("src",),
        "form": ("action",),
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.lang = ""
        self.h1_count = 0
        self.metas: list[dict[str, str]] = []
        self.canonical: list[str] = []
        self.images = 0
        self.images_without_alt: list[str] = []
        self.controls: list[Control] = []
        self.label_targets: set[str] = set()
        self.links: list[str] = []
        self.ld_json: list[str] = []

        self._in_title = False
        self._title_parts: list[str] = []
        self._capture: str = ""
        self._capture_parts: list[str] = []

    # -- 解析回调 ---------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: (value or "") for key, value in attrs}
        tag = tag.lower()

        if tag == "html":
            self.lang = attr.get("lang", "").strip()
        elif tag == "title":
            self._in_title = True
            self._title_parts = []
        elif tag == "h1":
            self.h1_count += 1
        elif tag == "meta":
            self.metas.append(attr)
        elif tag == "link" and "canonical" in attr.get("rel", "").lower().split():
            self.canonical.append(attr.get("href", "").strip())
        elif tag == "img":
            self.images += 1
            if "alt" not in attr:
                self.images_without_alt.append(attr.get("src", "<未知 src>"))
        elif tag in ("input", "textarea", "select"):
            self.controls.append(
                Control(
                    tag=tag,
                    ident=attr.get("id", ""),
                    type=attr.get("type", ""),
                    aria_label=attr.get("aria-label", "").strip(),
                    aria_labelledby=attr.get("aria-labelledby", "").strip(),
                )
            )
        elif tag == "label":
            target = attr.get("for", "").strip()
            if target:
                self.label_targets.add(target)
        elif tag == "script":
            script_type = attr.get("type", "").strip().lower()
            if script_type == "application/ld+json":
                self._capture = "ld+json"
                self._capture_parts = []

        for name in self._LINK_ATTRS.get(tag, ()):
            value = attr.get(name, "").strip()
            if value:
                self.links.append(value)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        if self._capture:
            self._capture_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title" and self._in_title:
            self._in_title = False
            self.title = "".join(self._title_parts).strip()
        elif tag == "script" and self._capture:
            self.ld_json.append("".join(self._capture_parts).strip())
            self._capture = ""

    # -- 便捷查询 ---------------------------------------------------------

    def meta_content(self, key: str, attr: str = "name") -> str:
        """取 <meta name|property="key" content="..."> 的值。"""
        for meta in self.metas:
            if meta.get(attr, "").strip().lower() == key.lower():
                return meta.get("content", "").strip()
        return ""

    def has_meta(self, key: str, attr: str = "name") -> bool:
        return bool(self.meta_content(key, attr))

    def unlabelled_controls(self) -> list[str]:
        """返回缺少可访问名称的控件描述（已排除 type=hidden）。"""
        missing: list[str] = []
        for control in self.controls:
            if control.is_hidden:
                continue
            if control.aria_label or control.aria_labelledby:
                continue
            if control.ident and control.ident in self.label_targets:
                continue
            desc = control.ident or control.type or control.tag
            missing.append(f"<{control.tag}#{desc}>")
        return missing

    def local_links(self) -> list[str]:
        """筛出同源、以 / 开头的站内链接（去掉锚点与外部链接）。"""
        result: list[str] = []
        for raw in self.links:
            if not raw.startswith("/") or raw.startswith("//"):
                continue
            cleaned = raw.split("#", 1)[0].strip()
            if cleaned:
                result.append(cleaned)
        return result


# ---------------------------------------------------------------------------
# 结果记录与输出
# ---------------------------------------------------------------------------


@dataclass
class Result:
    section: str
    name: str
    ok: bool
    detail: str = ""
    skipped: bool = False
    duration_ms: int = 0


class Checker:
    """收集检查结果并负责人类可读 / JSON 两种输出。"""

    def __init__(self, base: str, verbose: bool = False) -> None:
        self.base = base
        self.verbose = verbose
        self.results: list[Result] = []

    def _add(self, section: str, name: str, ok: bool, detail: str, skipped: bool) -> None:
        self.results.append(
            Result(section=section, name=name, ok=ok, detail=detail, skipped=skipped, duration_ms=0)
        )

    def passed(self, section: str, name: str, detail: str = "") -> None:
        self._add(section, name, True, detail, False)

    def failed(self, section: str, name: str, detail: str) -> None:
        self._add(section, name, False, detail, False)

    def skipped(self, section: str, name: str, reason: str) -> None:
        self._add(section, name, True, reason, True)

    def check(self, section: str, name: str, ok: bool, detail: str = "") -> None:
        """按布尔值记一条结果。"""
        if ok:
            self.passed(section, name, detail)
        else:
            self.failed(section, name, detail)

    # -- 统计与输出 -------------------------------------------------------

    @property
    def passed_count(self) -> int:
        return sum(1 for r in self.results if r.ok and not r.skipped)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if not r.ok)

    @property
    def skipped_count(self) -> int:
        return sum(1 for r in self.results if r.skipped)

    @property
    def failures(self) -> list[Result]:
        return [r for r in self.results if not r.ok]

    def render_text(self, duration: float, stream=None) -> None:
        """分节打印 ✓/✗，末尾汇总。"""
        out = stream or sys.stdout
        current = ""
        for result in self.results:
            if result.section != current:
                current = result.section
                print(f"\n■ {current}", file=out)
            if result.skipped:
                print(f"  – {result.name}（跳过：{result.detail}）", file=out)
            elif result.ok:
                detail = f"  {result.detail}" if (self.verbose and result.detail) else ""
                print(f"  ✓ {result.name}{detail}", file=out)
            else:
                print(f"  ✗ {result.name}  —— {result.detail}", file=out)

        total = self.passed_count + self.failed_count
        print("\n" + "─" * 56, file=out)
        print(
            f"汇总：检查 {total} 项 · 通过 {self.passed_count} · "
            f"失败 {self.failed_count} · 跳过 {self.skipped_count} · "
            f"耗时 {duration:.2f}s",
            file=out,
        )
        if self.failures:
            print("失败清单：", file=out)
            for result in self.failures:
                print(f"  ✗ [{result.section}] {result.name} —— {result.detail}", file=out)
        else:
            print("全部检查通过。", file=out)

    def to_json(self, duration: float) -> dict:
        return {
            "summary": {
                "base": self.base,
                "passed": self.passed_count,
                "failed": self.failed_count,
                "skipped": self.skipped_count,
                "total": self.passed_count + self.failed_count,
                "duration_seconds": round(duration, 3),
                "ok": self.failed_count == 0,
            },
            "results": [
                {
                    "section": r.section,
                    "name": r.name,
                    "ok": r.ok,
                    "detail": r.detail,
                    "skipped": r.skipped,
                }
                for r in self.results
            ],
        }


# ---------------------------------------------------------------------------
# 巡检上下文
# ---------------------------------------------------------------------------


@dataclass
class Context:
    """跨分节共享的状态：已抓到的 HTML 页面、动态发现的路由等。"""

    site: Site
    checker: Checker
    home: Response | None = None
    pages: list[tuple[str, str, PageScan]] = field(default_factory=list)
    has_posts: bool = False
    post_path: str | None = None
    tag_path: str | None = None
    feed: Response | None = None
    sitemap: Response | None = None
    authenticated: bool = False

    def remember_html(self, path: str, resp: Response) -> PageScan | None:
        """把 200 的 HTML 响应登记下来，供后续分节复用（避免重复请求）。"""
        if resp.status != 200 or not resp.is_html:
            return None
        scan = PageScan()
        try:
            scan.feed(resp.text)
        except Exception as exc:  # 解析器极端情况也不该中断巡检
            self.checker.failed(SECTION_HTML, f"{path} 解析", f"HTMLParser 抛错：{exc}")
            return None
        self.pages.append((path, resp.text, scan))
        return scan


# ---------------------------------------------------------------------------
# 第 1 节：页面可达性
# ---------------------------------------------------------------------------


def _fmt_status(resp: Response) -> str:
    if resp.status is None:
        return f"请求失败：{resp.error or '未知错误'}"
    return f"HTTP {resp.status}"


def _expect_status(checker: Checker, path: str, resp: Response, expected: int | tuple[int, ...],
                   extra: str = "") -> bool:
    """断言状态码，并把实际值写进 detail。"""
    wanted = (expected,) if isinstance(expected, int) else expected
    detail = _fmt_status(resp)
    if resp.status in wanted:
        suffix = f"，{extra}" if extra else ""
        checker.passed(SECTION_REACH, f"GET {path}", detail + suffix)
        return True
    hint = "/".join(str(code) for code in wanted)
    checker.failed(SECTION_REACH, f"GET {path}", f"{detail}（期望 {hint}）{('；' + extra) if extra else ''}")
    return False


def verify_reachability(ctx: Context) -> None:
    """第 1 节：静态路由、动态路由、404 页与后台鉴权。"""
    checker = ctx.checker
    site = ctx.site

    # -- 静态页面：应全部 200 --
    for path in (
        "/",
        "/page/2",
        "/archive",
        "/tags",
        "/about",
        "/search",
        "/search?q=SQLite",
        "/feed.xml",
        "/sitemap.xml",
        "/robots.txt",
        "/healthz",
        "/admin/login",
    ):
        resp = site.fetch(path)
        if (
            path == "/admin/login"
            and resp.status in (302, 303)
            and resp.location.rstrip("/").endswith("/admin")
        ):
            # 已登录时访问登录页会被跳回后台，这是正常行为，不算失败。
            checker.passed(SECTION_REACH, f"GET {path}",
                           f"HTTP {resp.status} → {resp.location}（已登录，登录页跳回后台）")
            continue
        if path == "/page/2" and resp.status in (301, 302, 404):
            # 文章不足一页时站点会把 /page/2 重定向或 404，这属于正常降级。
            checker.skipped(SECTION_REACH, f"GET {path} 返回 200",
                            f"{_fmt_status(resp)}：文章不足一页，无第 2 页可测")
            continue
        _expect_status(checker, path, resp, 200)
        if path == "/":
            ctx.home = resp
        elif path == "/feed.xml":
            ctx.feed = resp
        elif path == "/sitemap.xml":
            ctx.sitemap = resp
        if resp.status == 200 and resp.is_html:
            ctx.remember_html(path, resp)

    home = ctx.home
    home_html = home.text if home is not None and home.status == 200 else ""

    # -- 动态发现：首页第一篇章、/tags 第一个标签 --
    post_match = re.search(r'href="(/post/[^"#?]+)"', home_html)
    if post_match:
        ctx.post_path = post_match.group(1)
        ctx.has_posts = True
        resp = site.fetch(ctx.post_path)
        _expect_status(checker, ctx.post_path, resp, 200, "文章页（首页第一篇）")
        ctx.remember_html(ctx.post_path, resp)
    else:
        checker.skipped(SECTION_REACH, "GET /post/<slug> 返回 200",
                        "首页未发现任何文章链接：站点可能没有已发布文章")

    tags_resp = site.fetch("/tags")
    tag_html = tags_resp.text if tags_resp.status == 200 else ""
    tag_match = re.search(r'href="(/tag/[^"#?]+)"', tag_html)
    if tag_match:
        ctx.tag_path = tag_match.group(1)
        resp = site.fetch(ctx.tag_path)
        _expect_status(checker, ctx.tag_path, resp, 200, "标签页（/tags 第一个）")
        ctx.remember_html(ctx.tag_path, resp)
    else:
        checker.skipped(SECTION_REACH, "GET /tag/<tag> 返回 200",
                        "标签页未发现标签链接：站点可能还没有标签")

    # -- /nope 必须 404，且是带 404 字样的 HTML 错误页 --
    resp = site.fetch("/nope")
    if resp.status != 404:
        checker.failed(SECTION_REACH, "GET /nope 返回 404", f"{_fmt_status(resp)}（期望 404）")
    else:
        body = resp.text
        looks_html = "<html" in body.lower()
        has_404 = "404" in body
        detail = f"HTTP 404，Content-Type={resp.content_type or '空'}"
        if looks_html and has_404:
            checker.passed(SECTION_REACH, "GET /nope 返回自定义 404 页", detail + "，含 <html> 与 404 文案")
        else:
            missing = []
            if not looks_html:
                missing.append("缺少 <html>")
            if not has_404:
                missing.append("正文无 404 字样")
            checker.failed(SECTION_REACH, "GET /nope 返回自定义 404 页",
                           detail + "，" + "、".join(missing))

    # -- /admin 鉴权：未登录 303 → /admin/login；带 cookie 时 200 --
    resp = site.fetch("/admin")
    if site.has_cookie:
        ctx.authenticated = resp.status == 200
        if resp.status == 200:
            checker.passed(SECTION_REACH, "GET /admin（已带 cookie）", "HTTP 200")
            ctx.remember_html("/admin", resp)
        else:
            checker.failed(
                SECTION_REACH,
                "GET /admin（已带 cookie）",
                f"{_fmt_status(resp)}（期望 200；cookie 可能已过期，或会话未生效）",
            )
    else:
        location = resp.location
        if resp.status == 303 and "/admin/login" in location:
            checker.passed(SECTION_REACH, "GET /admin（未登录）", f"HTTP 303 → {location}")
        elif resp.status == 303:
            checker.failed(SECTION_REACH, "GET /admin（未登录）",
                           f"HTTP 303 但 Location={location!r}，未指向 /admin/login")
        else:
            checker.failed(SECTION_REACH, "GET /admin（未登录）",
                           f"{_fmt_status(resp)}（期望 303 → /admin/login）")

    # -- favicon：允许 200 或 302 重定向到静态资源 --
    resp = site.fetch("/favicon.ico")
    if resp.status in (200, 302):
        checker.passed(SECTION_REACH, "GET /favicon.ico", f"{_fmt_status(resp)}"
                       + (f" → {resp.location}" if resp.location else ""))
    else:
        checker.failed(SECTION_REACH, "GET /favicon.ico",
                       f"{_fmt_status(resp)}（期望 200 或 302）")


# ---------------------------------------------------------------------------
# 第 2 节：HTML 结构
# ---------------------------------------------------------------------------


def _aggregate(checker: Checker, section: str, name: str, offenders: list[str],
               success: str, limit: int = 8) -> None:
    """把「多页面同类问题」合并成一条结果，失败时列出问题页面。"""
    if offenders:
        shown = "；".join(offenders[:limit])
        more = f" 等 {len(offenders)} 处" if len(offenders) > limit else ""
        checker.failed(section, name, shown + more)
    else:
        checker.passed(section, name, success)


def verify_html(ctx: Context) -> None:
    """第 2 节：结构与可访问性，以及站内资源可达性。"""
    checker = ctx.checker
    if not ctx.pages:
        checker.skipped(SECTION_HTML, "HTML 结构检查", "没有可检查的 200 HTML 页面")
        return

    scan_by_path = {path: scan for path, _html, scan in ctx.pages}
    count = len(ctx.pages)

    # 1) <h1> 恰好 1 个
    bad = [f"{path}（{scan.h1_count} 个）" for path, scan in scan_by_path.items() if scan.h1_count != 1]
    _aggregate(checker, SECTION_HTML, "<h1> 恰好 1 个", bad, f"{count} 个页面均为 1 个 <h1>")

    # 2) 分页页的「首页」导航项：视觉高亮（.is-active）与 aria-current 必须同时出现。
    #    曾经 /page/2 上 is-active 命中（条件含 /page/），aria-current 只看 == "/"，
    #    视觉上高亮、读屏读不到「当前页」。
    page2 = next(((path, text) for path, text, _scan in ctx.pages if path == "/page/2"), None)
    nav_home_label = '/page/2 的「首页」导航带 aria-current="page"'
    if page2 is None:
        checker.skipped(SECTION_HTML, nav_home_label, "没有可检查的 /page/2（文章不足一页）")
    else:
        match = re.search(r'<a[^>]*class="[^"]*\bnav__link\b[^"]*"[^>]*href="/"[^>]*>首页</a>', page2[1])
        if match is None:
            checker.failed(SECTION_HTML, nav_home_label,
                           "主导航里找不到「首页」链接（class=nav__link、href=/）")
        elif 'aria-current="page"' in match.group(0):
            checker.passed(SECTION_HTML, nav_home_label, match.group(0).strip()[:120])
        else:
            checker.failed(SECTION_HTML, nav_home_label,
                           f"该链接没有 aria-current=\"page\"：{match.group(0).strip()!r}")

    # 3) <title> 非空
    bad = [f"{path}（title 为空）" for path, scan in scan_by_path.items() if not scan.title]
    _aggregate(checker, SECTION_HTML, "<title> 非空", bad, f"{count} 个页面 <title> 均非空")

    # 4) <html lang> 存在
    bad = [f"{path}（缺 lang）" for path, scan in scan_by_path.items() if not scan.lang]
    _aggregate(checker, SECTION_HTML, "<html lang> 存在", bad,
               f"{count} 个页面 lang 均存在（如 {next(iter(scan_by_path.values())).lang}）")

    # 5) meta description 存在（后台页 noindex，不要求 SEO 描述）
    offenders: list[str] = []
    checked = 0
    for path, scan in scan_by_path.items():
        if path.startswith("/admin"):
            continue
        checked += 1
        if not scan.has_meta("description"):
            offenders.append(f"{path}（缺 meta description）")
    _aggregate(checker, SECTION_HTML, "meta name=description 存在", offenders,
               f"{checked} 个前台页面均有 meta description")

    # 6) <img> 均有 alt
    offenders = []
    total_images = 0
    for path, scan in scan_by_path.items():
        total_images += scan.images
        if scan.images_without_alt:
            offenders.append(f"{path}（缺 alt：{scan.images_without_alt[0]}）")
    _aggregate(checker, SECTION_HTML, "<img> 均有 alt 属性", offenders,
               f"{count} 个页面共 {total_images} 张图片均有 alt")

    # 7) 表单控件有 label[for] / aria-label / aria-labelledby
    offenders = []
    for path, scan in scan_by_path.items():
        missing = scan.unlabelled_controls()
        if missing:
            offenders.append(f"{path}（{'、'.join(missing[:3])}）")
    _aggregate(checker, SECTION_HTML, "表单控件均可访问命名（label/aria-*）", offenders,
               f"{count} 个页面的表单控件均有 label 或 aria 属性")

    # 8) 站内资源（href/src）可达，去重后最多校验 MAX_LINK_CHECKS 个
    probe_cache: dict[str, int | None] = {}

    def probe_status(path: str) -> int | None:
        if path not in probe_cache:
            resp = ctx.site.probe(path)
            probe_cache[path] = resp.status
        return probe_cache[path]

    checked_urls: set[str] = set()
    for path, _html, scan in ctx.pages:
        links = []
        for link in scan.local_links():
            if link not in links:
                links.append(link)
        if not links:
            checker.skipped(SECTION_HTML, f"{path} 站内资源", "页面没有站内 href/src 链接")
            continue
        broken: list[str] = []
        for link in links:
            if len(checked_urls) >= MAX_LINK_CHECKS and link not in checked_urls:
                break
            checked_urls.add(link)
            status = probe_status(link)
            if status not in ALLOWED_LINK_STATUS:
                broken.append(f"{link} → {status if status is not None else '请求失败'}")
        detail = f"{len(links)} 个站内链接全部可达"
        if checker.verbose:
            detail += f"（累计去重 {len(checked_urls)} 个；{' '.join(links[:6])}…）"
        if broken:
            checker.failed(SECTION_HTML, f"{path} 站内资源",
                           "坏链：" + "；".join(broken[:6]) + (f" 等 {len(broken)} 个" if len(broken) > 6 else ""))
        else:
            checker.passed(SECTION_HTML, f"{path} 站内资源", detail)

    # 9) 主题皮肤：html 同时带 data-skin / data-default-skin，且值与站点默认一致；
    #    页头/侧栏的「外观」菜单提供 ink/nes/island/bubbletea 与 跟随系统/浅色/深色 选项。
    skin_offenders: list[str] = []
    menu_offenders: list[str] = []
    for path, html_text, _scan in ctx.pages:
        html_match = re.search(r"<html\b[^>]*>", html_text, re.I)
        tag = html_match.group(0) if html_match else ""
        skin_match = re.search(r'\bdata-skin="([^"]+)"', tag)
        default_match = re.search(r'\bdata-default-skin="([^"]+)"', tag)
        if not skin_match or not default_match:
            skin_offenders.append(f"{path}（缺 data-skin 或 data-default-skin）")
        elif (
            skin_match.group(1) not in SKIN_IDS
            or default_match.group(1) not in SKIN_IDS
        ):
            skin_offenders.append(
                f"{path}（data-skin={skin_match.group(1)!r} / default={default_match.group(1)!r}）"
            )
        elif skin_match.group(1) != default_match.group(1):
            skin_offenders.append(
                f"{path}（服务端 data-skin={skin_match.group(1)!r} 与默认 {default_match.group(1)!r} 不一致）"
            )

        missing: list[str] = []
        if 'class="appearance ' not in html_text and 'class="appearance"' not in html_text:
            missing.append("外观菜单")
        for value in SKIN_IDS:
            if f'data-skin-value="{value}"' not in html_text:
                missing.append(f"皮肤选项 {value}")
        for value in ("system", "light", "dark"):
            if f'data-theme-value="{value}"' not in html_text:
                missing.append(f"配色选项 {value}")
        if "localStorage.getItem(\"skin\")" not in html_text:
            missing.append("防闪烁皮肤脚本")
        if missing:
            menu_offenders.append(f"{path}（缺 {'、'.join(missing)}）")
    _aggregate(
        checker,
        SECTION_HTML,
        "html 带合法的 data-skin / data-default-skin",
        skin_offenders,
        f"{count} 个页面均带 data-skin 与 data-default-skin，且服务端值与默认主题一致",
    )
    _aggregate(
        checker,
        SECTION_HTML,
        "每页都有「外观」菜单（ink/nes/island/bubbletea × 跟随系统/浅色/深色）",
        menu_offenders,
        f"{count} 个页面均含外观菜单、四种皮肤与三种配色选项",
    )


# ---------------------------------------------------------------------------
# 第 3 节：SEO / 元信息
# ---------------------------------------------------------------------------


def _ld_json_items(scan: PageScan) -> tuple[list[dict], list[str]]:
    """把页面里每块 ld+json 解析成扁平的对象列表，同时收集解析错误。"""
    items: list[dict] = []
    problems: list[str] = []
    for index, blob in enumerate(scan.ld_json, start=1):
        try:
            data = json.loads(blob)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {index} 块 JSON 解析失败：{exc.msg}（位置 {exc.pos}）")
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict):
                items.append(item)
    return items, problems


def _iso_datetime(value: str) -> datetime | None:
    """解析 JSON-LD 里的 ISO 8601 时间；带 Z 的写法转成 +00:00 再解析。"""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _search_action_target(action: dict) -> str:
    """取 SearchAction 的 target：EntryPoint 对象/数组与纯字符串三种写法都认。"""
    target = action.get("target")
    candidates = target if isinstance(target, list) else [target]
    for candidate in candidates:
        if isinstance(candidate, dict):
            value = candidate.get("urlTemplate") or candidate.get("url") or ""
        else:
            value = candidate or ""
        if value:
            return str(value)
    return ""


def _description_entries(ctx: Context) -> dict[str, str]:
    """取「最容易被分享、也最容易复制同一句话」的若干页面的 description。

    路径固定为首页、第 2 页、归档、标签索引、标签页、关于、搜索、404：
    这正是审计里「8 个页面描述全一样」的那一组。404 页不在 200 抓取集合里
    （可达性那节只登记成功的 HTML），所以单独按 404 语义取一次。
    """
    entries: dict[str, str] = {}
    wanted = {"/", "/page/2", "/archive", "/tags", "/about", "/search"}
    if ctx.tag_path:
        wanted.add(ctx.tag_path)
    for path, _html, scan in ctx.pages:
        if path in wanted:
            entries[path] = scan.meta_content("description")
    resp = ctx.site.fetch("/nope")
    if resp.status == 404 and resp.is_html:
        scan = PageScan()
        scan.feed(resp.text)
        entries["/nope"] = scan.meta_content("description")
    return entries


def verify_seo(ctx: Context) -> None:
    """第 3 节：Open Graph、canonical、结构化数据，以及 SITE_URL 一致性。"""
    checker = ctx.checker
    if not ctx.pages:
        checker.skipped(SECTION_SEO, "SEO 元信息检查", "没有可检查的 200 HTML 页面")
        return

    # 后台页 noindex，不参与 SEO 断言
    targets = [(path, scan) for path, _html, scan in ctx.pages if not path.startswith("/admin")]
    if not targets:
        checker.skipped(SECTION_SEO, "SEO 元信息检查", "只有后台页面可检查")
        return

    og_keys = ("og:title", "og:description", "og:image", "og:url")
    offenders: list[str] = []
    for path, scan in targets:
        missing = [key for key in og_keys if not scan.meta_content(key, attr="property")]
        if missing:
            offenders.append(f"{path}（缺 {'、'.join(missing)}）")
    _aggregate(checker, SECTION_SEO, "og:title/description/image/url 齐全且非空", offenders,
                   f"{len(targets)} 个页面 OG 四件套齐全")

    offenders = [f"{path}（缺 canonical）" for path, scan in targets if not scan.canonical or not scan.canonical[0]]
    _aggregate(checker, SECTION_SEO, "canonical 存在", offenders,
                   f"{len(targets)} 个页面均有 canonical")

    # og:url / canonical 的主机应与 --base 一致（排查 SITE_URL 配错）
    base_host = ctx.site.host
    offenders = []
    for path, scan in targets:
        og_url = scan.meta_content("og:url", attr="property")
        for candidate in (og_url, scan.canonical[0] if scan.canonical else ""):
            if not candidate:
                continue
            host = urllib.parse.urlsplit(candidate).netloc
            if host and host != base_host:
                offenders.append(f"{path}（{candidate} 的主机 {host} ≠ {base_host}）")
                break
    _aggregate(checker, SECTION_SEO, f"canonical/og:url 主机与 --base 一致（{base_host}）", offenders,
                   f"canonical/og:url 均指向 {base_host}")

    # og:title 必须有区分度：曾经全站默认取站名，分享任何标签页/归档页都只有「砚边」。
    og_titles: dict[str, list[str]] = {}
    for path, scan in targets:
        og_titles.setdefault(scan.meta_content("og:title", attr="property"), []).append(path)
    duplicates = [
        f"{title!r} 同时出现在 {'、'.join(paths)}"
        for title, paths in og_titles.items()
        if len(paths) > 1
    ]
    _aggregate(checker, SECTION_SEO, "og:title 各页面互不相同", duplicates,
                   f"{len(targets)} 个页面 og:title 均不同")

    # 非文章页的 og:title 应与 <title> 一致（文章页按惯例只放文章标题，不带站名后缀）。
    mismatched = [
        f"{path}（og:title={scan.meta_content('og:title', attr='property')!r} ≠ title={scan.title!r}）"
        for path, scan in targets
        if path != ctx.post_path
        and scan.title
        and scan.meta_content("og:title", attr="property") != scan.title
    ]
    non_post_count = len(targets) - (1 if ctx.post_path else 0)
    _aggregate(checker, SECTION_SEO, "非文章页 og:title 与 <title> 一致", mismatched,
                   f"{non_post_count} 个非文章页 og:title 与 <title> 一致")

    # description 的区分度：分享卡与搜索结果里，这一段和标题一起出现三遍
    # （meta / og / twitter），全站复制同一句等于每张卡都长得一样。
    descriptions = _description_entries(ctx)
    by_text: dict[str, list[str]] = {}
    for path, text in descriptions.items():
        by_text.setdefault(text, []).append(path)
    duplicates = [
        f"{text!r} 同时出现在 {'、'.join(paths)}"
        for text, paths in by_text.items()
        if len(paths) > 1
    ]
    _aggregate(checker, SECTION_SEO, "description 各页面互不相同", duplicates,
                   f"{len(descriptions)} 个页面 description 均不同")

    too_long = [
        f"{path}（{len(text)} 字符：{text!r}）"
        for path, text in descriptions.items()
        if len(text) > DESCRIPTION_MAX
    ]
    _aggregate(checker, SECTION_SEO, f"description 长度 ≤{DESCRIPTION_MAX} 字符", too_long,
                   f"全部不超过 {DESCRIPTION_MAX} 字符")

    dirty = [
        f"{path}（{text!r}）"
        for path, text in descriptions.items()
        if not text.strip() or "<" in text or ">" in text or "&amp;" in text or "&#" in text
    ]
    _aggregate(checker, SECTION_SEO, "description 为纯文本（无 HTML 标签与实体残留）", dirty,
                   f"{len(descriptions)} 个页面的 description 均为纯文本")

    # 全站 ld+json：首页 WebSite 必须带 SearchAction（搜索引擎据此给站内搜索入口）。
    home_scan = next((scan for path, _html, scan in ctx.pages if path == "/"), None)
    if home_scan is None:
        checker.skipped(SECTION_SEO, "首页 WebSite JSON-LD 含 SearchAction", "首页未能抓取")
    else:
        site_items, site_problems = _ld_json_items(home_scan)
        if site_problems:
            checker.failed(SECTION_SEO, "首页 application/ld+json 可解析", "；".join(site_problems))
        websites = [item for item in site_items if item.get("@type") == "WebSite"]
        actions: list[dict] = []
        for website in websites:
            raw = website.get("potentialAction") or []
            for action in raw if isinstance(raw, list) else [raw]:
                if isinstance(action, dict) and action.get("@type") == "SearchAction":
                    actions.append(action)
        if actions:
            checker.passed(SECTION_SEO, "首页 WebSite JSON-LD 含 SearchAction",
                           f"{len(actions)} 个 SearchAction")
            expected = f"{ctx.site.base}/search?q={{search_term_string}}"
            problems: list[str] = []
            for action in actions:
                target = _search_action_target(action)
                query_input = str(action.get("query-input") or "")
                if target != expected:
                    problems.append(f"target={target!r}（期望 {expected!r}）")
                if query_input != "required name=search_term_string":
                    problems.append(f"query-input={query_input!r}（期望 'required name=search_term_string'）")
            _aggregate(checker, SECTION_SEO, "SearchAction target/query-input 正确", problems,
                       f"target 指向 {expected}，query-input 声明 search_term_string")
        else:
            checker.failed(SECTION_SEO, "首页 WebSite JSON-LD 含 SearchAction",
                           f"首页 {len(home_scan.ld_json)} 块 ld+json 里没有 WebSite.potentialAction"
                           "（@type=SearchAction）")

    # 文章页 ld+json：BlogPosting + publisher + dateModified 不早于 datePublished
    if not ctx.post_path:
        checker.skipped(SECTION_SEO, "文章页 application/ld+json 含 BlogPosting", "站点没有已发布文章")
        return
    scan = next((scan for path, _html, scan in ctx.pages if path == ctx.post_path), None)
    if scan is None:
        checker.skipped(SECTION_SEO, "文章页 application/ld+json 含 BlogPosting", "文章页未能抓取")
        return
    if not scan.ld_json:
        checker.failed(SECTION_SEO, "文章页 application/ld+json 含 BlogPosting",
                       f"{ctx.post_path} 内没有 application/ld+json 块")
        return
    items, problems = _ld_json_items(scan)
    if problems:
        checker.failed(SECTION_SEO, "文章页 application/ld+json 可解析", "；".join(problems))
    postings = [item for item in items if item.get("@type") == "BlogPosting"]
    if postings:
        checker.passed(SECTION_SEO, "文章页 application/ld+json 含 BlogPosting",
                       f"{ctx.post_path} 共 {len(scan.ld_json)} 块 ld+json，@type=BlogPosting")
    else:
        kinds = sorted({str(item.get("@type")) for item in items}) or ["（无可解析对象）"]
        checker.failed(SECTION_SEO, "文章页 application/ld+json 含 BlogPosting",
                       f"{ctx.post_path} 的 {len(scan.ld_json)} 块 ld+json 里没有 \"@type\": \"BlogPosting\""
                       f"（实际 {'、'.join(kinds)}）")

    # publisher：Google 要求 Organization 有 name 与可直接抓取的绝对 logo URL。
    offenders: list[str] = []
    for item in postings:
        publisher = item.get("publisher")
        if not isinstance(publisher, dict):
            offenders.append("缺 publisher")
            continue
        name = str(publisher.get("name") or "").strip()
        logo = publisher.get("logo")
        logo_url = str((logo or {}).get("url") or "").strip() if isinstance(logo, dict) else ""
        if not name:
            offenders.append("publisher.name 为空")
        if not logo_url.lower().startswith(("http://", "https://")):
            offenders.append(f"publisher.logo.url 不是绝对 URL（{logo_url!r}）")
    _aggregate(checker, SECTION_SEO, "文章页 JSON-LD publisher 含 name 与绝对 URL logo", offenders,
               "@type=Organization，name 与绝对 logo.url 齐全")

    # dateModified 早于 datePublished 会被结构化数据校验判成数据错误。
    offenders = []
    for item in postings:
        published = _iso_datetime(item.get("datePublished", ""))
        modified = _iso_datetime(item.get("dateModified", ""))
        if published is None:
            offenders.append(f"datePublished 缺失或非 ISO 8601（{item.get('datePublished')!r}）")
        elif modified is None:
            offenders.append(f"dateModified 缺失或非 ISO 8601（{item.get('dateModified')!r}）")
        else:
            try:
                if modified < published:
                    offenders.append(
                        f"dateModified {item['dateModified']} 早于 datePublished {item['datePublished']}"
                    )
            except TypeError:  # 一条带时区一条不带，无法比较
                offenders.append(
                    f"dateModified/datePublished 时区写法不一致（{item['dateModified']!r} vs "
                    f"{item['datePublished']!r}）"
                )
    _aggregate(checker, SECTION_SEO, "文章页 JSON-LD dateModified 不早于 datePublished", offenders,
               "dateModified ≥ datePublished")

    # 未来时间：本站没有定时发布，datePublished 晚于当前时刻说明发布时间填错了。
    offenders = []
    now = datetime.now(timezone.utc)
    for item in postings:
        published = _iso_datetime(item.get("datePublished", ""))
        if published is None:
            continue  # 缺失或格式问题上一条已经报过
        try:
            if published > now + timedelta(seconds=120):
                offenders.append(f"datePublished {item['datePublished']} 晚于当前时间")
        except TypeError:  # 一条带时区一条不带，无法比较
            continue
    _aggregate(checker, SECTION_SEO, "文章页 JSON-LD datePublished 不是未来时间", offenders,
               "datePublished ≤ 当前时间")


# ---------------------------------------------------------------------------
# 第 4 节：RSS / Sitemap
# ---------------------------------------------------------------------------


def _parse_xml(checker: Checker, section: str, name: str, resp: Response) -> ET.Element | None:
    """解析 XML，失败时记录具体错误位置。"""
    if resp.status != 200:
        checker.failed(section, name, f"{_fmt_status(resp)}（期望 200）")
        return None
    try:
        return ET.fromstring(resp.body)
    except ET.ParseError as exc:
        checker.failed(section, name, f"XML 解析失败：{exc}")
        return None


def verify_feeds(ctx: Context) -> None:
    """第 4 节：feed.xml 与 sitemap.xml 的结构完整性。"""
    checker = ctx.checker
    site = ctx.site

    # -- feed.xml --
    feed = ctx.feed if ctx.feed is not None else site.fetch("/feed.xml")
    root = _parse_xml(checker, SECTION_FEED, "feed.xml 为合法 XML", feed)
    if root is not None:
        checker.passed(SECTION_FEED, "feed.xml 为合法 XML", f"根元素 <{root.tag}>")
        channel = root.find("channel")
        if channel is None:
            checker.failed(SECTION_FEED, "feed.xml 含 <channel>", "未找到 <channel> 节点")
        else:
            checker.passed(SECTION_FEED, "feed.xml 含 <channel>")
            items = channel.findall("item")
            if items:
                checker.passed(SECTION_FEED, "feed.xml item 数量 > 0", f"{len(items)} 条")
            elif ctx.has_posts:
                checker.failed(SECTION_FEED, "feed.xml item 数量 > 0",
                               "首页有文章但 feed 里 0 条 item")
            else:
                checker.skipped(SECTION_FEED, "feed.xml item 数量 > 0", "站点暂无已发布文章")

            complete = 0
            for item in items:
                if all(item.find(tag) is not None and (item.find(tag).text or "").strip()
                       for tag in ("title", "link", "pubDate")):
                    complete += 1
            if complete:
                checker.passed(SECTION_FEED, "feed.xml item 含 title/link/pubDate",
                               f"{complete}/{len(items)} 条完整")
            elif items:
                checker.failed(SECTION_FEED, "feed.xml item 含 title/link/pubDate",
                               f"{len(items)} 条 item 中没有一条同时包含 title/link/pubDate")
            else:
                checker.skipped(SECTION_FEED, "feed.xml item 含 title/link/pubDate", "没有 item 可检查")

            # 未来时间：本站没有定时发布，pubDate 晚于当前时刻说明发布时间填错了。
            offenders = []
            now = datetime.now(timezone.utc)
            for item in items:
                raw = item.find("pubDate")
                text = (raw.text or "").strip() if raw is not None else ""
                if not text:
                    continue
                try:
                    published = parsedate_to_datetime(text)
                except (TypeError, ValueError):
                    continue
                if published is not None and published.tzinfo is not None:
                    if published > now + timedelta(seconds=120):
                        offenders.append(
                            f"{(item.findtext('title') or '?').strip()}（{text}）"
                        )
            if offenders:
                checker.failed(SECTION_FEED, "feed.xml 没有未来发布时间",
                               "；".join(offenders[:3]))
            else:
                checker.passed(SECTION_FEED, "feed.xml 没有未来发布时间")

    # -- sitemap.xml --
    sitemap = ctx.sitemap if ctx.sitemap is not None else site.fetch("/sitemap.xml")
    root = _parse_xml(checker, SECTION_FEED, "sitemap.xml 为合法 XML", sitemap)
    if root is None:
        return
    checker.passed(SECTION_FEED, "sitemap.xml 为合法 XML", f"根元素 <{root.tag}>")

    locs: list[str] = []
    for node in root.iter():
        if node.tag.endswith("loc") and (node.text or "").strip():
            locs.append(node.text.strip())

    if len(locs) >= 5:
        checker.passed(SECTION_FEED, "sitemap.xml URL 数量 >= 5", f"{len(locs)} 条")
    elif ctx.has_posts:
        checker.failed(SECTION_FEED, "sitemap.xml URL 数量 >= 5", f"只有 {len(locs)} 条")
    else:
        checker.skipped(SECTION_FEED, "sitemap.xml URL 数量 >= 5",
                        f"站点暂无文章，只有 {len(locs)} 条静态页")

    paths = {urllib.parse.urlsplit(loc).path or "/" for loc in locs}
    if "/" in paths:
        checker.passed(SECTION_FEED, "sitemap.xml 含首页 URL")
    else:
        checker.failed(SECTION_FEED, "sitemap.xml 含首页 URL", f"未找到 /；现有：{sorted(paths)[:6]}")

    if not ctx.post_path:
        checker.skipped(SECTION_FEED, "sitemap.xml 含文章 URL", "站点暂无已发布文章")
    elif ctx.post_path in paths:
        checker.passed(SECTION_FEED, "sitemap.xml 含文章 URL", ctx.post_path)
    else:
        checker.failed(SECTION_FEED, "sitemap.xml 含文章 URL",
                       f"未找到 {ctx.post_path}；现有 {len(paths)} 条路径")


# ---------------------------------------------------------------------------
# 第 5 节：HTTP 头
# ---------------------------------------------------------------------------


def verify_headers(ctx: Context) -> None:
    """第 5 节：静态资源与页面的缓存头、CSP、健康检查 JSON。"""
    checker = ctx.checker
    site = ctx.site

    resp = site.fetch("/static/style.css?v=1")
    cache_control = resp.header("cache-control")
    if resp.status != 200:
        checker.failed(SECTION_HEAD, "/static/style.css?v=1 可访问", _fmt_status(resp))
    elif "immutable" in cache_control.lower():
        checker.passed(SECTION_HEAD, "/static/style.css?v=1 Cache-Control 含 immutable", cache_control)
    else:
        checker.failed(SECTION_HEAD, "/static/style.css?v=1 Cache-Control 含 immutable",
                       f"实际 Cache-Control={cache_control!r}")

    style_css = resp.text if resp.status == 200 else ""
    if '[data-skin="nes"]' in style_css and "@font-face" in style_css:
        checker.passed(SECTION_HEAD, "style.css 含 NES 皮肤与像素字体声明",
                       '[data-skin="nes"] + @font-face')
    else:
        checker.failed(SECTION_HEAD, "style.css 含 NES 皮肤与像素字体声明",
                       "缺少 [data-skin=\"nes\"] 规则或 @font-face 声明")

    resp = site.fetch("/static/fonts/press-start-2p-latin.woff2")
    font_size = len(resp.body)
    if resp.status != 200:
        checker.failed(SECTION_HEAD, "像素字体文件可访问", _fmt_status(resp))
    elif font_size == 0 or font_size > 20000:
        checker.failed(SECTION_HEAD, "像素字体文件可访问",
                       f"HTTP 200 但大小异常：{font_size}B（期望 ≤20KB）")
    elif resp.content_type != "font/woff2":
        checker.failed(SECTION_HEAD, "像素字体文件可访问",
                       f"HTTP 200 · {font_size}B，但 Content-Type={resp.content_type!r}（期望 font/woff2）")
    else:
        checker.passed(SECTION_HEAD, "像素字体文件可访问",
                       f"HTTP 200 · {font_size}B · {resp.content_type or '未知类型'}")

    resp = site.fetch("/static/favicon.svg")
    cache_control = resp.header("cache-control")
    if resp.status != 200:
        checker.failed(SECTION_HEAD, "/static/favicon.svg 可访问", _fmt_status(resp))
    elif cache_control:
        checker.passed(SECTION_HEAD, "/static/favicon.svg 有 Cache-Control", cache_control)
    else:
        checker.failed(SECTION_HEAD, "/static/favicon.svg 有 Cache-Control", "响应缺少 Cache-Control")

    resp = site.fetch("/")
    cache_control = resp.header("cache-control")
    csp = resp.header("content-security-policy")
    if cache_control:
        checker.passed(SECTION_HEAD, "首页有 Cache-Control", cache_control)
    else:
        checker.failed(SECTION_HEAD, "首页有 Cache-Control", "响应缺少 Cache-Control")
    if "default-src 'self'" in csp:
        checker.passed(SECTION_HEAD, "首页 CSP 含 default-src 'self'", csp)
    elif not csp:
        checker.failed(SECTION_HEAD, "首页 CSP 含 default-src 'self'", "响应缺少 Content-Security-Policy")
    else:
        checker.failed(SECTION_HEAD, "首页 CSP 含 default-src 'self'", f"实际 CSP={csp!r}")

    # 点击劫持：CSP 的 frame-ancestors 是现代写法，X-Frame-Options 留给老浏览器，两条都要在。
    if "frame-ancestors 'self'" in csp:
        checker.passed(SECTION_HEAD, "首页 CSP 含 frame-ancestors 'self'", "禁止外站嵌入")
    else:
        checker.failed(SECTION_HEAD, "首页 CSP 含 frame-ancestors 'self'",
                       f"实际 CSP={csp!r}")
    xfo = resp.header("x-frame-options")
    if xfo.upper() == "SAMEORIGIN":
        checker.passed(SECTION_HEAD, "首页 X-Frame-Options 为 SAMEORIGIN", xfo)
    else:
        checker.failed(SECTION_HEAD, "首页 X-Frame-Options 为 SAMEORIGIN",
                       f"实际 X-Frame-Options={xfo!r}")

    resp = site.fetch("/healthz")
    if resp.status != 200:
        checker.failed(SECTION_HEAD, "/healthz 返回 200 JSON", _fmt_status(resp))
        return
    try:
        payload = json.loads(resp.text)
    except json.JSONDecodeError as exc:
        checker.failed(SECTION_HEAD, "/healthz 返回 200 JSON", f"JSON 解析失败：{exc}；原文={resp.text[:80]!r}")
        return
    if isinstance(payload, dict) and payload.get("status") == "ok":
        checker.passed(SECTION_HEAD, "/healthz 返回 200 JSON", "status=ok")
    else:
        checker.failed(SECTION_HEAD, "/healthz 返回 200 JSON", f"status 字段不为 ok；实际={payload!r}")


def verify_head(ctx: Context) -> None:
    """第 5 节补充：HEAD 与 GET 同语义（抓取器/监控先发 HEAD 探活，405 会被当成故障）。

    断言 200、Content-Length 与 GET 实体长度一致、Content-Type 与 GET 相同。
    「响应体为空」由 Content-Length 间接证明：标准库按 HTTP 语义丢弃 HEAD 实体，
    长度对得上才说明服务端既没少发头也没把实体混进来。
    """
    checker = ctx.checker
    site = ctx.site
    for path in _head_probe_paths(ctx):
        get_resp = site.fetch(path)
        if get_resp.status != 200:
            checker.skipped(SECTION_HEAD, f"HEAD {path} 与 GET 一致",
                            f"GET 为 {_fmt_status(get_resp)}，跳过对照")
            continue
        head_resp = site.fetch(path, "HEAD")
        if head_resp.status != 200:
            checker.failed(SECTION_HEAD, f"HEAD {path} 与 GET 一致",
                           f"{_fmt_status(head_resp)}（期望 200）")
            continue
        problems: list[str] = []
        if head_resp.content_type != get_resp.content_type:
            problems.append(
                f"Content-Type={head_resp.content_type or '空'} ≠ GET {get_resp.content_type or '空'}"
            )
        length = head_resp.header("content-length")
        if not length.isdigit():
            problems.append("响应头缺 Content-Length")
        elif int(length) != len(get_resp.body):
            problems.append(
                f"Content-Length={length} ≠ GET 实体 {len(get_resp.body)}B"
            )
        if problems:
            checker.failed(SECTION_HEAD, f"HEAD {path} 与 GET 一致", "；".join(problems))
        else:
            checker.passed(SECTION_HEAD, f"HEAD {path} 与 GET 一致",
                           f"200 · Content-Length={length} · {head_resp.content_type}")


def _head_probe_paths(ctx: Context) -> list[str]:
    """HEAD 断言覆盖的 12 条路径；文章页与标签页用巡检时实际发现的地址。"""
    paths = ["/", "/page/2"]
    if ctx.post_path:
        paths.append(ctx.post_path)
    paths.extend(["/archive", "/tags"])
    if ctx.tag_path:
        paths.append(ctx.tag_path)
    paths.extend(
        ["/about", "/search", "/feed.xml", "/sitemap.xml", "/robots.txt", "/healthz"]
    )
    return paths


def _flip_etag(etag: str) -> str:
    """把 ETag 摘要的最后一位十六进制定值改掉，模拟「内容已经变了」的旧校验值。"""
    parts = etag.split('"')
    if len(parts) < 3:
        return etag + "-stale"
    digest = parts[1]
    flipped = digest[:-1] + ("0" if digest[-1] != "0" else "1")
    return etag.replace(digest, flipped, 1)


def verify_etag(ctx: Context) -> None:
    """第 5 节补充：HTML 页面带 ETag，条件请求回 304（缓存校验器）。

    背景：公共页面发 `public, max-age=0, must-revalidate`，等于每次导航都要回源；
    没有校验器时浏览器只能整页重下（首页 22 KB / gzip 6 KB）。这里逐条验证
    校验器存在、条件请求生效、无关表示（RSS / sitemap / 后台）不被误加，
    以及 HEAD 组合不吐实体。
    """
    checker = ctx.checker
    site = ctx.site

    home = site.fetch("/")
    etag = home.header("etag")
    if home.status != 200:
        checker.failed(SECTION_HEAD, "首页有 ETag", _fmt_status(home))
        return
    if not etag:
        checker.failed(SECTION_HEAD, "首页有 ETag", "响应缺少 ETag")
        return
    checker.passed(SECTION_HEAD, "首页有 ETag", etag)

    # 弱校验格式：gzip 与 identity 共用一个校验值，所以只能是 W/"<hex>"。
    if re.fullmatch(r'W/"[0-9a-f]{16}"', etag):
        checker.passed(SECTION_HEAD, "首页 ETag 为弱校验格式", etag)
    else:
        checker.failed(
            SECTION_HEAD,
            "首页 ETag 为弱校验格式",
            f'实际 {etag!r}（期望 W/"<16 位十六进制>"）',
        )

    revalidated = site.fetch("/", headers={"If-None-Match": etag})
    problems: list[str] = []
    if revalidated.status != 304:
        problems.append(f"{_fmt_status(revalidated)}（期望 304）")
    if revalidated.body:
        problems.append(f"304 带了 {len(revalidated.body)}B 实体")
    if revalidated.header("etag") != etag:
        problems.append(f"304 的 ETag={revalidated.header('etag')!r} 与 200 不一致")
    if "must-revalidate" not in revalidated.header("cache-control"):
        problems.append(
            f"304 的 Cache-Control={revalidated.header('cache-control')!r} 丢了缓存策略"
        )
    if "accept-encoding" not in revalidated.header("vary").lower():
        problems.append(f"304 的 Vary={revalidated.header('vary')!r} 缺 Accept-Encoding")
    if problems:
        checker.failed(
            SECTION_HEAD, "If-None-Match 命中回 304 且无实体", "；".join(problems)
        )
    else:
        checker.passed(
            SECTION_HEAD,
            "If-None-Match 命中回 304 且无实体",
            "304 · ETag / Cache-Control / Vary 齐全",
        )

    # 校验值不匹配必须回 200：内容变了还回 304，浏览器会一直用旧页面。
    stale = site.fetch("/", headers={"If-None-Match": _flip_etag(etag)})
    if stale.status == 200 and stale.body:
        checker.passed(
            SECTION_HEAD, "旧 ETag 不匹配时回 200 全量", f"200 · {len(stale.body)}B"
        )
    else:
        checker.failed(
            SECTION_HEAD,
            "旧 ETag 不匹配时回 200 全量",
            f"{_fmt_status(stale)} · {len(stale.body)}B",
        )

    # If-None-Match: * 表示「只要有任何一份副本就算命中」。
    star = site.fetch("/", headers={"If-None-Match": "*"})
    if star.status == 304 and not star.body:
        checker.passed(SECTION_HEAD, "If-None-Match: * 回 304", "304 · 无实体")
    else:
        checker.failed(
            SECTION_HEAD,
            "If-None-Match: * 回 304",
            f"{_fmt_status(star)} · {len(star.body)}B",
        )

    # HEAD + If-None-Match：304、无实体，Content-Length 缺省或 0 都算合规。
    head = site.fetch("/", "HEAD", headers={"If-None-Match": etag})
    length = head.header("content-length")
    if head.status != 304:
        checker.failed(
            SECTION_HEAD, "HEAD + If-None-Match 回 304",
            f"{_fmt_status(head)}（期望 304）",
        )
    elif length not in ("", "0"):
        checker.failed(
            SECTION_HEAD, "HEAD + If-None-Match 回 304",
            f"304 带着 Content-Length={length}",
        )
    else:
        checker.passed(
            SECTION_HEAD,
            "HEAD + If-None-Match 回 304",
            f"304 · Content-Length={length or '缺省'}",
        )

    # 404 也是 HTML 页面：有 ETag 才能复用那份「这里没有内容」。
    missing = site.fetch("/__verify-404__")
    if missing.status == 404 and missing.header("etag"):
        checker.passed(SECTION_HEAD, "404 页面有 ETag", missing.header("etag"))
    else:
        checker.failed(
            SECTION_HEAD,
            "404 页面有 ETag",
            f"{_fmt_status(missing)} · ETag={missing.header('etag')!r}",
        )

    # 后台是 no-store：给它校验器反而会让浏览器以为存着一份可复用副本。
    login = site.fetch("/admin/login")
    if login.status != 200:
        checker.skipped(SECTION_HEAD, "/admin/login 不带 ETag", _fmt_status(login))
    elif login.header("etag"):
        checker.failed(
            SECTION_HEAD,
            "/admin/login 不带 ETag",
            f"实际 ETag={login.header('etag')!r}",
        )
    else:
        checker.passed(
            SECTION_HEAD, "/admin/login 不带 ETag", "no-store 页面跳过校验器"
        )

    # 非 HTML 表示保持原样：RSS / sitemap 不进这条中间件。
    for path in ("/feed.xml", "/sitemap.xml"):
        resp = site.fetch(path)
        if resp.status == 200 and not resp.header("etag"):
            checker.passed(SECTION_HEAD, f"{path} 不受 HTML ETag 影响", "200 · 无 ETag")
        else:
            checker.failed(
                SECTION_HEAD,
                f"{path} 不受 HTML ETag 影响",
                f"{_fmt_status(resp)} · ETag={resp.header('etag')!r}",
            )


# ---------------------------------------------------------------------------
# 第 6 节：Markdown / 数学渲染
# ---------------------------------------------------------------------------


class VisibleText(HTMLParser):
    """收集正文可见文本，跳过 <pre>/<code>/<script>/<style> 与标签属性。

    用途：断言「正文里没有裸 $$」这类问题。代码块里的美元符号、data-tex
    属性里保留的 LaTeX 原文都不算泄漏，必须排除。
    """

    _SKIP_TAGS = ("pre", "code", "script", "style", "textarea")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self._SKIP_TAGS:
            self._depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # 自闭合标签（<br />、<math />）不改变跳过深度。
        return

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._SKIP_TAGS and self._depth:
            self._depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._depth:
            self.parts.append(data)


def page_visible_text(html_text: str) -> str:
    """把 HTML 压成可见文本（失败时返回空串，不阻断巡检）。"""
    parser = VisibleText()
    try:
        parser.feed(html_text)
    except Exception:  # noqa: BLE001 - 解析器极端情况不应中断巡检
        return ""
    return "".join(parser.parts)


def _article_paths_from_sitemap(ctx: Context, limit: int) -> list[str]:
    """按 sitemap 文档顺序取前 limit 篇文章路径（取不到时返回空列表）。"""
    sitemap = ctx.sitemap if ctx.sitemap is not None else ctx.site.fetch("/sitemap.xml")
    if sitemap.status != 200:
        return []
    try:
        root = ET.fromstring(sitemap.body)
    except ET.ParseError:
        return []
    paths: list[str] = []
    for node in root.iter():
        if not node.tag.endswith("loc") or not (node.text or "").strip():
            continue
        path = urllib.parse.urlsplit(node.text.strip()).path or "/"
        if path.startswith("/post/"):
            paths.append(path)
            if len(paths) >= limit:
                break
    return paths


def _math_leftovers(html_text: str) -> str:
    """检查 MathML 里是否残留 LaTeX 命令，返回第一处残留（没有则空串）。"""
    for segment in re.findall(r"<math\b.*?</math>", html_text, flags=re.S | re.I):
        # <annotation> 里本来就可以放 TeX 原文（MathML 的标准做法），先摘掉。
        body = re.sub(r"<annotation\b.*?</annotation>", " ", segment, flags=re.S | re.I)
        plain = html.unescape(re.sub(r"<[^>]+>", "", body)).strip()
        match = re.search(r"\\[A-Za-z]+|\\begin\{|\\end\{", plain)
        if match:
            return f"残留 {match.group(0)!r}（公式文本：{plain[:40]!r}）"
    return ""


def verify_markdown(ctx: Context) -> None:
    """第 6 节：正文里的 Markdown 扩展与 LaTeX 是否真的渲染出来了。

    只在「站点确实有数学内容」时做硬断言；演示库没有公式文章时整节记跳过，
    避免把「还没写数学文章」误判成「渲染器坏了」。
    """
    checker = ctx.checker
    site = ctx.site

    math_checks = (
        "<math> 开闭标签成对",
        "公式标签内无未渲染的 LaTeX 命令",
        "正文无裸 $$（排除 pre/code）",
    )

    paths = _article_paths_from_sitemap(ctx, MAX_MATH_PROBE_POSTS)
    if not paths:
        for name in ("站点存在含公式的文章",) + math_checks:
            checker.skipped(SECTION_MD, name, "sitemap.xml 里没有文章 URL，无从探测")
        return

    fetched: list[tuple[str, str]] = []
    unreachable: list[str] = []
    for path in paths:
        resp = site.fetch(path)
        if resp.status == 200 and resp.is_html:
            fetched.append((path, resp.text))
        else:
            unreachable.append(f"{path}（{_fmt_status(resp)}）")

    if not fetched:
        checker.failed(SECTION_MD, "sitemap 里的文章页可抓取",
                       "；".join(unreachable[:5]) or "所有文章页都抓不到")
        return

    detail = f"{len(fetched)}/{len(paths)} 篇可读"
    if unreachable:
        detail += f"，{len(unreachable)} 篇抓取失败（{unreachable[0]}）"
    checker.passed(SECTION_MD, "sitemap 里的文章页可抓取", detail)

    # 含公式的页面：有 math 容器且真的有 MathML
    math_pages = [(path, text) for path, text in fetched if 'class="math' in text]
    real_pages = [(path, text) for path, text in math_pages if re.search(r"<math\b", text, re.I)]

    if not math_pages:
        for name in math_checks:
            checker.skipped(
                SECTION_MD, name,
                f"探测的 {len(fetched)} 篇文章都没有 class=\"math\"（站点暂无数学内容）",
            )
        return

    if not real_pages:
        checker.failed(SECTION_MD, "至少一篇文章渲染了 MathML",
                       f"{len(math_pages)} 篇出现 class=\"math\"，但内部没有 <math> 元素："
                       + ", ".join(path for path, _ in math_pages[:3]))
    else:
        formula_total = sum(text.count('class="math') for _, text in real_pages)
        checker.passed(
            SECTION_MD, "至少一篇文章渲染了 MathML",
            f"{len(real_pages)}/{len(fetched)} 篇含公式（共 {formula_total} 个 math 容器）："
            + ", ".join(path for path, _ in real_pages[:3]),
        )

    broken = [path for path, text in real_pages if text.count("<math") != text.count("</math>")]
    _aggregate(checker, SECTION_MD, math_checks[0], broken,
               f"{len(real_pages)} 篇含公式页面 <math>/</math> 均成对")

    offenders = []
    for path, text in real_pages:
        leftover = _math_leftovers(text)
        if leftover:
            offenders.append(f"{path}：{leftover}")
    _aggregate(checker, SECTION_MD, math_checks[1], offenders,
               "MathML 文本里没有 \\frac / \\begin 之类的原文")

    # 裸 $$ 在所有已抓取文章里都查：公式没渲染出来的页面正是最需要抓的那种。
    offenders = []
    for path, text in fetched:
        plain = page_visible_text(text)
        position = plain.find("$$")
        if position >= 0:
            context = " ".join(plain[max(0, position - 30):position + 40].split())
            offenders.append(f"{path}：正文出现 $$（…{context}…）")
    _aggregate(checker, SECTION_MD, math_checks[2], offenders,
               f"{len(fetched)} 篇文章正文均无裸 $$")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verify_site.py",
        description="「砚边」博客全站巡检：可达性、HTML 结构、SEO、RSS/Sitemap、HTTP 头、Markdown/数学渲染。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  .venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099\n"
            "  .venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 -v\n"
            "  .venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 --json > /tmp/report.json\n"
        ),
    )
    parser.add_argument("--base", default="http://127.0.0.1:8099", help="站点根地址（默认 http://127.0.0.1:8099）")
    parser.add_argument("--cookie", default="", help="额外的 Cookie，例如 \"blog_session=xxx\"；带上后按已登录验收 /admin")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON 到 stdout（人类可读输出转到 stderr）")
    parser.add_argument("-v", "--verbose", action="store_true", help="打印每条检查的详细信息")
    parser.add_argument("--timeout", type=float, default=5.0, help="单请求超时秒数（默认 5）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    base = args.base.rstrip("/")
    if not base.startswith(("http://", "https://")):
        print(f"错误：--base 必须是 http(s) 地址，收到 {args.base!r}", file=sys.stderr)
        return 2

    site = Site(base, timeout=args.timeout, cookie=args.cookie)
    checker = Checker(base, verbose=args.verbose)
    ctx = Context(site=site, checker=checker, authenticated=site.has_cookie)

    started = time.perf_counter()
    try:
        verify_reachability(ctx)
        verify_html(ctx)
        verify_seo(ctx)
        verify_feeds(ctx)
        verify_headers(ctx)
        verify_head(ctx)
        verify_etag(ctx)
        verify_markdown(ctx)
    except KeyboardInterrupt:
        print("已中断。", file=sys.stderr)
        return 130
    duration = time.perf_counter() - started

    if args.json:
        # 人类可读输出走 stderr，stdout 只留 JSON，便于管道消费
        checker.render_text(duration, stream=sys.stderr)
        json.dump(checker.to_json(duration), sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    else:
        checker.render_text(duration, stream=sys.stdout)

    return 1 if checker.failed_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
