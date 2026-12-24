"""后台路由：登录、仪表盘、文章 CRUD、评论审核、站点设置、Markdown 预览与导入、
媒体库（上传 / 列表 / 删除）以及工具页（文章导出、数据库备份）。"""

from __future__ import annotations

import hmac
import io
import json
import logging
import os
import secrets
import math
import re
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    StreamingResponse,
)
from starlette.background import BackgroundTask

from . import auth, frontmatter, repo
from .config import settings
from .markdown_render import render_markdown
from .templating import render_admin
from .utils import (
    is_future,
    local_input_to_utc_iso,
    normalize_tags,
    parse_iso,
    site_offset_at,
    slugify,
    taglist,
)

logger = logging.getLogger("inkstone.import")

router = APIRouter()


# ---------------------------------------------------------------- 辅助


def _current_user(request: Request) -> dict | None:
    return getattr(request.state, "user", None)


def _login_redirect() -> RedirectResponse:
    return RedirectResponse("/admin/login", status_code=303)


def _csrf_ok(request: Request, form) -> bool:
    expected = str(getattr(request.state, "csrf", "") or "")
    provided = str(form.get("csrf_token") or "")
    if not expected or not provided:
        return False
    return hmac.compare_digest(
        provided.encode("utf-8", "backslashreplace"),
        expected.encode("utf-8", "backslashreplace"),
    )


def _ensure_valid_id(value: int) -> None:
    if not repo.valid_id(value):
        raise HTTPException(status_code=404)


def _field(form, name: str, limit: int = 10000) -> str:
    return str(form.get(name) or "").strip()[:limit]


def _admin_pagination(
    page: int, total_pages: int, total_items: int, base_path: str, status_filter: str
) -> dict:
    def page_url(number: int) -> str:
        return f"{base_path}?{urlencode({'status': status_filter, 'page': number})}"

    return {
        "page": page,
        "total_pages": total_pages,
        "total_items": total_items,
        "prev_url": page_url(page - 1) if page > 1 else None,
        "next_url": page_url(page + 1) if page < total_pages else None,
    }


def _int_param(request: Request, name: str, default: int) -> int:
    try:
        return int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- 登录 / 退出


@router.get("/admin/login", response_class=HTMLResponse)
def login_page(request: Request):
    if _current_user(request):
        return RedirectResponse("/admin", status_code=303)
    token = request.cookies.get(auth.LOGIN_CSRF_COOKIE) or auth.new_login_csrf()
    response = render_admin(
        request,
        "admin/login.html",
        csrf=token,
        username="",
        error=None,
        page_title="登录",
    )
    response.set_cookie(
        auth.LOGIN_CSRF_COOKIE,
        token,
        max_age=1800,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/admin",
    )
    return response


@router.post("/admin/login")
async def login_submit(request: Request):
    if _current_user(request):
        return RedirectResponse("/admin", status_code=303)

    form = await request.form()
    username = _field(form, "username", 80)
    password = str(form.get("password") or "")
    provided = str(form.get("csrf_token") or "")
    cookie_token = request.cookies.get(auth.LOGIN_CSRF_COOKIE) or ""

    if (
        not cookie_token
        or not provided
        or not hmac.compare_digest(
            provided.encode("utf-8", "backslashreplace"),
            cookie_token.encode("utf-8", "backslashreplace"),
        )
    ):
        return PlainTextResponse("表单已过期，请刷新页面后重试。", status_code=400)

    ip = auth.client_ip(request)
    if not auth.login_allowed(ip):
        response = render_admin(
            request,
            "admin/login.html",
            csrf=cookie_token,
            username=username,
            error="尝试次数过多，请 10 分钟后再试。",
            page_title="登录",
            status_code=429,
        )
        response.headers["Retry-After"] = "600"
        return response

    user = repo.get_user_by_username(username)
    if user is None or not auth.verify_password(password, user["password_hash"]):
        auth.record_login_failure(ip)
        return render_admin(
            request,
            "admin/login.html",
            csrf=cookie_token,
            username=username,
            error="用户名或密码不正确。",
            page_title="登录",
            status_code=401,
        )

    auth.clear_login_failures(ip)
    token = auth.create_session(
        user["id"], user["username"], int(user.get("session_version") or 0)
    )
    response = RedirectResponse("/admin?ok=login", status_code=303)
    auth.set_session_cookie(response, token)
    response.delete_cookie(auth.LOGIN_CSRF_COOKIE, path="/admin")
    return response


@router.post("/admin/logout")
async def logout(request: Request):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)
    response = RedirectResponse("/admin/login?ok=logged_out", status_code=303)
    auth.clear_session_cookie(response)
    return response


# ---------------------------------------------------------------- 仪表盘


@router.get("/admin", response_class=HTMLResponse)
def dashboard(request: Request):
    if not _current_user(request):
        return _login_redirect()
    return render_admin(
        request,
        "admin/dashboard.html",
        active_nav="dashboard",
        stats=repo.dashboard_stats(),
        posts=repo.recent_posts(10),
        recent_comments=repo.recent_comments(5),
        page_title="仪表盘",
    )


# ---------------------------------------------------------------- 文章


@router.get("/admin/posts", response_class=HTMLResponse)
def posts_page(request: Request):
    if not _current_user(request):
        return _login_redirect()
    status_filter = request.query_params.get("status", "all")
    if status_filter not in ("all", "published", "draft"):
        status_filter = "all"
    page = _int_param(request, "page", 1)
    per_page = 12
    filter_status = None if status_filter == "all" else status_filter
    total = repo.count_posts(filter_status)
    total_pages = max(1, math.ceil(total / per_page))
    page = min(max(1, page), total_pages)
    posts = repo.list_posts(per_page, (page - 1) * per_page, filter_status)
    return render_admin(
        request,
        "admin/posts.html",
        active_nav="posts",
        posts=posts,
        status_filter=status_filter,
        counts=repo.post_counts(),
        pagination=_admin_pagination(
            page, total_pages, total, "/admin/posts", status_filter
        ),
        page_title="文章",
    )


@router.get("/admin/posts/new", response_class=HTMLResponse)
def new_post_page(request: Request):
    if not _current_user(request):
        return _login_redirect()
    return render_admin(
        request,
        "admin/editor.html",
        active_nav="new",
        post=None,
        error=None,
        page_title="写文章",
    )


@router.get("/admin/posts/{post_id:int}/edit", response_class=HTMLResponse)
def edit_post_page(request: Request, post_id: int):
    if not _current_user(request):
        return _login_redirect()
    _ensure_valid_id(post_id)
    post = repo.get_post_by_id(post_id)
    if post is None:
        raise HTTPException(status_code=404)
    return render_admin(
        request,
        "admin/editor.html",
        active_nav="posts",
        post=post,
        error=None,
        page_title=f"编辑：{post['title']}",
    )


