#!/usr/bin/env python3
"""Markdown / LaTeX 数学渲染断言（仅用标准库，直接调用应用内渲染器）。

用一份内置 fixture 覆盖「完整 Markdown + 数学」的全部语法，渲染后对 HTML 做
结构断言；另外检查代码块隔离、mermaid 图表容器、坏公式降级与输出幂等。

用法：
    .venv/bin/python scripts/check_markdown.py
    .venv/bin/python scripts/check_markdown.py --verbose
    .venv/bin/python scripts/check_markdown.py --dump-html /tmp/md-render.html

退出码：
    0  全部断言通过
    1  有断言失败（会打印期望/实际片段）
    2  渲染器无法导入（依赖或 import 路径问题）
"""

from __future__ import annotations

import argparse
import os
import re
import struct
import sys
import tempfile
import traceback
import zlib
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

# 允许从仓库根目录之外调用：把仓库根塞进 sys.path 后再导入应用模块。
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# 数学公式的 HTML 契约（与 app/markdown_render.py + app/markdown_math.py 对齐）
BLOCK_MATH_MARKER = "math math--block"
INLINE_MATH_MARKER = "math math--inline"
MIN_BLOCK_MATH = 2
# fixture 里真正的块级公式：引用里 1 个 + 独立 3 个 + 裸环境 1 个。
EXPECTED_BLOCK_MATH = 5
MIN_INLINE_MATH = 3
ERROR_CLASS_MARKER = "math-error"

# 代码块隔离探针：这段围栏代码里的 $x$ / **加粗** 必须原样保留。
CODE_PROBE = "CODE_PROBE"

# ---------------------------------------------------------------------------
# 渲染夹具：一份覆盖全部语法的 Markdown 文档
# ---------------------------------------------------------------------------

FIXTURE = r"""## 渲染夹具：标题与强调

这是**加粗**、*斜体*、***加粗斜体***与~~删除线~~，还有==高亮==、H~2~O、x^2^、
行内代码 `print("hi")`、行内公式 $a^2 + b^2 = c^2$。

### 三级标题

> 引用里也有行内公式 $E = mc^2$，以及 [站外链接](https://example.com/path?a=1)。

- 无序项一
- 无序项二
    - 嵌套项
- 无序项三

1. 有序项一
2. 有序项二

- [ ] 未完成任务
- [x] 已完成任务

| 语法 | 说明 | 对齐 |
|:-----|:----:|-----:|
| 左对齐 | 居中 | 右对齐 |
| `a` | **b** | $c$ |

```python
# CODE_PROBE 这里的 $x$ 与 **加粗** 必须原样保留
# 围栏里的 $$ 与 \[y\] 也不应触发块级公式
# 围栏里的裸环境块 \begin{pmatrix} 1 & 2 \end{pmatrix} 同样不该变公式
def probe(value):
    return f"$value={value}$"  # **不是强调**
```

*[HTML]: HyperText Markup Language

行内 HTML 片段：<kbd>Ctrl</kbd> + <kbd>S</kbd>，原生 <mark>荧光笔</mark>。

HTML 是缩写写法的试验对象。

术语
: 定义列表的第一条解释

术语二
: 定义列表的第二条解释

!!! note "提示块标题"
    admonition 正文，含行内公式 $n! = \prod_{k=1}^{n} k$。

/// note | 第二种提示块
用 blocks 写法写的提示块，公式 $p = 0.5$。
///

??? warning "折叠块标题"
    details 里的内容，公式 $\sqrt{2} \approx 1.414$。

/// details | 第二种折叠块
再一个折叠块，验证 blocks.details 写法。
///

---

![示意图](/static/favicon.svg "图注")

> 引用里的块级公式：
>
> $$\int_{0}^{1} t\,\mathrm{d}t = \frac{1}{2}$$

转义演示：\*这不是斜体\*，\$这不是公式\$。

脚注引用[^note]，正文继续。

[^note]: 这是脚注正文，含行内公式 $\frac{a}{b}$。

$$
\int_{0}^{1} x^{2}\,\mathrm{d}x = \frac{1}{3}
$$

$$
\begin{aligned}
a + b &= c \\
d &= e + f
\end{aligned}
$$

$$
\begin{pmatrix}
1 & 2 \\
3 & 4
\end{pmatrix}
$$

\begin{pmatrix}
a & b \\
c & d
\end{pmatrix}
"""

# 坏公式：不要求渲染成功，但绝不能抛异常，且要降级成 .math-error。
BAD_FORMULA = (
    "坏公式一：$\\frac{1}{$ 后面还有文字。\n\n"
    "$$\n\\frac{1}{\n$$\n\n"
    "尾行：末尾文字仍在。\n"
)

# 引用里的多行块公式：`>` 引用标记不能被抽进 TeX（会渲染成字面「>」）。
QUOTED_BLOCK_MATH = (
    "> 看这个：\n"
    ">\n"
    "> $$\n"
    "> \\int_0^1 x\\,dx = \\frac{1}{2}\n"
    "> $$\n"
)

# 替换定界符变体：\(...\) 与 \[...\]
ALT_DELIMITERS = (
    "行内 $\\alpha$ 与 \\(\\beta\\) 并存。\n\n"
    "\\[\n\\gamma = \\delta + 1\n\\]\n"
)


# ---------------------------------------------------------------------------
# 标题层级 / 嵌套锚点夹具（对应线上那几篇踩过的写法）
# ---------------------------------------------------------------------------

# 「用 # 写小节」：作者拿 h1 当小节标题，线上这篇因此有 5 个 <h1>、目录为空。
# 期望：全部降级，正文最浅 h2、较深的各自收敛，标题序列 2,2,3,3,4,4,2。
MULTI_H1_DOC = (
    "# 云flare 域名解析\n"
    "\n"
    "正文一。\n"
    "\n"
    "## nginx 安装\n"
    "\n"
    "#### 下载 ArchLinux\n"
    "\n"
    "##### 压到第四级\n"
    "\n"
    "###### 第六级也压到第四级\n"
    "\n"
    "# 参考文献\n"
)

# 跳级：h2 之后直接 h4、再直接 h6。期望收敛成 2,3,4（逐级只差一层）。
SKIP_LEVEL_DOC = (
    "## 一级小节\n"
    "\n"
    "#### 作者直接跳到四级\n"
    "\n"
    "###### 又直接跳到六级\n"
)

# 只写一段 h4 开头的文档：正文第一个标题必须是 h2，不能从 h4 起步。
ONLY_DEEP_DOC = "#### 起步就是四级\n\n正文。\n"

# 嵌套锚点：作者写 [<a>X</a>](同一URL)，md_in_html 原样放行，线上因此出现 0 宽空链接。
NESTED_ANCHOR_DOC = (
    '## 下载 <a href="https://archlinux.org/download/">'
    '<a href="https://archlinux.org/download/">ArchLinux</a></a> 镜像\n'
    "\n"
    '<a href="https://example.com/a"><a href="https://example.com/a">外层文字</a></a>'
    " 普通段落。\n"
    "\n"
    '<a href="https://example.com/b">普通单层链接</a>\n'
    "\n"
    '<a href="https://example.com/c"><img src="/static/favicon.svg" alt="图示"></a>\n'
    "\n"
    '<a href="https://example.com/d"><code>ls -l</code></a>\n'
)

# 一页多表：每个 .table-scroll 容器都要有页内唯一的可访问名称，
# 否则屏幕阅读器的「区域」列表里两个「表格」根本分不清。
MULTI_TABLE_DOC = (
    "| 名称 | 数量 |\n"
    "| :--- | ---: |\n"
    "| 甲 | 1 |\n"
    "\n"
    "两表之间的段落。\n"
    "\n"
    "| 名称 | 数量 |\n"
    "| --- | --- |\n"
    "| 乙 | 2 |\n"
)

# 手写 HTML 表格：<tbody> 行首的 <th> 是行标题（scope="row"），
# <thead> 里的才是列标题（scope="col"）。
ROW_HEADER_TABLE_DOC = (
    "<table>\n"
    "<thead><tr><th>项目</th><th>数值</th></tr></thead>\n"
    "<tbody><tr><th>厚度</th><td>12 mm</td></tr></tbody>\n"
    "</table>\n"
)

# ---------------------------------------------------------------------------
# mermaid 图表夹具（对应 app/markdown_render.py 的 _mermaid_fence_format）
# ---------------------------------------------------------------------------

# 流程图：aria-label 应推断成「流程图」；源码里的 --> 必须转义成 --&gt;
MERMAID_FLOWCHART_DOC = (
    "```mermaid\n"
    "flowchart TD\n"
    "    A[开始] --> B{判断}\n"
    "    B -->|是| C[结束]\n"
    "```\n"
)

# 时序图：类型推断不能只会认 flowchart
MERMAID_SEQUENCE_DOC = (
    "```mermaid\n"
    "sequenceDiagram\n"
    "    Alice->>Bob: 你好\n"
    "```\n"
)

# 认不出的声明行：退化成通名「图表」，不能抛异常
MERMAID_UNKNOWN_DOC = (
    "```mermaid\n"
    "mysterydiagram TD\n"
    "    X --> Y\n"
    "```\n"
)

# 注释打头：声明行在后面，类型推断要跳过 %% 继续往下找
MERMAID_COMMENT_FIRST_DOC = (
    "```mermaid\n"
    "%% 先写一行注释\n"
    "gantt\n"
    "    title 排期\n"
    "```\n"
)

