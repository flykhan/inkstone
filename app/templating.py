"""Jinja2 环境、过滤器与模板渲染辅助函数。"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from jinja2 import StrictUndefined
from markupsafe import Markup, escape

from . import repo
from .config import settings
from .markdown_render import render_markdown
from .utils import (
    build_flash,
    cjk_breaks,
    clean_summary,
    excerpt,
    format_date,
    format_footer,
    format_with_recorded_offset,
    meta_description,
    offset_label,
    reading_time,
    search_terms,
    taglist,
    utc_offset_label,
)

BASE_DIR = Path(__file__).resolve().parent

# 静态资源版本号：进程启动（容器重启）时变化，配合长缓存让 style.css / app.js 自动失效。
ASSET_VERSION = str(int(time.time()))


def jsonld_dumps(data: dict) -> str:
    """把 JSON-LD 数据序列化为可安全内嵌到 <script> 的字符串。

    转义 `</` 为 `<\\/`，避免正文/标题里出现 `</script>` 提前闭合脚本块；
    该转义仍是合法 JSON，解析后字符串内容不变。
    """
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text.replace("</", "<\\/")


def site_jsonld(site: dict) -> str:
    """生成站点级 WebSite 结构化数据（JSON 字符串）。

    带 `potentialAction: SearchAction`：告诉搜索引擎站内有搜索框，目标就是
    `/search?q=`（schema.org 约定的占位符 `{search_term_string}` 由抓取器替换）。
    少了这段，搜索结果里不会给站内搜索入口。
    """
    search_target = f"{settings.site_url_base}/search?q={{search_term_string}}"
    return jsonld_dumps(
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": site.get("site_title", ""),
            "url": settings.site_url_base,
            "description": site.get("site_description", ""),
            "inLanguage": "zh-CN",
            "potentialAction": {
                "@type": "SearchAction",
                "target": {"@type": "EntryPoint", "urlTemplate": search_target},
                "query-input": "required name=search_term_string",
            },
        }
    )


def highlight_filter(text, query) -> Markup:
    """把命中的关键词包成 <mark>，返回已转义的 HTML。

    用于搜索结果页：先按空白拆关键词，再逐个定位（大小写不敏感）。
    """
    if text is None or text == "":
        return Markup("")
    source = str(text)
    terms = search_terms(str(query or ""))
    if not terms:
        return Markup(escape(source))

    lowered = source.casefold()
    spans: list[tuple[int, int]] = []
    for term in terms:
        needle = term.casefold()
        start = 0
        while True:
            found = lowered.find(needle, start)
            if found == -1:
                break
            spans.append((found, found + len(needle)))
            start = found + len(needle)
    if not spans:
        return Markup(escape(source))

    spans.sort()
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    parts: list[Markup] = []
    cursor = 0
    for start, end in merged:
        parts.append(escape(source[cursor:start]))
        parts.append(Markup('<mark class="hl">%s</mark>') % source[start:end])
        cursor = end
    parts.append(escape(source[cursor:]))
    return Markup("").join(parts)


templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.undefined = StrictUndefined
templates.env.trim_blocks = True
templates.env.lstrip_blocks = True
templates.env.filters.update(
    {
        "date": format_date,
        "tz_offset": utc_offset_label,
        # 优先按文章记录下来的偏移显示；没有记录时才退回站点时区。
        "recorded_date": format_with_recorded_offset,
        "recorded_tz": offset_label,
        "md": render_markdown,
        "taglist": taglist,
        "excerpt": excerpt,
        "reading_time": reading_time,
        "footer": format_footer,
        "clean_summary": clean_summary,
        "cjk_breaks": cjk_breaks,
        "hl": highlight_filter,
    }
)


# 前台「版式 / 交互」开关的白名单。为什么必须归一而不是直接透传：
#   settings 表是普通 SQLite 表，作者手改、老库升级、外部脚本写入都可能塞进
#   非法值（比如 layout_width=BOGUS）。这些值最终会原样拼进 <html> 的 data-*
#   属性，前台 CSS / app.js 只认白名单里的取值 —— 非法值会让属性落到第三种
#   分支上（宽度错乱、开关失效），而且这种错误在页面上是静默的，看不出哪里坏了。
#   所以在渲染入口按白名单收敛一次：认得的照用，认不出一律回落默认值，
#   保证吐到 HTML 上的永远只有契约里那几个合法值。
_LAYOUT_WIDTH_CHOICES = ("narrow", "normal", "wide")

# 标签页（/tags）显示方式的白名单：list = 一行一个标签 + 文章数进度条，
# cloud = 词云（字号按文章数量分档）。理由同 _LAYOUT_WIDTH_CHOICES —— 这个值
# 会原样拼进 <html data-tags-view>，前台 CSS / app.js 只认这两个取值。
_TAGS_VIEW_CHOICES = ("list", "cloud")

# 正文字体的白名单：auto = 跟随皮肤（style.css 里不写任何覆盖），其余五档各自
# 把 --font-body 指到对应的字体 token（serif / sans / rounded / mono / pixel）。
# 理由同 _LAYOUT_WIDTH_CHOICES —— 这个值会原样拼进 <html data-font>，
# 前台 style.css 的六条 html[data-font=...] 与 app.js 的 FONT_VALUES 只认这六个。
_FONT_CHOICES = ("auto", "serif", "sans", "rounded", "mono", "pixel")


def _whitelist_setting(value, choices: tuple[str, ...], default: str) -> str:
    """设置值按白名单归一：认不出就回落默认，避免非法值直接进 HTML 属性。"""
    text = str(value or "")
    return text if text in choices else default


def base_context(request: Request) -> dict:
    session_user = getattr(request.state, "user", None)
    site = repo.get_settings()
    default_skin = site.get("default_skin", "ink")
    if default_skin not in ("ink", "nes", "island", "bubbletea"):
        default_skin = "ink"
    # 代码行号默认值：只认 "0" / "1"，其余（手改数据库、老库缺键）一律回落到关闭。
    # 前台 _theme_init.html 与 app.js 都按「1 才是显示」解释这个值。
    default_line_numbers = site.get("default_line_numbers", "0")
    if default_line_numbers not in ("0", "1"):
        default_line_numbers = "0"
    # 下面四个是「文章页版式 / 交互」开关，取值全部走白名单归一（见上面
    # _whitelist_setting 的注释）：数据库里被塞了非法值时，前台拿到的一定是
    # 默认值而不是乱码，data-* 属性不会变成前端认不出的分支。
    show_comments = _whitelist_setting(site.get("show_comments", "1"), ("0", "1"), "1")
    layout_width = _whitelist_setting(
        site.get("layout_width", "normal"), _LAYOUT_WIDTH_CHOICES, "normal"
    )
    layout_toc = _whitelist_setting(site.get("layout_toc", "1"), ("0", "1"), "1")
    vim_keys = _whitelist_setting(site.get("vim_keys", "0"), ("0", "1"), "0")
    # 标签页显示方式：默认 list（与老版本一致），认不出的值一律回落。
    tags_view = _whitelist_setting(site.get("tags_view", "list"), _TAGS_VIEW_CHOICES, "list")
    # 正文字体：默认 auto（跟随皮肤），认不出的值一律回落。与上面几个开关同一套
    # 归一 —— 非法值会让 <html data-font> 落到 CSS 里没有的第三种分支上
    # （五档覆盖全不命中，等于静默回到 auto），页面上完全看不出哪里坏了。
    font_family = _whitelist_setting(site.get("font_family", "auto"), _FONT_CHOICES, "auto")
    # 精选策略：前台模板据此决定精选区的 kicker 文案（手动写「精选」、按阅读量写「最热」），
    # 后台文章列表据此提示「当前策略不是手动，星标不生效」。
    # 只认白名单值：手改数据库写错时回落到 manual，模板里不会出现第三种文案。
    featured_mode = repo.featured_mode()
    return {
        "request": request,
        "site": site,
        "default_skin": default_skin,
        "default_line_numbers": default_line_numbers,
        # 版式 / 交互开关：base.html 把它们写成 <html> 上的 data-* 属性，
        # 前台 JS 与 CSS 只读属性、不读库，属性是唯一契约。
        "show_comments": show_comments,
        "layout_width": layout_width,
        "layout_toc": layout_toc,
        "vim_keys": vim_keys,
        # 标签页显示方式：base.html 写成 <html data-tags-view>，
        # 前台 CSS / app.js 只读属性，属性是唯一契约。
        "tags_view": tags_view,
        # 正文字体：base.html 写成 <html data-font>，_theme_init.html 会在样式表
        # 之前按 localStorage["fontfamily"] 回写这个属性（首屏不闪字形）。
        "font_family": font_family,
        "featured_mode": featured_mode,
        "user": session_user,
        "csrf": getattr(request.state, "csrf", "") or "",
        "flash": build_flash(
            request.query_params.get("ok"), request.query_params.get("err")
        ),
        "now_year": datetime.now(settings.timezone).year,
        # 后台编辑器「发布时间」的默认值：打开页面那一刻的站点本地时间，
        # 让作者一眼看到「这一篇会被记成什么时候」。
        "now_local_input": datetime.now(settings.timezone).strftime("%Y-%m-%dT%H:%M"),
        "site_url": settings.site_url_base,
        # canonical / og:url 用的路径：Starlette 给的 request.url.path 是解码态，
        # 直接拼进 <link rel="canonical"> 会输出 /tag/技术 这样的非 ASCII URL。
        # 这里只编码一次（quote 不会二次编码 %，也不会动已解码的字符），
        # 让 /tag/技术 与 /tag/%E6%8A%80%E6%9C%AF 两个入口得到同一个 canonical。
        "quoted_path": quote(request.url.path, safe="/"),
        # 默认描述：站点描述；各页面通过 render(description=...) 覆盖成有区分度的文案。
        "page_description": meta_description(
            site.get("site_description") or site.get("site_title", "")
        ),
        "asset_version": ASSET_VERSION,
        "site_jsonld": site_jsonld(site),
    }


def render(request: Request, template_name: str, status_code: int = 200, **context) -> HTMLResponse:
    ctx = base_context(request)
    # render(description=...) 是给各页面的「人话入口」：模板里只认 page_description
    # 一份真源（meta / og / twitter 三处同源），避免调用方各写各的字段名。
    description = context.pop("description", None)
    if description:
        ctx["page_description"] = meta_description(description)
    ctx.update(context)
    return templates.TemplateResponse(
        request=request, name=template_name, context=ctx, status_code=status_code
    )


def render_admin(
    request: Request, template_name: str, status_code: int = 200, **context
) -> HTMLResponse:
    ctx = base_context(request)
    ctx["pending_comments"] = repo.count_comments("pending")
    ctx.update(context)
    return templates.TemplateResponse(
        request=request, name=template_name, context=ctx, status_code=status_code
    )