@router.post("/admin/posts/save")
async def save_post(request: Request):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    try:
        post_id = int(str(form.get("id") or "0"))
    except ValueError:
        post_id = 0
    title = _field(form, "title", 200)
    slug_input = _field(form, "slug", 120)
    summary = _field(form, "summary", 500)
    tags = _field(form, "tags", 200)
    content_md = str(form.get("content_md") or "")[:200000]
    status = str(form.get("status") or "draft")
    if status not in ("draft", "published"):
        status = "draft"
    # 编辑器里的「设为精选」复选框。没勾选时浏览器根本不提交这个键，
    # 所以「没出现」一律按「关」处理（和设置页的复选框同一套规矩）。
    # views / off 策略下这一项不影响首页，但仍然照常写库：策略随时可能切回
    # manual，那时作者标的精选应该还在，不该因为「当前用不上」就偷偷清掉。
    featured_flag = str(form.get("featured") or "") in ("1", "on", "true", "yes")
    published_at_input = _field(form, "published_at", 40)
    published_at = local_input_to_utc_iso(published_at_input) if published_at_input else None
    # 后台的「发布时间」按站点时区填写，所以写库时把该时刻的站点偏移一并记下，
    # 保证自己写的文章也有「记录下来的偏移」，和导入文章走同一套回显。
    tz_offset = site_offset_at(published_at)
    # 未来时间没有「定时发布」语义，repo.save_post 会把它拉回保存时刻；
    # 这里先记下，好在跳转后告诉作者「你填的时间被改掉了」。
    # 草稿不写 published_at（保存时置空），提示也就无从说起。
    future_date = status == "published" and bool(published_at) and is_future(published_at)

    if not title:
        existing = repo.get_post_by_id(post_id) if post_id else None
        post = dict(existing) if existing else {
            "id": post_id or 0,
            "slug": "",
            "title": "",
            "summary": "",
            "tags": "",
            "content_md": "",
            "status": "draft",
            "tz_offset": "",
            # 新建文章还没进库时也要有这个键：模板开着 StrictUndefined，
            # 少一个键就是 500，而不是「复选框显示成未勾选」。
            "featured": 0,
        }
        post.update(
            {
                "title": title,
                "slug": slug_input,
                "summary": summary,
                "tags": tags,
                "content_md": content_md,
                "status": status,
                "featured": 1 if featured_flag else 0,
            }
        )
        return render_admin(
            request,
            "admin/editor.html",
            active_nav="new" if not post_id else "posts",
            post=post,
            error="标题不能为空。",
            page_title="写文章",
            status_code=400,
        )

    saved_id = repo.save_post(
        post_id=post_id or None,
        title=title,
        slug=slug_input,
        summary=summary,
        tags=tags,
        content_md=content_md,
        status=status,
        published_at=published_at,
        tz_offset=tz_offset,
    )
    if saved_id is None:
        raise HTTPException(status_code=404)
    # 精选标记和文章一起保存：编辑器里勾了就标上，取消勾选就摘掉。
    repo.set_featured(saved_id, featured_flag)
    flash_code = "saved_future" if future_date else "saved"
    return RedirectResponse(
        f"/admin/posts/{saved_id}/edit?ok={flash_code}", status_code=303
    )


@router.post("/admin/posts/{post_id:int}/delete")
async def delete_post(request: Request, post_id: int):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)
    _ensure_valid_id(post_id)
    if not repo.delete_post(post_id):
        raise HTTPException(status_code=404)
    return RedirectResponse("/admin/posts?ok=deleted", status_code=303)


@router.post("/admin/posts/{post_id:int}/toggle")
async def toggle_post(request: Request, post_id: int):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)
    _ensure_valid_id(post_id)
    new_status = repo.toggle_post_status(post_id)
    if new_status is None:
        raise HTTPException(status_code=404)
    code = "published" if new_status == "published" else "unpublished"
    return RedirectResponse(f"/admin/posts?ok={code}", status_code=303)


@router.post("/admin/posts/{post_id:int}/feature")
async def toggle_post_feature(request: Request, post_id: int):
    """文章列表里的星标：切换精选标记，然后回到列表原来的筛选与页码。"""
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)
    _ensure_valid_id(post_id)
    post = repo.get_post_by_id(post_id)
    if post is None:
        raise HTTPException(status_code=404)
    new_value = not bool(post.get("featured"))
    if not repo.set_featured(post_id, new_value):
        raise HTTPException(status_code=404)

    # 回到列表原来的筛选与页码：翻到第 3 页点一下星标就被扔回第 1 页，
    # 看起来像「文章自己跑了」。back 是表单里带回来的，用户能改，
    # 所以只认 /admin/posts 开头的相对地址 —— 放开就成了开放重定向。
    back = str(form.get("back") or "").strip()
    if not re.fullmatch(r"/admin/posts(?:\?[A-Za-z0-9=&%._-]*)?", back):
        back = "/admin/posts"
    code = "featured_set" if new_value else "featured_cleared"
    separator = "&" if "?" in back else "?"
    return RedirectResponse(f"{back}{separator}ok={code}", status_code=303)


# ---------------------------------------------------------------- 评论


@router.get("/admin/comments", response_class=HTMLResponse)
def comments_page(request: Request):
    if not _current_user(request):
        return _login_redirect()
    status_filter = request.query_params.get("status", "pending")
    if status_filter not in ("pending", "approved", "all"):
        status_filter = "pending"
    page = _int_param(request, "page", 1)
    per_page = 20
    filter_status = None if status_filter == "all" else status_filter
    total = repo.count_comments(filter_status)
    total_pages = max(1, math.ceil(total / per_page))
    page = min(max(1, page), total_pages)
    comments = repo.list_comments(filter_status, per_page, (page - 1) * per_page)
    return render_admin(
        request,
        "admin/comments.html",
        active_nav="comments",
        comments=comments,
        status_filter=status_filter,
        counts=repo.comment_counts(),
        pagination=_admin_pagination(
            page, total_pages, total, "/admin/comments", status_filter
        ),
        page_title="评论",
    )


@router.post("/admin/comments/{comment_id:int}/approve")
async def approve_comment(request: Request, comment_id: int):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)
    _ensure_valid_id(comment_id)
    if not repo.set_comment_status(comment_id, "approved"):
        raise HTTPException(status_code=404)
    return RedirectResponse("/admin/comments?status=pending&ok=approved", status_code=303)


@router.post("/admin/comments/{comment_id:int}/delete")
async def delete_comment(request: Request, comment_id: int):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)
    _ensure_valid_id(comment_id)
    if not repo.delete_comment(comment_id):
        raise HTTPException(status_code=404)
    return RedirectResponse("/admin/comments?status=all&ok=comment_deleted", status_code=303)


# ---------------------------------------------------------------- 设置 / 密码


