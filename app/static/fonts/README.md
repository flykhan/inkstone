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
