#!/usr/bin/env python3
"""「砚边」品牌资产构建脚本
=====================================================================
三份资产都从同一个字形、同一套色值生成，改一处就重新跑一次：

  app/static/favicon.svg           64 网格，朱砂圆角方块 + 白色「砚」
  app/static/apple-touch-icon.png  180×180，满幅朱砂（圆角交给 iOS 切）
  app/static/og-default.png        1200×630 社交分享图

字形来源：Noto Serif CJK SC SemiBold 的「砚」(U+7827)，已转成 path 烘焙进
64×64 网格（墨迹 48×48 居中）。SVG 里没有任何字体引用，离线也能渲染。
path 额外加了 0.9 单位的同色描边——16px 时衬线细笔画不到半像素，不补这一
点，左半边会糊成一片。

用法：
    python3 brand/build_brand.py          # 生成三份资产
    python3 brand/build_brand.py --glyph  # 从字体重新提取字形路径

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
# 源文件在仓库根的 brand/，产物写进 app/static/（不放 static 里是为了不把构建脚本公开出去）。
STATIC_DIR = BRAND_DIR.parent / "app" / "static"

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

# 「砚」字形路径：64 网格、墨迹 48 居中、SemiBold。由 --glyph 重新提取。
GLYPH_PATH = (
    "M45.65 35.06 41.92 34.55V51.03C41.92 52.86 42.48 53.48 45.34 53.48H49.11C54.83 53.48 56.00 53.0"
    "7 56.00 51.94C56.00 51.49 55.80 51.18 54.93 50.87L54.78 43.94H54.06C53.70 46.74 53.25 49.90 52."
    "94 50.67C52.79 51.18 52.63 51.28 52.23 51.28C51.77 51.33 50.59 51.38 49.01 51.38H45.70C44.32 51"
    ".38 44.17 51.18 44.17 50.52V36.23C45.08 36.13 45.59 35.67 45.65 35.06ZM43.60 17.72 39.52 17.26C"
    "39.47 33.73 40.09 45.82 24.78 53.68L25.45 54.65C42.02 46.84 41.62 34.75 41.87 19.04C43.04 18.94"
    " 43.50 18.38 43.60 17.72ZM31.06 9.66V39.09H31.36C32.54 39.09 33.25 38.43 33.25 38.22V12.31H49.4"
    "2V38.48H49.73C50.64 38.48 51.66 37.82 51.66 37.61V12.67C52.74 12.57 53.25 12.26 53.60 11.90L50."
    "44 9.35L49.22 10.98H33.86ZM15.60 52.10V28.38H16.21L14.38 27.51L13.36 29.35V53.02H13.71C14.78 53"
    ".02 15.60 52.30 15.60 52.10ZM22.74 28.38H23.25V50.41H23.56C24.32 50.41 25.45 49.85 25.50 49.60V"
    "30.37C26.52 30.16 27.38 29.81 27.74 29.40L24.22 26.70ZM24.43 45.47H14.48V47.00H24.43ZM24.37 28."
    "38H14.68V29.91H24.37ZM18.10 14.15V13.33H15.75C14.48 22.00 12.08 30.83 8.00 37.76L8.82 38.43C13."
    "76 31.59 16.62 23.18 18.10 14.15ZM25.50 10.27 23.46 12.82H8.51L8.92 14.35H28.05C28.76 14.35 29."
    "22 14.10 29.37 13.53C27.84 12.11 25.50 10.27 25.50 10.27Z"
)

# ---------------------------------------------------------------- 印章

def seal_svg(px: int = TILE, radius: float = TILE_RADIUS, ink_scale: float = 1.0) -> str:
    """印章：朱砂底 + 白色「砚」，带无障碍标题。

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
        f'<title id="seal-title">砚边</title>'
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
    layout.set_text("砚", -1)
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
    ap = argparse.ArgumentParser(description="生成「砚边」品牌资产")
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
        print(f"{name:<8} {out.relative_to(STATIC_DIR.parent.parent)}  {human(out.stat().st_size)}")


if __name__ == "__main__":
    main()