# 设置页的分区表：一级分组 → 二级分区，顺序就是左侧导航的顺序。
#
# 为什么把「分区 → 字段」的映射放在 Python 而不是模板里：
#   1) save_settings 是唯一能写库的地方，白名单必须跟它待在一起 ——
#      模板里少写一个 input 也越不了权，改不到本分区之外的字段。
#   2) 导航和表单读同一份数据，不会出现「导航有这一项、点进去是空的」。
#   3) 每个分区一个独立 URL（?section=xxx），能收藏、能分享、刷新不丢，
#      而且不依赖一行 JS —— 这个项目是服务端渲染，能不用 JS 就不用。
# 新增一个分区：往 groups 里加一项，再往 _SETTINGS_FIELD_READERS 补取值函数。
SETTINGS_SECTION_GROUPS: tuple[dict, ...] = (
    {
        "key": "site",
        "label": "站点",
        "sections": (
            {
                "key": "basic",
                "label": "基本信息",
                "title": "基本信息",
                "sub": "标题、副标题、描述、页脚与项目地址",
                "fields": (
                    "site_title",
                    "site_subtitle",
                    "site_description",
                    "footer_text",
                    "site_repo_url",
                ),
            },
            {
                "key": "author",
                "label": "作者",
                "title": "作者信息",
                "sub": "署名、简介与头像，展示在文章页与关于页",
                "fields": ("author_name", "author_bio", "author_avatar"),
            },
            {
                "key": "about",
                "label": "关于页",
                "title": "关于页",
                "sub": "Markdown · 展示在 /about",
                "fields": ("about_md",),
            },
        ),
    },
    {
        "key": "content",
        "label": "内容",
        "sections": (
            {
                "key": "list",
                "label": "列表与排序",
                "title": "列表与排序",
                "sub": "首页、标签页与文章流怎么排",
                # 标签页显示方式也放这一节：它讲的是「标签页怎么显示」，与
                # 「列表与排序」是同一个心智（这一节本来就管首页 / 标签页 /
                # 文章流的呈现）。不单独开分区：为一个下拉单开一节会让左侧
                # 导航多出一项只有一行的页面，作者反而要找。
                "fields": ("posts_per_page", "post_order", "tags_view"),
            },
            {
                # 精选区策略。两种自动程度不同的做法放在同一节，让作者自己选：
                # manual 是作者手工挑（文章列表的星标 / 编辑器的复选框），
                # views 是按阅读量自动取，off 干脆不显示这一块。
                "key": "featured",
                "label": "精选文章",
                "title": "精选文章",
                "sub": "首页顶部那一块放什么：手动挑、按阅读量，或者不显示",
                "fields": ("featured_mode", "featured_count"),
            },
            {
                "key": "comments",
                "label": "评论",
                "title": "评论",
                "sub": "访客能不能在文章页留言",
                "fields": ("allow_comments", "show_comments"),
            },
        ),
    },
    {
        "key": "appearance",
        "label": "外观",
        "sections": (
            {
                "key": "skin",
                # 正文字体默认值也放这一节（?section=skin），不单独开分区：
                #   1) 两者是同一个心智 —— 「新访客第一次进来看到什么样子」，
                #      都只影响还没有本地偏好的访客，随时可被访客在页头覆盖；
                #   2) 作者调字体时几乎一定会顺便看一眼皮肤（等宽档 + 终端皮肤
                #      是常见搭配），分开放等于让他在两个页面之间来回跳；
                #   3) 为一个下拉单开一节，左侧导航会多出一项只有一行的页面。
                "label": "皮肤与字体",
                "title": "皮肤与字体",
                "sub": "新访客未保存本地偏好时显示的默认主题与正文字体",
                "fields": ("default_skin", "font_family"),
            },
            {
                # 代码块相关的默认开关。字段接线两步：① 把字段名加进这个 fields；
                # ② 在 _SETTINGS_FIELD_READERS 里加一行取值函数。缺第二步只会
                # 「不保存」，不会写错值。
                "key": "code",
                "label": "代码",
                "title": "代码块",
                "sub": "代码块在新访客那边的默认表现",
                "fields": ("default_line_numbers",),
            },
            {
                # 宽屏下的正文与侧栏排布。两个字段都是「同一件事的旋钮」，
                # 所以放在同一个分区里，作者一次就能把版式调完，不用在两个页面
                # 之间来回跳。宽度 / 目录各占一个字段，互不覆盖。
                "key": "layout",
                "label": "版式",
                "title": "版式",
                "sub": "宽屏下的正文与侧栏排布",
                "fields": ("layout_width", "layout_toc"),
            },
            {
                # Vim 键绑定单独成节，不塞进「代码」：代码分区讲的是「代码块怎么
                # 显示」，键绑定讲的是「键盘怎么用」，两件事的作者心智不一样；
                # 而且键绑定会抢浏览器与输入框的按键，值得一句独立的说明。
                "key": "keys",
                "label": "键绑定",
                "title": "键绑定",
                "sub": "键盘快捷键的默认开关",
                "fields": ("vim_keys",),
            },
        ),
    },
    {
        "key": "account",
        "label": "账号",
        "sections": (
            {
                # 独立端点：密码不混在设置表单里 —— 改完要轮换 session，
                # 所以这一节走 /admin/password，不进 /admin/settings 的保存逻辑。
                "key": "password",
                "label": "修改密码",
                "title": "修改密码",
                "sub": "修改后需要重新登录",
                "fields": (),
                "standalone": True,
            },
        ),
    },
)

# 没写 ?section= 时落在这一节。选「基本信息」是因为它最常改，
# 而且站点标题是必填项，落在这一节能第一时间看到「站点叫什么」。
SETTINGS_DEFAULT_SECTION = "basic"

# 扁平索引：分区 key → 分区字典。模块导入时算一次，之后只读。
_SETTINGS_SECTIONS: dict[str, dict] = {
    section["key"]: section
    for group in SETTINGS_SECTION_GROUPS
    for section in group["sections"]
}

# 所有分区认得的字段并集。只在「老式全量表单」回落时用到，见 save_settings。
_ALL_SETTINGS_FIELDS: tuple[str, ...] = tuple(
    dict.fromkeys(
        key for section in _SETTINGS_SECTIONS.values() for key in section["fields"]
    )
)


def _resolve_section(raw: object) -> str:
    """把 ?section= 收敛到白名单内：缺失 / 拼错 / 手改一律回落到默认分区。"""
    key = str(raw or "").strip()
    return key if key in _SETTINGS_SECTIONS else SETTINGS_DEFAULT_SECTION


def _settings_context(section_key: str, error: str | None = None) -> dict:
    """设置页两个渲染入口（GET 与「改密失败」重绘）共用的上下文。
    模板开着 StrictUndefined，少一个键就是 500，所以必须收在一处。"""
    meta = _SETTINGS_SECTIONS[section_key]
    # 独立端点的分区（改密）没有 settings-form，顶栏那颗「保存设置」不能出现，
    # 否则点下去提交一个不存在的表单，看起来像「保存没反应」。
    return {
        "settings_groups": SETTINGS_SECTION_GROUPS,
        "current_section": section_key,
        "current_section_meta": meta,
        "settings_editable": bool(meta["fields"]) and not meta.get("standalone"),
        "error": error,
        "page_title": "设置",
    }


