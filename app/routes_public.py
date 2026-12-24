"""公共路由：首页、文章、标签、归档、搜索、关于、RSS、sitemap、健康检查。"""

from __future__ import annotations

import html
import json
import math
import re
from datetime import date
from urllib.parse import quote
# 仅用于输出转义（不是解析），不存在 XXE 风险。
from xml.sax.saxutils import escape as xml_escape  # nosec B406

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)

from . import auth, db, feeds, og_card, repo
from .config import settings
from .markdown_render import render_markdown
from .templating import jsonld_dumps, render
from .utils import (
    clean_summary,
    comment_email_valid,
    meta_description,
    parse_iso,
    strip_leading_h1,
)

router = APIRouter()


# ---------------------------------------------------------------- 辅助


def _per_page() -> int:
    try:
        value = int(repo.get_setting("posts_per_page", "8"))
    except (TypeError, ValueError):
        value = 8
    return max(1, min(50, value))


def _pagination(page: int, total_pages: int, total_items: int, base_url: str) -> dict:
    """base_url 指向第 1 页；第 N 页为 base_url + /page/N。

    page_urls 供模板渲染带页码的分页器，避免在模板里重复拼接路由规则。
    """

    def page_url(number: int) -> str:
        if number <= 1:
            return base_url
        return f"{base_url.rstrip('/')}/page/{number}"

    return {
        "page": page,
        "total_pages": total_pages,
        "total_items": total_items,
        "prev_url": page_url(page - 1) if page > 1 else None,
        "next_url": page_url(page + 1) if page < total_pages else None,
        "page_urls": {number: page_url(number) for number in range(1, total_pages + 1)},
    }


def _home_stats() -> dict:
    """首页 masthead 的站点统计：文章数、标签数、最近更新日期。

    原来这里还返回侧栏用的 tags / recent / view_count。首页侧栏已经整块删掉
    （三张卡的内容在 masthead、顶栏导航、主列文章列表里各有一份），这三个字段
    随之没有消费者：标签走顶栏「标签」与 /tags 全量页，最近更新就是主列前几篇，
    view_count 没有任何出口。每次首页渲染因此少打两次查询：total_views() 一次，
    list_published 从 5 条降到 1 条。

    函数名从 _sidebar_sections 改成 _home_stats —— 已经没有「sections」了。
    注意 SPEC.md 14.5 还按旧名字和旧字段记录这张表，本次没动文档，需要跟着改。
    """
    latest = repo.list_published(1, 0)
    return {
        # masthead 的「15 篇文章 · 11 个标签 · 最近更新 2026-12-24」三项
        "post_count": repo.count_published(),
        "tag_count": len(repo.all_tags()),
        "last_updated": latest[0]["published_at"] if latest else None,
    }


def _post_url(slug: str) -> str:
    return f"/post/{quote(slug)}"


def _featured_posts() -> list[dict]:
    """首页精选区：按设置里的策略取 1–3 篇；关闭策略或一篇都没标时返回空列表。

    返回空列表 = 模板不渲染精选区（不显示「暂无精选」占位）：手动模式下作者一篇
    都没标，说明他现在不想高亮任何东西，弹一个空盒子只是噪音。
    """
    mode = repo.featured_mode()
    if mode == "off":
        return []
    limit = repo.featured_limit()
    if mode == "views":
        return repo.list_top_viewed(limit)
    return repo.list_featured(limit)


# ---------------------------------------------------------------- 分享 / SEO 辅助

# Markdown 内联图片：![alt](url) 或 ![alt](<url with space> "title")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(\s*(?:<([^>]+)>|([^)\s]+))", re.IGNORECASE)
# 内联 HTML 图片：<img src="..."> / src='...' / src=...
_HTML_IMAGE_RE = re.compile(
    r"""<img\b[^>]*?\bsrc\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>"']+))""",
    re.IGNORECASE,
)


def _first_content_image(content_md: str) -> str:
    """取正文中位置最靠前的一张图片 URL（Markdown 或内联 HTML），没有则返回空串。"""
    if not content_md:
        return ""
    first = None
    for pattern in (_MD_IMAGE_RE, _HTML_IMAGE_RE):
        match = pattern.search(content_md)
        if match and (first is None or match.start() < first.start()):
            first = match
    if first is None:
        return ""
    for group in first.groups():
        if group and group.strip():
            return html.unescape(group.strip())
    return ""


