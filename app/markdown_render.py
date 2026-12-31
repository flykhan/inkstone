"""Markdown 渲染：完整语法 + LaTeX 公式。

支持范围（与原版相比新增了脚注、定义列表、缩写、提示块、任务列表、
折叠块、删除线/上下标/高亮，以及数学公式）：

- 内置：tables、sane_lists、nl2br、footnotes、def_list、abbr、attr_list、
  md_in_html、admonition、toc（标题自动 id）
- pymdownx：superfences（围栏代码 + mermaid 图表）、highlight（Pygments
  服务端着色）、tasklist、details、tilde（~~删除~~ / ~下标~）、caret（^^下划线^^ /
  ^上标^）、mark（==高亮==）、arithmatex（识别数学，交给 markdown_math 转 MathML）

```mermaid 围栏不走代码块，而是输出 <div class="mermaid">源码</div>：
服务端只产出结构与无障碍名称，真正画图在浏览器里由本地打包的 mermaid.js
完成（`app/static/mermaid.js` + `app/static/vendor/mermaid/`，无 CDN）。

关于 nl2br：单换行即换行，符合中文写作者的习惯；标准 CommonMark 里单换行
只是空格，如果要严格 CommonMark 语义，把 EXTENSIONS 里的 nl2br 去掉即可。
mermaid 源码是多行的，但它的换行不会被 nl2br 转成 <br>（见 _mermaid_fence_format
的注释，以及 scripts/check_markdown.py 里的 check_mermaid 断言）。

文章内容只来自受信任的管理员（单用户博客），因此允许内嵌 HTML；
如果需要多作者或开放投稿，请在渲染后追加 HTML 白名单清洗。
"""

from __future__ import annotations

import html
import logging
import os
import re
import struct
import unicodedata
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

import markdown
from markupsafe import Markup

from .markdown_math import render_math

logger = logging.getLogger("inkstone.markdown")

def _slugify(value, separator: str = "-") -> str:
    """标题锚点 slug：保留中文，其余转成连字符。"""
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    text = re.sub(r"[^\w\u3400-\u4dbf\u4e00-\u9fff]+", separator, text)
    text = re.sub(rf"{re.escape(separator)}{{2,}}", separator, text)
    return text.strip(separator) or "section"


# ---------------------------------------------------------------------------
# mermaid 图表
# ---------------------------------------------------------------------------

# 图表容器的类名。JS（app/static/mermaid.js）按这个选择器找图，
# CSS（app/static/style.css 的「mermaid 图表」段）按它排版，三处必须一致。
MERMAID_CLASS = "mermaid"

# 首行图表类型 → 中文通名，用于 aria-label（屏幕阅读器念出来的名字）。
# mermaid 的图表声明都在第一行（flowchart TD / sequenceDiagram / ...），
# 按「-」截断以兼容 flowchart-elk 这类带渲染器后缀的写法。
_MERMAID_DIAGRAM_KINDS = {
    "flowchart": "流程图",
    "graph": "流程图",
    "sequencediagram": "时序图",
    "classdiagram": "类图",
    "statediagram": "状态图",
    "erdiagram": "实体关系图",
    "journey": "用户旅程图",
    "gantt": "甘特图",
    "pie": "饼图",
    "quadrantchart": "象限图",
    "requirementdiagram": "需求图",
    "gitgraph": "Git 分支图",
    "mindmap": "思维导图",
    "timeline": "时间线",
    "sankey": "桑基图",
    "xychart": "XY 图表",
    "block": "区块图",
    "packet": "数据包图",
    "architecture": "架构图",
    "kanban": "看板",
    "c4context": "C4 架构图",
    "c4container": "C4 架构图",
    "c4component": "C4 架构图",
    "c4dynamic": "C4 架构图",
}
_MERMAID_FALLBACK_KIND = "图表"