# 注入探针：源码里的标签、引号、箭头都必须被 HTML 转义
MERMAID_ESCAPE_DOC = (
    "```mermaid\n"
    'flowchart LR\n    A["<script>alert(1)</script>"] --> B\n'
    "```\n"
)

# 普通围栏回归探针：非 mermaid 的代码块行为必须一点没变
MERMAID_NEIGHBOUR_DOC = (
    "```python\n"
    "print('不是图表')\n"
    "```\n"
)


def make_test_png(width: int, height: int) -> bytes:
    """构造一张真实可解析的 PNG（IHDR + IDAT + IEND），尺寸就是入参。"""

    def _chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    scanlines = b"".join(b"\x00" + b"\x11\x22\x33" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(scanlines))
        + _chunk(b"IEND", b"")
    )

# ---------------------------------------------------------------------------
# 断言收集与输出
# ---------------------------------------------------------------------------


@dataclass
class Outcome:
    section: str
    name: str
    ok: bool
    expected: str = ""
    actual: str = ""


class Checks:
    """收集断言结果，负责 ✓/✗ 输出与退出码。"""

    def __init__(self, verbose: bool = False) -> None:
        self.verbose = verbose
        self.results: list[Outcome] = []

    def check(self, section: str, name: str, ok: bool, expected: str = "",
              actual: str = "") -> bool:
        self.results.append(Outcome(section, name, ok, expected, actual))
        return ok

    def expect(self, section: str, name: str, ok: bool, expected: str,
               actual: str) -> bool:
        """结构化断言：失败时 expected/actual 会原样打印，方便定位。"""
        return self.check(section, name, ok, expected, actual)

    @property
    def failed(self) -> list[Outcome]:
        return [item for item in self.results if not item.ok]

    def render(self, stream=None) -> None:
        out = stream or sys.stdout
        current = ""
        for item in self.results:
            if item.section != current:
                current = item.section
                print(f"\n■ {current}", file=out)
            if item.ok:
                detail = f"  {item.actual}" if (self.verbose and item.actual) else ""
                print(f"  ✓ {item.name}{detail}", file=out)
            else:
                print(f"  ✗ {item.name}", file=out)
                if item.expected:
                    print(f"      期望：{item.expected}", file=out)
                if item.actual:
                    print(f"      实际：{item.actual}", file=out)

        passed = len(self.results) - len(self.failed)
        print("\n" + "─" * 56, file=out)
        print(f"汇总：断言 {len(self.results)} 项 · 通过 {passed} · 失败 {len(self.failed)}", file=out)
        if self.failed:
            print("失败清单：", file=out)
            for item in self.failed:
                print(f"  ✗ [{item.section}] {item.name}", file=out)
                if item.expected:
                    print(f"      期望：{item.expected}", file=out)
                if item.actual:
                    print(f"      实际：{item.actual}", file=out)
        else:
            print("全部断言通过。", file=out)


# ---------------------------------------------------------------------------
# HTML 片段工具
# ---------------------------------------------------------------------------


def snippet(text: str, needle: str = "", before: int = 40, after: int = 80) -> str:
    """截取 needle 附近的上下文；找不到时退回开头一小段。"""
    if not needle:
        return _shorten(text, 120)
    pos = text.find(needle)
    if pos < 0:
        return f"（未出现 {needle!r}）；输出开头：{_shorten(text, 120)}"
    start = max(0, pos - before)
    end = min(len(text), pos + len(needle) + after)
    return _shorten(text[start:end].replace("\n", "⏎"), 220)