def _absolute_image_url(url: str) -> str:
    """把正文图片 URL 归一为 og:image 可用的绝对地址。"""
    default = settings.site_url_base + "/static/og-default.png"
    if not url:
        return default
    if url.startswith("//"):  # 协议相对地址
        return "https:" + url
    scheme = re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url)
    if scheme:
        # 已有协议：http(s) 原样使用；data:/其他协议不能作为分享图。
        return url if url.lower().startswith(("http://", "https://")) else default
    path = url[2:] if url.startswith("./") else url
    return f"{settings.site_url_base}/{path.lstrip('/')}"


def _post_og_image(post: dict) -> str:
    """文章页 og:image：优先用现生成的分享卡，卡片不可用时退回正文首图/默认图。"""
    if og_card.available():
        slug = quote(post["slug"], safe="")
        return f"{settings.site_url_base}/og/{slug}.png?v={og_card.cache_stamp(post)}"
    return _absolute_image_url(_first_content_image(post["content_md"]))


def _card_cover(post: dict) -> str:
    """列表卡片封面：正文第一张图。

    相对路径（如 /uploads/x.png）原样返回，`//` 补 https:，http(s) 原样，
    其他协议（data: 等）与无图返回空串。
    """
    url = _first_content_image(post.get("content_md") or "")
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.lower().startswith(("http://", "https://")):
        return url
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url):
        return ""
    return url


def _with_covers(posts: list[dict]) -> list[dict]:
    """给列表页文章 dict 补 cover_url 键（原地补充并返回同一列表）。"""
    for post in posts:
        post["cover_url"] = _card_cover(post)
    return posts


def _jsonld_date(value) -> str:
    dt = parse_iso(value)
    return dt.isoformat() if dt else ""


def _breadcrumb_jsonld(post: dict, site: dict) -> str:
    """文章页的 BreadcrumbList 结构化数据：首页 → 首个标签 → 文章。"""
    base = settings.site_url_base
    items = [
        {"@type": "ListItem", "position": 1, "name": "首页", "item": base + "/"}
    ]
    tags = post.get("tag_list") or []
    if tags:
        items.append(
            {
                "@type": "ListItem",
                "position": 2,
                "name": tags[0],
                "item": f"{base}/tag/{quote(tags[0])}",
            }
        )
    items.append(
        {
            "@type": "ListItem",
            "position": len(items) + 1,
            "name": post["title"],
            "item": base + _post_url(post["slug"]),
        }
    )
    return jsonld_dumps(
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}
    )


def _publisher_jsonld(site: dict) -> dict:
    """文章 publisher：Organization + logo。

    Google 要求 publisher.logo 是抓取器能直接取到的绝对 URL（≥112×112 的位图最稳）。
    有站点头像就用头像，没有则退回品牌 mark `apple-touch-icon.png`（180×180 PNG）；
    favicon.svg 也是品牌 mark，但矢量图标拿不到像素尺寸，部分校验链路会判为不合规。
    站点名为空时返回空 dict，调用方据此不输出 publisher，避免生成半截 Organization。
    """
    name = (site.get("site_title") or "").strip()
    if not name:
        return {}
    avatar = (site.get("author_avatar") or "").strip()
    logo = (
        _absolute_image_url(avatar)
        if avatar
        else settings.site_url_base + "/static/apple-touch-icon.png"
    )
    return {
        "@type": "Organization",
        "name": name,
        "url": settings.site_url_base + "/",
        "logo": {"@type": "ImageObject", "url": logo},
    }


