"""Markdown 渲染：完整语法 + LaTeX 公式。

支持范围（与原版相比新增了脚注、定义列表、缩写、提示块、任务列表、
折叠块、删除线/上下标/高亮，以及数学公式）：

- 内置：tables、sane_lists、nl2br、footnotes、def_list、abbr、attr_list、
  md_in_html、admonition、toc（标题自动 id）
- pymdownx：superfences（围栏代码）、highlight（Pygments 服务端着色）、
  tasklist、details、tilde（~~删除~~ / ~下标~）、caret（^^下划线^^ / ^上标^）、
  mark（==高亮==）、arithmatex（识别数学，交给 markdown_math 转 MathML）

关于 nl2br：单换行即换行，符合中文写作者的习惯；标准 CommonMark 里单换行
只是空格，如果要严格 CommonMark 语义，把 EXTENSIONS 里的 nl2br 去掉即可。

文章内容只来自受信任的管理员（单用户博客），因此允许内嵌 HTML；
如果需要多作者或开放投稿，请在渲染后追加 HTML 白名单清洗。
"""

from __future__ import annotations

import html
import re
import unicodedata

import markdown
from markupsafe import Markup

from .markdown_math import render_math

def _slugify(value, separator: str = "-") -> str:
    """标题锚点 slug：保留中文，其余转成连字符。"""
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    text = re.sub(r"[^\w\u3400-\u4dbf\u4e00-\u9fff]+", separator, text)
    text = re.sub(rf"{re.escape(separator)}{{2,}}", separator, text)
    return text.strip(separator) or "section"


EXTENSIONS = [
    "tables",
    "sane_lists",
    "nl2br",
    "footnotes",
    "def_list",
    "abbr",
    "attr_list",
    "md_in_html",
    "admonition",
    "toc",
    "pymdownx.superfences",
    "pymdownx.highlight",
    "pymdownx.tasklist",
    "pymdownx.details",
    "pymdownx.blocks.admonition",
    "pymdownx.blocks.details",
    "pymdownx.tilde",
    "pymdownx.caret",
    "pymdownx.mark",
    "pymdownx.arithmatex",
]

EXTENSION_CONFIGS = {
    # 数学：识别 $…$ / \(…\) / $$…$$ / \[…\]；smart_dollar 会让
    # 「$5 和 $10」这类金额不被误判成公式。
    "pymdownx.arithmatex": {
        "generic": True,
        "smart_dollar": True,
        "block_syntax": [],
        "inline_syntax": ["dollar", "round"],
        "preview": False,
    },
    # 代码：服务端 Pygments 着色，输出 <div class="language-x highlight">。
    "pymdownx.superfences": {},
    "pymdownx.highlight": {
        "use_pygments": True,
        "css_class": "highlight",
        "guess_lang": False,
        "pygments_lang_class": True,
        "linenums": False,
        "auto_title": False,
    },
    "pymdownx.tasklist": {"custom_checkbox": True, "clickable_checkbox": False},
    "toc": {"permalink": False, "anchorlink": False, "toc_depth": "2-3", "slugify": _slugify},
    "footnotes": {
        "BACKLINK_TEXT": "↩",
        "BACKLINK_TITLE": "回到正文第 %d 条引用",
        "SUPERSCRIPT_TEXT": "{}",
    },
}

# 匹配 <img ...>（属性值里允许出现 ">"，避免截断标签；不跨越到下一个标签）。
_IMG_TAG_RE = re.compile(r"""<img\b(?:[^<>"']|"[^"]*"|'[^']*')*>""", re.IGNORECASE)
_LOADING_ATTR_RE = re.compile(r"\s+loading\s*=", re.IGNORECASE)
_DECODING_ATTR_RE = re.compile(r"\s+decoding\s*=", re.IGNORECASE)

# arithmatex 的 generic 输出：行内 \( … \)，块级 \[ … \]。
_MATH_INLINE_RE = re.compile(r'<span class="arithmatex">\\\((.+?)\\\)</span>', re.S)
_MATH_BLOCK_RE = re.compile(r'<div class="arithmatex">\\\[(.+?)\\\]</div>', re.S)

# 给 h2/h3 追加可点击的锚点链接（保持标题文本本身不变）。
_HEADING_RE = re.compile(r"<h([23]) id=\"([^\"]+)\">(.+?)</h\1>", re.S)


# 块级公式：$$ … $$ 或 \[ … \]
_DISPLAY_MATH_RE = re.compile(
    r"\$\$(?P<dollar>.+?)\$\$|\\\[(?P<bracket>.+?)\\\]", re.S
)
# 不带 $$ 的独立环境块：\begin{pmatrix} … \end{pmatrix} 独占一段时也当块级公式
_BARE_ENV_RE = re.compile(
    r"^[ \t]*(\\begin\{(?P<env>[a-zA-Z*]+)\}.*?\\end\{(?P=env)\})[ \t]*$",
    re.S | re.M,
)
_FENCE_LINE_RE = re.compile(r"^[ \t]{0,3}(?P<fence>`{3,}|~{3,})")
_MATH_TOKEN_RE = re.compile(r"<p>\s*@@MATHBLOCK(\d+)@@\s*</p>|@@MATHBLOCK(\d+)@@")