def _shorten(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def find_tag(html: str, pattern: str) -> str | None:
    """返回第一个匹配 pattern 的片段，没有则 None。"""
    match = re.search(pattern, html, flags=re.IGNORECASE | re.DOTALL)
    return match.group(0) if match else None


def math_spans(html: str, marker: str) -> list[str]:
    """按 class 标记切出数学元素片段（从 class 出现处一直到 </math>）。"""
    spans: list[str] = []
    for match in re.finditer(re.escape(marker), html):
        # 从所在标签的 "<" 开始切，否则片段会从属性中间开始，
        # 后面的 strip_inner_tags 就剥不掉 data-tex 这类属性文本。
        start = html.rfind("<", 0, match.start())
        start = 0 if start < 0 else start
        math_start = html.find("<math", start)
        if math_start < 0:
            spans.append(html[start:start + 120])
            continue
        math_end = html.find("</math>", math_start)
        end = math_start + 7 if math_end < 0 else math_end + len("</math>")
        spans.append(html[start:end])
    return spans


def pre_segments(html: str) -> list[str]:
    """切出所有 <pre>…</pre>（含其中的 <code>）。"""
    return re.findall(r"<pre\b.*?</pre>", html, flags=re.IGNORECASE | re.DOTALL)


def strip_inner_tags(fragment: str) -> str:
    """去掉标签只留文本（用于检查 MathML 里是否残留 LaTeX 命令）。"""
    return re.sub(r"<[^>]+>", "", fragment)


def heading_levels(html: str) -> list[int]:
    """按文档顺序取正文标题层级：`<h2 …>` → 2。"""
    return [int(match) for match in re.findall(r"<h([1-6])\b", html, flags=re.IGNORECASE)]


def max_anchor_depth(html: str) -> int:
    """用 HTMLParser 数 <a> 的最大嵌套深度（正则数不了属性里的 > 与配对）。"""

    class _Counter(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=False)
            self.depth = 0
            self.peak = 0

        def handle_starttag(self, tag, attrs) -> None:
            if tag.lower() == "a":
                self.depth += 1
                self.peak = max(self.peak, self.depth)

        def handle_endtag(self, tag) -> None:
            if tag.lower() == "a" and self.depth:
                self.depth -= 1

    counter = _Counter()
    counter.feed(html)
    counter.close()
    return counter.peak


def empty_anchor_spans(html: str) -> list[str]:
    """找出内容为空的 <a>：`<a …></a>`，浏览器里就是 0 宽、可聚焦的空链接。"""
    return re.findall(r"<a\b[^>]*>\s*</a>", html, flags=re.IGNORECASE)


# ---------------------------------------------------------------------------
# 断言主体
# ---------------------------------------------------------------------------


def check_structure(checks: Checks, html: str) -> None:
    """结构断言：Markdown 各语法是否都渲染成了对应标签。"""
    section = "结构"

    node = find_tag(html, r'<h2\b[^>]*\bid="[^"]+"[^>]*>')
    checks.expect(section, "<h2> 带 id 锚点", node is not None,
                  '<h2 id="…">（toc 扩展自动生成）',
                  node or snippet(html, "<h2"))

    # 标题里现在可能带 .header-anchor 链接，只断言文本仍然完整。
    node = find_tag(html, r"<h2\b[^>]*>(?:(?!</h2>).)*渲染夹具(?:(?!</h2>).)*</h2>")
    checks.expect(section, "<h2> 文本内容正确（中文标题未被吞）", node is not None,
                  "含「渲染夹具」的 <h2>", node or snippet(html, "渲染夹具"))

    checks.expect(section, "表格 <table> 存在", "<table" in html.lower(),
                  "包含 <table>", snippet(html, "<table"))

    checks.expect(section, "表头 <th> 存在", "<th" in html.lower(),
                  "包含 <th>", snippet(html, "<th"))

    align = find_tag(html, r'<(?:th|td)\b[^>]*text-align:\s*right[^>]*>')
    checks.expect(section, "表格列对齐生效（右对齐）", align is not None,
                  'style="text-align: right"', align or snippet(html, "<table"))

    # 表格外面套一层可聚焦的滚动容器：<table> 自己保持 display:table，
    # 屏幕阅读器才拿得到行列表头语义；容器 tabindex 让键盘能横向滚动。
    wrapper = find_tag(html, r'<div class="table-scroll"[^>]*>')
    checks.expect(section, "表格被 .table-scroll 容器包裹", wrapper is not None,
                  '<div class="table-scroll" …>', wrapper or snippet(html, "<table"))
    checks.expect(section, "表格滚动容器可聚焦且带可访问名称",
                  bool(wrapper and 'tabindex="0"' in wrapper and 'role="region"' in wrapper
                       and 'aria-label=' in wrapper),
                  'role="region" tabindex="0" aria-label="表格 1"', wrapper or "")

    # 围栏代码：Pygments 会把语言类挂在容器上（<div class="language-python highlight">），
    # 没有 Pygments 时则挂在 <code class="language-python"> 上，两者都算通过。
    has_lang = re.search(r'class="[^"]*\blanguage-python\b', html) is not None
    has_highlight = "highlight" in html
    checks.expect(section, "围栏代码带语言标记（language-python 或 .highlight）",
                  has_lang or has_highlight,
                  'class="language-python"（code 或 .highlight 容器上）',
                  snippet(html, "language-python") if has_lang else snippet(html, "highlight"))

    checks.expect(section, "代码块容器为 <pre>", "<pre" in html.lower(),
                  "包含 <pre>", snippet(html, "<pre"))

    checks.expect(section, "删除线 <del>", "<del" in html.lower(),
                  "包含 <del>", snippet(html, "<del"))

    checks.expect(section, "高亮 <mark>", re.search(r"<mark\b", html, re.I) is not None,
                  "包含 <mark>", snippet(html, "<mark"))

    checks.expect(section, "行内代码 <code>", re.search(r"<p[^>]*>.*?<code>", html, re.S) is not None,
                  "段落内的 <code>", snippet(html, "<code>"))

    # 上下标：排除脚注引用 <sup class="footnote-ref"> 的干扰
    sub = find_tag(html, r'<sub\b(?![^>]*footnote)[^>]*>')
    checks.expect(section, "下标 <sub>（H~2~O）", sub is not None,
                  "<sub>2</sub>", sub or snippet(html, "H~2~O"))
    sup = find_tag(html, r'<sup\b(?![^>]*footnote)[^>]*>')
    checks.expect(section, "上标 <sup>（x^2^）", sup is not None,
                  "<sup>2</sup>", sup or snippet(html, "x^2"))

    checks.expect(section, "引用 <blockquote>", "<blockquote" in html.lower(),
                  "包含 <blockquote>", snippet(html, "<blockquote"))

    checks.expect(section, "有序列表 <ol>", "<ol" in html.lower(),
                  "包含 <ol>", snippet(html, "<ol"))

    nested = find_tag(html, r"<li\b(?:(?!</li>).)*?<(?:ul|ol)\b")
    checks.expect(section, "嵌套列表（<li> 内再套列表）", nested is not None,
                  "<li>…<ul>…</ul></li>", nested or snippet(html, "<li>"))

    checkbox = find_tag(html, r'<input\b[^>]*type="checkbox"[^>]*>')
    checks.expect(section, "任务列表 input[type=checkbox]", checkbox is not None,
                  '<input type="checkbox">', checkbox or snippet(html, "[ ]"))

    task_list = find_tag(html, r'<(?:ul|li)\b[^>]*class="[^"]*task-list')
    checks.expect(section, "任务列表容器（task-list / task-list-item）", task_list is not None,
                  'class="task-list" 或 class="task-list-item"',
                  task_list or snippet(html, "checkbox"))

    # 装饰性复选框必须带可访问名称（disabled 的 checkbox 读屏器也会念）。
    checkboxes = re.findall(r"<input\b[^>]*type=\"checkbox\"[^>]*>", html)
    missing_aria = [tag for tag in checkboxes if "aria-label=" not in tag]
    checks.expect(section, "任务列表复选框有 aria-label", not missing_aria,
                  '<input type="checkbox" aria-label="已完成|未完成" …>',
                  f"{len(missing_aria)}/{len(checkboxes)} 个缺 aria-label：{missing_aria[:2]}")
    labels = set(re.findall(r'aria-label="([^"]*)"', " ".join(checkboxes)))
    checks.expect(section, "任务列表状态文案可读（已完成/未完成）",
                  labels == {"已完成", "未完成"},
                  'aria-label 覆盖「已完成」与「未完成」', f"实际：{sorted(labels)}")

    checks.expect(section, "定义列表 <dl>", "<dl" in html.lower(),
                  "包含 <dl>", snippet(html, "<dl"))
    checks.expect(section, "定义列表 <dt>/<dd>",
                  "<dt" in html.lower() and "<dd" in html.lower(),
                  "同时包含 <dt> 与 <dd>", snippet(html, "<dd"))

    abbr = find_tag(html, r'<abbr\b[^>]*title="[^"]+"[^>]*>')
    checks.expect(section, "缩写 <abbr title=…>", abbr is not None,
                  '<abbr title="HyperText Markup Language">HTML</abbr>',
                  abbr or snippet(html, "HTML 是缩写"))

    admonition = find_tag(html, r'<div\b[^>]*class="admonition\b[^"]*"[^>]*>')
    checks.expect(section, "提示块 admonition 容器", admonition is not None,
                  'class="admonition note|tip|warning|…"', admonition or snippet(html, "提示块标题"))

    # 两种写法都要生效：!!! note "…"（内置 admonition）与 /// note | …（blocks.admonition）。
    admonitions = re.findall(r'<div\b[^>]*class="admonition\b', html)
    checks.expect(section, "两种 admonition 写法都生效（2 个容器）", len(admonitions) == 2,
                  "2 个 <div class=\"admonition …\">",
                  f"{len(admonitions)} 个：" + snippet(html, 'class="admonition'))

    title = find_tag(html, r'<p\b[^>]*class="[^"]*admonition-title[^"]*"[^>]*>')
    checks.expect(section, "提示块标题 admonition-title", title is not None,
                  'class="admonition-title"', title or snippet(html, "提示块标题"))

    details = find_tag(html, r"<details\b[^>]*>")
    checks.expect(section, "折叠块 <details>", details is not None,
                  "<details>…</details>", details or snippet(html, "折叠块标题"))
    checks.expect(section, "折叠块 <summary>", "<summary" in html.lower(),
                  "<summary>", snippet(html, "<summary"))

    details_tags = re.findall(r"<details\b[^>]*>", html)
    checks.expect(section, "两种 details 写法都生效（2 个折叠块）", len(details_tags) == 2,
                  "2 个 <details>（??? 与 ///）", f"{len(details_tags)} 个：{details_tags[:3]}")
    # pymdownx.details 把提示类型写成 class（<details class="warning">），不是 class="details"。
    typed_details = [tag for tag in details_tags if re.search(r'class="[^"]+"', tag)]
    checks.expect(section, "折叠块 class 记录提示类型", bool(typed_details),
                  '<details class="warning">', typed_details[0] if typed_details else str(details_tags[:2]))

    # python-markdown 的 footnotes 把 class 放在 <a> 上：<sup id="fnref:x"><a class="footnote-ref" …>
    footnote_ref = find_tag(html, r'<a\b[^>]*class="[^"]*footnote-ref[^"]*"[^>]*>')
    checks.expect(section, "脚注引用 <a class=footnote-ref>", footnote_ref is not None,
                  '<a class="footnote-ref" href="#fn:…">', footnote_ref or snippet(html, "脚注引用"))

    footnote_block = find_tag(html, r'<div\b[^>]*class="[^"]*footnote[^"]*"[^>]*>')
    checks.expect(section, "脚注区块（class 含 footnote）", footnote_block is not None,
                  '<div class="footnote">', footnote_block or snippet(html, "[^note]"))

    backref = find_tag(html, r'<a\b[^>]*class="[^"]*footnote-backref[^"]*"[^>]*>[^<]*</a>')
    checks.expect(section, "脚注返回链接 .footnote-backref", backref is not None,
                  '<a class="footnote-backref" …>↩</a>', backref or snippet(html, "footnote-backref"))
    checks.expect(section, "脚注返回文案已中文化（↩ + 回到正文第 1 条引用）",
                  bool(backref) and "↩" in backref and "回到正文第 1 条引用" in backref,
                  'title="回到正文第 1 条引用" 且文本为 ↩',
                  backref or snippet(html, "footnote"))

    # 引用里的块级公式：<blockquote> 内部应当有 math--block（不能整段被踢到外面）。
    quote_with_math = find_tag(
        html,
        r'<blockquote\b(?:(?!</blockquote>).)*?class="math math--block"(?:(?!</blockquote>).)*?</blockquote>',
    )
    checks.expect(section, "引用内的块级公式留在 <blockquote> 里", quote_with_math is not None,
                  "<blockquote> 内含 <div class=\"math math--block\">",
                  quote_with_math or snippet(html, "<blockquote"))

    checks.expect(section, "分隔线 <hr>", re.search(r"<hr\b", html, re.I) is not None,
                  "包含 <hr>", snippet(html, "<hr"))

    img = find_tag(html, r'<img\b[^>]*src="/static/favicon\.svg"[^>]*>')
    checks.expect(section, "图片渲染且保留 alt", img is not None and "alt=" in (img or ""),
                  '<img src="/static/favicon.svg" alt="示意图" …>', img or snippet(html, "<img"))

    checks.expect(section, "图片补充 loading=lazy", img is not None and "loading=" in (img or ""),
                  'loading="lazy"', img or snippet(html, "<img"))

    link = find_tag(html, r'<a\b[^>]*href="https://example\.com[^"]*"[^>]*>')
    checks.expect(section, "外链 <a>", link is not None,
                  '<a href="https://example.com/path?a=1">', link or snippet(html, "站外链接"))

    checks.expect(section, "行内 HTML 原样保留（<kbd>）", "<kbd>" in html.lower(),
                  "<kbd>Ctrl</kbd>", snippet(html, "<kbd"))

    checks.expect(section, "转义反斜杠：\\*不是斜体\\* 未被弱化",
                  "这不是斜体" in html and not re.search(r"<em>[^<]*这不是斜体", html),
                  "文本「*这不是斜体*」原样输出且无 <em>",
                  snippet(html, "这不是斜体"))


def check_heading_slugs(checks: Checks, render) -> None:
    """标题锚点：中文 slug 要保留，不被削成空 id 或 section。"""
    section = "标题锚点"

    html = str(render("## 少的原因\n\n正文段落。"))
    heading = find_tag(html, r'<h2\b[^>]*\bid="[^"]+"[^>]*>')
    checks.expect(section, "中文标题保留为锚点（## 少的原因）",
                  'id="少的原因"' in html,
                  '<h2 id="少的原因">',
                  heading or snippet(html, "<h2"))

    anchor = find_tag(html, r'<a\b[^>]*class="header-anchor"[^>]*>')
    checks.expect(section, "header-anchor 指向自身 id",
                  bool(anchor) and 'href="#少的原因"' in anchor,
                  'href="#少的原因"', anchor or snippet(html, "header-anchor"))

    whole = find_tag(html, r"<h2\b[^>]*id=\"少的原因\"[^>]*>.*?</h2>")
    checks.expect(section, "锚点链接不污染标题文本",
                  bool(whole) and strip_inner_tags(whole).startswith("少的原因"),
                  "标题文本仍为「少的原因」（# 只出现在 header-anchor 里）",
                  whole or "（没有 <h2>）")


def check_math(checks: Checks, html: str) -> None:
    """数学断言：MathML 输出、class 契约、数量下限、特例环境。"""
    section = "数学"

    blocks = math_spans(html, BLOCK_MATH_MARKER)
    inlines = math_spans(html, INLINE_MATH_MARKER)

    checks.expect(section, f"块级公式数量 >= {MIN_BLOCK_MATH}", len(blocks) >= MIN_BLOCK_MATH,
                  f">= {MIN_BLOCK_MATH} 个 class=\"{BLOCK_MATH_MARKER}\"",
                  f"{len(blocks)} 个：{[snippet(b, '', 0, 60) for b in blocks[:4]]}")

    checks.expect(section, f"行内公式数量 >= {MIN_INLINE_MATH}", len(inlines) >= MIN_INLINE_MATH,
                  f">= {MIN_INLINE_MATH} 个 class=\"{INLINE_MATH_MARKER}\"",
                  f"{len(inlines)} 个：{[snippet(i, '', 0, 60) for i in inlines[:5]]}")

    bad = [span for span in blocks if "<math" not in span]
    checks.expect(section, "每个块级公式内部含 <math>", not bad,
                  "所有块级公式都含 <math …>",
                  f"{len(bad)} 个不含 <math>：{snippet(bad[0], '', 0, 120) if bad else ''}")

    bad = [span for span in inlines if "<math" not in span]
    checks.expect(section, "每个行内公式内部含 <math>", not bad,
                  "所有行内公式都含 <math …>",
                  f"{len(bad)} 个不含 <math>：{snippet(bad[0], '', 0, 120) if bad else ''}")

    div_blocks = find_tag(html, r'<div\b[^>]*class="math math--block"[^>]*>')
    # 围栏代码里的 $$ 不能被抽成块级公式——多抽一个就会把后面的正文/脚注全吞掉。
    checks.expect(section, f"块级公式数量恰好 {EXPECTED_BLOCK_MATH}（围栏里的 $$ 未误抽）",
                  len(blocks) == EXPECTED_BLOCK_MATH,
                  f"{EXPECTED_BLOCK_MATH} 个 math--block",
                  f"{len(blocks)} 个；各块 data-tex 开头："
                  + str([snippet(span, 'data-tex="', 0, 50)[:38] for span in blocks[:6]]))

    checks.expect(section, "块级公式外层是 <div>", div_blocks is not None,
                  '<div class="math math--block" data-tex="…"><math display="block">',
                  div_blocks or snippet(html, BLOCK_MATH_MARKER))

    span_inline = find_tag(html, r'<span\b[^>]*class="math math--inline"[^>]*>')
    checks.expect(section, "行内公式外层是 <span>", span_inline is not None,
                  '<span class="math math--inline" data-tex="…"><math display="inline">',
                  span_inline or snippet(html, INLINE_MATH_MARKER))

    checks.expect(section, "块级 <math display=\"block\">",
                  re.search(r'<math\b[^>]*display="block"', html) is not None,
                  '<math display="block">', find_tag(html, r'<math\b[^>]*>') or snippet(html, "<math"))

    checks.expect(section, "行内 <math display=\"inline\">",
                  re.search(r'<math\b[^>]*display="inline"', html) is not None,
                  '<math display="inline">', find_tag(html, r'<math\b[^>]*>') or snippet(html, "<math"))

    # 上下标公式应产出 msup（$a^2$ 这类）
    checks.expect(section, "公式上标渲染为 <msup>", "<msup" in html.lower(),
                  "<msup>", snippet(html, "<msup"))

    # 多行对齐公式：渲染器会把 aligned / align / gather 归一成 align*，
    # 所以别再抓环境名，改抓「对齐标记 &」——data-tex 里是 &amp;=
    aligned = [span for span in blocks if "&amp;=" in span]
    aligned_ok = [span for span in aligned if re.search(r"<(?:mtable|mtr)\b", span)]
    checks.expect(section, "aligned 多行公式渲染为 mtable/mtr 结构",
                  bool(aligned) and len(aligned_ok) == len(aligned),
                  "含对齐标记 & 的块级公式内部有 <mtable>/<mtr>",
                  f"对齐块 {len(aligned)} 个，其中含 mtable/mtr {len(aligned_ok)} 个："
                  + (snippet(aligned[0], '', 0, 160) if aligned else "（没有块级公式带对齐标记）"))

    matrix = [span for span in blocks if "pmatrix" in span]
    matrix_ok = [span for span in matrix if re.search(r"<(?:mtable|mtr)\b", span)]
    checks.expect(section, "矩阵 pmatrix 渲染为 mtable/mtr 结构",
                  bool(matrix) and len(matrix_ok) == len(matrix),
                  "含 pmatrix 的块级公式内部有 <mtable>/<mtr>",
                  f"矩阵块 {len(matrix)} 个，其中含 mtable/mtr {len(matrix_ok)} 个："
                  + (snippet(matrix[0], '', 0, 160) if matrix else "（没有任何块级公式带 pmatrix）"))

    # 对齐符被当成文本时的典型症状：<mi>&</mi> 会真的显示出一个「&」。
    literal_amp = re.search(r"<m[ioe]>&</m[ioe]>", html)
    checks.expect(section, "公式里没有字面 & 字符（对齐符已消化）", literal_amp is None,
                  "MathML 里不出现 <mi>&</mi> 这类字面字符",
                  snippet(html, "<mi>&</mi>") if literal_amp else "未出现")

    # 公式里的 LaTeX 命令必须已被渲染掉：可见文本里不应残留反斜杠命令
    leftovers = []
    for span in blocks + inlines:
        text = strip_inner_tags(span)
        if re.search(r"\\[A-Za-z]+|\\[{}]", text):
            leftovers.append(snippet(text, "", 0, 100))
    checks.expect(section, "公式可见文本无残留 LaTeX 命令", not leftovers,
                  "MathML 文本里没有 \\frac / \\begin 之类的原文",
                  f"{len(leftovers)} 处：{leftovers[:3]}")

    checks.expect(section, "公式未把 $ 定界符带进输出",
                  not any(re.search(r"\$\$?", strip_inner_tags(span)) for span in blocks + inlines),
                  "公式元素内不出现 $",
                  f"示例：{snippet(blocks[0], '', 0, 140) if blocks else '（无块级公式）'}")

    # data-tex 只应被转义一次：出现 amp;amp; 说明 LaTeX 源码在进 latex2mathml
    # 之前没有 unescape，`&` 会被当成文本渲染（aligned / pmatrix 直接错）。
    checks.expect(section, "data-tex 未被二次转义（&amp;amp; 不出现）",
                  "amp;amp;" not in html,
                  "data-tex 里最多一次转义：&amp;",
                  snippet(html, "amp;amp;") if "amp;amp;" in html else "未出现")


def check_bad_formula(checks: Checks, render) -> None:
    """坏公式：不抛异常、降级为 .math-error、且不吞掉后续正文。"""
    section = "坏公式降级"

    try:
        html = str(render(BAD_FORMULA))
    except Exception as exc:  # noqa: BLE001 —— 这里就是要断言「不抛异常」
        checks.expect(section, "坏公式不抛异常", False,
                      "render_markdown 正常返回",
                      f"{type(exc).__name__}: {exc}；{traceback.format_exc(limit=2)}")
        return

    checks.expect(section, "坏公式不抛异常", True, "render_markdown 正常返回", "已正常返回")

    error_tag = find_tag(html, r'<code\b[^>]*class="[^"]*math-error[^"]*"[^>]*>')
    checks.expect(section, "坏公式降级为 .math-error", error_tag is not None,
                  'class="math-error"', error_tag or snippet(html, "坏公式一"))

    checks.expect(section, "坏公式后面还有文字（未被吞）", "后面还有文字" in html,
                  "文本「后面还有文字」仍在输出中", snippet(html, "后面还有文字"))

    checks.expect(section, "坏公式不产生半截 <math>",
                  html.count("<math") == html.count("</math>"),
                  "<math> 与 </math> 数量一致",
                  f"{html.count('<math')} 个 <math> / {html.count('</math>')} 个 </math>")


def check_alt_delimiters(checks: Checks, render) -> None:
    """替代定界符 \\(…\\) 与 \\[…\\] 必须和 $…$ 等价。"""
    section = "替代定界符"

    try:
        html = str(render(ALT_DELIMITERS))
    except Exception as exc:  # noqa: BLE001
        checks.expect(section, "替代定界符渲染不抛异常", False,
                      "render_markdown 正常返回", f"{type(exc).__name__}: {exc}")
        return

    inline = math_spans(html, INLINE_MATH_MARKER)
    checks.expect(section, "\\(…\\) 识别为行内公式", len(inline) >= 2,
                  "2 个行内公式（$\\alpha$ 与 \\(\\beta\\)）",
                  f"{len(inline)} 个：{snippet(html, 'beta')}")

    blocks = math_spans(html, BLOCK_MATH_MARKER)
    checks.expect(section, "\\[…\\] 识别为块级公式", len(blocks) >= 1,
                  f">= 1 个 class=\"{BLOCK_MATH_MARKER}\"",
                  f"{len(blocks)} 个；原样残留检查：{snippet(html, 'gamma')}")

    checks.expect(section, "替代定界符未原样泄漏", "\\[" not in html and "\\(" not in html,
                  "输出中不再出现 \\[ 或 \\(", snippet(html, "gamma"))


def check_quoted_math(checks: Checks, render) -> None:
    """引用里的多行块公式：留在 blockquote 内，且 `>` 引用标记不进公式。"""
    section = "引用里的公式"

    try:
        html = str(render(QUOTED_BLOCK_MATH))
    except Exception as exc:  # noqa: BLE001
        checks.expect(section, "引用内多行块公式不抛异常", False,
                      "render_markdown 正常返回", f"{type(exc).__name__}: {exc}")
        return

    in_quote = find_tag(
        html,
        r'<blockquote\b(?:(?!</blockquote>).)*?class="math math--block"(?:(?!</blockquote>).)*?</blockquote>',
    )
    checks.expect(section, "块级公式留在 <blockquote> 里", in_quote is not None,
                  "<blockquote> 内含 <div class=\"math math--block\">",
                  in_quote or snippet(html, "<blockquote"))

    data_tex = find_tag(html, r'data-tex="[^"]*"')
    checks.expect(section, "data-tex 里没有引用标记 >",
                  bool(data_tex) and "&gt;" not in data_tex and ">" not in (data_tex or ""),
                  'data-tex="\\int_0^1 x\\,dx = \\frac{1}{2}"',
                  data_tex or snippet(html, "data-tex"))

    checks.expect(section, "公式里没有字面 > 字符",
                  re.search(r"<mo>&gt;</mo>|<mi>&gt;</mi>|&#x0003E;", html) is None,
                  "MathML 里不出现 > 的字面量",
                  snippet(html, "&#x0003E;") if "&#x0003E;" in html else "未出现")

    checks.expect(section, "引用里的比较运算不被误伤（a > b）",
                  "a &gt; b" in str(render("比较 a > b 与 $x$。")),
                  "正文 a &gt; b 原样保留",
                  snippet(str(render("比较 a > b 与 $x$。")), "a &gt; b"))


def check_heading_normalization(checks: Checks, render) -> None:
    """标题层级归一化：正文只留 h2–h4、不跳级、id 唯一且幂等。"""
    section = "标题层级归一化"

    try:
        html = str(render(MULTI_H1_DOC))
    except Exception as exc:  # noqa: BLE001
        checks.expect(section, "多 h1 文档渲染不抛异常", False,
                      "render_markdown 正常返回", f"{type(exc).__name__}: {exc}")
        return
    checks.expect(section, "多 h1 文档渲染不抛异常", True, "render_markdown 正常返回", "已正常返回")

    node = find_tag(html, r"<h1\b[^>]*>")
    checks.expect(section, "正文里不出现 <h1>（页面上只有模板那一个）", node is None,
                  "没有任何 <h1>", node or "未出现")

    levels = heading_levels(html)
    # 期望：h1→h2、h2 保持、h4 提到 h3、h5 提到 h4、h6 压到 h4、末尾 h1→h2
    checks.expect(section, "多 h1 文档的标题序列为 2,2,3,4,4,2", levels == [2, 2, 3, 4, 4, 2],
                  "[2, 2, 3, 4, 4, 2]", f"实际：{levels}")

    jumps = [(before, after) for before, after in zip(levels, levels[1:]) if after - before > 1]
    checks.expect(section, "标题不跳级（相邻层级差 ≤ 1）", not jumps,
                  "没有「深了不止一层」的相邻标题", f"跳级处：{jumps}")

    too_deep = [level for level in levels if level > 4]
    checks.expect(section, "正文最深不超过 h4（CSS 与目录都只到 h4）", not too_deep,
                  "所有标题层级 ≤ 4", f"过深：{too_deep}")

    first = levels[:1]
    checks.expect(section, "正文第一个标题是 h2", first == [2], "[2]", f"{first}")

    skip_html = str(render(SKIP_LEVEL_DOC))
    skip_levels = heading_levels(skip_html)
    checks.expect(section, "h2→h4→h6 收敛为 2,3,4", skip_levels == [2, 3, 4],
                  "[2, 3, 4]", f"{skip_levels}")

    deep_html = str(render(ONLY_DEEP_DOC))
    deep_levels = heading_levels(deep_html)
    checks.expect(section, "首个标题就写 h4 的文档被提到 h2", deep_levels[:1] == [2],
                  "[2]", f"{deep_levels}")

    heading_tags = re.findall(r"<h[2-4]\b[^<>]*>", html, flags=re.IGNORECASE)
    missing = [tag for tag in heading_tags if not re.search(r"\bid\s*=", tag, re.IGNORECASE)]
    checks.expect(section, "每个 h2/h3/h4 都有 id（目录与锚点都靠它）", not missing,
                  '每个标题带 id="…"',
                  f"{len(missing)}/{len(heading_tags)} 个没有 id：{missing[:2]}")

    ids = re.findall(r'\bid\s*=\s*"([^"]*)"', html)
    duplicated = sorted({value for value in ids if ids.count(value) > 1})
    checks.expect(section, "标题 id 全局唯一（不产生重复锚点）", not duplicated,
                  "没有重复 id", f"{duplicated[:5]}")

    keep_html = str(render("## 少的原因\n\n正文。\n\n# 也是小节\n"))
    checks.expect(section, "降级后的标题仍带自己的锚点 id",
                  'id="少的原因"' in keep_html and 'id="也是小节"' in keep_html,
                  'id="少的原因" / id="也是小节"（降级后按文本补 id）',
                  snippet(keep_html, "也是小节", 60, 40))

    from app.markdown_render import _normalize_headings  # 局部导入：直接测归一化本身

    again = _normalize_headings(html)
    checks.expect(section, "归一化幂等（对已归一化输出再跑一遍完全不变）", again == html,
                  "输出与输入逐字节相同",
                  "长度相同但内容不同" if len(again) == len(html) else f"长度 {len(html)} → {len(again)}")

    twice = _normalize_headings(again)
    checks.expect(section, "归一化连跑三次仍稳定", twice == again, "三次结果相同",
                  f"第二次 {len(again)} 字符 / 第三次 {len(twice)} 字符")

    duplicated_html = _normalize_headings('<h2 id="dup">一</h2><h2 id="dup">二</h2>')
    checks.expect(section, "重复 id 自动改名（前者不动、后者加后缀）",
                  'id="dup"' in duplicated_html and 'id="dup-2"' in duplicated_html,
                  '<h2 id="dup">…</h2><h2 id="dup-2">…</h2>', duplicated_html)

    protected_html = _normalize_headings(
        "<pre><code>&lt;h1&gt;样例&lt;/h1&gt;</code></pre><h1>真的</h1>"
    )
    checks.expect(section, "代码块里的标题样例不被改写",
                  "&lt;h1&gt;样例&lt;/h1&gt;" in protected_html
                  and '<h2 id="真的">真的</h2>' in protected_html,
                  "<pre> 内原样 + 正文 h1 → h2", protected_html)


def check_nested_anchors(checks: Checks, render) -> None:
    """嵌套 <a> 扁平化：只留内层标签，外层只丢标签不丢文字。"""
    section = "嵌套锚点"

    try:
        html = str(render(NESTED_ANCHOR_DOC))
    except Exception as exc:  # noqa: BLE001
        checks.expect(section, "嵌套锚点文档渲染不抛异常", False,
                      "render_markdown 正常返回", f"{type(exc).__name__}: {exc}")
        return
    checks.expect(section, "嵌套锚点文档渲染不抛异常", True, "render_markdown 正常返回", "已正常返回")

    depth = max_anchor_depth(html)
    checks.expect(section, "<a> 嵌套深度不超过 1", depth <= 1, "<= 1", f"{depth}")

    empties = empty_anchor_spans(html)
    checks.expect(section, "没有 0 宽空链接（<a …></a>）", not empties,
                  "不出现内容为空的 <a>", f"{len(empties)} 个：{empties[:2]}")

    checks.expect(section, "外层锚点的文字没有丢", "外层文字" in html,
                  "「外层文字」仍在正文里", snippet(html, "外层文字"))

    checks.expect(section, "内层链接被保留",
                  'href="https://archlinux.org/download/"' in html and "ArchLinux" in html,
                  'href="https://archlinux.org/download/" 与文字 ArchLinux',
                  snippet(html, "archlinux.org/download/"))

    heading = find_tag(html, r"<h2\b[^>]*>.*?</h2>")
    heading_text = strip_inner_tags(heading or "")
    checks.expect(section, "标题可访问名不重复（ArchLinux 只出现一次）",
                  heading_text.count("ArchLinux") == 1,
                  "1 次", f"{heading_text.count('ArchLinux')} 次：{_shorten(heading_text, 60)}")

    checks.expect(section, "普通单层 <a> 原样保留",
                  '<a href="https://example.com/b">普通单层链接</a>' in html,
                  "单层链接一个字符没改", snippet(html, "普通单层链接"))

    checks.expect(section, "<a> 里嵌 <img> 不被破坏",
                  re.search(r'<a href="https://example\.com/c"><img[^>]*></a>', html) is not None,
                  '<a href="…"><img …></a>', snippet(html, "example.com/c"))

    checks.expect(section, "<a> 里嵌 <code> 不被破坏",
                  '<a href="https://example.com/d"><code>ls -l</code></a>' in html,
                  '<a href="…"><code>ls -l</code></a>', snippet(html, "ls -l"))

    once = str(render(NESTED_ANCHOR_DOC))
    checks.expect(section, "嵌套锚点文档渲染幂等", once == html, "两次输出完全相同",
                  f"长度 {len(once)} vs {len(html)}")

    from app.markdown_render import _flatten_nested_anchors  # 局部导入：直接测扁平化本身

    tricky = _flatten_nested_anchors('<a title="a>b" href="/x"><a href="/y">内层</a></a>')
    checks.expect(section, "标签属性里的 > 不破坏扁平化",
                  max_anchor_depth(tricky) <= 1 and "内层" in tricky and 'title="a>b"' not in tricky,
                  "外层整段摘掉、内层与文字留下", tricky)

    triple = _flatten_nested_anchors('<a href="/1">A<a href="/2">B<a href="/3">C</a></a></a>')
    checks.expect(section, "三层嵌套只留最内层", triple == 'AB<a href="/3">C</a>',
                  'AB<a href="/3">C</a>', triple)

    stray = _flatten_nested_anchors('<a href="/x">X</a></a>')
    checks.expect(section, "多余的 </a> 被清理", stray == '<a href="/x">X</a>',
                  '<a href="/x">X</a>', stray)


def check_tables_and_images(checks: Checks, render) -> None:
    """表格语义（编号 / scope / 幂等）与站内图片尺寸注入（#21 #22 #23 的验收）。"""
    section = "表格语义 / 图片尺寸"

    from app.markdown_render import _wrap_tables, measure_image_size  # 局部导入：直接测这两步

    html = str(render(MULTI_TABLE_DOC))
    labels = re.findall(r'<div class="table-scroll"[^>]*aria-label="([^"]*)"', html)
    checks.expect(section, "多表格容器按出现顺序编号（表格 1 / 表格 2）",
                  labels == ["表格 1", "表格 2"], '["表格 1", "表格 2"]', f"实际：{labels}")
    checks.expect(section, "多表格 aria-label 不重复",
                  len(labels) == 2 and len(set(labels)) == len(labels),
                  "2 个互不相同的名称", f"{len(labels)} 个：{labels}")
    checks.expect(section, "wrapper 数量 == 表格数量（没有漏包/重包）",
                  html.count('class="table-scroll"') == 2 and html.count("<table") == 2,
                  "2 个 .table-scroll / 2 个 <table>",
                  f"{html.count('class=\"table-scroll\"')} / {html.count('<table')}")

    th_tags = re.findall(r"<th\b[^>]*>", html)
    missing = [tag for tag in th_tags if not re.search(r'\bscope="(?:col|row)"', tag)]
    checks.expect(section, "每个 <th> 都有 scope", bool(th_tags) and not missing,
                  '所有 <th> 带 scope="col" 或 scope="row"',
                  f"{len(missing)}/{len(th_tags)} 个缺 scope：{missing[:2]}")
    checks.expect(section, "管道表格的表头都是列标题（scope=col）",
                  bool(th_tags) and all('scope="col"' in tag for tag in th_tags),
                  '全部 scope="col"', str(th_tags[:3]))

    row_html = str(render(ROW_HEADER_TABLE_DOC))
    row_scope = re.findall(r'<th scope="row"[^>]*>([^<]*)</th>', row_html)
    checks.expect(section, "tbody 行首 <th> 用 scope=row（行标题）",
                  row_scope == ["厚度"], '["厚度"]', f"实际：{row_scope}")
    checks.expect(section, "thead 的 <th> 仍是 scope=col",
                  row_html.count('scope="col"') == 2,
                  "2 个 scope=\"col\"", f"{row_html.count('scope=\"col\"')} 个")

    again = _wrap_tables(html)
    checks.expect(section, "再跑一次 _wrap_tables 不叠第二层 wrapper", again == html,
                  "输出与输入逐字节相同",
                  f"表格数 {html.count('<table')} / wrapper 数 {again.count('table-scroll')}")
    checks.expect(section, "wrapper 的 aria-label 在二次处理后不变",
                  re.findall(r'aria-label="([^"]*)"', again) == labels,
                  f"{labels}", f"{re.findall(r'aria-label=\"([^\"]*)\"', again)}")

    # 站内图片尺寸：用临时 DATA_DIR 放一张真实 PNG，走完整的文件头探测路径。
    previous = os.environ.get("DATA_DIR")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DATA_DIR"] = tmp
        try:
            uploads = Path(tmp) / "uploads"
            uploads.mkdir()
            (uploads / "probe.png").write_bytes(make_test_png(3, 2))
            (uploads / "probe.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 32"></svg>',
                encoding="utf-8",
            )
            doc = (
                "![探针](/uploads/probe.png)\n"
                "\n"
                "![SVG 探针](/uploads/probe.svg)\n"
                "\n"
                "![外链](https://example.com/a.png)\n"
                "\n"
                "![越界](/uploads/../escape.png)\n"
                "\n"
                "![不存在](/uploads/missing-file.png)\n"
            )
            first = str(render(doc))
            second = str(render(doc))
        finally:
            if previous is None:
                os.environ.pop("DATA_DIR", None)
            else:
                os.environ["DATA_DIR"] = previous

    probe = find_tag(first, r'<img\b[^>]*src="/uploads/probe\.png"[^>]*>')
    checks.expect(section, "站内 PNG 注入真实 width/height",
                  bool(probe) and 'width="3"' in probe and 'height="2"' in probe,
                  'width="3" height="2"', probe or snippet(first, "/uploads/probe.png"))
    checks.expect(section, "注入尺寸的同时保留 loading/decoding",
                  bool(probe) and 'loading="lazy"' in probe and 'decoding="async"' in probe,
                  'loading="lazy" decoding="async"', probe or "")
    svg_probe = find_tag(first, r'<img\b[^>]*src="/uploads/probe\.svg"[^>]*>')
    checks.expect(section, "站内 SVG 用 viewBox 补 width/height",
                  bool(svg_probe) and 'width="64"' in svg_probe and 'height="32"' in svg_probe,
                  'width="64" height="32"', svg_probe or "")

    external = find_tag(first, r'<img\b[^>]*src="https://example\.com/a\.png"[^>]*>')
    checks.expect(section, "外链图片不加 width/height",
                  bool(external) and "width=" not in external and "height=" not in external,
                  "只有 loading/decoding", external or "")
    escape = find_tag(first, r'<img\b[^>]*src="/uploads/\.\./escape\.png"[^>]*>')
    checks.expect(section, "路径穿越（/uploads/../）不加 width/height",
                  bool(escape) and "width=" not in escape,
                  "不加属性、不抛异常", escape or "")
    missing_img = find_tag(first, r'<img\b[^>]*src="/uploads/missing-file\.png"[^>]*>')
    checks.expect(section, "文件不存在的站内图不加 width/height",
                  bool(missing_img) and "width=" not in missing_img,
                  "不加属性、记 warning", missing_img or "")
    checks.expect(section, "含图片尺寸探测时两次渲染逐字节相同（幂等）", first == second,
                  "两次输出完全相同",
                  f"长度 {len(first)} vs {len(second)}")

    checks.expect(section, "PNG 文件头解析（3×2）",
                  measure_image_size(make_test_png(3, 2)) == (3, 2),
                  "(3, 2)", str(measure_image_size(make_test_png(3, 2))))

    gif = b"GIF89a" + struct.pack("<HH", 40, 30) + b"\x00" * 10
    checks.expect(section, "GIF 逻辑屏幕描述符解析", measure_image_size(gif) == (40, 30),
                  "(40, 30)", str(measure_image_size(gif)))

    jpeg = (
        b"\xff\xd8"
        + b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
        + b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, 120, 160, 3) + b"\x00" * 9
    )
    checks.expect(section, "JPEG SOF 段解析（跳过 APP0 后取宽高）",
                  measure_image_size(jpeg) == (160, 120),
                  "(160, 120)", str(measure_image_size(jpeg)))

    webp = (
        b"RIFF" + struct.pack("<I", 18) + b"WEBPVP8L" + struct.pack("<I", 5)
        + b"\x2f" + (((24 - 1) | ((10 - 1) << 14)).to_bytes(4, "little"))
    )
    checks.expect(section, "WebP VP8L 解析", measure_image_size(webp) == (24, 10),
                  "(24, 10)", str(measure_image_size(webp)))

    svg_attr = b'<svg xmlns="http://www.w3.org/2000/svg" width="120px" height="90"></svg>'
    checks.expect(section, "SVG 根标签 width/height 解析（含 px 单位）",
                  measure_image_size(svg_attr) == (120, 90),
                  "(120, 90)", str(measure_image_size(svg_attr)))
    svg_percent = (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%"'
        b' viewBox="0 0 200 100"></svg>'
    )
    checks.expect(section, "SVG 百分比宽高退回 viewBox",
                  measure_image_size(svg_percent) == (200, 100),
                  "(200, 100)", str(measure_image_size(svg_percent)))
    svg_comment = b'<!-- <svg width="1" height="1"> --><svg viewBox="0 0 300 150"></svg>'
    checks.expect(section, "SVG 注释里的假标签被忽略",
                  measure_image_size(svg_comment) == (300, 150),
                  "(300, 150)", str(measure_image_size(svg_comment)))

    checks.expect(section, "未知格式返回 None（不抛异常）",
                  measure_image_size(b"BM" + b"\x00" * 40) is None,
                  "None", str(measure_image_size(b"BM" + b"\x00" * 40)))