def _article_jsonld(post: dict, site: dict, image_url: str) -> str:
    """生成文章页 BlogPosting JSON-LD（字符串，`</` 已转义）。

    用 BlogPosting 而不是 Article：它是 Article 的子类型，语义更具体，
    Google 两种都收，但博客文章优先报 BlogPosting。
    """
    page_url = settings.site_url_base + _post_url(post["slug"])
    published = _jsonld_date(post["published_at"] or post["created_at"])
    modified = _jsonld_date(post["updated_at"]) or published
    # dateModified 不能早于 datePublished：结构化数据里这条会被判成数据错误
    # （导入的文章 updated_at 是导入时刻，published_at 可能更晚）。按字符串比较安全，
    # 两者都是同一种 ISO 8601 写法。
    if modified < published:
        modified = published
    author = {
        "@type": "Person",
        "name": site.get("author_name", ""),
        # Person 也指向站点首页（本站没有作者页），有头像时补 image。
        "url": settings.site_url_base + "/",
    }
    avatar = (site.get("author_avatar") or "").strip()
    if avatar:
        author["image"] = _absolute_image_url(avatar)
    data = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": post["title"],
        "description": clean_summary(post["summary"], 200)
        or site.get("site_description", ""),
        "image": [image_url],
        "datePublished": published,
        "dateModified": modified,
        "inLanguage": "zh-CN",
        "author": author,
        "mainEntityOfPage": {"@type": "WebPage", "@id": page_url},
        "url": page_url,
    }
    publisher = _publisher_jsonld(site)
    if publisher:
        data["publisher"] = publisher
    return jsonld_dumps(data)


# ---------------------------------------------------------------- 列表 / 详情


@router.get("/", response_class=HTMLResponse)
def index(request: Request):
    return _index_page(request, 1)


@router.get("/page/{page:int}", response_class=HTMLResponse)
def index_page(request: Request, page: int):
    return _index_page(request, page)


def _index_page(request: Request, page: int):
    per_page = _per_page()
    total = repo.count_published()
    total_pages = max(1, math.ceil(total / per_page))
    clamped = min(max(1, page), total_pages)
    if clamped != page or (page == 1 and request.url.path != "/"):
        target = "/" if clamped == 1 else f"/page/{clamped}"
        return RedirectResponse(target, status_code=301)
    page = clamped
    posts = _with_covers(repo.list_published(per_page, (page - 1) * per_page))
    # 精选区只在第 1 页出现，且是**额外的高亮**，不从 posts 里摘文章。
    #
    # ⚠️ 这里刻意删掉了旧代码的 `posts = posts[1:]`（以及 `featured = posts[0]`）。
    # 旧逻辑等于「最新一篇自动当精选」，有两个问题：
    #   1) 精选没有任何语义 —— 作者没标过任何东西，首页却每次把刚发的那篇供在最上面；
    #   2) 更糟的是它被从「最新文章」里摘走了，列表第一条变成了它的上一篇，
    #      读者在首页反而看不到刚发的那篇（除非点进精选卡片）。
    # 现在精选是独立的一层：manual 取作者标的、views 取阅读量最高的、off 不显示；
    # 无论哪种策略，文章该出现在「最新文章」里还是出现在里面，精选区只是把它再摆一次。
    # 首页第 1 页因此会从 per_page - 1 条变成 per_page 条 —— 这是修正后的正确行为，
    # 不是重复渲染；分页总数仍然来自 count_published()，不会因为多显示一篇而错页。
    featured = _with_covers(_featured_posts()) if page == 1 else []
    page_title = "首页" if page == 1 else f"第 {page} 页"
    # 分页描述把「第几页」放在最前面：截断是从尾部开始的，放后面会被省略号吃掉。
    site_description = repo.get_setting("site_description", "")
    if page == 1:
        description = meta_description(site_description)
    else:
        description = meta_description(
            f"「{repo.get_setting('site_title', '')}」第 {page} 页：{site_description}"
            + "（按发布时间倒序）"
        )
    return render(
        request,
        "index.html",
        posts=posts,
        featured=featured,
        stats=_home_stats(),
        pagination=_pagination(page, total_pages, total, "/"),
        page_title=page_title,
        description=description,
    )


@router.get("/post/{slug}", response_class=HTMLResponse)
def post_detail(request: Request, slug: str):
    post = repo.get_post_by_slug(slug)
    if post is None:
        raise HTTPException(status_code=404)
    user = getattr(request.state, "user", None)
    if post["status"] != "published" and user is None:
        raise HTTPException(status_code=404)
    if post["status"] == "published" and user is None:
        repo.increment_views(post["id"])
    content_md = strip_leading_h1(post["content_md"], post["title"])
    post["content_html"] = str(render_markdown(content_md))
    site = repo.get_settings()
    og_image = _post_og_image(post)
    comments = repo.list_approved_comments(post["id"])
    adjacent = repo.get_adjacent_posts(post)
    return render(
        request,
        "post.html",
        post=post,
        comments=comments,
        comment_count=len(comments),
        comments_open=repo.get_setting("allow_comments", "1") == "1",
        comment_submitted=request.query_params.get("ok") == "comment"
        or request.query_params.get("comment") == "ok",
        page_title=post["title"],
        # 文章描述取摘要（已清洗成纯文本并限长）；摘要为空时退回站点描述，别让分享卡空白。
        description=meta_description(post["summary"])
        or meta_description(repo.get_setting("site_description", "")),
        og_image=og_image,
        og_image_is_card=og_card.available(),
        article_jsonld=_article_jsonld(post, site, og_image),
        breadcrumb_jsonld=_breadcrumb_jsonld(post, site),
        prev_post=adjacent["prev"],
        next_post=adjacent["next"],
    )