def _mermaid_kind(source: str) -> str:
    """从源码首行推断图表类型；认不出就退回通名。

    只影响 aria-label 的说法（「Mermaid 流程图」vs「Mermaid 图表」），
    推断失败不会让渲染出错，所以这里允许宽松。
    """
    for line in source.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # 声明后面可能跟方向（flowchart TD）、标题（pie title 销量）或注释（%%）。
        token = stripped.split(maxsplit=1)[0]
        if token.startswith("%%"):  # 首行是注释：继续往下找声明行
            continue
        key = token.lower().split("-", 1)[0]
        return _MERMAID_DIAGRAM_KINDS.get(key, _MERMAID_FALLBACK_KIND)
    return _MERMAID_FALLBACK_KIND


def _mermaid_fence_format(source, language, class_name, options, md, **kwargs) -> str:
    """superfences 的 mermaid 围栏 formatter：源码 → 图表容器。

    输出形如
        <div class="mermaid" role="img" aria-label="Mermaid 流程图">flowchart TD
            A[开始] --&gt; B[结束]</div>

    三点设计说明：

    1. **源码以文本节点留在 div 里**（HTML 转义后）。浏览器端 mermaid 读
       `textContent` 拿到原始源码再画 SVG；JS 没跑起来时读者看到的是源码
       本身而不是空白，属于可接受的降级。
    2. **换行不会被 nl2br 转成 <br>**。nl2br 是行内 pattern（
       `markdown.extensions.nl2br` 注册在 inlinePatterns 的 `nl` 上），
       而围栏内容在进入行内解析之前已被 superfences stash 成占位符，
       换行不会经过 nl2br。用 div 而不是 <pre><code> 也不影响这一点。
       结论由 scripts/check_markdown.py 的 check_mermaid 断言守住。
    3. **不继承 pymdownx 的 fence_div_format**：那个函数不转义双引号，而且
       没法加 role / aria-label。这里自己拼属性，转义交给 html.escape。
    """
    classes = list(kwargs.get("classes") or [])
    if class_name:
        classes.insert(0, class_name)
    class_attr = f' class="{html.escape(" ".join(classes), quote=True)}"' if classes else ""
    raw_id = kwargs.get("id_value") or ""
    id_attr = f' id="{html.escape(str(raw_id), quote=True)}"' if raw_id else ""
    extra_attrs = kwargs.get("attrs") or {}
    extra_attr = "".join(
        f' {key}="{html.escape(str(value), quote=True)}"' for key, value in extra_attrs.items()
    )
    kind = _mermaid_kind(source)
    label = f"Mermaid {kind}" if kind != _MERMAID_FALLBACK_KIND else f"Mermaid {_MERMAID_FALLBACK_KIND}"
    return (
        f"<div{class_attr}{id_attr}{extra_attr} role=\"img\" "
        f'aria-label="{html.escape(label, quote=True)}">'
        f"{html.escape(source, quote=True)}</div>"
    )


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
    # custom_fences：```mermaid 单独走一条路，输出 <div class="mermaid">源码</div>
    # 交给浏览器里的 mermaid.js 画图（见 _mermaid_fence_format）。
    # 注意 format 必须是可调用的 formatter：传 None 会让 _formatter 直接返回
    # None，围栏内容退化成裸文本，不会报错但图是坏的。
    "pymdownx.superfences": {
        "custom_fences": [
            {
                "name": "mermaid",
                "class": MERMAID_CLASS,
                "format": _mermaid_fence_format,
            }
        ]
    },
    "pymdownx.highlight": {
        "use_pygments": True,
        "css_class": "highlight",
        "guess_lang": False,
        "pygments_lang_class": True,
        "linenums": False,
        "auto_title": False,
    },
    "pymdownx.tasklist": {"custom_checkbox": True, "clickable_checkbox": False},
    # toc_depth 到 4：h4 小节也要有 id（目录要列出 h4），更深的层级由
    # _normalize_headings 提前压到 h4，所以这里写 2-4 就够。
    "toc": {"permalink": False, "anchorlink": False, "toc_depth": "2-4", "slugify": _slugify},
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
_SRC_ATTR_RE = re.compile(r"""\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
_WIDTH_ATTR_RE = re.compile(r"\swidth\s*=", re.IGNORECASE)
_HEIGHT_ATTR_RE = re.compile(r"\sheight\s*=", re.IGNORECASE)

# arithmatex 的 generic 输出：行内 \( … \)，块级 \[ … \]。
_MATH_INLINE_RE = re.compile(r'<span class="arithmatex">\\\((.+?)\\\)</span>', re.S)
_MATH_BLOCK_RE = re.compile(r'<div class="arithmatex">\\\[(.+?)\\\]</div>', re.S)

# 给 h2/h3/h4 追加可点击的锚点链接（保持标题文本本身不变）。
# 属性段单独捕获：归一化之后标题可能带 class 之类的额外属性，不能只认 id。
_HEADING_RE = re.compile(r"<h([234])\b([^<>]*)>(.*?)</h\1>", re.S | re.I)

# 正文标题的层级上限。CSS（`app/static/style.css` 的 `.prose h2/h3/h4`）与
# 前端目录（`app/static/app.js` 的 `#article-body h2/h3/h4`）都只做到 h4，
# 更深的层级既没有排版也没有目录条目，所以 h5/h6 一律提到 h4。
MAX_BODY_HEADING = 4
# 模板已经在页面上放了 <h1>（`post.html` 的 `.article__title`），
# 正文标题的最低层级是 h2；正文里的 h1 全部降级。
BODY_TOP_HEADING = 2

# 正文标题归一化：整块匹配 <hN …>…</hN>，属性段不许出现 <>，正文里不会再嵌标题。
_HEADING_BLOCK_RE = re.compile(
    r"<h(?P<level>[1-6])(?P<attrs>(?:\s[^<>]*)?)>(?P<inner>.*?)</h(?P=level)\s*>",
    re.S | re.I,
)
_ID_ATTR_RE = re.compile(r"""\bid\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)