def check_toc_contract(checks: Checks, render) -> None:
    """目录契约：h2–h4 都能进目录，前端选择器与缩进样式跟着层级走。"""
    section = "目录结构"

    html = str(render(MULTI_H1_DOC))
    total = len(re.findall(r"<h[2-4]\b", html, flags=re.IGNORECASE))
    with_id = len(re.findall(r"<h[2-4]\b[^<>]*\bid\s*=", html, flags=re.IGNORECASE))
    checks.expect(section, "目录可选条目数 == h2–h4 标题数",
                  total > 0 and total == with_id,
                  f"两者相等且 > 0", f"标题 {total} 个 / 带 id {with_id} 个")

    js_path = REPO_ROOT / "app" / "static" / "app.js"
    js = js_path.read_text(encoding="utf-8") if js_path.exists() else ""
    checks.expect(section, "前端目录选择器覆盖 h4",
                  "#article-body h4[id]" in js,
                  "app.js 里选择器含 #article-body h4[id]",
                  snippet(js, "article-body h2[id]", 0, 120))

    css_path = REPO_ROOT / "app" / "static" / "style.css"
    css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    checks.expect(section, "目录 h4 缩进样式存在",
                  ".toc__item--h4" in css,
                  "style.css 里有 .toc__item--h4", snippet(css, "--h4", 40, 40))