@router.post("/post/{slug}/comment")
async def submit_comment(request: Request, slug: str):
    post = repo.get_post_by_slug(slug)
    if post is None or post["status"] != "published":
        raise HTTPException(status_code=404)

    back = _post_url(slug)
    if repo.get_setting("allow_comments", "1") != "1":
        return RedirectResponse(f"{back}?err=comment_closed#comments", status_code=303)

    form = await request.form()
    author = str(form.get("author") or "").strip()
    email = str(form.get("email") or "").strip()
    content = str(form.get("content") or "").strip()
    honeypot = str(form.get("website") or "").strip()

    if honeypot:  # 蜜罐：机器人填写了隐藏字段，直接假装成功
        return RedirectResponse(f"{back}?ok=comment#comments", status_code=303)

    valid = (
        1 <= len(author) <= 60
        and 2 <= len(content) <= 2000
        and len(email) <= 120
        and (not email or comment_email_valid(email))
    )
    if not valid:
        return RedirectResponse(f"{back}?err=comment_invalid#comments", status_code=303)

    ip = auth.client_ip(request)
    if not auth.comment_allowed(ip):
        return RedirectResponse(f"{back}?err=rate_limited#comments", status_code=303)
    auth.record_comment(ip)

    repo.create_comment(post["id"], author, email, content, ip)
    return RedirectResponse(f"{back}?ok=comment#comments", status_code=303)


# ---------------------------------------------------------------- 标签 / 搜索 / 归档


@router.get("/tags", response_class=HTMLResponse)
def tags_page(request: Request):
    tags = repo.all_tags()
    hottest = "、".join(item["name"] for item in tags[:3])
    description = meta_description(
        f"「{repo.get_setting('site_title', '')}」共 {len(tags)} 个标签"
        + (f"，最热的是 {hottest}。" if hottest else "。")
    )
    return render(
        request,
        "tags.html",
        tags=tags,
        page_title="标签",
        description=description,
    )


@router.get("/tag/{tag}", response_class=HTMLResponse)
def tag_page(request: Request, tag: str):
    return _tag_page(request, tag, 1)


@router.get("/tag/{tag}/page/{page:int}", response_class=HTMLResponse)
def tag_page_numbered(request: Request, tag: str, page: int):
    return _tag_page(request, tag, page)


def _tag_page(request: Request, tag: str, page: int):
    tag = tag.strip()[:40]
    # 标签必须真实存在。以前不校验，于是 /tag/<任意串> 都返回 200 的空列表页：
    # 既是 soft 404，又给爬虫开了无限大的 URL 空间（每个拼错/猜测的标签都能被收录）。
    if tag not in {item["name"] for item in repo.all_tags()}:
        raise HTTPException(status_code=404)
    per_page = _per_page()
    total = repo.count_posts_by_tag(tag)
    total_pages = max(1, math.ceil(total / per_page))
    clamped = min(max(1, page), total_pages)
    if clamped != page or request.url.path.endswith("/page/1"):
        target = (
            f"/tag/{quote(tag)}"
            if clamped == 1
            else f"/tag/{quote(tag)}/page/{clamped}"
        )
        return RedirectResponse(target, status_code=301)
    page = clamped
    posts = _with_covers(repo.list_posts_by_tag(tag, per_page, (page - 1) * per_page))
    description = meta_description(
        f"「{repo.get_setting('site_title', '')}」中标签为「{tag}」的文章，共 {total} 篇。"
    )
    return render(
        request,
        "tag.html",
        tag=tag,
        posts=posts,
        pagination=_pagination(page, total_pages, total, f"/tag/{quote(tag)}"),
        page_title=f"标签：{tag}",
        description=description,
    )


