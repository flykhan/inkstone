# 字体说明

## 前台像素字体（NES 皮肤）

`press-start-2p-latin.woff2` 是从 **Press Start 2P**（SIL Open Font License 1.1）
裁出来的拉丁子集，只含 ASCII、Latin-1 补充、常用标点与符号，4.4 KB。
只在 `data-skin="nes"` 下通过 `--font-pixel` 引用；默认 `ink` 主题不会请求它。
许可全文见同目录 `OFL-PressStart2P.txt`。

重新生成（需要 `fonttools`）：

```bash
pyftsubset PressStart2P-Regular.ttf \
  --unicodes='U+0020-007E,U+00A0-00FF,U+2010-2027,U+2030-205E,U+20AC,U+2122,U+2190-2193,U+2212,U+25A0-25FF' \
  --flavor=woff2 --layout-features='*' --no-hinting --desubroutinize \
  --output-file=press-start-2p-latin.woff2
```

---

## 前台圆体（island 皮肤）

`nunito-latin-{500,700,900}-normal.woff2` 是从 **Nunito**（Vernon Adams / Cyreal，
SIL Open Font License 1.1）裁出来的拉丁子集，三个字重各约 13 KB
（500 = 13.4 KB / 700 = 13.2 KB / 900 = 13.6 KB），
共 258 个字形 / 209 个 cmap 映射，覆盖 ASCII、Latin-1 补充、常用标点与符号。
只在 `data-skin="island"` 下通过 `--font-rounded` 引用；默认 `ink` 与 `nes`
皮肤不会请求它。

字重 500 / 700 / 900 来自 **可变字体**（`wght` 轴 200–1000）的静态实例，
用 `fontTools.varLib.instancer` 先钉住 `wght` 再子集化——直接子集会带着整条
变化轴，体积翻倍且浏览器可能选错字重。
许可全文见同目录 `OFL-Nunito.txt`。

上游来源：Google Fonts CSS API 返回的 latin 子集
`https://fonts.gstatic.com/s/nunito/v32/XRXV3I6Li01BKofINeaB.woff2`
（三个字重共用同一个可变字体文件）。

重新生成（需要 `fonttools` 与 `brotli`）：

```bash
# 1. 取可变字体（Google 给的三档字重是同一个 URL，即整条 wght 轴）
curl -o /tmp/nunito-var.woff2 \
  'https://fonts.gstatic.com/s/nunito/v32/XRXV3I6Li01BKofINeaB.woff2'

# 2. 逐档钉住字重，得到静态实例
for w in 500 700 900; do
  python -m fontTools.varLib.instancer /tmp/nunito-var.woff2 \
    wght=$w -o /tmp/nunito-$w.ttf
done

# 3. 裁拉丁子集（与上面 Press Start 2P 的口径一致）
for w in 500 700 900; do
  pyftsubset /tmp/nunito-$w.ttf \
    --unicodes='U+0020-007E,U+00A0-00FF,U+2010-2027,U+2030-205E,U+20AC,U+2122,U+2190-2193,U+2212,U+25A0-25FF' \
    --flavor=woff2 --layout-features='*' --no-hinting --desubroutinize \
    --output-file=nunito-latin-$w-normal.woff2
done
```

验证字重与字形数：

```bash
python -c "
from fontTools.ttLib import TTFont
for w in (500,700,900):
    f = TTFont(f'nunito-latin-{w}-normal.woff2')
    print(w, f['name'].getDebugName(4), f['OS/2'].usWeightClass, f['maxp'].numGlyphs)
"
```

注意：实例化后 `name` 表的第 4/6 项仍继承上游可变字体的
`Nunito ExtraLight`（Google 上游本身就带这个名字），
实际字重以 `OS/2.usWeightClass` 为准（500 / 700 / 900）。
这里刻意保留原名：浏览器是靠 CSS 里的 `font-weight` 描述符挑字重，
不看 `name` 表，所以不影响渲染；改名反而会歪曲上游字体、也违背 OFL
「保留原作者声明」的要求。若哪天要用 `local()` 按名字匹配，需先改名。

---

## 前台终端字体（xzos 同款，字体切换用）

`unifont-latin-18.0.01.woff2` 是从 **GNU Unifont 18.0.01**（SIL Open Font
License 1.1 / GPLv2+ 字体嵌入例外 双许可，本项目取 OFL 1.1）裁出来的拉丁子集，
1490 个字形 / 15.6 KB，覆盖 U+0000–036F、U+2000–206F、U+20A0–20CF、
U+2100–214F、U+2190–21FF、U+2500–25FF（含制表符 ─ │ ┌ ┐ └ ┘ ├ ┤ ┬ ┴ ┼）
与 U+FFFD。只在访客把「外观 → 字体」切成「等宽」时通过 `--font-unifont`
引用，默认 `auto` 档一个字都不会下载。