def _fence_spans(text: str) -> list[tuple[int, int]]:
    """返回围栏代码块在原文中的字符区间，用于跳过其中的 $ 符号。"""
    spans: list[tuple[int, int]] = []
    offset = 0
    fence: str | None = None
    start = 0
    for line in text.splitlines(keepends=True):
        match = _FENCE_LINE_RE.match(line)
        if match:
            marker = match.group("fence")[0]
            if fence is None:
                fence = marker
                start = offset
            elif marker == fence:
                spans.append((start, offset + len(line)))
                fence = None
        offset += len(line)
    if fence is not None:
        spans.append((start, len(text)))
    return spans


_QUOTE_PREFIX_RE = re.compile(r"^[ \t]*(?:>[ \t]?)+")


def _strip_quote_prefix(raw: str) -> str:
    """引用块里的多行公式会把 `>` 一起抽进来，这里按行剥掉引用前缀。

    只在「除首行外每一非空行都以 > 开头」时才剥离，避免误伤 `a > b` 这种正文比较。
    """
    lines = raw.split("\n")
    meaningful = [line for line in lines if line.strip()]
    if len(meaningful) < 2:
        return raw
    if not all(_QUOTE_PREFIX_RE.match(line) for line in meaningful[1:]):
        return raw
    return "\n".join(_QUOTE_PREFIX_RE.sub("", line) for line in lines)


_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)