@router.get("/search", response_class=HTMLResponse)
def search(request: Request):
    query = (request.query_params.get("q") or "").strip()[:80]
    posts = _with_covers(repo.search_posts(query)) if query else []
    response = render(
        request,
        "search.html",
        query=query,
        posts=posts,
        total=repo.count_search_posts(query) if query else 0,
        page_title=f"搜索：{query}" if query else "搜索",
        # 搜索页 noindex，描述不必花心思，只要别和其他页面撞、别是空的。
        description=meta_description("站内搜索：按标题、摘要与正文查找已发布文章。"),
    )
    # robots.txt 的 Disallow 省抓取预算，但爬虫因此读不到页面里的 meta robots，
    # 所以索引策略用响应头再说一次（Google 官方推荐的 Disallow + noindex 组合）：
    # 已收录或被直接分享的搜索 URL 会自己掉出索引，follow 仍让结果里的文章链接可爬。
    response.headers["X-Robots-Tag"] = "noindex, follow"
    return response


@router.get("/api/search")
def api_search(request: Request):
    """即时搜索 JSON API：只读、最多 20 条，不返回正文。"""
    query = (request.query_params.get("q") or "").strip()[:80]
    if not query:
        return JSONResponse({"query": "", "total": 0, "results": []})
    posts = repo.search_posts(query, limit=20)
    results = [
        {
            "title": post["title"],
            "slug": post["slug"],
            "summary": clean_summary(post["summary"]),
            "snippet": post.get("snippet") or clean_summary(post["summary"]),
            "published_at": post["published_at"] or post["created_at"],
            "reading_time": post["reading_time"],
            "tags": post["tags"] or "",
            "cover_url": _card_cover(post),
        }
        for post in posts
    ]
    return JSONResponse(
        {"query": query, "total": repo.count_search_posts(query), "results": results}
    )


@router.get("/archive", response_class=HTMLResponse)
def archive(request: Request):
    count = repo.count_published()
    description = meta_description(
        f"「{repo.get_setting('site_title', '')}」按年月归档的全部文章，共 {count} 篇。"
    )
    return render(
        request,
        "archive.html",
        groups=repo.archive_groups(),
        page_title="归档",
        description=description,
    )


@router.get("/about", response_class=HTMLResponse)
def about(request: Request):
    # 关于页已经有 <h1>关于</h1>，去掉正文开头与页面标题重复的一级标题；
    # 层级本身交给渲染器归一化，这里只负责去重。
    about_md = strip_leading_h1(repo.get_setting("about_md", ""), "关于")
    # 描述优先用作者简介；简介为空时用站点描述 + 一句「这里讲什么」，避免与首页一字不差。
    description = meta_description(repo.get_setting("author_bio", "")) or meta_description(
        f"{repo.get_setting('site_description', '')}关于作者与这个站点。"
    )
    # 贡献热力图的年份：?year=2026 看某一年，不带给读者「最近 52 周」的滚动窗口
    # （GitHub 的默认行为）。非法值交给 repo.contribution_calendar() 回落成滚动窗口。
    raw_year = (request.query_params.get("year") or "").strip()
    year = int(raw_year) if raw_year.isdigit() else None
    return render(
        request,
        "about.html",
        about_md=about_md,
        post_count=repo.count_published(),
        tag_count=len(repo.all_tags()),
        calendar=repo.contribution_calendar(year=year),
        page_title="关于",
        description=description,
    )


# ---------------------------------------------------------------- 关于页：热力图的局部刷新接口


def _heatmap_title(calendar: dict) -> str:
    """热力图标题（「2026 年 42 次更新」/「过去一年 42 次更新」）。

    文案在服务端拼、不让前端拼：about.html 里的 <h2> 与这里的 JSON 必须逐字
    一致，否则局部刷新前后标题会「跳一下字」（前端少个空格、多个「年」都看得出来）。
    改 about.html 里那句时，这里要同步改。
    """
    scope = f"{calendar['year']} 年 " if calendar["year"] else "过去一年 "
    return f"{scope}{calendar['total']} 次更新"


def _day_label(day: str) -> str:
    """`2026-12-06` → `2026年12月6日`；不补零，与格子 title 的写法保持一致。"""
    parsed = date.fromisoformat(day)
    return f"{parsed.year}年{parsed.month}月{parsed.day}日"


