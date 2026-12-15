#!/usr/bin/env python3
"""生成社交分享卡用的中文字体子集（开发期工具，不参与运行时）。

为什么需要它
------------
python:3.12-slim 里没有任何中文字体，而一份完整的中文字体（思源 / Noto CJK）
是 30–60 MB —— 为了 1200×630 的标题图付这个体积不划算。这里把字体裁到
GB2312 全集（一级 3755 汉字 + 二级 3008 汉字 + 常用标点 + 可打印 ASCII），
体积能压到 1 MB 量级，直接提交进仓库，容器里不需要联网也不需要装系统字体。

用法
----
    python scripts/build_og_font.py --src <字体文件> --out app/static/fonts/og-title.otf

    # 可变字体（Noto CJK VF）取 600 字重
    python scripts/build_og_font.py --src /usr/share/fonts/google-noto-serif-cjk-vf-fonts/NotoSerifCJK-VF.ttc \
        --index 2 --weight 600 --out app/static/fonts/og-title.otf

    # 只保留最常见的一级字（体积更小，生僻标题会出现豆腐块）
    python scripts/build_og_font.py --src ... --level 1 --out app/static/fonts/og-title.otf

注意：需要 fontTools（仅构建期依赖，不在 requirements.txt 里）。产物请一并提交，
运行时不依赖 fontTools。

已知坑（fontTools 4.69）：对「先 subset 后的 CFF2 可变字体」调
`instantiateVariableFont` 会抛 `TypeError: 'NoneType' object is not iterable`
（instancer/__init__.py:872，subsetter 把 FDArray 里没用到的 private dict 项留成
None，converter 读回 None）。本脚本因此固定「先定字重、再取子集」的顺序。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

try:
    from fontTools import subset
    from fontTools.ttLib import TTCollection, TTFont
except ImportError:  # pragma: no cover - 构建机没装 fontTools
    sys.exit("需要 fontTools：pip install fonttools")


# 常用中文标点 / 全角符号：标题里出现频率很高，必须带上
PUNCTUATION = (
    "，。、；：？！“”‘’（）《》〈〉【】〔〕—…·～￥％＃＠＆＊＋－／＝｜＼＾"
    "「」『』【】〖〗〝〞﹏　·×÷±≤≥≠∞°′″€£¥©®™←→↑↓"
)


def gb2312_chars(level: int = 2) -> str:
    """GB2312 一级（3755 汉字）/ 一级+二级（6763 汉字）字符表。

    GB2312 一级：区 0xB0A1–0xD7F9，按拼音排序，常用字都在这里；
    二级：0xD8A1–0xF7FE，量少但覆盖人名地名里的生僻字。
    """
    ranges = [(0xB0, 0xD8)] if level <= 1 else [(0xB0, 0xD8), (0xD8, 0xF8)]
    chars: list[str] = []
    for start, end in ranges:
        for high in range(start, end):
            for low in range(0xA1, 0xFF):
                try:
                    chars.append(bytes([high, low]).decode("gb2312"))
                except UnicodeDecodeError:
                    continue
    return "".join(chars)


def charset(level: int = 2) -> str:
    ascii_chars = "".join(chr(code) for code in range(0x20, 0x7F))
    text = ascii_chars + gb2312_chars(level) + PUNCTUATION
    # 去重但保持顺序，fontTools 不在乎顺序，纯粹为了日志好读
    return "".join(dict.fromkeys(text))


def load_font(path: Path, index: int = 0) -> TTFont:
    if path.suffix.lower() in {".ttc", ".otc"}:
        collection = TTCollection(str(path), lazy=False)
        try:
            return collection.fonts[index]
        except IndexError:
            sys.exit(f"{path} 里只有 {len(collection.fonts)} 个 face，index={index} 越界")
    return TTFont(str(path))


def main() -> int:
    parser = argparse.ArgumentParser(description="生成分享卡用的中文字体子集")
    parser.add_argument("--src", required=True, help="源字体路径（.ttf/.otf/.ttc）")
    parser.add_argument("--out", required=True, help="输出路径（建议 .otf/.ttf）")
    parser.add_argument("--index", type=int, default=0, help="TTC 里的 face 序号")
    parser.add_argument(
        "--level", type=int, default=2, choices=[1, 2], help="1=GB2312 一级，2=一级+二级"
    )
    parser.add_argument(
        "--weight", type=int, default=0, help="可变字体字重（0 = 不实例化）"
    )
    args = parser.parse_args()

    src = Path(args.src)
    out = Path(args.out)
    text = charset(args.level)
    print(f"源字体：{src}（{src.stat().st_size / 1048576:.1f} MB，face {args.index}）")
    print(f"字符集：{len(text)} 个字符（GB2312 {'一级+二级' if args.level == 2 else '一级'} + ASCII + 标点）")

    started = time.perf_counter()
    font = load_font(src, args.index)

    # 先定字重再取子集：反过来会踩上面注释里的 fontTools 坑
    if args.weight:
        from fontTools.varLib import instancer

        try:
            font = instancer.instantiateVariableFont(font, {"wght": args.weight}, inplace=True)
            print(f"已实例化为 wght={args.weight} 的静态字体")
        except Exception as exc:  # pragma: no cover - 非可变字体 / 特殊字体
            print(f"实例化失败（{exc}），继续用原字体")

    options = subset.Options()
    options.name_IDs = ["*"]  # 保留字体名，方便 Pillow/FreeType 认出来
    options.notdef_outline = True  # 缺字时画出 .notdef 轮廓而不是空白
    options.hinting = False  # 分享卡是 1200×630 大字号，hinting 没用还占体积
    options.layout_features = ["*"]  # 保留竖排/避头尾等特性，中文排版更稳
    options.drop_tables += ["EBDT", "EBLC", "SVG "]  # 位图与彩色 SVG，卡片用不到

    subsetter = subset.Subsetter(options=options)
    subsetter.populate(text=text)
    subsetter.subset(font)

    out.parent.mkdir(parents=True, exist_ok=True)
    font.save(str(out))
    elapsed = time.perf_counter() - started
    size_mb = out.stat().st_size / 1048576
    print(f"字形数：{len(font.getGlyphOrder())}")
    print(f"输出：{out}（{size_mb:.2f} MB），耗时 {elapsed:.1f}s")
    if size_mb > 2:
        print("警告：超过 2 MB，建议降到 --level 1 或换更小的字体")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())