@router.get("/admin/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    if not _current_user(request):
        return _login_redirect()
    # 每个分区一个独立 URL：刷新、收藏、分享都停在当前这一节。
    section = _resolve_section(request.query_params.get("section"))
    return render_admin(
        request,
        "admin/settings.html",
        active_nav="settings",
        **_settings_context(section),
    )


# 主题白名单：与 templating.base_context 里那份保持一致（前台也只认这四个值）。
_SKIN_CHOICES = ("ink", "nes", "island", "bubbletea")

# 正文字体白名单，同样三处一致：
#   ① 这里（保存时挡住非法 posted 值）；
#   ② templating.base_context 的 _FONT_CHOICES（渲染时兜底手改数据库）；
#   ③ 前台 style.css 的六条 html[data-font=...] 与 app.js 的 FONT_VALUES。
# auto 不是「没设置」的占位符，而是一个实打实的档位：跟随皮肤。
_FONT_FAMILY_CHOICES = ("auto", "serif", "sans", "rounded", "mono", "pixel")

# 版式 / 交互开关的白名单。三处必须一致，改一处就是一处 bug：
#   ① 这里（保存时把非法 posted 值挡在库外）；
#   ② templating.base_context（渲染时兜底，防手改数据库）；
#   ③ 前台 CSS / app.js 认的取值。
# 保存时归一 + 渲染时再归一，是「双保险」而不是冗余：写库那条挡住正常表单，
# 渲染那条挡住手改数据库与历史脏数据。
_LAYOUT_WIDTH_CHOICES = ("narrow", "normal", "wide")

# 标签页（/tags）显示方式的白名单，同样三处一致：
#   ① 这里（保存时挡住非法 posted 值）；
#   ② templating.base_context（渲染时兜底手改数据库 / 历史脏数据）；
#   ③ 前台 CSS 的 [data-tags-view] 分支与 app.js 的 TAGS_VIEW_VALUES。
_TAGS_VIEW_CHOICES = ("list", "cloud")

# 复选框专属：没勾选时浏览器根本不提交这个键，所以「没出现」必须按「关」处理，
# 不能像文本字段那样「没出现就保持原值」—— 否则评论开关永远关不掉。
# show_comments / layout_toc / vim_keys 同样是「1 / 0」语义的开关，必须一起登记，
# 漏登记的表现是「勾掉保存后还是 1」——静默失败，页面上完全看不出来。
_SETTINGS_CHECKBOX_FIELDS = frozenset(
    {
        "allow_comments",
        "default_line_numbers",
        "show_comments",
        "layout_toc",
        "vim_keys",
    }
)


def _read_checkbox(form, key: str) -> str:
    return "1" if str(form.get(key) or "") in ("1", "on", "true", "yes") else "0"


def _read_posts_per_page(form, key: str) -> str:
    try:
        value = int(str(form.get(key) or "8"))
    except ValueError:
        value = 8
    return str(max(1, min(50, value)))


def _read_post_order(form, key: str) -> str:
    value = str(form.get(key) or "published")
    return value if value in repo.POST_ORDERS else "published"


def _read_featured_mode(form, key: str) -> str:
    # 只认 manual / views / off：手改表单 posted 值也写不进非法策略，
    # 否则前台模板的 kicker 文案会落到第三种分支上。
    value = str(form.get(key) or repo.DEFAULT_FEATURED_MODE)
    return value if value in repo.FEATURED_MODES else repo.DEFAULT_FEATURED_MODE


def _read_featured_count(form, key: str) -> str:
    value = str(form.get(key) or repo.DEFAULT_FEATURED_COUNT)
    return value if value in repo.FEATURED_COUNTS else repo.DEFAULT_FEATURED_COUNT


def _read_default_skin(form, key: str) -> str:
    value = str(form.get(key) or "ink")
    return value if value in _SKIN_CHOICES else "ink"


def _read_font_family(form, key: str) -> str:
    # 下拉取值，认白名单：手改表单 posted 值也写不进六档之外的东西，
    # 否则前台 <html data-font> 会落到 CSS 里没有的第三种分支上
    # （五档覆盖全不命中，静默退回 auto，作者根本看不出自己没保存成功）。
    value = str(form.get(key) or "auto")
    return value if value in _FONT_FAMILY_CHOICES else "auto"


def _read_layout_width(form, key: str) -> str:
    value = str(form.get(key) or "normal")
    return value if value in _LAYOUT_WIDTH_CHOICES else "normal"


def _read_tags_view(form, key: str) -> str:
    # 下拉取值，认白名单：手改表单 posted 值也写不进 list / cloud 之外的东西，
    # 否则前台 <html data-tags-view> 会落到第三种分支上（两套视图都不显示）。
    value = str(form.get(key) or "list")
    return value if value in _TAGS_VIEW_CHOICES else "list"


def _read_site_title(form, key: str) -> str:
    # 站点标题是必填项，被绕过校验清空时回落到默认名，而不是往库里写一个空标题。
    return _field(form, key, 80) or "砚边"


def _read_author_name(form, key: str) -> str:
    return _field(form, key, 80) or "砚边"


def _read_text(limit: int):
    """文本字段的取值函数工厂：读出来、去首尾空白、截断到 limit。"""

    def read(form, key: str) -> str:
        return _field(form, key, limit)

    return read


# 字段 → 取值函数。保存时只对本分区 fields 里的键逐个调用，
# 每个函数只负责「把自己那个键读成合法字符串」，不关心别的字段。
# 为什么不用一个通用的 form.get() 循环：不同字段的语义不一样 ——
# 复选框没勾要写 "0"、排序方式要认白名单、每页篇数要夹在 1..50。
_SETTINGS_FIELD_READERS = {
    "site_title": _read_site_title,
    "site_subtitle": _read_text(120),
    "site_description": _read_text(300),
    "footer_text": _read_text(200),
    "site_repo_url": _read_text(200),
    "author_name": _read_author_name,
    "author_bio": _read_text(300),
    "author_avatar": _read_text(300),
    "about_md": _read_text(50000),
    "posts_per_page": _read_posts_per_page,
    "post_order": _read_post_order,
    "featured_mode": _read_featured_mode,
    "featured_count": _read_featured_count,
    "default_skin": _read_default_skin,
    # 正文字体：下拉，取值必须落在 auto / serif / sans / rounded / mono / pixel 里。
    "font_family": _read_font_family,
    "allow_comments": _read_checkbox,
    # 复用复选框取值函数：没勾选时浏览器不提交这个键，这里统一归一成 "0" / "1"，
    # 与前台 _theme_init.html / app.js 的解释（"1" 才是显示）保持一致。
    "default_line_numbers": _read_checkbox,
    # 文章页评论区开关：「1 / 0」语义，走复选框取值函数（没提交 = 关）。
    "show_comments": _read_checkbox,
    # 宽屏正文宽度：下拉，取值必须落在白名单里。
    "layout_width": _read_layout_width,
    # 标签页显示方式：下拉，取值必须落在 list / cloud 里。
    "tags_view": _read_tags_view,
    # 宽屏目录侧栏开关：「1 / 0」语义，同上。
    "layout_toc": _read_checkbox,
    # Vim 键绑定开关：「1 / 0」语义，同上。
    "vim_keys": _read_checkbox,
}


@router.post("/admin/settings")
async def save_settings(request: Request):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    # 这一节保存哪个分区：表单里的隐藏字段优先（模板一定带），查询参数兜底
    # （有人把 ?section=xxx 收藏了直接 POST 也认）。
    raw_section = form.get("section") or request.query_params.get("section")
    if raw_section is None or not str(raw_section).strip():
        # 完全没有 section：按老做法整页保存，兼容旧书签和外部脚本直接 POST
        # 全量表单。这条分支不会把没提交的字段刷成空 —— 下面那条
        # 「没出现就保持原值」的规矩对两种分支同样生效。
        section = ""
        fields = _ALL_SETTINGS_FIELDS
    else:
        section = _resolve_section(raw_section)
        fields = _SETTINGS_SECTIONS[section]["fields"]

    updates: dict[str, str] = {}
    for key in fields:
        # 文本 / 下拉 / 数字字段：表单里没出现就保持现值。
        # 这是「只改主题皮肤不会清空站点标题」的关键一条：每个分区只渲染自己
        # 那几个 input，没渲染的字段压根不会出现在表单里，无脑 form.get()
        # 会把它们读成 None 再写成空串 / 默认值，而且是静默的（页面看起来一切正常）。
        # 模板改漏了 input，顶多这一项没保存，绝不会把用户填好的数据刷掉。
        if key not in form and key not in _SETTINGS_CHECKBOX_FIELDS:
            continue
        reader = _SETTINGS_FIELD_READERS.get(key)
        if reader is None:
            # 白名单里有、取值函数没有：接线漏了一半。宁可不写，也不写错值。
            logger.warning("设置字段 %s 缺少取值函数，已跳过", key)
            continue
        updates[key] = reader(form, key)

    # repo.update_settings 是「按 key upsert」，只传进来的键才会被写，
    # 其余键在 settings 表里原样不动 —— 合并式保存成立的前提就在这里。
    if updates:
        repo.update_settings(updates)

    # 回到来的那一节：保存后不会跳回第一页，连续调几项设置不用反复点导航。
    back = {"section": section} if section else {}
    back["ok"] = "settings_saved"
    return RedirectResponse(f"/admin/settings?{urlencode(back)}", status_code=303)


@router.post("/admin/password")
async def change_password(request: Request):
    user = _current_user(request)
    if not user:
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    current = str(form.get("current_password") or "")
    new_password = str(form.get("new_password") or "")
    confirm = str(form.get("confirm_password") or "")

    db_user = repo.get_user_by_id(int(user["id"]))
    error = None
    if db_user is None:
        error = "账号不存在，请重新登录。"
    elif not auth.verify_password(current, db_user["password_hash"]):
        error = "当前密码不正确。"
    elif len(new_password) < 6:
        error = "新密码至少 6 位。"
    elif len(new_password) > 200:
        error = "新密码过长。"
    elif new_password != confirm:
        error = "两次输入的新密码不一致。"

    if error:
        return render_admin(
            request,
            "admin/settings.html",
            active_nav="settings",
            status_code=400,
            **_settings_context("password", error=error),
        )

    new_version = repo.update_user_password(
        int(user["id"]), auth.hash_password(new_password)
    )
    # 回到「账号 / 修改密码」这一节，而不是设置页第一屏。
    response = RedirectResponse(
        "/admin/settings?section=password&ok=password_changed", status_code=303
    )
    if new_version is not None:
        token = auth.create_session(
            int(user["id"]), str(user["username"]), new_version
        )
        auth.set_session_cookie(response, token)
    return response


# ---------------------------------------------------------------- Markdown 预览


@router.post("/admin/preview")
async def preview(request: Request):
    # 只读接口（不修改任何状态），因此不要求 CSRF token。
    if not _current_user(request):
        return JSONResponse({"error": "未登录"}, status_code=401)
    form = await request.form()
    content = str(form.get("content_md") or "")[:200000]
    return JSONResponse({"html": str(render_markdown(content))})


# ---------------------------------------------------------------- Markdown 导入

IMPORT_MAX_FILES = 50
IMPORT_MAX_FILE_BYTES = 5 * 1024 * 1024
IMPORT_MAX_CONTENT_CHARS = 200_000
IMPORT_ALLOWED_SUFFIXES = {".md", ".markdown", ".txt"}


def _import_error(filename: str, message: str) -> dict:
    return {
        "filename": filename,
        "status": "error",
        "message": message,
        "title": "",
        "slug": "",
        "edit_url": "",
        "view_url": "",
    }


def _decode_text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别文件编码，请使用 UTF-8")


async def _import_markdown_file(
    upload, default_status: str, on_conflict: str, default_tags: str
) -> dict:
    filename = Path(upload.filename or "untitled.md").name
    if Path(filename).suffix.lower() not in IMPORT_ALLOWED_SUFFIXES:
        return _import_error(filename, "仅支持 .md / .markdown / .txt 文件")

    try:
        raw = await upload.read()
    except Exception:  # noqa: BLE001 - 上传流异常统一转换为该文件的错误结果
        return _import_error(filename, "读取上传文件失败")
    if not raw:
        return _import_error(filename, "文件内容为空")
    if len(raw) > IMPORT_MAX_FILE_BYTES:
        return _import_error(filename, "单个文件不能超过 5MB")

    try:
        text = _decode_text(raw)
    except ValueError as exc:
        return _import_error(filename, str(exc))
    if "\x00" in text:
        return _import_error(filename, "文件看起来不是文本文件")

    try:
        data, body = frontmatter.split_frontmatter(text)
    except frontmatter.FrontmatterError as exc:
        return _import_error(filename, str(exc))

    content = body.strip("\n").strip()
    if not content:
        return _import_error(filename, "正文内容为空，已跳过")
    if len(content) > IMPORT_MAX_CONTENT_CHARS:
        return _import_error(filename, "正文超过 200000 字符限制")

    title = frontmatter.extract_title(data, content, Path(filename).stem)
    if not title:
        return _import_error(filename, "无法确定文章标题")

    status = frontmatter.resolve_status(data, default_status)
    tags = normalize_tags(
        ",".join(frontmatter.extract_tags(data) + [default_tags])
    )
    summary = frontmatter.extract_summary(data)
    published_at, tz_offset = frontmatter.extract_published_at_with_offset(data)
    if published_at:
        date_note = (
            f"发布日期按原记录偏移 {tz_offset} 保存"
            if tz_offset
            else "发布日期没有写时区偏移，按站点时区解释"
        )
    else:
        # 没写 frontmatter 的情况下，文件名里的日期通常就是原始发布日期
        # 支持 2021-03-05-标题.md / 20210305_标题.md / 2021.03.05 标题.md
        published_at = frontmatter.extract_date_from_filename(filename)
        if published_at:
            date_note = "只从文件名取到日期，没有时区偏移，按站点时区解释"
        else:
            # 不再静默改成导入时刻：留下一条明确的日志，结果里也照实说明。
            date_note = "没有找到发布日期，按导入时刻记录"
            logger.warning(
                "导入 %s：frontmatter 与文件名里都没有日期，已按导入时刻记录", filename
            )
    if status == "published" and published_at and is_future(published_at):
        # repo.save_post 会把未来时间拉回导入时刻，这里如实告诉作者发生了什么。
        date_note += "；该时间晚于当前时刻，已按导入时刻保存"
    slug = frontmatter.extract_slug(data) or slugify(title)
    if not slug:
        slug = (
            "imported-"
            + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            + "-"
            + secrets.token_hex(3)
        )

    existing = repo.get_post_by_slug(slug)
    post_id: int | None = None
    result_status = "created"
    if existing is not None:
        if on_conflict == "skip":
            return {
                "filename": filename,
                "status": "skipped",
                "message": "slug 已存在，已跳过",
                "title": existing["title"],
                "slug": existing["slug"],
                "edit_url": f"/admin/posts/{existing['id']}/edit",
                "view_url": (
                    f"/post/{quote(existing['slug'])}"
                    if existing["status"] == "published"
                    else ""
                ),
            }
        post_id = int(existing["id"])
        result_status = "updated"

    saved_id = repo.save_post(
        post_id=post_id,
        title=title,
        slug=slug,
        summary=summary,
        tags=tags,
        content_md=content,
        status=status,
        published_at=published_at,
        tz_offset=tz_offset,
    )
    if saved_id is None:
        return _import_error(filename, "保存失败：目标文章不存在")

    saved = repo.get_post_by_id(saved_id)
    if saved is None:
        return _import_error(filename, "保存后无法读取文章")
    return {
        "filename": filename,
        "status": result_status,
        "message": ("已更新" if result_status == "updated" else "已导入")
        + "；"
        + date_note,
        "tz_offset": tz_offset or "",
        "title": saved["title"],
        "slug": saved["slug"],
        "edit_url": f"/admin/posts/{saved_id}/edit",
        "view_url": (
            f"/post/{quote(saved['slug'])}" if saved["status"] == "published" else ""
        ),
    }


@router.get("/admin/import", response_class=HTMLResponse)
def import_page(request: Request):
    if not _current_user(request):
        return _login_redirect()
    return render_admin(
        request,
        "admin/import.html",
        active_nav="import",
        results=None,
        summary=None,
        error=None,
        page_title="导入",
    )


@router.post("/admin/import")
async def import_markdown(request: Request):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    uploads = [
        item
        for item in form.getlist("files")
        if hasattr(item, "filename") and hasattr(item, "read")
    ]
    status_default = str(form.get("status") or "published").strip().lower()
    if status_default not in ("published", "draft"):
        status_default = "published"
    on_conflict = str(form.get("on_conflict") or "skip").strip().lower()
    if on_conflict not in ("skip", "overwrite"):
        on_conflict = "skip"
    default_tags = normalize_tags(str(form.get("default_tags") or "")[:300])

    if not uploads:
        return render_admin(
            request,
            "admin/import.html",
            active_nav="import",
            results=None,
            summary=None,
            error="请选择至少一个 Markdown 文件（.md / .markdown / .txt）。",
            page_title="导入",
            status_code=400,
        )
    if len(uploads) > IMPORT_MAX_FILES:
        return render_admin(
            request,
            "admin/import.html",
            active_nav="import",
            results=None,
            summary=None,
            error="一次最多导入 50 个文件，请分批上传。",
            page_title="导入",
            status_code=400,
        )

    results: list[dict] = []
    for upload in uploads:
        try:
            results.append(
                await _import_markdown_file(
                    upload, status_default, on_conflict, default_tags
                )
            )
        except Exception:  # noqa: BLE001 - 单个文件失败不影响其余文件
            logger.exception(
                "导入文件失败：%s", getattr(upload, "filename", "?")
            )
            results.append(
                _import_error(
                    Path(str(getattr(upload, "filename", "untitled"))).name,
                    "导入失败，请查看服务端日志",
                )
            )

    summary = {
        "total": len(results),
        "created": sum(1 for item in results if item["status"] == "created"),
        "updated": sum(1 for item in results if item["status"] == "updated"),
        "skipped": sum(1 for item in results if item["status"] == "skipped"),
        "failed": sum(1 for item in results if item["status"] == "error"),
    }
    return render_admin(
        request,
        "admin/import.html",
        active_nav="import",
        results=results,
        summary=summary,
        error=None,
        page_title="导入",
    )


# ---------------------------------------------------------------- 媒体库
#
# 上传目录与 main.py 的静态挂载保持一致：<数据库所在目录>/uploads → /uploads。
# 文件名处理原则：先压平（只留最后一段，去掉任何路径分隔符），再 slug 化，
# 最后用 O_EXCL 写入，所以「覆盖已存在文件」和「穿越到目录外」都不可能发生。

MEDIA_MAX_BYTES = 10 * 1024 * 1024
MEDIA_BATCH_BYTES = 20 * 1024 * 1024
MEDIA_MAX_FILES = 20
MEDIA_ALLOWED_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")

# 保留字母、数字、下划线、中文、点与连字符，其余统一折叠成 "-"。
_MEDIA_NAME_RE = re.compile(r"[^\w.\-]+", re.UNICODE)
_MEDIA_DASH_RE = re.compile(r"-{2,}")
# SVG 会在同源下渲染：含脚本的 SVG 等于把 XSS 手写进站内，直接拒绝。
_MEDIA_SVG_RISK_RE = re.compile(
    r"<\s*script|<\s*foreignobject|javascript:|\son[a-z]{3,}\s*=", re.IGNORECASE
)


def _uploads_dir(create: bool = True) -> Path:
    """上传目录：与 settings.db_path 同级的 uploads。"""
    directory = Path(settings.db_path).expanduser().resolve().parent / "uploads"
    if create:
        directory.mkdir(parents=True, exist_ok=True)
    return directory


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    if size < 1024 * 1024 * 1024:
        return f"{size / 1024 / 1024:.2f} MB"
    return f"{size / 1024 / 1024 / 1024:.2f} GB"


def _flatten_name(raw: str) -> str:
    """把任意上传名压成「只有文件名」的一段，路径与 Windows 分隔符都被丢掉。"""
    flat = str(raw or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return flat.lstrip(".").strip()


def _media_stem_and_suffix(raw: str) -> tuple[str, str]:
    """解析上传名 → (slug 化主名, 小写扩展名)；不合法时抛 ValueError。"""
    flat = _flatten_name(raw)
    if not flat or flat in {".", ".."}:
        raise ValueError("文件名无效")

    stem, dot, extension = flat.rpartition(".")
    if not dot or not stem:
        raise ValueError("文件缺少扩展名")
    suffix = "." + extension.lower()
    if suffix == "." or suffix not in MEDIA_ALLOWED_SUFFIXES:
        allowed = " / ".join(item.lstrip(".") for item in MEDIA_ALLOWED_SUFFIXES)
        raise ValueError(f"仅支持 {allowed}")

    clean = _MEDIA_NAME_RE.sub("-", stem)
    clean = _MEDIA_DASH_RE.sub("-", clean).strip("-._ ")
    clean = clean.lower()[:60].strip("-._ ")
    if not clean:
        # 纯符号名经过 slug 化会变成空串，退化成一个不会撞车的兜底名。
        clean = f"upload-{int(time.time())}-{secrets.token_hex(2)}"
    return clean, suffix


def _store_media(directory: Path, stem: str, suffix: str, data: bytes) -> str:
    """以独占方式写入，重名自动加 -2 / -3；返回最终文件名。"""
    for index in range(1, 1000):
        name = f"{stem}{suffix}" if index == 1 else f"{stem}-{index}{suffix}"
        try:
            with open(directory / name, "xb") as handle:
                handle.write(data)
        except FileExistsError:
            continue
        return name
    raise OSError("同名文件过多，请改名后重试")


def _media_file_path(raw: str) -> Path | None:
    """把用户给的文件名解析成安全路径；越界、不存在、不是文件都返回 None。"""
    flat = _flatten_name(raw)
    if not flat or flat in {".", ".."}:
        return None
    directory = _uploads_dir(create=False)
    try:
        candidate = (directory / flat).resolve(strict=True)
        root = directory.resolve()
    except (OSError, RuntimeError):
        return None
    # 软链接指向外部目录时 resolved 的 parent 也会变，这一句同时挡住两种越界。
    if candidate.parent != root or not candidate.is_file():
        return None
    return candidate


def _list_media_files() -> list[dict]:
    """列出上传目录里的文件（按修改时间倒序）。"""
    directory = _uploads_dir(create=False)
    if not directory.is_dir():
        return []

    items: list[dict] = []
    for entry in directory.iterdir():
        if entry.name.startswith("."):
            continue
        try:
            if not entry.is_file():
                continue
            stat = entry.stat()
        except OSError:
            continue
        suffix = entry.suffix.lower()
        items.append(
            {
                "name": entry.name,
                "url": "/uploads/" + quote(entry.name),
                "ext": suffix.lstrip(".").upper() or "FILE",
                "is_image": suffix in MEDIA_ALLOWED_SUFFIXES,
                "alt": entry.stem,
                "size": stat.st_size,
                "size_human": _human_size(stat.st_size),
                "mtime": stat.st_mtime,
                "mtime_human": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).astimezone(settings.timezone).strftime("%Y-%m-%d %H:%M"),
            }
        )
    items.sort(key=lambda item: (-item["mtime"], item["name"]))
    return items


def _media_flash(request: Request) -> list[dict]:
    """媒体库自己的轻提示（不复用 utils.build_flash，避免动公共文件）。"""
    messages: list[dict] = []
    ok_code = request.query_params.get("ok")
    if ok_code == "media_deleted":
        messages.append({"kind": "ok", "text": "文件已删除。"})
    elif ok_code == "media_uploaded":
        count = request.query_params.get("n") or ""
        messages.append(
            {
                "kind": "ok",
                "text": f"已上传 {count} 个文件。" if count.isdigit() else "上传完成。",
            }
        )
    return messages


def _render_media(
    request: Request,
    *,
    results: list[dict] | None = None,
    summary: dict | None = None,
    error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    files = _list_media_files()
    return render_admin(
        request,
        "admin/media.html",
        active_nav="media",
        files=files,
        media_count=len(files),
        media_bytes=_human_size(sum(item["size"] for item in files)),
        upload_results=results,
        upload_summary=summary,
        error=error,
        flash=_media_flash(request),
        page_title="媒体库",
        status_code=status_code,
    )


def _media_result(
    filename: str,
    status: str,
    message: str,
    *,
    name: str = "",
    url: str = "",
    size: int = 0,
) -> dict:
    return {
        "filename": filename,
        "status": status,
        "message": message,
        "name": name,
        "url": url,
        "size_human": _human_size(size) if size else "",
    }


@router.get("/admin/media", response_class=HTMLResponse)
def media_page(request: Request):
    if not _current_user(request):
        return _login_redirect()
    return _render_media(request)


@router.post("/admin/media", response_class=HTMLResponse)
async def media_upload(request: Request):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    uploads = [
        item
        for item in form.getlist("files")
        if hasattr(item, "filename") and hasattr(item, "read")
    ]
    if not uploads:
        return _render_media(
            request, error="请选择至少一个文件。", status_code=400
        )
    if len(uploads) > MEDIA_MAX_FILES:
        return _render_media(
            request,
            error=f"一次最多上传 {MEDIA_MAX_FILES} 个文件，请分批上传。",
            status_code=400,
        )

    directory = _uploads_dir()
    results: list[dict] = []
    batch_bytes = 0

    for upload in uploads:
        original = str(getattr(upload, "filename", "") or "")
        display = _flatten_name(original) or "未命名文件"
        try:
            raw = await upload.read()
        except Exception:  # noqa: BLE001 - 单个文件读失败不影响其余文件
            logger.exception("读取上传文件失败：%s", display)
            results.append(_media_result(display, "error", "读取上传文件失败"))
            continue

        try:
            stem, suffix = _media_stem_and_suffix(original)
        except ValueError as exc:
            results.append(_media_result(display, "error", str(exc)))
            continue

        if not raw:
            results.append(_media_result(display, "error", "文件内容为空"))
            continue
        if len(raw) > MEDIA_MAX_BYTES:
            results.append(_media_result(display, "error", "单个文件不能超过 10 MB"))
            continue
        if batch_bytes + len(raw) > MEDIA_BATCH_BYTES:
            results.append(
                _media_result(display, "error", "本批累计超过 20 MB，请分批上传")
            )
            continue
        if suffix == ".svg":
            if _MEDIA_SVG_RISK_RE.search(raw.decode("utf-8", "ignore")):
                results.append(
                    _media_result(display, "error", "SVG 内含脚本或事件属性，已拒绝")
                )
                continue

        try:
            saved = _store_media(directory, stem, suffix, raw)
        except OSError:
            logger.exception("保存上传文件失败：%s", display)
            results.append(_media_result(display, "error", "保存失败，请稍后重试"))
            continue

        batch_bytes += len(raw)
        results.append(
            _media_result(
                display,
                "ok",
                "已保存" if saved == f"{stem}{suffix}" else f"已保存为 {saved}",
                name=saved,
                url="/uploads/" + quote(saved),
                size=len(raw),
            )
        )

    summary = {
        "total": len(results),
        "ok": sum(1 for item in results if item["status"] == "ok"),
        "failed": sum(1 for item in results if item["status"] == "error"),
    }
    return _render_media(request, results=results, summary=summary)


@router.post("/admin/media/delete")
async def media_delete(request: Request):
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    target = _media_file_path(str(form.get("name") or ""))
    if target is None:
        return _render_media(
            request, error="文件不存在或文件名不合法。", status_code=404
        )
    try:
        target.unlink()
    except OSError:
        logger.exception("删除上传文件失败：%s", target.name)
        return _render_media(request, error="删除失败，请稍后重试。", status_code=500)
    return RedirectResponse("/admin/media?ok=media_deleted", status_code=303)


# ---------------------------------------------------------------- 工具：导出 / 备份


def _db_file() -> Path:
    return Path(settings.db_path).expanduser()


def _db_size_bytes() -> int:
    """数据库实际占用：主库 + WAL + 共享内存，只算存在的那几个。"""
    base = _db_file()
    total = 0
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(base) + suffix)
        try:
            if candidate.is_file():
                total += candidate.stat().st_size
        except OSError:
            continue
    return total


def _yaml_string(value) -> str:
    """用 JSON 的双引号字符串当 YAML 标量：转义规则兼容，中文不转义。"""
    return json.dumps(str(value or ""), ensure_ascii=False)


def _post_date_iso(post: dict) -> str:
    raw = post.get("published_at") or post.get("created_at")
    moment = parse_iso(raw)
    if moment is None:
        moment = datetime.now(timezone.utc)
    return moment.astimezone(settings.timezone).isoformat(timespec="seconds")


def _export_post_markdown(post: dict) -> str:
    """一篇一文件：YAML frontmatter + 原文正文。"""
    tags = taglist(post.get("tags") or "")
    tag_line = "[" + ", ".join(_yaml_string(tag) for tag in tags) + "]"
    lines = [
        "---",
        f"title: {_yaml_string(post.get('title'))}",
        f"date: {_post_date_iso(post)}",
        f"tags: {tag_line}",
        f"slug: {_yaml_string(post.get('slug'))}",
        f"summary: {_yaml_string(post.get('summary'))}",
        f"status: {_yaml_string(post.get('status') or 'draft')}",
        "---",
        "",
    ]
    body = str(post.get("content_md") or "").rstrip()
    return "\n".join(lines) + body + "\n"


def _export_readme(posts: list[dict], generated_at: str) -> str:
    published = sum(1 for post in posts if post.get("status") == "published")
    return (
        "砚边 · 文章导出包\n"
        "=================\n\n"
        f"生成时间：{generated_at}\n"
        f"导出文章：{len(posts)} 篇（其中已发布 {published} 篇，草稿 "
        f"{len(posts) - published} 篇）\n\n"
        "每个 <slug>.md 是一篇文章，正文是 Markdown 原文，未做任何转换。\n"
        "文件开头的 YAML frontmatter 字段含义：\n\n"
        "  title    文章标题\n"
        "  date     发布时间（ISO 8601，带站点时区偏移）\n"
        "  tags     标签数组\n"
        "  slug     站内地址：/post/<slug>\n"
        "  summary  摘要\n"
        "  status   published（已发布）/ draft（草稿）\n\n"
        "如何导回\n"
        "--------\n"
        "后台「导入」页（/admin/import）可以直接上传这些 .md 文件，\n"
        "一次可多选；文件内已声明的字段优先于页面上的选项。\n"
        "slug 与现有文章冲突时，导入页可以选「跳过」或「覆盖」。\n"
    )


@router.get("/admin/tools", response_class=HTMLResponse)
def tools_page(request: Request):
    if not _current_user(request):
        return _login_redirect()
    files = _list_media_files()
    counts = repo.post_counts()
    return render_admin(
        request,
        "admin/tools.html",
        active_nav="tools",
        db_size_human=_human_size(_db_size_bytes()),
        db_name=_db_file().name,
        post_total=counts["all"],
        post_published=counts["published"],
        post_drafts=counts["drafts"],
        comment_total=repo.count_comments(),
        upload_count=len(files),
        upload_bytes_human=_human_size(sum(item["size"] for item in files)),
        page_title="工具",
    )


@router.post("/admin/tools/export-markdown")
async def export_markdown(request: Request):
    """把全部文章打包成一个 Markdown ZIP（内存生成，边读边发）。"""
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    posts = repo.list_posts(limit=100000, offset=0)
    posts.sort(
        key=lambda post: (
            post.get("published_at") or post.get("created_at") or "",
            int(post.get("id") or 0),
        )
    )

    now = datetime.now(settings.timezone)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "README.txt",
            _export_readme(posts, now.strftime("%Y-%m-%d %H:%M")),
        )
        for post in posts:
            filename = f"{post['slug'] or 'post-' + str(post['id'])}.md"
            archive.writestr(filename, _export_post_markdown(post))
    buffer.seek(0)

    filename = f"inkstone-posts-{now.strftime('%Y%m%d')}.zip"
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return StreamingResponse(
        buffer, media_type="application/zip", headers=headers
    )