@router.get("/api/about/calendar")
def api_about_calendar(request: Request):
    """贡献热力图的 JSON 数据：?year=2026 看某一年，不传则是最近 52 周的滚动窗口。

    与 /about 的服务端渲染走的是同一个 repo.contribution_calendar()，所以
    「局部刷新换过来的图」和「整页刷新看到的图」必然一模一样 —— 前端只负责把
    weeks / months 铺成 DOM，不自己算任何日期，也就不会算出第二套口径。

    weeks 给的是完整网格（含窗口外的补白格与 0 档），因为前端要拿它重绘整张图；
    days 只列「有活动」的日子，给只想知道「哪些天写过东西」的调用方，
    不必自己过滤 371 个格子。
    """
    raw_year = (request.query_params.get("year") or "").strip()
    year = int(raw_year) if raw_year.isdigit() else None
    calendar = repo.contribution_calendar(year=year)
    return JSONResponse(
        {
            # year=None 表示滚动窗口。前端据此把 URL 改回 /about，而不是留下一个
            # 服务端根本不认识的 ?year=1999（contribution_calendar() 会把它回落成
            # 滚动窗口，但地址栏上那个 1999 会一直骗人）。
            "year": calendar["year"],
            "years": calendar["years"],
            "total": calendar["total"],
            "title": _heatmap_title(calendar),
            "range_label": calendar["range_label"],
            "start": calendar["start"],
            "end": calendar["end"],
            "months": calendar["months"],
            "weeks": calendar["weeks"],
            "days": [
                {"date": day["date"], "count": day["count"]}
                for week in calendar["weeks"]
                for day in week
                if not day["blank"] and day["count"]
            ],
        }
    )


@router.get("/api/about/day")
def api_about_day(request: Request):
    """某一天的已发布文章：关于页点热力图格子时用。

    date 的口径与 contribution_calendar() 完全一致（作者当地日期，见
    repo._local_day_key），所以格子上写的「N 篇」和这里列出来的篇数必然对得上。
    当天一篇都没有不算错误：返回 count=0 + 空数组，由前端显示「这天没有更新」。
    """
    raw_day = (request.query_params.get("date") or "").strip()
    # 格式先卡死。这个值本身是参数化查询（不拼 SQL，注入无从谈起），但
    # `2026-1-1` 这类写法会让「日期对不上」变成一场猜谜 —— 宁可 400 说清楚。
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_day):
        raise HTTPException(status_code=400, detail="date 需要 YYYY-MM-DD 格式")
    posts = repo.posts_on_day(raw_day)
    return JSONResponse(
        {
            "date": raw_day,
            "label": _day_label(raw_day),
            "count": len(posts),
            "posts": [
                {
                    "title": post["title"],
                    "slug": post["slug"],
                    # 复用 _post_url()（模板里写的是 /post/{{ post.slug|urlencode }}）：
                    # 前端不自己拼链接，slug 里的中文与空格由服务端统一转义。
                    "url": _post_url(post["slug"]),
                    "reading_time": post["reading_time"],
                    "tags": post["tags"],
                }
                for post in posts
            ],
        }
    )


# ---------------------------------------------------------------- Feed / SEO / 健康检查


@router.get("/feed.xml")
def feed():
    """全站 RSS 2.0：最近 20 篇已发布文章，字段与旧版保持一致。"""
    xml = feeds.build_rss(
        site=repo.get_settings(),
        posts=repo.list_published(feeds.FEED_LIMIT, 0),
        base_url=settings.site_url_base,
        self_url="/feed.xml",
    )
    return Response(content=xml, media_type="application/rss+xml; charset=utf-8")


@router.get("/feed.json")
def feed_json():
    """JSON Feed 1.1：结构化的同一条订阅源，正文为渲染后的 HTML（含 MathML）。"""
    document = feeds.build_json_feed(
        site=repo.get_settings(),
        posts=repo.list_published(feeds.FEED_LIMIT, 0),
        base_url=settings.site_url_base,
    )
    return Response(
        content=feeds.dumps_json_feed(document),
        media_type="application/feed+json; charset=utf-8",
    )


