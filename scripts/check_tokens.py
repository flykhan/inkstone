#!/usr/bin/env python3
"""检查两份样式表里的配色 token 与字体栈。

灵感来自 xzos-blog 的做法：颜色只在 token 块里定义，其余规则一律 `var()`，
再用脚本把「对比度够不够」变成可自动跑的断言，而不是靠肉眼。

四件事：
1. 纸墨 / NES 两套皮肤 × 浅色 / 深色共 4 种组合逐对算 WCAG 对比度（正文类 ≥ 4.5:1）
2. 扫描 token 块之外的硬编码颜色
3. 断言字体栈只走 `--font-*` token 或 `inherit`（@font-face 的字面族名除外）
4. 断言打印配色自洽：`@media print` 里该重钉的正文 token 都重钉到 print-*，
   且那套 print-* 值本身对比度达标（打印曾整篇 1.24:1，是「文字印到纸上直接消失」级别的事故）

用法：
    python3 scripts/check_tokens.py            # 只检查
    python3 scripts/check_tokens.py --list     # 顺带打印每对配色的比值

任何一项不通过就以非零退出码结束，方便塞进 CI。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLE = ROOT / "app" / "static" / "style.css"
HIGHLIGHT = ROOT / "app" / "static" / "highlight.css"

# 每个文件的 token 块：皮肤/主题 → 正则。顺序即覆盖顺序。
# 皮肤叠在明暗模式之上：ink 用 light/dark；nes 用 light/dark + nes 覆盖 + nes 深色覆盖。
TOKEN_BLOCKS: dict[Path, dict[str, re.Pattern[str]]] = {
    STYLE: {
        "light": re.compile(r"(?m)^:root\s*\{(.*?)\}", re.DOTALL),
        "dark": re.compile(r'(?m)^\[data-theme="dark"\]\s*\{(.*?)\}', re.DOTALL),
        "nes": re.compile(r'(?m)^\[data-skin="nes"\]\s*\{(.*?)\}', re.DOTALL),
        "nes-dark": re.compile(
            r'(?m)^\[data-skin="nes"\]\[data-theme="dark"\]\s*\{(.*?)\}', re.DOTALL
        ),
    },
    HIGHLIGHT: {
        "light": re.compile(r"(?m)^\.highlight\s*\{(.*?)\}", re.DOTALL),
        "dark": re.compile(r'(?m)^\[data-theme="dark"\]\s*\.highlight\s*\{(.*?)\}', re.DOTALL),
        "nes": re.compile(r'(?m)^\[data-skin="nes"\]\s*\.highlight\s*\{(.*?)\}', re.DOTALL),
        "nes-dark": re.compile(
            r'(?m)^\[data-skin="nes"\]\[data-theme="dark"\]\s*\.highlight\s*\{(.*?)\}',
            re.DOTALL,
        ),
    },
}

# 正文配色对：(前景, 背景, 最低比值, 说明)，在 style.css 的 token 里解析
TEXT_PAIRS = [
    ("--ink", "--bg", 4.5, "正文 / 纸底"),
    ("--ink", "--surface", 4.5, "正文 / 卡片"),
    ("--ink-2", "--bg", 4.5, "次级正文 / 纸底"),
    ("--ink-2", "--surface-2", 4.5, "次级正文 / 浅底"),
    ("--muted", "--bg", 4.5, "弱化文字 / 纸底"),
    ("--muted", "--surface-2", 4.5, "弱化文字 / 浅底"),
    ("--accent", "--bg", 4.5, "朱色文字 / 纸底"),
    ("--accent-strong", "--bg", 4.5, "深朱文字 / 纸底"),
    ("--pine", "--bg", 4.5, "松绿文字 / 纸底"),
    ("--on-accent", "--accent", 4.5, "朱色块上的字"),
]

# 代码高亮 token 对：背景取 style.css 的 --code-bg
CODE_PAIRS = [
    ("--hl-keyword", "--code-bg", 4.5, "代码·关键字"),
    ("--hl-string", "--code-bg", 4.5, "代码·字符串"),
    ("--hl-number", "--code-bg", 4.5, "代码·数字"),
    ("--hl-comment", "--code-bg", 4.5, "代码·注释"),
    ("--hl-func", "--code-bg", 4.5, "代码·函数名"),
    ("--hl-builtin", "--code-bg", 4.5, "代码·内建"),
    ("--hl-operator", "--code-bg", 4.5, "代码·运算符"),
    # 代码块工具条（语言角标、复制按钮）用的是 --muted，压在 --code-bg 上。
    # 角标曾经靠 opacity:0.9 把自己压淡到 4.0 左右，这条断言就是防它再被调淡。
    ("--muted", "--code-bg", 4.5, "代码块角标·工具条 / 代码底"),
]

# 装饰性分隔线不承担「识别控件」的职责，只报告比值，不计入失败
DECOR_PAIRS = [
    ("--line-2", "--bg", "分隔线 / 纸底"),
    ("--line-2", "--surface", "分隔线 / 卡片"),
]

# 打印配色对：纸只有白底，正文按 ≥7:1、次要文字与代码按 ≥4.5:1 验
PRINT_PAIRS = [
    ("--print-ink", "--print-bg", 7.0, "打印正文 / 纸底"),
    ("--print-ink-2", "--print-bg", 7.0, "打印次级正文 / 纸底"),
    ("--print-muted", "--print-bg", 4.5, "打印弱化文字 / 纸底"),
    ("--print-muted", "--print-code-bg", 4.5, "打印弱化文字 / 代码底"),
    ("--print-line", "--print-bg", 3.0, "打印表格/分隔线 / 纸底"),
    ("--print-accent", "--print-bg", 4.5, "打印链接·引用边框 / 纸底"),
    ("--print-accent-strong", "--print-code-bg", 4.5, "打印行内代码 / 代码底"),
    ("--print-pine", "--print-code-bg", 4.5, "打印字符串 / 代码底"),
    ("--print-number", "--print-code-bg", 4.5, "打印数字 / 代码底"),
    ("--print-builtin", "--print-code-bg", 4.5, "打印内建名 / 代码底"),
    ("--print-bg", "--print-accent", 4.5, "朱色块上的字（打印）"),
]

# 打印时必须重钉的正文 token：漏一个，那一类文字就会带着屏幕主题的颜色上纸
PRINT_REMAP = [
    "--bg",
    "--bg-deep",
    "--surface",
    "--surface-2",
    "--ink",
    "--ink-2",
    "--muted",
    "--line",
    "--line-2",
    "--accent",
    "--accent-strong",
    "--accent-soft",
    "--pine",
    "--code-bg",
]

# 语法高亮同理，但它的 token 定义在 highlight.css，重钉也必须在 highlight.css
PRINT_REMAP_HIGHLIGHT = [
    "--hl-keyword",
    "--hl-string",
    "--hl-number",
    "--hl-comment",
    "--hl-name",
    "--hl-func",
    "--hl-builtin",
    "--hl-operator",
    "--hl-punct",
    "--hl-error",
    "--hl-heading",
]

PRINT_BLOCK = re.compile(r"@media print\s*\{(.*)\Z", re.DOTALL)
REMAP_BLOCK = re.compile(r":root,\s*\[data-theme=\"dark\"\][^{]*\{(.*?)\}", re.DOTALL)

VAR_RE = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")
HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
FONT_FAMILY_RE = re.compile(r"font-family\s*:\s*([^;}]+)")


def parse_vars(block: str) -> dict[str, str]:
    return {name: value.strip() for name, value in VAR_RE.findall(block)}


def theme_tokens(path: Path) -> dict[str, dict[str, str]]:
    """返回 {组合: token 表}：ink/nes × light/dark，缺项按 CSS 覆盖顺序回落。"""
    css = path.read_text(encoding="utf-8")
    parsed: dict[str, dict[str, str]] = {}
    for key, pattern in TOKEN_BLOCKS[path].items():
        match = pattern.search(css)
        parsed[key] = parse_vars(match.group(1)) if match else {}
    light = parsed["light"]
    if not light:
        raise SystemExit(f"错误：{path.name} 里找不到浅色 token 块")
    dark = {**light, **parsed["dark"]}
    nes_light = {**light, **parsed["nes"]}
    nes_dark = {**dark, **parsed["nes"], **parsed["nes-dark"]}
    return {
        "light": light,
        "dark": dark,
        "nes-light": nes_light,
        "nes-dark": nes_dark,
    }


def to_rgb(value: str) -> tuple[int, int, int] | None:
    """只处理 #rgb / #rrggbb；rgba() 与渐变不是实心背景，跳过。"""
    value = value.strip()
    if not value.startswith("#"):
        return None
    hex_part = value[1:]
    if len(hex_part) == 3:
        hex_part = "".join(ch * 2 for ch in hex_part)
    if len(hex_part) not in (6, 8):
        return None
    return tuple(int(hex_part[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        srgb = c / 255
        return srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def resolve(tokens: dict[str, str], name: str) -> tuple[int, int, int] | None:
    """token 可能指向另一个 token；指向 rgba()/渐变时返回 None。"""
    seen = set()
    value = tokens.get(name)
    while value and value.startswith("var("):
        inner = re.match(r"var\((--[a-z0-9-]+)\)", value)
        if not inner or inner.group(1) in seen:
            return None
        seen.add(inner.group(1))
        value = tokens.get(inner.group(1))
    if not value:
        return None
    return to_rgb(value)


def _blank(match: re.Match[str]) -> str:
    """用等长空白遮掉一段文本，保证后续行号与原文一致。"""
    return re.sub(r"[^\n]", " ", match.group(0))


def _outside_tokens(css: str, path: Path) -> str:
    stripped = css
    for pattern in TOKEN_BLOCKS[path].values():
        stripped = pattern.sub(_blank, stripped)
    return re.sub(r"/\*.*?\*/", _blank, stripped, flags=re.DOTALL)


def find_strays(path: Path) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    css = path.read_text(encoding="utf-8")
    stripped = _outside_tokens(css, path)
    # @font-face 的 font-family 必须是字面族名（不能写 var()），字体栈检查跳过它。
    stripped_for_fonts = re.sub(
        r"@font-face\s*\{[^}]*\}",
        lambda match: re.sub(r"[^\n]", " ", match.group(0)),
        stripped,
    )
    colors = []
    for match in HEX_RE.finditer(stripped):
        colors.append((stripped.count("\n", 0, match.start()) + 1, match.group(0)))
    fonts = []
    for match in FONT_FAMILY_RE.finditer(stripped_for_fonts):
        value = match.group(1).strip()
        if value.startswith("var(--font-") or value == "inherit":
            continue
        fonts.append(
            (stripped_for_fonts.count("\n", 0, match.start()) + 1, " ".join(value.split()))
        )
    return colors, fonts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="打印每对配色的对比度")
    args = parser.parse_args()

    style = theme_tokens(STYLE)
    highlight = theme_tokens(HIGHLIGHT)

    failures: list[str] = []
    checked = 0

    def run_pairs(theme: str, where: str, pairs, tokens, bg_tokens) -> None:
        nonlocal checked
        for fg, bg, minimum, label in pairs:
            fg_rgb = resolve(tokens, fg)
            bg_rgb = resolve(bg_tokens, bg)
            if fg_rgb is None or bg_rgb is None:
                failures.append(f"[{theme}] {where} {label}: {fg} 或 {bg} 不是实心颜色")
                continue
            ratio = contrast(fg_rgb, bg_rgb)
            checked += 1
            ok = ratio >= minimum
            if args.list or not ok:
                print(f"{'✓' if ok else '✗'} [{theme}] {where}{label}: {ratio:.2f}:1（要求 ≥ {minimum}）")
            if not ok:
                failures.append(f"[{theme}] {where}{label} 对比度 {ratio:.2f} < {minimum}")

    for theme in ("light", "dark", "nes-light", "nes-dark"):
        run_pairs(theme, "", TEXT_PAIRS, style[theme], style[theme])
        # 代码配色表里大量是 var(--accent-strong) 这类引用，解析时要能回落到正文 token
        merged = {**style[theme], **highlight[theme]}
        run_pairs(theme, "代码 ", CODE_PAIRS, merged, style[theme])
        for fg, bg, label in DECOR_PAIRS:
            fg_rgb, bg_rgb = resolve(style[theme], fg), resolve(style[theme], bg)
            if fg_rgb and bg_rgb and args.list:
                print(f"· [{theme}] {label}: {contrast(fg_rgb, bg_rgb):.2f}:1（装饰线，仅参考）")

    # 打印配色：先验「该重钉的都重钉了」，再验那套值本身够不够黑
    def print_block(path: Path) -> str:
        css = path.read_text(encoding="utf-8")
        match = PRINT_BLOCK.search(css)
        if not match:
            failures.append(f"{path.name} 里找不到 @media print 块")
            return ""
        return match.group(1)

    style_print = print_block(STYLE)
    remap_match = REMAP_BLOCK.search(style_print)
    if not remap_match:
        print("✗ style.css: @media print 里没有包含深色/NES 皮肤的 token 重钉块")
        failures.append("style.css 打印 token 未重钉")
        remapped: dict[str, str] = {}
    else:
        remapped = parse_vars(remap_match.group(1))
        for name in PRINT_REMAP:
            value = remapped.get(name, "")
            # 值必须指回 print-*，否则深色主题那套亮色仍会印到纸上
            if not value.startswith("var(--print-"):
                print(f"✗ style.css 打印配色漏钉 {name}（当前：{value or '未定义'}）")
                failures.append(f"style.css 打印配色漏钉 {name}")

    highlight_print = print_block(HIGHLIGHT)
    hl_remap = parse_vars(highlight_print)
    for name in PRINT_REMAP_HIGHLIGHT:
        value = hl_remap.get(name, "")
        if not value.startswith("var(--print-"):
            print(f"✗ highlight.css 打印配色漏钉 {name}（当前：{value or '未定义'}）")
            failures.append(f"highlight.css 打印配色漏钉 {name}")

    print_tokens = {**style["light"], **remapped}
    run_pairs("print", "打印 ", PRINT_PAIRS, print_tokens, print_tokens)

    for path in (STYLE, HIGHLIGHT):
        colors, fonts = find_strays(path)
        for line, value in colors:
            print(f"✗ {path.name}:{line} token 块外出现硬编码颜色 {value}")
            failures.append(f"{path.name}:{line} 硬编码颜色 {value}")
        for line, value in fonts:
            print(f"✗ {path.name}:{line} 字体栈没有走 token：{value}")
            failures.append(f"{path.name}:{line} 字体栈 {value}")

    print()
    if failures:
        print(f"汇总：对比度 {checked} 对，失败 {len(failures)} 项")
        for item in failures:
            print(f"  - {item}")
        return 1
    print(
        f"汇总：对比度 {checked} 对全部达标"
        f"（含打印配色 {len(PRINT_PAIRS)} 对、{len(PRINT_REMAP)} 个正文 token + "
        f"{len(PRINT_REMAP_HIGHLIGHT)} 个语法 token 已重钉到打印配色）；"
        "两份样式表都没有硬编码颜色，字体栈只用 token。"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