def check_mermaid(checks: Checks, render) -> None:
    """mermaid 围栏：出图表容器 + 无障碍名称，源码转义且不经过 nl2br。"""
    section = "mermaid 图表"

    try:
        html = str(render(MERMAID_FLOWCHART_DOC))
    except Exception as exc:  # noqa: BLE001
        checks.expect(section, "mermaid 围栏渲染不抛异常", False,
                      "render_markdown 正常返回", f"{type(exc).__name__}: {exc}")
        return
    checks.expect(section, "mermaid 围栏渲染不抛异常", True,
                  "render_markdown 正常返回", "已正常返回")

    container = find_tag(html, r'<div class="mermaid"[^>]*>.*?</div>')
    checks.expect(section, "围栏渲染成 <div class=\"mermaid\">", container is not None,
                  '<div class="mermaid" …>源码</div>', snippet(html, "mermaid"))
    checks.expect(section, "不再退化成 <pre><code class=\"language-mermaid\">",
                  "language-mermaid" not in html.lower()
                  and "class=\"mermaid\"" in html,
                  "没有 language-mermaid 类，容器是 .mermaid",
                  snippet(html, "language-mermaid") if "language-mermaid" in html.lower()
                  else snippet(html, "mermaid"))

    if container is None:
        return

    checks.expect(section, "容器不套 <pre>/<code>（源码是纯文本节点）",
                  "<pre" not in container.lower() and "<code" not in container.lower(),
                  "容器内没有 <pre>/<code>", snippet(container, "flowchart"))
    checks.expect(section, "容器带 role=\"img\"（屏幕阅读器按图读）",
                  'role="img"' in container,
                  'role="img"', snippet(container, "role="))
    checks.expect(section, "容器带 aria-label（可访问名称非空）",
                  re.search(r'aria-label="[^"]+"', container) is not None,
                  'aria-label="Mermaid …"', snippet(container, "aria-label"))
    checks.expect(section, "流程图推断为「流程图」",
                  'aria-label="Mermaid 流程图"' in container,
                  'aria-label="Mermaid 流程图"', snippet(container, "aria-label"))
    checks.expect(section, "aria-label 与 role 在同一个标签上",
                  re.search(r'<div[^>]*role="img"[^>]*aria-label="[^"]+"[^>]*>', container) is not None,
                  "同一个 <div> 上同时有 role 与 aria-label", snippet(container, "<div"))
    checks.expect(section, "源码作为文本节点留下（JS 未加载时仍可读）",
                  "flowchart TD" in container and "A[开始]" in container,
                  "容器文本里能读到原始源码", snippet(container, "flowchart TD"))

    # nl2br 是行内 pattern，围栏内容在进 行内解析前已被 superfences stash。
    # 这条断言就是防「哪换位围栏实现导致多行 mermaid 贴成一团」。
    checks.expect(section, "多行源码里没有 <br>（nl2br 未误伤围栏内容）",
                  "<br" not in container.lower(),
                  "容器里不出现 <br> / <br />", snippet(container, "<br") if "<br" in container.lower()
                  else snippet(container, "flowchart TD"))
    checks.expect(section, "源码换行保留为文本换行（未压成一行）",
                  "\n    A[开始] --&gt; B{判断}" in container,
                  "第二行前面仍带 4 个空格缩进",
                  snippet(container, "A[开始]"))

    # 箭头若不转义，浏览器会把 --> 当成注释/标签边界的开始。
    checks.expect(section, "箭头 --> 被转义成 --&gt;",
                  "--&gt;" in container and "-->" not in container,
                  "源码里只有 --&gt;，没有裸 -->", snippet(container, "--&gt;"))

    escaped = str(render(MERMAID_ESCAPE_DOC))
    checks.expect(section, "源码里的标签被转义（无裸 <script> 注入）",
                  "<script" not in escaped.lower() and "&lt;script&gt;" in escaped,
                  "&lt;script&gt; 出现、裸 <script 不出现",
                  snippet(escaped, "script"))
    escaped_text = strip_inner_tags(escaped)
    checks.expect(section, "源码里的双引号被转义（属性不提前闭合）",
                  '"' not in escaped_text and "&quot;" in escaped,
                  "文本节点里没有裸双引号，引号以 &quot; 出现",
                  snippet(escaped_text, "A["))
    checks.expect(section, "转义后源码仍完整（没被剥掉内容）",
                  "alert(1)" in escaped and "A[" in escaped,
                  "alert(1) 与 A[ 都还在",
                  snippet(escaped, "alert(1)"))

    sequence = str(render(MERMAID_SEQUENCE_DOC))
    checks.expect(section, "时序图推断为「时序图」",
                  'aria-label="Mermaid 时序图"' in sequence,
                  'aria-label="Mermaid 时序图"', snippet(sequence, "aria-label"))
    checks.expect(section, "时序图源码同样被转义（->> → -&gt;&gt;）",
                  "-&gt;&gt;" in sequence and "->>" not in sequence,
                  "-&gt;&gt;", snippet(sequence, "-&gt;"))

    commented = str(render(MERMAID_COMMENT_FIRST_DOC))
    checks.expect(section, "首行是 %% 注释时仍推断出「甘特图」",
                  'aria-label="Mermaid 甘特图"' in commented,
                  'aria-label="Mermaid 甘特图"', snippet(commented, "aria-label"))

    unknown = ""
    try:
        unknown = str(render(MERMAID_UNKNOWN_DOC))
        unknown_ok = True
    except Exception as exc:  # noqa: BLE001
        unknown_ok = False
        unknown = f"{type(exc).__name__}: {exc}"
    checks.expect(section, "认不出的图表类型不抛异常", unknown_ok,
                  "render_markdown 正常返回", "已正常返回" if unknown_ok else unknown)
    checks.expect(section, "认不出的图表类型退化成「图表」",
                  'aria-label="Mermaid 图表"' in unknown and 'class="mermaid"' in unknown,
                  'aria-label="Mermaid 图表"',
                  snippet(unknown, "aria-label") if unknown_ok else unknown)

    # 普通围栏回归：mermaid 定制不能把别的语言带跑。
    neighbour = str(render(MERMAID_NEIGHBOUR_DOC))
    checks.expect(section, "普通围栏仍是 <pre><code>（行为未变）",
                  "<pre" in neighbour and "class=\"mermaid\"" not in neighbour,
                  "<pre>…</code></pre>，且无 .mermaid 容器",
                  snippet(neighbour, "print"))
    checks.expect(section, "普通围栏仍带语言类（language-python）",
                  "language-python" in neighbour.lower(),
                  "language-python", snippet(neighbour, "language-"))
    checks.expect(section, "普通围栏不套 mermaid 的 role/aria-label",
                  'role="img"' not in neighbour,
                  "没有 role=\"img\"", snippet(neighbour, "<pre"))

    again = str(render(MERMAID_FLOWCHART_DOC))
    checks.expect(section, "mermaid 围栏渲染幂等", again == html,
                  "两次输出完全相同",
                  f"长度 {len(again)} vs {len(html)}")

    # 直接测类型推断本身：边界（空源码、渲染器后缀）由这里兜住。
    from app.markdown_render import _mermaid_kind  # 局部导入：直接测推断本身

    checks.expect(section, "_mermaid_kind：带渲染器后缀（flowchart-elk）仍认 flowchart",
                  _mermaid_kind("flowchart-elk TD\n    A-->B") == "流程图",
                  "流程图", _mermaid_kind("flowchart-elk TD\n    A-->B"))
    checks.expect(section, "_mermaid_kind：空源码退化成「图表」",
                  _mermaid_kind("") == "图表" and _mermaid_kind("\n   \n") == "图表",
                  "图表", _mermaid_kind(""))
    checks.expect(section, "_mermaid_kind：只有注释也退化成「图表」",
                  _mermaid_kind("%% 只有注释\n") == "图表",
                  "图表", _mermaid_kind("%% 只有注释\n"))
    checks.expect(section, "_mermaid_kind：首行空行后仍能识别声明",
                  _mermaid_kind("\n\npie title 销量") == "饼图",
                  "饼图", _mermaid_kind("\n\npie title 销量"))