def _inline_code_spans(text: str, fence_spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """找出围栏之外的 `行内代码` 区间（markdown 的等长反引号配对规则）。"""
    spans: list[tuple[int, int]] = []
    cursor = 0
    for fence_start, fence_end in fence_spans + [(len(text), len(text))]:
        segment = text[cursor:fence_start]
        for match in _INLINE_CODE_RE.finditer(segment):
            spans.append((cursor + match.start(), cursor + match.end()))
        cursor = max(cursor, fence_end)
    return spans


def _mask_code(text: str) -> str:
    """把代码（围栏块与行内代码）里的 $ 与 \\ 换成哨兵字符。

    公式定界符的识别发生在 Markdown 解析之前，如果不先遮蔽代码区域，
    ``` 里的 `$$` 会被当成块级公式的开头，吃掉后面真正的公式与正文。
    只替换不删除，长度不变，匹配位置仍然对应原文。
    """
    fence_spans = _fence_spans(text)
    spans = fence_spans + _inline_code_spans(text, fence_spans)
    if not spans:
        return text
    chars = list(text)
    for start, end in spans:
        for index in range(start, min(end, len(chars))):
            char = chars[index]
            if char == "$":
                chars[index] = "\x00"
            elif char == "\\":
                chars[index] = "\x01"
    masked = "".join(chars)
    # 转义的美元符 \$ 也不能参与定界符匹配（例如 $\$$ 这种写法）
    return masked.replace("\\$", "\x02\x00")


def _unmask_code(text: str) -> str:
    return (
        text.replace("\x02", "\\")
        .replace("\x01", "\\")
        .replace("\x00", "$")
    )


def _extract_display_math(text: str) -> tuple[str, list[str]]:
    """把块级公式抽成占位符，避免 Markdown 把公式里的 _ * \\ & 当成语法。

    占位符是 @@MATHBLOCKn@@，渲染后由 _render_math_blocks 换回 MathML。
    行内出现（前面还有正文）时前后补空行，让它独占一段，避免 <div> 嵌在 <p> 里。
    """
    blocks: list[str] = []
    text = _mask_code(text)
    spans = _fence_spans(text)

    def inside_fence(position: int) -> bool:
        return any(start <= position < end for start, end in spans)

    def repl(match: re.Match) -> str:
        if inside_fence(match.start()):
            return match.group(0)
        groups = match.groupdict()
        raw = groups.get("dollar") or groups.get("bracket")
        if raw is None:  # 裸环境块：整段（含 \begin / \end）才是公式
            raw = match.group(1)
        blocks.append(_strip_quote_prefix(raw).strip())
        token = f"@@MATHBLOCK{len(blocks) - 1}@@"
        line_start = text.rfind("\n", 0, match.start()) + 1
        prefix = text[line_start:match.start()]
        line_end = text.find("\n", match.end())
        suffix = text[match.end(): line_end if line_end != -1 else len(text)]
        # 只有空白 / 引用符号 / 列表缩进时，公式本来就独占一行，直接替换
        if not prefix.strip() or prefix.strip().startswith(">"):
            if not suffix.strip():
                return token
        return f"\n\n{token}\n\n"

    text = _DISPLAY_MATH_RE.sub(repl, text)
    text = _BARE_ENV_RE.sub(repl, text)
    return _unmask_code(text), blocks


def _add_lazy_images(html_text: str) -> str:
    """给渲染后的 <img> 补充 loading="lazy" / decoding="async"。

    已存在的同名属性（大小写不敏感）不会重复添加；`<img>` 与 `<img />` 均可处理。
    """
    if "<img" not in html_text.lower():
        return html_text

    def _repl(match: re.Match) -> str:
        tag = match.group(0)
        additions = []
        if not _LOADING_ATTR_RE.search(tag):
            additions.append('loading="lazy"')
        if not _DECODING_ATTR_RE.search(tag):
            additions.append('decoding="async"')
        if not additions:
            return tag
        if tag.endswith("/>"):
            return f"{tag[:-2].rstrip()} {' '.join(additions)} />"
        return f"{tag[:-1].rstrip()} {' '.join(additions)}>"

    return _IMG_TAG_RE.sub(_repl, html_text)


_TASKLIST_INPUT_RE = re.compile(r'<input type="checkbox"([^>]*)>')


def _fix_tasklist_a11y(html_text: str) -> str:
    """任务列表的复选框补可访问名称：勾选=已完成，未勾选=未完成。

    pymdownx 的输出是 <label><input type="checkbox" disabled checked/><span/></label>，
    label 里没有文字，屏幕阅读器读不出状态。
    """

    def _repl(match: re.Match) -> str:
        attrs = match.group(1)
        if "aria-label" in attrs:
            return match.group(0)
        label = "已完成" if "checked" in attrs else "未完成"
        return f'<input type="checkbox" aria-label="{label}"{attrs}>'

    return _TASKLIST_INPUT_RE.sub(_repl, html_text)


_TABLE_RE = re.compile(r"<table>.*?</table>", re.DOTALL)


def _wrap_tables(html_text: str) -> str:
    """把 <table> 包进可聚焦的横向滚动容器。

    直接给 <table> 设 display:block 也能横向滚动，但那样表格对屏幕阅读器
    就退化成一块纯文本：行、列、表头的对应关系全丢了。改成外层 div 负责滚动，
    表格保持 display:table；容器补 role="region" 与 tabindex="0"，
    键盘用户聚焦后可以用方向键左右滚动。

    每次渲染只调用一次（render_markdown 内部），不做重复包裹判断。
    """
    if "<table" not in html_text:
        return html_text

    def _repl(match: re.Match) -> str:
        return (
            '<div class="table-scroll" role="region" aria-label="表格" tabindex="0">'
            f"{match.group(0)}</div>"
        )

    return _TABLE_RE.sub(_repl, html_text)


def _render_math_blocks(html_text: str, blocks: list[str]) -> str:
    """把块级公式占位符和行内 arithmatex 标记换成真正的 MathML。"""

    def _block_repl(match: re.Match) -> str:
        index = match.group(1) or match.group(2)
        try:
            tex = blocks[int(index)]
        except (IndexError, TypeError, ValueError):
            return match.group(0)
        return render_math(tex, display=True)

    html_text = _MATH_TOKEN_RE.sub(_block_repl, html_text)
    return _MATH_INLINE_RE.sub(
        lambda m: render_math(html.unescape(m.group(1)), display=False), html_text
    )


def _add_heading_anchors(html_text: str) -> str:
    """给 h2/h3 末尾加一个 # 锚点链接，悬停可见，点击复制本节地址。"""

    def _repl(match: re.Match) -> str:
        level, anchor_id, inner = match.groups()
        # 已经有锚点链接（例如作者手写的）就不重复添加。
        if "header-anchor" in inner:
            return match.group(0)
        return (
            f'<h{level} id="{anchor_id}">{inner}'
            f'<a class="header-anchor" href="#{anchor_id}" '
            f'aria-label="复制本节链接" title="复制本节链接">#</a>'
            f"</h{level}>"
        )

    return _HEADING_RE.sub(_repl, html_text)


def render_markdown(text: str) -> Markup:
    if not text:
        return Markup("")
    source, math_blocks = _extract_display_math(text)
    converter = markdown.Markdown(
        extensions=EXTENSIONS,
        extension_configs=EXTENSION_CONFIGS,
        output_format="html5",
    )
    # 文章内容仅来自受信任的管理员（见模块 docstring），此处 Markup 为有意为之。
    rendered = converter.convert(source)
    rendered = _add_lazy_images(rendered)
    rendered = _render_math_blocks(rendered, math_blocks)
    rendered = _add_heading_anchors(rendered)
    rendered = _fix_tasklist_a11y(rendered)
    rendered = _wrap_tables(rendered)
    return Markup(rendered)  # nosec B704
