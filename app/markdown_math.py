"""LaTeX 数学公式渲染：服务端转成 MathML。

为什么用 MathML 而不是 MathJax / KaTeX：
- 不需要在页面里塞几百 KB 的 JS 和字体文件，站点依然可以完全离线；
- 公式是结构化标记，屏幕阅读器能读，RSS 与「复制正文」也不会丢；
- 现代浏览器（Chrome 109+、Safari、Firefox）原生支持 MathML Core。

限制：只接受 latex2mathml 支持的命令子集，宏包扩展（\\require、自定义宏）、
TikZ、需要 amsmath 编号的 equation 环境都不支持；解析失败时降级成带原始
TeX 的 <code class="math-error">，不抛异常、不吞内容。
"""

from __future__ import annotations

import html
import re

import latex2mathml.converter


# latex2mathml 没有实现 amsmath 的 aligned/align/gather 环境，
# 统一换成它支持的 split（同样按 & 对齐、\\ 换行，输出 mtable）。
_ENV_ALIASES = {
    "aligned": "align*",
    "align": "align*",
    "alignedat": "align*",
    "gather": "align*",
    "gathered": "align*",
    "eqnarray": "align*",
}
_ENV_RE = re.compile(r"\\begin\{(?P<env>[a-zA-Z*]+)\}|\\end\{(?P<end>[a-zA-Z*]+)\}")


def _normalize_env(tex: str) -> str:
    def _repl(match: re.Match) -> str:
        name = match.group("env")
        kind = "begin" if name else "end"
        target = _ENV_ALIASES.get(name or match.group("end"))
        if target is None:
            return match.group(0)
        return f"\\{kind}{{{target}}}"

    return _ENV_RE.sub(_repl, tex)


def _clean(tex: str) -> str:
    """去掉公式两端多余空白，并把行内公式里的换行压成空格。

    arithmatex 交过来的 TeX 已经过 HTML 转义（& → &amp;），这里先还原，
    否则矩阵、对齐环境里的 & 会被当成普通文本。
    """
    text = html.unescape(tex or "")
    return re.sub(r"\s+", " ", text).strip()


def to_mathml(tex: str, display: bool = False) -> str:
    """把 LaTeX 片段转成 MathML 字符串，失败时抛异常（由调用方降级）。"""
    return latex2mathml.converter.convert(
        tex, display="block" if display else "inline"
    )


def _error_html(tex: str, display: bool, message: str) -> str:
    delim = ("$$", "$$") if display else ("$", "$")
    title = html.escape(f"公式解析失败：{message}", quote=True)
    body = html.escape(delim[0] + tex + delim[1])
    return f'<code class="math-error" title="{title}">{body}</code>'


def render_math(tex: str, display: bool = False) -> str:
    """渲染一段 LaTeX，返回可直接插入正文的 HTML。

    行内：<span class="math math--inline" data-tex="…"><math …></math></span>
    块级：<div class="math math--block" data-tex="…"><math …></math></div>
    data-tex 保留原文，方便复制回 LaTeX 或后续做「复制公式」按钮。
    """
    source = _normalize_env(_clean(tex))
    if not source:
        return ""
    try:
        mathml = to_mathml(source, display=display)
    except Exception as exc:  # noqa: BLE001 - 任何解析错误都降级展示原文
        message = str(exc).strip() or exc.__class__.__name__
        return _error_html(source, display, message.splitlines()[0][:120])

    tag = "div" if display else "span"
    kind = "math--block" if display else "math--inline"
    return (
        f'<{tag} class="math {kind}" data-tex="{html.escape(source, quote=True)}">'
        f"{mathml}</{tag}>"
    )