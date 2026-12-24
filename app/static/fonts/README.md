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
# 箭头 + 制表符方块。CJK 不在这份里，见下面「中文子集」那一节。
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

### 中文子集

`unifont-cjk-common-18.0.01.woff2` 是同一款字体的中文子集：**3780 个 cmap 映射 /
3781 个字形 / 99.2 KB**。没有它的时候，访客把「外观 → 字体」切成「等宽」只有
拉丁字母变成 Unifont，中文照样回落到系统黑体 —— 视觉上只变了一半。xzos.net
的中文也是走 Unifont 的（它自托管 `unifont-18.0.01-cjk-common.woff2`，103 536 B），
这里按同样的口径自己裁一份。

字符集取两者并集，共 **3780 字**：

| 来源 | 字数 | 说明 |
| --- | --- | --- |
| GB2312 一级字库 | 3755 | 区 16–55（`0xB0A1`–`0xD7F9`），覆盖现代中文绝大多数用法 |
| 本站实际用到的 CJK 字符 | 1102 | `data/preview-verify.db` 的 `posts` 表（`title` / `summary` / `content_md`）+ `app/templates/*.html` |
| 其中不在一级字库里的 | 25 | 中文标点 `、。《》「」（），：；？` 与生僻字 `叨扉斐昵浏渲瘾禅羲荞阱饸饹` |

体积口径：目标 < 250 KB，实测 99.2 KB，还有余量。若哪天文章变多把体积顶上去，
先砍「本站实际用到的字」这一项（保留 GB2312 一级），再考虑缩到 1000 个最常用字。

上游来源与许可同上面那节（同一个 `unifont-18.0.01.otf`，SIL OFL 1.1，
许可全文见 `OFL-Unifont.txt`）。

重新生成（需要 `fonttools` 与 `brotli`，在仓库根目录执行）：

```bash
curl -o /tmp/unifont-18.0.01.otf \
  'https://unifoundry.com/pub/unifont/unifont-18.0.01/font-builds/unifont-18.0.01.otf'

# 0. 上游 OTF 的 OS/2 ulUnicodeRange4 带了 bit 27（全局 bit 123），超出
#    OpenType 规范的 0–122 位。fontTools ≥ 4.69 的 --prune-unicode-ranges
#    会因此抛 ValueError: expected 0 <= int <= 122，先清掉这一位再裁。
python - <<'PY'
from fontTools.ttLib import TTFont
f = TTFont('/tmp/unifont-18.0.01.otf')
f['OS/2'].ulUnicodeRange4 &= ~(1 << 27)
f.save('/tmp/unifont-cjk-src.otf')
PY

# 1. 字符集 = GB2312 一级 ∪ 本站实际用到的 CJK 字符
python - <<'PY' > /tmp/cjk_unicodes.txt
import glob, sqlite3

def cjk(ch):
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF) or (0xF900 <= o <= 0xFAFF) \
        or (0xFE30 <= o <= 0xFE4F) or (0xFF00 <= o <= 0xFFEF)

chars = set()
con = sqlite3.connect('data/preview-verify.db')
for row in con.execute('select title, summary, content_md from posts'):
    for value in row:
        if value:
            chars |= {c for c in value if cjk(c)}
for path in glob.glob('app/templates/*.html'):
    chars |= {c for c in open(path, encoding='utf-8').read() if cjk(c)}
for hi in range(0xB0, 0xD8):        # GB2312 一级：区 16–55
    for lo in range(0xA1, 0xFF):    # 位 01–94
        try:
            chars.add(bytes([hi, lo]).decode('gb2312'))
        except UnicodeDecodeError:
            pass
print(','.join('U+%04X' % ord(c) for c in sorted(chars)))
PY

# 2. 裁子集
pyftsubset /tmp/unifont-cjk-src.otf \
  --unicodes-file=/tmp/cjk_unicodes.txt \
  --flavor=woff2 --layout-features='*' --no-hinting --desubroutinize \
  --output-file=unifont-cjk-common-18.0.01.woff2
```

验证（`3781 3780` 是字形数与 cmap 映射数）：

```bash
python -c "
from fontTools.ttLib import TTFont
f = TTFont('unifont-cjk-common-18.0.01.woff2')
print(f['name'].getDebugName(4), f['maxp'].numGlyphs, len(f.getBestCmap()))
for ch in '砚边文章的一':
    assert ord(ch) in f.getBestCmap(), ch
print('砚边文章的一 全覆盖')
"
```

两次裁出来的文件字节不完全一样（`head` 里的 `created` / `modified` 时间戳会被
fontTools 刷成当前时间），字形与 cmap 是一致的，比对时请用 cmap 而不是 sha256。

与拉丁那份的分工写在 `app/static/style.css` 的两条 `@font-face` 上：同族
`"Unifont"`，靠 `unicode-range` 切开 —— 拉丁那份管 `U+0000-036F` 等区段，
中文这份管 `U+2E80-9FFF, U+F900-FAFF, U+FE30-FE4F, U+FF00-FFEF`。
`unicode-range` 同时是浏览器的下载触发器：页面上没出现某段码位，对应文件
就不会被请求（纯英文页面只下 15.6 KB 的拉丁子集）。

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
