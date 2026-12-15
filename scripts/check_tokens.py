#!/usr/bin/env python3
"""检查 style.css 的配色 token：对比度是否够、组件有没有偷偷写死颜色。

灵感来自 xzos-blog 的做法：颜色只在 token 块里定义，其余规则一律用 var()，
再用测试把「对比度够不够」变成可以自动跑的断言，而不是靠肉眼。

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
CSS_PATH = ROOT / "app" / "static" / "style.css"

# 需要达标的配色对：(前景 token, 背景 token, 最低比值, 说明)
PAIRS = [
    ("--ink", "--bg", 4.5, "正文 / 纸底"),
    ("--ink", "--surface", 4.5, "正文 / 卡片"),
    ("--ink-2", "--bg", 4.5, "次级正文 / 纸底"),
    ("--ink-2", "--surface-2", 4.5, "次级正文 / 浅底"),
    ("--muted", "--bg", 4.5, "弱化文字 / 纸底"),
    ("--muted", "--surface-2", 4.5, "弱化文字 / 浅底"),
    ("--accent", "--bg", 3.0, "朱色文字 / 纸底（大字号、链接）"),
    ("--accent-strong", "--bg", 4.5, "深朱文字 / 纸底"),
    ("--pine", "--bg", 4.5, "松绿文字 / 纸底"),
    ("--on-accent", "--accent", 4.5, "朱色块上的字"),
]
# 装饰性分隔线不承担「识别控件」的职责，只报告比值，不计入失败
DECOR_PAIRS = [
    ("--line-2", "--bg", "分隔线 / 纸底"),
    ("--line-2", "--surface", "分隔线 / 卡片"),
]

BLOCKS = {
    "light": re.compile(r":root\s*\{(.*?)\}", re.DOTALL),
    "dark": re.compile(r'\[data-theme="dark"\]\s*\{(.*?)\}', re.DOTALL),
}
VAR_RE = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")
HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def parse_vars(block: str) -> dict[str, str]:
    return {name: value.strip() for name, value in VAR_RE.findall(block)}


def to_rgb(value: str) -> tuple[int, int, int] | None:
    """只处理 #rgb / #rrggbb；rgba() 与渐变直接跳过（它们不是实心背景）。"""
    value = value.strip()
    if not value.startswith("#"):
        return None
    hex_part = value[1:]
    if len(hex_part) == 3:
        hex_part = "".join(ch * 2 for ch in hex_part)
    if len(hex_part) not in (6, 8):
        return None
    rgb = tuple(int(hex_part[i : i + 2], 16) for i in (0, 2, 4))
    return rgb  # type: ignore[return-value]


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
    """token 可能指向另一个 token（--accent-soft: rgba(...) 这类跳过）。"""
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


def stray_hex(css: str) -> list[tuple[int, str]]:
    """token 块之外出现的十六进制颜色（组件里写死颜色是最容易失控的地方）。"""
    # 用等长空白遮掉 token 块与注释，保证行号与原文一致
    def blank(match: re.Match) -> str:
        return re.sub(r"[^\n]", " ", match.group(0))

    stripped = css
    for pattern in BLOCKS.values():
        stripped = pattern.sub(blank, stripped)
    stripped = re.sub(r"/\*.*?\*/", blank, stripped, flags=re.DOTALL)
    hits = []
    for match in HEX_RE.finditer(stripped):
        line = stripped.count("\n", 0, match.start()) + 1
        hits.append((line, match.group(0)))
    return hits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="打印每对配色的对比度")
    args = parser.parse_args()

    css = CSS_PATH.read_text(encoding="utf-8")
    failures: list[str] = []
    checked = 0

    for theme, pattern in BLOCKS.items():
        block = pattern.search(css)
        if not block:
            failures.append(f"[{theme}] 找不到 token 块")
            continue
        # 深色块只覆盖颜色，缺的变量回落到 :root
        base = parse_vars(BLOCKS["light"].search(css).group(1))
        tokens = {**base, **parse_vars(block.group(1))}
        for fg, bg, minimum, label in PAIRS:
            fg_rgb, bg_rgb = resolve(tokens, fg), resolve(tokens, bg)
            if fg_rgb is None or bg_rgb is None:
                failures.append(f"[{theme}] {fg} 或 {bg} 不是实心颜色，无法计算对比度（{label}）")
                continue
            ratio = contrast(fg_rgb, bg_rgb)
            checked += 1
            ok = ratio >= minimum
            if args.list or not ok:
                print(f"{'✓' if ok else '✗'} [{theme}] {label}: {ratio:.2f}:1（要求 ≥ {minimum}）")
            if not ok:
                failures.append(f"[{theme}] {label} 对比度 {ratio:.2f} < {minimum}")

        for fg, bg, label in DECOR_PAIRS:
            fg_rgb, bg_rgb = resolve(tokens, fg), resolve(tokens, bg)
            if fg_rgb is None or bg_rgb is None:
                continue
            if args.list:
                print(f"· [{theme}] {label}: {contrast(fg_rgb, bg_rgb):.2f}:1（装饰线，仅参考）")

    strays = stray_hex(css)
    if strays:
        for line, value in strays:
            print(f"✗ style.css:{line} token 块外出现硬编码颜色 {value}")
        failures.append(f"token 块外有 {len(strays)} 处硬编码颜色")

    print()
    if failures:
        print(f"汇总：对比度 {checked} 对，失败 {len(failures)} 项")
        for item in failures:
            print(f"  - {item}")
        return 1
    print(f"汇总：对比度 {checked} 对全部达标，未发现硬编码颜色。")
    return 0


if __name__ == "__main__":
    sys.exit(main())