def check_mermaid_wiring(checks: Checks) -> None:
    """前端接线：模板引 mermaid.js、JS 按 .mermaid 找图、CSS 有对应段落。"""
    section = "mermaid 接线"

    template_path = REPO_ROOT / "app" / "templates" / "base.html"
    template = template_path.read_text(encoding="utf-8") if template_path.exists() else ""
    checks.expect(section, "base.html 引入 mermaid.js 且带 defer",
                  re.search(r'<script[^>]+src="/static/mermaid\.js[^"]*"[^>]*\bdefer\b',
                            template) is not None,
                  '<script src="/static/mermaid.js…" defer>',
                  snippet(template, "mermaid.js"))

    js_path = REPO_ROOT / "app" / "static" / "mermaid.js"
    js = js_path.read_text(encoding="utf-8") if js_path.exists() else ""
    checks.expect(section, "mermaid.js 存在", bool(js),
                  "app/static/mermaid.js 非空", f"{len(js)} 字符")
    checks.expect(section, "按 .mermaid 选择器找图（与渲染器类名一致）",
                  'DIAGRAM_SELECTOR = ".mermaid"' in js,
                  'DIAGRAM_SELECTOR = ".mermaid"', snippet(js, "DIAGRAM_SELECTOR"))
    checks.expect(section, "画成功后打 data-mermaid=\"rendered\"",
                  'setAttribute(STATE_ATTR, "rendered")' in js,
                  'data-mermaid="rendered"', snippet(js, '"rendered"'))
    checks.expect(section, "画坏了退回源码态 data-mermaid=\"error\"",
                  'setAttribute(STATE_ATTR, "error")' in js,
                  'data-mermaid="error"', snippet(js, '"error"'))
    checks.expect(section, "没有图表就完全不下载渲染库（按需加载）",
                  "nodes.length === 0" in js and "return;" in js,
                  "boot() 里 nodes 为空直接 return", snippet(js, "nodes.length === 0"))
    checks.expect(section, "渲染库走本地 vendor，不引 CDN",
                  "/static/vendor/mermaid/mermaid.min.js" in js
                  and "cdn." not in js.lower() and "unpkg" not in js.lower(),
                  "/static/vendor/mermaid/mermaid.min.js", snippet(js, "BUNDLE_URL"))
    checks.expect(section, "关闭 mermaid 自带 startOnLoad（防两次并发 run）",
                  "startOnLoad = false" in js,
                  "window.mermaid.startOnLoad = false", snippet(js, "startOnLoad"))

    bundle = REPO_ROOT / "app" / "static" / "vendor" / "mermaid" / "mermaid.min.js"
    size = bundle.stat().st_size if bundle.exists() else 0
    checks.expect(section, "本地 mermaid 产物存在且是完整包（> 1 MB）",
                  size > 1_000_000,
                  "> 1 000 000 字节", f"{size} 字节")
    license_path = REPO_ROOT / "app" / "static" / "vendor" / "mermaid" / "LICENSE"
    checks.expect(section, "vendor 里带 LICENSE", license_path.exists(),
                  "app/static/vendor/mermaid/LICENSE", str(license_path))

    css_path = REPO_ROOT / "app" / "static" / "style.css"
    css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    checks.expect(section, "style.css 有 mermaid 段落",
                  ".prose .mermaid" in css,
                  ".prose .mermaid 选择器", snippet(css, ".prose .mermaid"))
    checks.expect(section, "CSS 按 data-mermaid 分源码态与已渲染态",
                  '[data-mermaid="rendered"]' in css and '[data-mermaid="error"]' in css,
                  '两套 [data-mermaid=…] 样式',
                  snippet(css, 'data-mermaid="rendered"'))
    checks.expect(section, "源码态保留换行与缩进（white-space）",
                  re.search(r'\.prose \.mermaid\b[^}]*white-space:\s*pre', css, re.S) is not None,
                  "white-space: pre", snippet(css, "white-space"))


