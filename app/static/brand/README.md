# 品牌资产源文件

这个目录只放源与构建脚本，产物写回 `app/static/` 根部（`base.html` 引用的就是那三个路径）。

| 产物 | 规格 | 用途 |
| --- | --- | --- |
| `../favicon.svg` | 64×64 viewBox，2.0 KB | 浏览器标签、书签 |
| `../apple-touch-icon.png` | 180×180，满幅无色边 | iOS 桌面图标 |
| `../og-default.png` | 1200×630，83 KB | 社交分享卡（og:image / twitter:image） |

`../favicon.ico` 是历史遗留的多尺寸位图，本次保持不变（`base.html` 里作为 `alternate icon` 兜底）。

## 标志

一个朱砂方块印章，里面是白色的「纸」。站头 `.brand__seal` 也是同一个东西
（30×30、圆角 5px、`var(--accent)` 底、白色衬线「纸」），所以 favicon 不是另造的
图形，而是它的同源放大版：圆角固定为边长 17%，与 5/30 一致。

色值取自 `app/static/style.css` 的 `:root`：

- 朱砂 `#b34527`（印章底）
- 纸白 `#fbf9f5` / 墨 `#1a1815` / 发丝线 `#e9e2d6`（OG 图用）

## 字形怎么来的

「纸」(U+7EB8) 取 **Noto Serif CJK SC SemiBold** 的轮廓，用 Pango/cairo 拿贝塞尔路径，
再烘焙到 64×64 网格（墨迹 48×48 居中）。SVG 里因此**没有任何字体引用**，不依赖
系统是否装了思源/PingFang，也不会有 FOUT。

两处刻意的处理：

1. **同色描边 0.9 单位**。衬线字的细笔画在 16px 下不足半像素，不补这一点，左半边
   「糹」会糊成一坨；补 0.9 之后 16px 仍能看出是个字，32px 以上又不会显胖。
2. **iOS 图标把墨迹缩到 0.8 倍**（`ink_scale`）。同一枚印章，小图标要满一点才看得清，
   180px 的图标要留白才不被圆角切到、也不显得挤。

## 重新生成

```bash
python3 app/static/brand/build_brand.py            # 三份一起重建
python3 app/static/brand/build_brand.py --only og  # 只重做分享图
python3 app/static/brand/build_brand.py --glyph    # 换字形（会回写本脚本里的路径常量）
```

依赖：`google-chrome`（截屏）、`Pillow`（缩放）；`--glyph` 另需 `Pango` + `cairo`。

OG 图不是手绘位图，而是 `og-source.html` 排好版后由 headless chrome 以 2 倍截屏、
再用 LANCZOS 缩回 1200×630 —— 文字边缘比 1 倍直出干净一档。改文案/字号/间距直接改
那个 HTML；`{{SEAL}}` 会被脚本替换成印章 SVG，别删。

## 自查清单

- `favicon.svg`：`<title>纸上</title>` + `role="img"`，无外部引用，16px 可辨。
- `apple-touch-icon.png`：180×180、RGB 无 alpha、四角满色（圆角交给 iOS）。
- `og-default.png`：正好 1200×630，< 300 KB；600px 缩略下主标题仍清楚。
- 三个文件 HTTP 200，`Content-Type` 分别为 `image/svg+xml` / `image/png`。