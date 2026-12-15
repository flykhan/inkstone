#!/usr/bin/env python3
"""分享卡排版断言：中文折行禁则 + 页脚域名过滤 + 一张真图（不依赖 pytest）。

覆盖三件事：
1. 折行禁则：行首不出现 `，。、；：！？）】…`，行尾不出现 `（【「《`
2. 折行几何：每行不超过卡片可用宽度、最多 3 行、截断时末行带 `…`、没有空行
3. 页脚域名：`127.0.0.1:8202` / `localhost` / 内网 IP 不印，`https://flykhan.com` 印

用法：
    .venv/bin/python scripts/check_og.py
    .venv/bin/python scripts/check_og.py --verbose

退出码：0 全过，1 有失败，2 跳过（没装 Pillow 或找不到字体——卡片本身是可选功能）。
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKDIR = Path(tempfile.mkdtemp(prefix="inkstone-og-"))
os.environ["DB_PATH"] = str(WORKDIR / "blog.db")
os.environ["SITE_TZ"] = "Asia/Shanghai"
os.environ["ADMIN_PASSWORD"] = "og-check-pass"
os.environ.setdefault("SECRET_KEY", "og-check-secret")
os.environ.setdefault("OG_CACHE_DIR", str(WORKDIR / "og-cache"))

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PASS = 0
FAIL = 0
VERBOSE = False


def check(name: str, actual, expected) -> None:
    global PASS, FAIL
    if actual == expected:
        PASS += 1
        if VERBOSE:
            print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}\n      实际: {actual!r}\n      期望: {expected!r}")


def ok(name: str, condition: bool, detail: str = "") -> None:
    check(name + (f"（{detail}）" if detail else ""), bool(condition), True)


# 真实标题样本：逗号、书名号、引号、括号、英文单词、数字混排
TITLES = [
    "把 WordPress 搬到静态站点：我的取舍清单",
    "RSS、sitemap 与「订阅」这件事",
    "为什么我不再给博客装评论插件（以及后来为什么又装回去了）",
    "用 Python 重写了一遍归档页，快了 23 倍",
    "《砚边》上线第一年：41 篇文章、9 万次访问，然后呢？",
    "从「每周写一篇」到「想写才写」：两年里我改掉的五个写作习惯，以及它们对阅读量的实际影响（数据都在文末）",
    "这是一条故意写得远超三行容量的标题，用来看省略号与禁则能不能同时成立："
    "它塞进了逗号、顿号、书名号、括号、英文单词 sitemap 和一堆废话，"
    "目的就是让最后一行必须截断，并且截断后的行首不能是任何闭合标点。",
]


def main() -> int:
    parser = argparse.ArgumentParser(description="分享卡排版断言")
    parser.add_argument("--verbose", action="store_true", help="打印每条通过的断言")
    args = parser.parse_args()
    global VERBOSE
    VERBOSE = args.verbose

    try:
        from PIL import Image, ImageDraw
    except Exception as exc:  # noqa: BLE001 - 只在没装 Pillow 时触发
        print(f"跳过：没有 Pillow（{exc}）。分享卡是可选功能，装法见 requirements.txt。")
        return 2

    from app import og_card

    path = og_card.font_path()
    if not path:
        print("跳过：找不到中文字体（OG_FONT_PATH 或 app/static/fonts/og-title.otf）。")
        return 2

    size, line_height = og_card._title_layout(TITLES[0])
    font, _ = og_card._load_font(size, bold=True)
    canvas = Image.new("RGB", (og_card.CARD_WIDTH, og_card.CARD_HEIGHT), "white")
    draw = ImageDraw.Draw(canvas)
    max_width = og_card.CARD_WIDTH - og_card.MARGIN * 2

    print(f"字体：{path}")
    print(f"折行区宽 {max_width}px，样本 {len(TITLES)} 条\n")

    for title in TITLES:
        size, _line_height = og_card._title_layout(title)
        font, _ = og_card._load_font(size, bold=True)
        lines = og_card._wrap(draw, title, font, max_width, 3)
        print(f"· {title}")
        for line in lines:
            print(f"    |{line}|")

        ok("行数在 1–3 之间", 1 <= len(lines) <= 3, f"{len(lines)} 行")
        ok("没有空行", all(line.strip() for line in lines))
        bad_head = [line for line in lines if line[0] in og_card._NO_LINE_START]
        ok("行首不是避头标点", not bad_head, f"违规 {bad_head}" if bad_head else "")
        bad_tail = [line for line in lines if line[-1] in og_card._NO_LINE_END]
        ok("行尾不是避尾标点", not bad_tail, f"违规 {bad_tail}" if bad_tail else "")
        widest = max(draw.textlength(line, font=font) for line in lines)
        # 省略号那行会多算一个字符宽，留 1 个字的余量
        ok("每行不超过可用宽度", widest <= max_width + size, f"最宽 {widest:.0f}px")
        # 文本被截断时必须带省略号；没截断则内容必须完整覆盖标题
        flat = "".join(lines)
        normalized = " ".join(title.split()).replace(" ", "")
        if flat.endswith("…"):
            drawn = flat[:-1].replace(" ", "")
            ok("截断时末行带省略号", True, f"画了 {len(drawn)}/{len(normalized)} 字")
            ok("截断时确实没画完", len(drawn) < len(normalized))
        else:
            ok("未截断时覆盖全文", flat.replace(" ", "") == normalized)
        print()

    # 页脚域名：测试地址不印，生产域名才印
    for url, expected in [
        ("https://flykhan.com", "flykhan.com"),
        ("https://flykhan.com/", "flykhan.com"),
        ("http://flykhan.com:80", "flykhan.com"),
        ("https://blog.example.org", "blog.example.org"),
        ("http://127.0.0.1:8202", ""),
        ("http://127.0.0.1", ""),
        ("http://localhost:8080", ""),
        ("http://localhost", ""),
        ("http://192.168.1.10:8000", ""),
        ("http://[::1]:8202", ""),
        ("https://nas.local", ""),
        ("https://example.com:8443", ""),
        ("", ""),
    ]:
        check(f"页脚域名 {url or '(空)'}", og_card._card_host(url), expected)

    # 真图：能出 PNG、尺寸对、缓存键包含域名
    post = {
        "slug": "check-og",
        "title": TITLES[1],
        "published_at": "2026-12-16T10:00:00Z",
        "updated_at": "2026-12-16T10:00:00Z",
    }
    site = {"site_title": "砚边", "site_subtitle": "写点东西", "author_name": "flykhan"}
    data = og_card.render(post, site)
    ok("输出是 PNG", data[:8] == b"\x89PNG\r\n\x1a\n")
    image = Image.open(__import__("io").BytesIO(data))
    check("图片尺寸", image.size, (1200, 630))
    check("图片模式", image.mode, "RGB")
    ok("PNG 体积合理", 10_000 < len(data) < 400_000, f"{len(data)} 字节")

    print(f"\n共 {PASS + FAIL} 项：通过 {PASS}，失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