def check_isolation(checks: Checks, html: str) -> None:
    """代码块隔离：围栏里的数学/强调语法必须原样保留。"""
    section = "代码块隔离"

    segment = ""
    for pre in pre_segments(html):
        if CODE_PROBE in pre:
            segment = pre
            break

    checks.expect(section, "找到包含探针的 <pre> 代码块", bool(segment),
                  f"<pre> 内含 {CODE_PROBE}", snippet(html, CODE_PROBE))

    if not segment:
        return

    checks.expect(section, "代码块内 $x$ 未被渲染成公式",
                  INLINE_MATH_MARKER not in segment and "<math" not in segment.lower(),
                  "代码块里没有 math 类、也没有 <math>",
                  snippet(segment, "$x$") if "$x$" in segment else snippet(segment, "CODE_PROBE"))

    checks.expect(section, "代码块内 **加粗** 未被渲染成强调",
                  "<strong>" not in segment.lower() and "<em>" not in segment.lower(),
                  "代码块里没有 <strong>/<em>",
                  snippet(segment, "**") if "**" in segment else snippet(segment, "CODE_PROBE"))

    checks.expect(section, "代码块内 $$ 未被渲染成块级公式",
                  BLOCK_MATH_MARKER not in segment and "$$" in segment,
                  "代码块里保留 $$ 原文、没有 math--block",
                  snippet(segment, "$$") if "$$" in segment else snippet(segment, "CODE_PROBE"))

    checks.expect(section, "代码块内裸环境块未被渲染成公式",
                  BLOCK_MATH_MARKER not in segment and "begin{pmatrix}" in segment,
                  "代码块里保留 \\begin{pmatrix} 原文、没有 math--block",
                  snippet(segment, "begin{pmatrix") if "begin{pmatrix" in segment
                  else snippet(segment, "CODE_PROBE"))

    checks.expect(section, "代码块内容被 HTML 转义（无裸标签注入）",
                  "<script" not in segment.lower(),
                  "代码块里不出现可执行标签", snippet(segment, "CODE_PROBE"))