def _discard(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:  # pragma: no cover - 清理失败不影响已发出的响应
        logger.warning("临时备份文件清理失败：%s", path)


@router.post("/admin/tools/backup-db")
async def backup_database(request: Request):
    """用 sqlite3 的 backup() 生成一致性副本，而不是直接拷正在写的 .db。"""
    if not _current_user(request):
        return _login_redirect()
    form = await request.form()
    if not _csrf_ok(request, form):
        return PlainTextResponse("CSRF 校验失败", status_code=400)

    source_file = _db_file()
    if not source_file.is_file():
        raise HTTPException(status_code=404)

    handle, temp_name = tempfile.mkstemp(prefix="inkstone-backup-", suffix=".db")
    os.close(handle)
    temp_path = Path(temp_name)
    try:
        source = sqlite3.connect(str(source_file), timeout=15)
        try:
            target = sqlite3.connect(str(temp_path))
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()

        check = sqlite3.connect(str(temp_path))
        try:
            result = check.execute("PRAGMA integrity_check").fetchone()
        finally:
            check.close()
        if not result or str(result[0]).lower() != "ok":
            raise HTTPException(status_code=500, detail="备份文件校验未通过")
    except Exception:
        _discard(temp_path)
        logger.exception("生成数据库备份失败")
        raise

    stamp = datetime.now(settings.timezone).strftime("%Y%m%d-%H%M%S")
    filename = f"inkstone-backup-{stamp}.db"
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    }
    return FileResponse(
        temp_path,
        media_type="application/octet-stream",
        headers=headers,
        background=BackgroundTask(_discard, temp_path),
    )