为什么认这个版本：用户给的参考站 <https://xzos.net> 页脚写着
`Font: GNU Unifont 18.0.01`，它自托管的就是 18.0.01 的拉丁子集
（`https://xzos.net/fonts/unifont-18.0.01-latin.woff2`，15.7 KB）。
这里按同样的口径自己从上游重裁一份，来源可查、版本对得上。

上游来源（官方发布页，不是镜像）：

```
https://unifoundry.com/pub/unifont/unifont-18.0.01/font-builds/unifont-18.0.01.otf
```

许可全文见同目录 `OFL-Unifont.txt`（含上游 LICENSE.txt 的 OFL 1.1 原文与
字体版权行）。

重新生成（需要 `fonttools` 与 `brotli`）：

```bash
curl -o /tmp/unifont-18.0.01.otf \
  'https://unifoundry.com/pub/unifont/unifont-18.0.01/font-builds/unifont-18.0.01.otf'

# 口径与 xzos.net 的 latin 子集一致：拉丁 + 常用标点 + 货币 + 字母符号 +
# 箭头 + 制表符方块。CJK 不在里面 —— Unifont 全量 58911 字形 / 5.3 MB，
# 中文字形继续走系统字体回退，绝不为它打包。
pyftsubset /tmp/unifont-18.0.01.otf \
  --unicodes='U+0000-036F,U+2000-206F,U+20A0-20CF,U+2100-214F,U+2190-21FF,U+2500-25FF,U+FFFD' \
  --flavor=woff2 --layout-features='*' --no-hinting --desubroutinize \
  --output-file=unifont-latin-18.0.01.woff2
```

验证：

```bash
python -c "
from fontTools.ttLib import TTFont
f = TTFont('unifont-latin-18.0.01.woff2')
print(f['name'].getDebugName(4), f['maxp'].numGlyphs, len(f.getBestCmap()))
"
# Unifont 1490 1489
```

---

## 分享卡字体（og:image 用）

`og-title.otf` 是从 **文泉驿微米黑（WenQuanYi Micro Hei）** 裁出来的子集，
只含 GB2312 一级 + 二级汉字（6763 个）、可打印 ASCII 和常用中文标点，
共 12 572 个字形 / 1.12 MB。运行时不依赖 fontTools，也不联网。

## 为什么是子集

python:3.12-slim 里一个中文字体都没有；整包思源/Noto 是 30–60 MB，为了
1200×630 的标题图付这个体积不划算（对比：Pillow 装进镜像要 22 MB）。
裁到常用字集后 1.1 MB，直接进仓库，容器里不用装字体、不用下载。

## 为什么是微米黑而不是思源宋体

站头标题用的是衬线（Noto Serif CJK），卡片本来也想用衬线对齐品牌。实测：

| 字体 | 字集 | 子集体积 |
| --- | --- | --- |
| 文泉驿微米黑 | GB2312 一级+二级 6763 | **1.12 MB** |
| Noto Sans CJK SC | GB2312 一级 3755 | 1.47 MB |
| Noto Serif CJK SC | GB2312 一级 3755 | 2.18 MB |

前两个是静态字体，裁完就能用；Noto CJK 是**可变字体**（CFF2 + gvar），裁完
仍带着全部变化数据，衬线版 2.18 MB 已超过「二进制文件不超过 2 MB」的仓库红线，
所以没有提交。想要衬线效果的话，见下一节的 `OG_FONT_PATH`。

## 重新生成

```bash
# 默认：微米黑、GB2312 一级+二级
python scripts/build_og_font.py \
    --src /usr/share/fonts/wqy-microhei-fonts/wqy-microhei.ttc \
    --out app/static/fonts/og-title.otf

# 只保留一级字（3755），体积约 0.68 MB，生僻标题会出现豆腐块
python scripts/build_og_font.py --src ... --level 1 --out ...

# 换成衬线（需要 fontTools；产物 2.18 MB，请自行评估是否入库）
python scripts/build_og_font.py \
    --src /usr/share/fonts/google-noto-serif-cjk-vf-fonts/NotoSerifCJK-VF.ttc \
    --index 2 --weight 600 --level 1 --out /somewhere/og-title.otf
```

构建期需要 `pip install fonttools`（不在 `requirements.txt` 里）。

## 想用本机/自带的其他字体

不用改代码，设 `OG_FONT_PATH` 指过去即可（`.ttc` 默认取第 3 个 face，即简体中文）：

```bash
OG_FONT_PATH=/usr/share/fonts/google-noto-serif-cjk-vf-fonts/NotoSerifCJK-VF.ttc
```

路径不存在或 Pillow 缺失时，`/og/<slug>.png` 返回 404，文章页 `og:image`
退回正文首图——不会让整站 500。

## 许可

文泉驿微米黑以 **Apache License 2.0** 或 GPLv3+字体例外 双许可发布，本项目取
Apache-2.0，全文见 `LICENSE-wqy-microhei-Apache2.txt`。
子集化属于「修改」，因此保留了原字体的 name 记录（版权与许可字段）。
