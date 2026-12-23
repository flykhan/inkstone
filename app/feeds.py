"""订阅与分发内容的构造：全站 RSS、标签订阅 RSS、JSON Feed 1.1、Web App Manifest。

这里只做「数据 → 字符串」的事，不碰路由、不读数据库：调用方（routes_public.py）
负责取数（repo.list_published / repo.list_posts_by_tag）与设置响应头，
构造函数接收 (site, posts, base_url, ...) 并返回成品文本。

这样拆开的好处是同一个 RSS 拼装逻辑可以给 /feed.xml 与 /tag/{tag}/feed.xml 复用，
标签源只需换掉标题、self 链接与文章集合。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from email.utils import format_datetime
from urllib.parse import quote
# 仅用于输出转义（不是解析），不存在 XXE 风险。
from xml.sax.saxutils import escape as xml_escape  # nosec B406

from .config import settings
from .markdown_render import render_markdown
from .utils import clean_summary, parse_iso

# 全站 feed 与 JSON Feed 的最大条数（与旧版 /feed.xml 一致）。
FEED_LIMIT = 20
# 标签订阅源：单个标签的文章通常不多，给足上限即可完整收录。
TAG_FEED_LIMIT = 200

JSON_FEED_VERSION = "https://jsonfeed.org/version/1.1"
DEFAULT_LANGUAGE = "zh-CN"
DEFAULT_TITLE = "砚边"

# 站点图标：base.html 里用同一组文件，feed 与 manifest 里也指它们。
ICON_PATH = "/static/apple-touch-icon.png"
FAVICON_PATH = "/static/favicon.svg"
ICON_SIZE = "180x180"

MANIFEST_THEME_COLOR = "#fbf9f5"
MANIFEST_SHORT_NAME_MAX = 12


# ---------------------------------------------------------------- 通用辅助


def post_url(slug: str) -> str:
    """文章站内路径（slug 走 urlencode，兼容中文与特殊字符）。"""
    return f"/post/{quote(slug)}"


def tag_url(tag: str) -> str:
    """标签页站内路径。"""
    return f"/tag/{quote(tag)}"


def absolute(base_url: str, path: str) -> str:
    """把站内路径拼成绝对地址（base_url 去掉尾部斜杠，避免出现 //）。"""
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def _post_datetime(post: dict) -> datetime | None:
    """文章的发布时间：优先 published_at，缺失时退回 created_at。"""
    return parse_iso(post.get("published_at")) or parse_iso(post.get("created_at"))


def _post_modified(post: dict) -> datetime | None:
    """文章的修改时间：updated_at → published_at → created_at。"""
    return parse_iso(post.get("updated_at")) or _post_datetime(post)


def _rfc822(value: datetime | None) -> str:
    """RSS 的 pubDate / lastBuildDate：RFC 822 格式（GMT）。"""
    return format_datetime(value) if value else ""


def _iso8601(value: datetime | None) -> str:
    """JSON Feed 的日期：ISO 8601，并统一到站点时区（带 +08:00 这样的偏移）。"""
    if value is None:
        return ""
    return value.astimezone(settings.timezone).isoformat()


def _post_tags(post: dict) -> list[str]:
    return list(post.get("tag_list") or [])


def _render_content(post: dict) -> str:
    """正文 HTML（与文章页同一套渲染器，数学公式会变成 MathML）。"""
    return str(render_markdown(post.get("content_md") or ""))


def _site_title(site: dict) -> str:
    return (site.get("site_title") or DEFAULT_TITLE).strip() or DEFAULT_TITLE


def _site_description(site: dict) -> str:
    return (site.get("site_description") or "").strip()


def _author_name(site: dict) -> str:
    return (site.get("author_name") or "").strip() or _site_title(site)


# ---------------------------------------------------------------- RSS 2.0


def _rss_item(post: dict, base_url: str) -> str:
    """单条 <item>：保留旧版字段（title/link/guid/pubDate/description/content:encoded/category）。"""
    link = absolute(base_url, post_url(post["slug"]))
    pub_date = _rfc822(_post_datetime(post))
    categories = "".join(
        f"<category>{xml_escape(tag)}</category>" for tag in _post_tags(post)
    )
    # CDATA 内的 `]]>` 必须拆开，否则提前闭合内容块。
    body_html = _render_content(post).replace("]]>", "]]]]><![CDATA[>")
    return (
        "<item>"
        f"<title>{xml_escape(post['title'])}</title>"
        f"<link>{xml_escape(link)}</link>"
        f'<guid isPermaLink="true">{xml_escape(link)}</guid>'
        f"<pubDate>{pub_date}</pubDate>"
        f"<description>{xml_escape(clean_summary(post.get('summary')))}</description>"
        f"<content:encoded><![CDATA[{body_html}]]></content:encoded>"
        f"{categories}"
        "</item>"
    )