def check_stability(checks: Checks, render) -> None:
    """幂等与边界：同一输入两次渲染结果一致；空输入返回空。"""
    section = "幂等 / 边界"

    first = ""
    second = ""
    try:
        first = str(render(FIXTURE))
        second = str(render(FIXTURE))
    except Exception as exc:  # noqa: BLE001
        checks.expect(section, "同一输入渲染两次不抛异常", False,
                      "render_markdown 正常返回", f"{type(exc).__name__}: {exc}")
        return

    checks.expect(section, "同一输入渲染两次结果一致", first == second,
                  "两次输出完全相同",
                  "长度相同但内容不同" if len(first) == len(second) else
                  f"长度 {len(first)} vs {len(second)}")

    if first != second:
        pos = next((i for i, (a, b) in enumerate(zip(first, second)) if a != b), 0)
        checks.expect(section, "差异位置定位", False,
                      "无差异", f"首个差异在第 {pos} 字符附近：{snippet(first[pos:pos + 80], '')}")

    empty = str(render(""))
    checks.expect(section, "空输入返回空字符串", empty == "",
                  "render_markdown('') == ''", repr(empty[:40]))

    once = str(render("行内 $x$ 与 $$y$$"))
    twice = str(render("行内 $x$ 与 $$y$$"))
    checks.expect(section, "含公式的小输入渲染稳定", once == twice,
                  "两次输出相同", f"首次 {len(once)} 字符 / 第二次 {len(twice)} 字符")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check_markdown.py",
        description="Markdown / LaTeX 数学渲染断言：结构、数学、坏公式降级、引用内公式、代码隔离、幂等。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  .venv/bin/python scripts/check_markdown.py\n"
            "  .venv/bin/python scripts/check_markdown.py --verbose\n"
            "  .venv/bin/python scripts/check_markdown.py --dump-html /tmp/md.html\n"
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="打印每条断言的详细信息")
    parser.add_argument("--dump-html", metavar="PATH", default="",
                        help="把 fixture 的渲染结果写到文件，便于人工核对")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        from app.markdown_render import render_markdown
    except Exception as exc:  # noqa: BLE001
        print(f"错误：无法导入 app.markdown_render.render_markdown：{type(exc).__name__}: {exc}",
              file=sys.stderr)
        print(f"提示：请在仓库根目录或使用 .venv/bin/python 运行（当前 cwd={Path.cwd()}）",
              file=sys.stderr)
        return 2

    try:
        html = str(render_markdown(FIXTURE))
    except Exception as exc:  # noqa: BLE001
        print(f"错误：渲染 fixture 抛异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        traceback.print_exc(limit=5)
        return 1

    if args.dump_html:
        Path(args.dump_html).write_text(html, encoding="utf-8")
        print(f"已写出渲染结果：{args.dump_html}（{len(html)} 字符）")

    checks = Checks(verbose=args.verbose)
    check_structure(checks, html)
    check_heading_slugs(checks, render_markdown)
    check_math(checks, html)
    check_bad_formula(checks, render_markdown)
    check_alt_delimiters(checks, render_markdown)
    check_quoted_math(checks, render_markdown)
    check_heading_normalization(checks, render_markdown)
    check_nested_anchors(checks, render_markdown)
    check_tables_and_images(checks, render_markdown)
    check_toc_contract(checks, render_markdown)
    check_mermaid(checks, render_markdown)
    check_mermaid_wiring(checks)
    check_isolation(checks, html)
    check_stability(checks, render_markdown)

    checks.render()
    return 1 if checks.failed else 0


if __name__ == "__main__":
    sys.exit(main())
