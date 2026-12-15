#!/usr/bin/env python3
"""「纸上」品牌资产构建脚本
=====================================================================
三份资产都从同一个字形、同一套色值生成，改一处就重新跑一次：

  app/static/favicon.svg           64 网格，朱砂圆角方块 + 白色「纸」
  app/static/apple-touch-icon.png  180×180，满幅朱砂（圆角交给 iOS 切）
  app/static/og-default.png        1200×630 社交分享图

字形来源：Noto Serif CJK SC SemiBold 的「纸」(U+7EB8)，已转成 path 烘焙进
64×64 网格（墨迹 48×48 居中）。SVG 里没有任何字体引用，离线也能渲染。
path 额外加了 0.9 单位的同色描边——16px 时衬线细笔画不到半像素，不补这一
点，左半边会糊成一片。

用法：
    python3 app/static/brand/build_brand.py          # 生成三份资产
    python3 app/static/brand/build_brand.py --glyph  # 从字体重新提取字形路径

依赖：google-chrome（截屏）、Pillow（缩放）；--glyph 另需 Pango + cairo。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BRAND_DIR = Path(__file__).resolve().parent
STATIC_DIR = BRAND_DIR.parent

# 纸 / 墨 / 朱（与 app/static/style.css 的 :root token 一致）
PAPER = "#fbf9f5"
INK = "#1a1815"
VERMILION = "#b34527"
MUTED = "#7d766a"
HAIRLINE = "#e9e2d6"

# 64 单位网格上的印章参数
TILE = 64
GLYPH_INK = 48.0        # 墨迹边长：16px 下笔画够厚，内白又不至于糊死
GLYPH_STROKE = 0.9      # 同色描边，补足衬线细笔画
TILE_RADIUS = 11.0      # 圆角 ≈ 17%，与站头 30px 印章的 5px 圆角同比例

# 「纸」字形路径：64 网格、墨迹 48 居中、SemiBold。由 --glyph 重新提取。
GLYPH_PATH = (
    "M27.76,49.75L29.54,54.29C34.34,50.85 38.72,47.33 40.97,45.55L40.72,44.97C35.36,47.09 29.97,49.07 27."
    "76,49.75ZM28.09,11.67L28.09,17.38C31.17,17.38 32.58,17.38 32.58,17.38L32.58,14.36L33.34,14.36ZM31.50"
    ",15.62L28.09,15.62L28.09,47.84C28.09,48.96 27.84,49.37 26.31,50.51L29.51,55.01C30.44,54.39 31.56,52."
    "55 30.59,49.85L28.95,51.57L32.58,49.98L32.58,16.29ZM43.93,12.98L39.31,12.98C39.33,28.14 40.59,43.36 "
    "48.25,52.12C49.98,54.21 53.12,56.00 55.04,54.36C55.94,53.57 55.63,52.26 54.44,49.90L55.33,42.14L54.7"
    "2,42.01C54.06,43.97 53.16,46.24 52.55,47.41C52.14,48.27 51.76,48.30 51.18,47.63C44.82,41.21 43.26,25"
    ".51 43.93,12.98ZM53.90,12.62L49.06,8.00C44.93,10.06 36.82,13.07 30.53,14.65L30.73,15.46C37.66,14.93 "
    "45.81,13.68 50.97,12.54C52.32,13.10 53.34,13.08 53.90,12.62ZM51.20,25.25L48.65,28.83L31.64,28.83L31."
    "64,30.31L54.45,30.31C55.16,30.31 55.64,30.05 55.77,29.49C54.09,27.76 51.20,25.25 51.20,25.25ZM28.83,"
    "20.34L22.82,16.89C20.67,22.07 14.40,31.40 9.92,35.02C9.44,35.38 8.21,35.61 8.21,35.61L10.54,41.39C11"
    ".72,40.93 12.71,39.27 12.99,36.37L10.48,36.37L10.56,36.96C16.55,32.81 24.08,25.14 27.36,20.26L25.86,"
    "20.59C27.44,21.35 28.48,20.95 28.83,20.34ZM24.05,10.95L17.65,8.19C16.41,12.15 12.60,19.50 9.69,22.18"
    "C9.28,22.46 8.16,22.72 8.16,22.72L10.51,28.45C11.69,28.02 12.63,26.27 12.91,23.41L10.35,23.41L10.43,"
    "24.02C14.68,20.91 20.08,15.09 22.65,11.13L21.12,11.48C22.80,12.09 23.79,11.58 24.05,10.95ZM8.06,46.4"
    "1L10.43,52.64C10.99,52.46 11.50,51.97 11.70,51.34C18.51,48.06 23.39,45.30 26.68,43.31L26.53,42.68C19"
    ".11,44.43 11.36,45.93 8.06,46.41ZM8.96,35.86L10.90,40.68C17.50,38.33 23.23,35.80 26.30,34.47L26.20,3"
    "3.76C19.11,34.75 12.00,35.61 8.96,35.86ZM8.95,23.00L10.77,27.92C15.94,26.15 20.69,24.17 23.03,23.15L"
    "22.98,22.44C17.32,22.79 11.49,23.00 8.95,23.00Z"
)


# ---------------------------------------------------------------- 印章

def seal_svg(px: int = TILE, radius: float = TILE_RADIUS, ink_scale: float = 1.0) -> str:
    """印章：朱砂底 + 白色「纸」，带无障碍标题。

    radius 按 64 网格给，随尺寸等比缩放；ink_scale < 1 会把字形按中心整体缩小，
    大尺寸（180 的 iOS 图标）用得上——小图要满一点才看得清，大图要留白。
    """
    rx = radius * px / TILE
    glyph = (
        f'<path fill="#ffffff" stroke="#ffffff" stroke-width="{GLYPH_STROKE}" '
        f'stroke-linejoin="round" fill-rule="nonzero" d="{GLYPH_PATH}"/>'
    )
    if ink_scale != 1.0:
        t = TILE / 2
        glyph = (
            f'<g transform="translate({t} {t}) scale({ink_scale}) translate({-t} {-t})">'
            f'{glyph}</g>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {TILE} {TILE}" '
        f'width="{px}" height="{px}" role="img" aria-labelledby="seal-title">'
        f'<title id="seal-title">纸上</title>'
        f'<rect width="{TILE}" height="{TILE}" rx="{rx:.2f}" fill="{VERMILION}"/>'
        f"{glyph}</svg>"
    )


# ---------------------------------------------------------------- 截屏

def chrome_shot(html: Path, out: Path, width: int, height: int, scale: int) -> Path:
    """用 headless chrome 截固定尺寸的图，scale 倍超采样。"""
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        sys.exit("找不到 google-chrome / chromium，无法截屏")
    out.unlink(missing_ok=True)
    subprocess.run(
        [
            chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
            f"--force-device-scale-factor={scale}",
            f"--window-size={width},{height}",
            f"--screenshot={out}",
            html.resolve().as_uri(),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if not out.exists():
        sys.exit(f"截图失败：{out}")
    return out


# ---------------------------------------------------------------- 三份资产

def build_favicon() -> Path:
    out = STATIC_DIR / "favicon.svg"
    out.write_text(seal_svg(TILE) + "\n", encoding="utf-8")
    return out


def build_apple_touch_icon(scale: int = 4) -> Path:
    """满幅底色、不留透明边、不自己切圆角——iOS 会按自己的半径再切一次。"""
    from PIL import Image

    out = STATIC_DIR / "apple-touch-icon.png"
    px = 180
    svg = seal_svg(px, radius=0.0, ink_scale=0.80)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        html = tmp / "icon.html"
        html.write_text(
            "<!doctype html><meta charset=\"utf-8\">"
            f"<style>html,body{{margin:0;padding:0;background:{VERMILION};overflow:hidden}}"
            "svg{display:block}</style>" + svg,
            encoding="utf-8",
        )
        raw = chrome_shot(html, tmp / "icon.png", px, px, scale)
        im = Image.open(raw).convert("RGB")
        if im.size != (px * scale, px * scale):
            sys.exit(f"图标截屏尺寸异常：{im.size}")
        im.resize((px, px), Image.LANCZOS).save(out, optimize=True)
    return out


def build_og(scale: int = 2) -> Path:
    """1200×630：CSS 排好版后 2 倍截屏再缩回 1 倍，文字边缘最干净。"""
    from PIL import Image

    out = STATIC_DIR / "og-default.png"
    src = BRAND_DIR / "og-source.html"
    html_text = src.read_text(encoding="utf-8").replace("{{SEAL}}", seal_svg(58))
    if "{{SEAL}}" in html_text:
        sys.exit("og-source.html 里没有 {{SEAL}} 占位符")
    w, h = 1200, 630
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        html = tmp / "og.html"
        html.write_text(html_text, encoding="utf-8")
        raw = chrome_shot(html, tmp / "og.png", w, h, scale)
        im = Image.open(raw).convert("RGB")
        if im.size != (w * scale, h * scale):
            sys.exit(f"OG 截屏尺寸异常：{im.size}")
        im.resize((w, h), Image.LANCZOS).save(out, optimize=True)
    return out


# ---------------------------------------------------------------- 字形提取

def extract_glyph_path() -> str:
    """从 Noto Serif CJK SC SemiBold 取「纸」的轮廓，烘焙到 64 网格。"""
    try:
        import gi
        gi.require_version("Pango", "1.0")
        gi.require_version("PangoCairo", "1.0")
        from gi.repository import Pango, PangoCairo
        import cairo
    except (ImportError, ValueError):
        sys.exit("--glyph 需要 Pango + PangoCairo + pycairo；当前环境不具备")

    MOVE, LINE, CURVE = (
        cairo.PathDataType.MOVE_TO,
        cairo.PathDataType.LINE_TO,
        cairo.PathDataType.CURVE_TO,
    )
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 8, 8)
    cr = cairo.Context(surface)
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription("Noto Serif CJK SC")
    desc.set_absolute_size(1000 * Pango.SCALE)
    desc.set_weight(Pango.Weight.SEMIBOLD)
    layout.set_font_description(desc)
    layout.set_text("纸", -1)
    cr.new_path()
    PangoCairo.layout_path(cr, layout)
    items = list(cr.copy_path())

    xs = [v for _, pts in items for v in pts[::2]]
    ys = [v for _, pts in items for v in pts[1::2]]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    k = GLYPH_INK / max(x1 - x0, y1 - y0)
    ox = TILE / 2 - (x1 - x0) * k / 2 - x0 * k
    oy = TILE / 2 - (y1 - y0) * k / 2 - y0 * k

    def pt(x: float, y: float) -> str:
        return f"{x * k + ox:.2f},{y * k + oy:.2f}"

    out: list[str] = []
    for kind, pts in items:
        if kind == MOVE:
            out.append("M" + pt(pts[0], pts[1]))
        elif kind == LINE:
            out.append("L" + pt(pts[0], pts[1]))
        elif kind == CURVE:
            out.append("C" + " ".join(pt(pts[i], pts[i + 1]) for i in (0, 2, 4)))
        else:
            out.append("Z")
    return "".join(out)


def refresh_glyph_in_source() -> None:
    """把新提取的路径写回本文件（保持每行 100 字符，方便 diff）。"""
    path = extract_glyph_path()
    chunks = [path[i:i + 100] for i in range(0, len(path), 100)]
    literal = "\n".join(f'    "{c}"' for c in chunks)
    src = Path(__file__).resolve()
    text = src.read_text(encoding="utf-8")
    start = text.index("GLYPH_PATH = (") + len("GLYPH_PATH = (")
    end = text.index("\n)", start)
    src.write_text(text[:start] + "\n" + literal + text[end:], encoding="utf-8")
    print(f"字形已更新：{len(path)} 字符，{len(chunks)} 行")


# ---------------------------------------------------------------- main

def human(n: int) -> str:
    return f"{n / 1024:.1f} KB" if n >= 1024 else f"{n} B"


def main() -> None:
    ap = argparse.ArgumentParser(description="生成「纸上」品牌资产")
    ap.add_argument("--glyph", action="store_true", help="从字体重新提取「纸」字形")
    ap.add_argument("--only", choices=["favicon", "apple", "og"], help="只生成一份")
    args = ap.parse_args()

    if args.glyph:
        refresh_glyph_in_source()
        if not args.only:
            print("字形已换，继续重新生成资产…")

    jobs = {
        "favicon": lambda: build_favicon(),
        "apple": lambda: build_apple_touch_icon(),
        "og": lambda: build_og(),
    }
    for name, job in jobs.items():
        if args.only and args.only != name:
            continue
        out = job()
        print(f"{name:<8} {out.relative_to(STATIC_DIR.parent)}  {human(out.stat().st_size)}")


if __name__ == "__main__":
    main()