def build_rss(
    site: dict,
    posts: list[dict],
    base_url: str,
    self_url: str,
    tag: str | None = None,
) -> str:
    """构造 RSS 2.0 文本。

    - site：repo.get_settings() 的结果；
    - posts：已发布的文章（调用方决定数量与顺序）；
    - base_url：站点根地址，用来拼绝对链接；
    - self_url：这份 feed 自己的地址，写进 <atom:link rel="self">（标签源与全站源各指各的）；
    - tag：传入时为标签订阅源，标题与 <link> 指到标签页。
    """
    site_title = _site_title(site)
    if tag:
        channel_title = f"{site_title} · {tag}"
        channel_link = absolute(base_url, tag_url(tag))
        channel_desc = f"「{site_title}」中标签为「{tag}」的文章。"
    else:
        channel_title = site_title
        channel_link = absolute(base_url, "/")
        channel_desc = _site_description(site)

    items = "".join(_rss_item(post, base_url) for post in posts)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" '
        'xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
        f"<title>{xml_escape(channel_title)}</title>"
        f"<link>{xml_escape(channel_link)}</link>"
        f"<description>{xml_escape(channel_desc)}</description>"
        f"<language>{DEFAULT_LANGUAGE}</language>"
        f'<atom:link href="{xml_escape(absolute(base_url, self_url))}"'
        ' rel="self" type="application/rss+xml"/>'
        f"<lastBuildDate>{_rfc822(datetime.now(timezone.utc))}</lastBuildDate>"
        f"{items}"
        "</channel></rss>"
    )


# ---------------------------------------------------------------- JSON Feed 1.1


def _json_feed_item(post: dict, base_url: str, site: dict) -> dict:
    url = absolute(base_url, post_url(post["slug"]))
    published = _post_datetime(post)
    modified = _post_modified(post) or published
    # date_modified 不能早于 date_published：导入文章的 updated_at 是导入时刻，
    # published_at 可能是原记录里更晚的时间，不钳制的话订阅器与校验器会判成数据错误。
    if published is not None and modified is not None and modified < published:
        modified = published
    return {
        # JSON Feed 的 id 只要唯一且稳定即可：用文章绝对地址，阅读器不会重复推送。
        "id": url,
        "url": url,
        "title": post["title"],
        "content_html": _render_content(post),
        "summary": clean_summary(post.get("summary")),
        "date_published": _iso8601(published),
        "date_modified": _iso8601(modified),
        "tags": _post_tags(post),
        "authors": [{"name": _author_name(site)}],
    }


def build_json_feed(site: dict, posts: list[dict], base_url: str) -> dict:
    """构造 JSON Feed 1.1 文档（返回 dict，由路由序列化并设置 Content-Type）。"""
    site_title = _site_title(site)
    return {
        "version": JSON_FEED_VERSION,
        "title": site_title,
        "home_page_url": absolute(base_url, "/"),
        "feed_url": absolute(base_url, "/feed.json"),
        "description": _site_description(site),
        "icon": absolute(base_url, ICON_PATH),
        "favicon": absolute(base_url, FAVICON_PATH),
        "language": DEFAULT_LANGUAGE,
        "authors": [{"name": _author_name(site)}],
        "items": [_json_feed_item(post, base_url, site) for post in posts],
    }


def dumps_json_feed(feed: dict) -> str:
    """JSON Feed 序列化：保留中文、不转义 `<`（正文里有大量 HTML），紧凑输出。"""
    return json.dumps(feed, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- Web App Manifest


def build_manifest(site: dict) -> dict:
    """按站点设置动态生成 PWA manifest（改站点标题后无需重启即生效）。"""
    title = _site_title(site)
    return {
        "name": title,
        "short_name": title[:MANIFEST_SHORT_NAME_MAX],
        "description": _site_description(site),
        "lang": DEFAULT_LANGUAGE,
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "theme_color": MANIFEST_THEME_COLOR,
        "background_color": MANIFEST_THEME_COLOR,
        "icons": [
            {
                "src": ICON_PATH,
                "sizes": ICON_SIZE,
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": FAVICON_PATH,
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
        ],
    }