@router.get("/tag/{tag}/feed.xml")
def tag_feed(tag: str):
    """单标签订阅源：结构与全站 RSS 一致，atom:self 指向自己。"""
    tag = tag.strip()[:40]
    # 不存在的标签不能给 200 的空订阅源：订阅器会把它当成合法但「长期无更新」的源，
    # 读者端一声不响，比页面版 soft 404 更难被发现。直接 404 让它标记为失效。
    if tag not in {item["name"] for item in repo.all_tags()}:
        raise HTTPException(status_code=404)
    xml = feeds.build_rss(
        site=repo.get_settings(),
        posts=repo.list_posts_by_tag(tag, feeds.TAG_FEED_LIMIT, 0),
        base_url=settings.site_url_base,
        self_url=f"/tag/{quote(tag)}/feed.xml",
        tag=tag,
    )
    return Response(content=xml, media_type="application/rss+xml; charset=utf-8")


@router.get("/manifest.webmanifest")
def manifest():
    """PWA manifest：随站点设置动态生成，改名后无需重启即可生效。"""
    document = feeds.build_manifest(repo.get_settings())
    return Response(
        content=json.dumps(document, ensure_ascii=False, separators=(",", ":")),
        media_type="application/manifest+json; charset=utf-8",
    )


@router.get("/sitemap.xml")
def sitemap():
    base = settings.site_url_base
    urls: list[str] = []
    for path in ("/", "/archive", "/tags", "/about"):
        urls.append(f"<url><loc>{xml_escape(base + path)}</loc></url>")
    for tag in repo.all_tags():
        urls.append(
            f"<url><loc>{xml_escape(base + '/tag/' + quote(tag['name']))}</loc></url>"
        )
    for post in repo.list_published(500, 0):
        dt = parse_iso(post["updated_at"]) or parse_iso(post["created_at"])
        lastmod = (
            f"<lastmod>{dt.astimezone(settings.timezone).strftime('%Y-%m-%d')}</lastmod>"
            if dt
            else ""
        )
        urls.append(
            f"<url><loc>{xml_escape(base + _post_url(post['slug']))}</loc>{lastmod}</url>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(urls)
        + "</urlset>"
    )
    return Response(content=xml, media_type="application/xml; charset=utf-8")


@router.get("/robots.txt")
def robots():
    # 保留 Disallow: /search：搜索页几百个查询串不值得花抓取预算。
    # noindex 由 app/routes_public.py 的 search() 用 X-Robots-Tag 给出（两条互补）。
    return PlainTextResponse(
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /search\n"
        "Disallow: /api/\n"
        "\n"
        f"Sitemap: {settings.site_url_base}/sitemap.xml\n"
    )


@router.get("/healthz")
def healthz():
    try:
        with db.get_conn() as con:
            con.execute("SELECT 1").fetchone()
    except Exception:  # pragma: no cover - 仅在数据库异常时触发
        return JSONResponse({"status": "error"}, status_code=503)
    return JSONResponse({"status": "ok", "service": "inkstone"})


# 同时接 HEAD：部分抓取器（Slack、微信、部分 RSS 阅读器）先发 HEAD 探尺寸
@router.api_route("/og/{slug}.png", methods=["GET", "HEAD"])
def og_card_png(slug: str, request: Request):
    """文章分享卡：1200×630 PNG，落盘缓存，Pillow 或字体缺失时返回 404。

    降级路径刻意做成 404 而不是 500：模板那边同样不再输出 og:image，
    抓取器看到 404 只会退回纯文本卡片，站点本身不受影响。
    """
    if not og_card.available():
        raise HTTPException(status_code=404)
    post = repo.get_post_by_slug(slug)
    user = getattr(request.state, "user", None)
    if post is None or (post["status"] != "published" and user is None):
        raise HTTPException(status_code=404)

    data = og_card.card_for(post, repo.get_settings())
    etag = f'"{og_card.cache_stamp(post)}"'
    headers = {
        # 7 天：卡片地址带 ?v=<版本戳>，文章一改就换 URL，不需要短 TTL
        "Cache-Control": "public, max-age=604800",
        "ETag": etag,
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=data, media_type="image/png", headers=headers)


@router.get("/favicon.ico")
def favicon():
    # 本轮新增了 ICO/SVG 两套图标：浏览器直接请求 /favicon.ico 时交给静态 ICO。
    return RedirectResponse("/static/favicon.ico", status_code=302)