# 这些容器里的内容不是正文排版对象（代码、脚本），标题归一化必须整体跳过，
# 否则作者在 <pre> 里贴的 HTML 片段会被改。
_PROTECTED_BLOCK_RE = re.compile(
    r"<(pre|code|script|style|textarea)\b[^>]*>.*?</\1\s*>", re.S | re.I
)

# 目录里不显示渲染器自己加的 # 锚点，算标题文本时也要先摘掉。
_HEADER_ANCHOR_RE = re.compile(r'<a\b[^>]*class="[^"]*header-anchor[^"]*"[^>]*>.*?</a>', re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")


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


# 只读图片的文件头，不把整张图读进内存；JPEG 的 SOF 偶尔排在大段 EXIF 之后，
# 256 KiB 足够覆盖常见相机导出的文件，超出就当「读不到」处理（不加属性）。
IMAGE_HEADER_BYTES = 256 * 1024

# 站内图片：正文 <img> 有了真实的 width/height，浏览器在图片下载完成前就能
# 按比例占位，图片一多也不会把正文推得跳来跳去（CLS）。
# 这里只认两种站内前缀；外链、data:、协议相对地址都没有本地文件可读，静默跳过。
_SITE_IMAGE_PREFIXES = ("/uploads/", "/static/")


def _uploads_root() -> Path:
    """上传目录：与 app/main.py 的 UPLOADS_DIR、app/routes_admin.py 的 _uploads_dir()
    同一条规则（`<数据库所在目录>/uploads` → `/uploads`）。

    `DATA_DIR` 可以显式覆盖（部署脚本与 check_markdown.py 的临时目录用它）。
    config 延迟导入：只渲染一次 Markdown 的小脚本不该顺手在仓库里建 .secret_key。
    """
    configured = os.environ.get("DATA_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve() / "uploads"
    from .config import settings  # noqa: PLC0415 —— 见 docstring 的延迟导入理由

    return Path(settings.db_path).expanduser().resolve().parent / "uploads"


def _site_image_root(prefix: str) -> Path | None:
    """站内图片前缀 → 本地根目录；不认识的前缀返回 None。"""
    if prefix == "/uploads/":
        return _uploads_root()
    if prefix == "/static/":
        # 与 app/main.py 的 app.mount("/static", directory=str(BASE_DIR / "static")) 一致。
        return Path(__file__).resolve().parent / "static"
    return None


def _png_size(data: bytes) -> tuple[int, int] | None:
    """PNG：8 字节签名 + 第一个块必须是 IHDR，宽高是大端 uint32。"""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return (width, height) if width and height else None


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    """JPEG：从 SOI 开始扫标记段，第一个 SOF（C0–CF，去掉 C4/C8/CC）带真实尺寸。

    SOF 段结构：长度(2) 精度(1) 高(2) 宽(2)；其余段按长度跳过。
    """
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    pos = 2
    total = len(data)
    while pos + 4 <= total:
        if data[pos] != 0xFF:
            return None
        while pos < total and data[pos] == 0xFF:  # 标记前可以有任意个填充 0xFF
            pos += 1
        if pos >= total:
            return None
        marker = data[pos]
        pos += 1
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            continue  # 无长度的独立标记
        if marker in (0xD9, 0xDA) or pos + 2 > total:
            return None  # 到了 EOI / 扫描数据，说明这张图没有 SOF
        length = struct.unpack(">H", data[pos:pos + 2])[0]
        if length < 2:
            return None
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if pos + 7 > total:
                return None
            height = struct.unpack(">H", data[pos + 3:pos + 5])[0]
            width = struct.unpack(">H", data[pos + 5:pos + 7])[0]
            return (width, height) if width and height else None
        pos += length
    return None


def _webp_size(data: bytes) -> tuple[int, int] | None:
    """WebP：RIFF 容器里第一个块是 VP8 / VP8L / VP8X 三种之一。"""
    if len(data) < 20 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    kind = data[12:16]
    if kind == b"VP8 ":
        if len(data) < 30 or data[23:26] != b"\x9d\x01\x2a":  # 关键帧起始码
            return None
        width, height = struct.unpack("<HH", data[26:30])
        width &= 0x3FFF
        height &= 0x3FFF
    elif kind == b"VP8L":
        if len(data) < 25 or data[20] != 0x2F:  # 无损格式签名
            return None
        bits = int.from_bytes(data[21:25], "little")
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
    elif kind == b"VP8X":
        if len(data) < 30:
            return None
        # 扩展格式的宽高是 24 位小端「画布尺寸 - 1」
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
    else:
        return None
    return (width, height) if width and height else None


def _gif_size(data: bytes) -> tuple[int, int] | None:
    """GIF：逻辑屏幕描述符紧跟 6 字节签名，宽高是小端 uint16。"""
    if len(data) < 10 or data[:6] not in (b"GIF87a", b"GIF89a"):
        return None
    width, height = struct.unpack("<HH", data[6:10])
    return (width, height) if width and height else None


# 站内的封面图、图标都是 SVG，浏览器只有拿到宽高（或 viewBox 的比例）才能在
# 加载前占好位置；这里只读根 <svg> 标签，不解析整份 XML（不引 lxml/defusedxml）。
_SVG_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_SVG_ROOT_RE = re.compile(r"<svg\b([^>]*)>", re.IGNORECASE | re.DOTALL)
_SVG_ATTR_RE = re.compile(r"""([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# 只认 px 与无单位的长度；`100%`、`2em` 之类没法换算成像素，交给 viewBox。
_SVG_LENGTH_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:px)?\s*$", re.IGNORECASE)


def _svg_length(value: str) -> int | None:
    match = _SVG_LENGTH_RE.match(value or "")
    if not match:
        return None
    pixels = round(float(match.group(1)))
    return pixels if pixels > 0 else None


def _svg_size(data: bytes) -> tuple[int, int] | None:
    """SVG：优先取根 <svg> 的 width/height 属性，没有就退回 viewBox 的宽高。"""
    head = _SVG_COMMENT_RE.sub("", data[:4096].decode("utf-8", "replace"))
    match = _SVG_ROOT_RE.search(head)
    if not match:
        return None
    attrs = {
        item.group(1).lower(): html.unescape(item.group(2) or item.group(3) or "").strip()
        for item in _SVG_ATTR_RE.finditer(match.group(1))
    }
    width = _svg_length(attrs.get("width", ""))
    height = _svg_length(attrs.get("height", ""))
    if width and height:
        return (width, height)
    view = re.split(r"[,\s]+", attrs.get("viewbox", "").strip())
    if len(view) == 4:
        try:
            view_width, view_height = float(view[2]), float(view[3])
        except ValueError:
            return None
        if view_width > 0 and view_height > 0:
            return (round(view_width), round(view_height))
    return None


def measure_image_size(data: bytes) -> tuple[int, int] | None:
    """按文件头识别常见位图格式的像素尺寸；不认识或数据不完整时返回 None。

    只做字节解析（不引入 Pillow：它在本项目是可选依赖，渲染主路径不能依赖它）。
    """
    for reader in (_png_size, _jpeg_size, _webp_size, _gif_size, _svg_size):
        size = reader(data)
        if size:
            return size
    return None


@lru_cache(maxsize=512)
def _cached_image_size(path_text: str, _mtime_ns: int, _size: int) -> tuple[int, int] | None:
    """按「路径 + 修改时间 + 大小」缓存尺寸，同名替换文件会自动失效。"""
    try:
        with open(path_text, "rb") as handle:
            data = handle.read(IMAGE_HEADER_BYTES)
    except OSError:
        return None
    return measure_image_size(data)


def _site_image_size(src: str) -> tuple[int, int] | None:
    """站内图片 → 像素尺寸；外链/越界/缺失/不支持格式一律 None（缺失类会记 warning）。"""
    source = html.unescape(src or "").strip()
    for prefix in _SITE_IMAGE_PREFIXES:
        if not source.startswith(prefix):
            continue
        # 查询串/锚点不参与文件查找（`/uploads/a.png?raw=1` 仍然指向同一个文件）。
        tail = source.split("?", 1)[0].split("#", 1)[0][len(prefix):]
        if not tail or "\\" in tail or "\x00" in tail:
            logger.warning("站内图片路径不合法，跳过 width/height：%s", src)
            return None
        parts = Path(tail).parts
        # 路径穿越：`..` 会跑出根目录，`~` 可能被别的层展开成用户主目录，
        # 以 / 开头的绝对路径更不该出现在站内相对路径里。
        if Path(tail).is_absolute() or any(
            part in {"..", "."} or part.startswith("~") for part in parts
        ):
            logger.warning("站内图片路径越界，跳过 width/height：%s", src)
            return None
        root = _site_image_root(prefix)
        if root is None:
            return None
        candidate = (root / tail).resolve()
        if not candidate.is_relative_to(root.resolve()):
            logger.warning("站内图片路径越界，跳过 width/height：%s", src)
            return None
        try:
            stat = candidate.stat()
        except OSError:
            logger.warning("站内图片不存在，跳过 width/height：%s", src)
            return None
        if not candidate.is_file():
            logger.warning("站内图片不是普通文件，跳过 width/height：%s", src)
            return None
        size = _cached_image_size(str(candidate), stat.st_mtime_ns, stat.st_size)
        if size is None:
            logger.warning("站内图片格式不受支持或文件头损坏，跳过 width/height：%s", src)
        return size
    return None


def _add_lazy_images(html_text: str) -> str:
    """给渲染后的 <img> 补 loading="lazy" / decoding="async"，站内图再补 width/height。

    已存在的同名属性（大小写不敏感）不会重复添加；`<img>` 与 `<img />` 均可处理。
    站内图（`/uploads/`、`/static/`）读文件头拿真实像素尺寸，把宽高写进标签，
    图片加载前后占位一致，正文不会先塌再弹（CLS）。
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
        found = _SRC_ATTR_RE.search(tag)
        source = ""
        if found:
            source = found.group(1) if found.group(1) is not None else found.group(2)
        size = _site_image_size(source) if source else None
        if size:
            width, height = size
            if not _WIDTH_ATTR_RE.search(tag):
                additions.append(f'width="{width}"')
            if not _HEIGHT_ATTR_RE.search(tag):
                additions.append(f'height="{height}"')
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


_TABLE_RE = re.compile(
    r"<table\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>.*?</table>", re.S | re.I
)
_TBODY_RE = re.compile(r"<tbody\b", re.I)
_TH_TAG_RE = re.compile(r"<th\b((?:[^<>\"']|\"[^\"]*\"|'[^']*')*)>", re.I)
_SCOPE_ATTR_RE = re.compile(r"\bscope\s*=", re.I)
_CELL_START_RE = re.compile(r"<(?:th|td)\b", re.I)
# 上一趟自己写出来的 wrapper 结尾；用它判断表格是否已经包过（幂等）。
_TABLE_WRAPPER_TAIL_RE = re.compile(
    r'<div class="table-scroll" role="region" aria-label="表格 \d+" tabindex="0">$'
)


def _add_table_scopes(table_html: str) -> str:
    """给 <th> 补 scope：屏幕阅读器才知道这个格子是哪一列 / 哪一行的表头。

    判据刻意保持简单（python-markdown 生成的表格里只有 <thead>，行标题只可能
    来自作者手写的 HTML 表格）：

    - `<tbody>` 里某一行最前面的单元格如果是 `<th>`，它是这一行的行标题 → `scope="row"`；
    - 其余 `<th>`（`<thead>` 里的、行中间的）都是列标题 → `scope="col"`。

    已经有 scope 的（作者手写）原样保留，所以对同一段 HTML 再跑一次不会有变化。
    """
    body = _TBODY_RE.search(table_html)
    body_start = body.start() if body else len(table_html)

    def _repl(match: re.Match) -> str:
        attrs = match.group(1) or ""
        if _SCOPE_ATTR_RE.search(attrs):
            return match.group(0)
        row_open = table_html.rfind("<tr", 0, match.start())
        in_body = row_open != -1 and row_open > body_start
        row_open_end = table_html.find(">", row_open) + 1 if row_open != -1 else 0
        first_cell = not _CELL_START_RE.search(table_html[row_open_end:match.start()])
        scope = "row" if (in_body and first_cell) else "col"
        return f'<th scope="{scope}"{attrs}>'

    return _TH_TAG_RE.sub(_repl, table_html)


def _wrap_tables(html_text: str) -> str:
    """把 <table> 包进可聚焦的横向滚动容器，并给表格一个页内唯一的可访问名称。

    直接给 <table> 设 display:block 也能横向滚动，但那样表格对屏幕阅读器
    就退化成一块纯文本：行、列、表头的对应关系全丢了。改成外层 div 负责滚动，
    表格保持 display:table；容器补 role="region" 与 tabindex="0"，
    键盘用户聚焦后可以用方向键左右滚动。

    容器名按页内出现顺序编号（`表格 1`、`表格 2`……）：一页多表时两个 region
    同名，屏幕阅读器的「区域」列表里根本分不清哪个是哪个。

    幂等：已经包过 wrapper 的表格不再叠第二层（判断依据是前文紧邻本次自己
    产出的 wrapper 开头标签）；<th> 的 scope 同样只补一次。
    """
    if "<table" not in html_text.lower():
        return html_text

    counter = 0

    def _repl(match: re.Match) -> str:
        nonlocal counter
        counter += 1
        table_html = _add_table_scopes(match.group(0))
        if _TABLE_WRAPPER_TAIL_RE.search(html_text[: match.start()]):
            return table_html
        return (
            '<div class="table-scroll" role="region" '
            f'aria-label="表格 {counter}" tabindex="0">{table_html}</div>'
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
    """给 h2/h3/h4 末尾加一个 # 锚点链接，悬停可见，点击复制本节地址。

    id 由 `_normalize_headings` 保证存在且唯一，这里只负责追加锚点，
    所以取不到 id 的标题（理论上不会出现）直接跳过，不生成半截 href。
    """

    def _repl(match: re.Match) -> str:
        level, attrs, inner = match.groups()
        found = _ID_ATTR_RE.search(attrs or "")
        anchor_id = (found.group(1) or found.group(2) or "") if found else ""
        # 已经有锚点链接（例如作者手写的）就不重复添加。
        if not anchor_id or "header-anchor" in inner:
            return match.group(0)
        return (
            f"<h{level}{attrs}>{inner}"
            f'<a class="header-anchor" href="#{anchor_id}" '
            f'aria-label="复制本节链接" title="复制本节链接">#</a>'
            f"</h{level}>"
        )

    return _HEADING_RE.sub(_repl, html_text)


def _protected_spans(html_text: str) -> list[tuple[int, int]]:
    """返回代码/脚本容器的字符区间，标题归一化要跳过这些位置。"""
    return [match.span() for match in _PROTECTED_BLOCK_RE.finditer(html_text)]


def _heading_text(fragment: str) -> str:
    """标题 HTML → 纯文本：去掉标签、摘掉渲染器自己加的 # 锚点、还原实体。"""
    fragment = _HEADER_ANCHOR_RE.sub("", fragment)
    return html.unescape(_TAG_RE.sub("", fragment)).strip()


def _unique_id(base: str, used: set[str]) -> str:
    """在 used 里取一个没被占用的 id；占用时依次尝试 base-2、base-3…"""
    stem = base or "section"
    candidate = stem
    index = 2
    while candidate in used:
        candidate = f"{stem}-{index}"
        index += 1
    used.add(candidate)
    return candidate


def _normalize_headings(html_text: str) -> str:
    """正文标题层级归一化：只允许 h2–h4，且不许跳级。

    为什么要做：作者习惯在 Markdown 里用 `#` 写小节，于是正文冒出好几个
    `<h1>`（模板已经给了一个文章标题的 h1，目录选择器又只认 h2/h3），
    结果整页 5 个 h1、目录直接为空。渲染层统一收口比让作者逐篇改可靠。

    规则（按文档顺序一趟扫完，逐条都有断言在 `scripts/check_markdown.py`）：

    1. 正文里没有 h1：模板的 `.article__title` 是页面上唯一的 h1，正文 h1 降为 h2；
    2. 不跳级：某标题的层级最多比前一个标题深一层（前一个按「模板 h1」起算），
       所以 h2 后面直接写 h4 会收敛成 h3；
    3. 层级夹在 [2, 4]：h5/h6 提到 h4（CSS 与目录都只到 h4）。

    每个 h2–h4 都保证有唯一 id：本来有 id 的原样保留（同一 id 只留第一个，
    后面的改名为 `id-2`），没有 id 的按标题文本 `_slugify` 生成。
    归一化幂等——对已归一化的输出再跑一遍不会有任何改动。
    """
    if not re.search(r"<h[1-6]\b", html_text, re.I):
        return html_text

    protected = _protected_spans(html_text)
    # 文档里所有已占用的 id：手写锚点、脚注、代码块外层容器等都算。
    used_ids = {
        match.group(1) or match.group(2) or ""
        for match in _ID_ATTR_RE.finditer(html_text)
    }
    kept_ids: set[str] = set()
    # 起点是 1：模板的 <h1> 已经在文档里，正文标题不能比它深超过一层。
    previous_level = 1

    def _repl(match: re.Match) -> str:
        nonlocal previous_level
        if any(start <= match.start() < end for start, end in protected):
            return match.group(0)

        level = int(match.group("level"))
        # 先按「不跳级」压平，再夹到 [2, 4]，顺序不能反：
        # 反过来的话 h6 → 4 会被判成「从 1 跳到 4」，再压一次才落到 2，
        # 语义就变成「深标题反而变浅」，读者看层级关系会断。
        level = min(level, previous_level + 1)
        level = min(max(level, BODY_TOP_HEADING), MAX_BODY_HEADING)
        previous_level = level

        attrs = match.group("attrs") or ""
        inner = match.group("inner")
        found = _ID_ATTR_RE.search(attrs)
        if found:
            current = found.group(1) or found.group(2) or ""
            if current in kept_ids:
                # 同一 id 出现两次（作者用 attr_list 手写、或 h1 降级后撞车）：
                # 后面那个改名，前面的保持不动——已有锚点链接仍然可用。
                new_id = _unique_id(current, used_ids)
                quote = '"' if found.group(1) is not None else "'"
                attrs = (
                    attrs[: found.start()]
                    + f"id={quote}{new_id}{quote}"
                    + attrs[found.end():]
                )
            else:
                new_id = current
        else:
            # 降级/提升过的标题可能没有 id（toc 扩展只给 toc_depth 内的标题发 id），
            # 这里按正文文本补一个，规则与 toc 的 slugify 完全一致。
            new_id = _unique_id(_slugify(_heading_text(inner)), used_ids)
            attrs = f'{attrs.rstrip()} id="{new_id}"'
        kept_ids.add(new_id)
        return f"<h{level}{attrs}>{inner}</h{level}>"

    return _HEADING_BLOCK_RE.sub(_repl, html_text)


class _AnchorNestingParser(HTMLParser):
    """找出嵌套的 <a>，记录要删掉的标签位置。

    用 HTMLParser 而不是正则：标签属性里允许出现 `>`（`<a title="a>b">`），
    正则切标签会在这里切错，把属性值当成标签边界。
    """

    def __init__(self, source: str) -> None:
        # convert_charrefs=False：只做结构分析，不碰文本，实体保持原样。
        super().__init__(convert_charrefs=False)
        self._source = source
        # getpos() 给的是 (行号, 列)，换算成绝对偏移才能回原文切片。
        self._line_starts = [0]
        for line in source.splitlines(keepends=True):
            self._line_starts.append(self._line_starts[-1] + len(line))
        self._stack: list[dict] = []
        self.nodes: list[dict] = []
        self.stray_ends: list[tuple[int, int]] = []
        self.max_depth = 0

    def _offset(self) -> int:
        line, column = self.getpos()
        index = line - 1
        if 0 <= index < len(self._line_starts):
            return self._line_starts[index] + column
        return len(self._source)

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag != "a":
            return
        raw = self.get_starttag_text() or "<a>"
        start = self._offset()
        node = {"start": start, "start_end": start + len(raw), "end": None, "drop": False}
        if self._stack:
            # 已经有一层未闭合的 <a>：它以及更外层的祖先都得摘掉标签，
            # 只留最内层（否则三层嵌套摘掉最外层还剩两层）。
            for ancestor in self._stack:
                ancestor["drop"] = True
        self._stack.append(node)
        self.nodes.append(node)
        self.max_depth = max(self.max_depth, len(self._stack))

    def handle_endtag(self, tag: str) -> None:
        if tag != "a":
            return
        start = self._offset()
        end = self._source.find(">", start)
        end_end = (end + 1) if end != -1 else len(self._source)
        if self._stack:
            node = self._stack.pop()
            node["end"] = start
            node["end_end"] = end_end
        else:
            # 多出来的 </a>：浏览器直接忽略，留着也没意义，一并清掉。
            self.stray_ends.append((start, end_end))

    def removal_spans(self) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = list(self.stray_ends)
        for node in self.nodes:
            if not node["drop"]:
                continue
            spans.append((node["start"], node["start_end"]))
            if node["end"] is not None:
                spans.append((node["end"], node["end_end"]))
        return spans


def _flatten_nested_anchors(html_text: str) -> str:
    """嵌套 <a> 扁平化：外层锚点只丢标签、保留里面的文字与内层链接。

    为什么必须做：`md_in_html` 让作者写的内联 HTML 原样通过，正文里
    `<a href=…><a href=…>X</a></a>` 这种写法浏览器会把标签拆开，
    产生两个 0 宽的空链接（可 Tab 聚焦、可访问名为空），h4 的可访问名
    还会把内层文字念两遍。渲染层统一收口，作者不用记这条禁忌。

    只处理 <a> 的嵌套关系：单个 <a>、<a> 里嵌 <img>/<code>/<span> 一律不动；
    `<a/>` 这种自闭合写法由 HTMLParser 走 start+end 两个回调，天然不算嵌套。
    """
    if "<a" not in html_text.lower():
        return html_text
    parser = _AnchorNestingParser(html_text)
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:  # noqa: BLE001 —— 解析异常时宁可原样输出，也不能让文章打不开
        return html_text
    spans = parser.removal_spans()
    if not spans:
        return html_text
    # 从后往前删：这样前面的偏移量始终有效，不用重新计算。
    for start, end in sorted(spans, reverse=True):
        html_text = html_text[:start] + html_text[end:]
    return html_text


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
    # 顺序固定成「先拆嵌套锚点、再归一化标题」：两步都不改可见文字，但先拆掉
    # 外层 <a> 标签，后面按标题文本生成 id 时输入结构是确定的，重复渲染可复现。
    rendered = _flatten_nested_anchors(rendered)
    rendered = _normalize_headings(rendered)
    rendered = _add_heading_anchors(rendered)
    rendered = _fix_tasklist_a11y(rendered)
    rendered = _wrap_tables(rendered)
    return Markup(rendered)  # nosec B704
