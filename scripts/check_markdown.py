#!/usr/bin/env python3
"""Markdown / LaTeX 数学渲染断言（仅用标准库，直接调用应用内渲染器）。

用一份内置 fixture 覆盖「完整 Markdown + 数学」的全部语法，渲染后对 HTML 做
结构断言；另外检查代码块隔离、坏公式降级与输出幂等。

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
import re
import sys
import traceback
from dataclasses import dataclass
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
                  'role="region" tabindex="0" aria-label="表格"', wrapper or "")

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
    check_isolation(checks, html)
    check_stability(checks, render_markdown)

    checks.render()
    return 1 if checks.failed else 0


if __name__ == "__main__":
    sys.exit(main())
