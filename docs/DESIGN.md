# 「砚边」前台设计系统

本文是前台界面（`app/templates/*.html` + `app/static/style.css` + `app/static/app.js`）的维护规范。
所有 token 名称、类名、断点、状态类都取自当前代码，改样式前先在这里确认归属。

- token 唯一来源：`app/static/style.css` 第 1 节 `:root`、`[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]`、`[data-skin="island"]`、`[data-skin="island"][data-theme="dark"]`、`[data-skin="bubbletea"]`、`[data-skin="bubbletea"][data-theme="dark"]`
- 交互唯一来源：`app/static/app.js` 顶部注释列出的 1–10 号模块（另有 `1b. 版式 / 交互开关`、`4b. 窄屏目录抽屉`、`5.5 代码块按行拆分` 三个子模块）
- 后台 `/admin` 的界面已同步重设计；设置页从 2.13.0 起按 `?section=` 分区（见 §6「后台设置页的分区导航」与 [SPEC.md](../SPEC.md) §17.4）；后台页面先加载 `style.css` 再加载 `admin.css`，颜色与字体沿用这里的 token，`admin.css` 只负责后台专用布局

---

## 1. 设计基调

纸／墨／朱。暖白纸底、墨色正文、朱砂做强调色；衬线字体承担标题，无衬线承担正文与控件。
页面不用外部字体、图标库、CDN，图标一律内联 SVG（`aria-hidden="true" focusable="false"`）。

---

## 2. 颜色 token

浅色写在 `:root`，深色写在 `[data-theme="dark"]`；NES 皮肤的颜色、圆角与阴影写在 `[data-skin="nes"]`，NES 深色写在 `[data-skin="nes"][data-theme="dark"]`；海岛写在 `[data-skin="island"]` 与 `[data-skin="island"][data-theme="dark"]`；终端皮肤写在 `[data-skin="bubbletea"]` 与 `[data-skin="bubbletea"][data-theme="dark"]`。新增颜色时**八块一起补**——`scripts/check_tokens.py` 会逐个断言这些块存在且非空（`style.css` 8 块 + `highlight.css` 8 块 = 16 块），缺一块就失败，不会静默回落到 `:root`。

| token | 浅色 | 深色 | 用途 |
|---|---|---|---|
| `--bg` | `#fbf9f5` | `#131210` | 页面底色、输入框底 |
| `--bg-deep` | `#f4f0e7` | `#0f0e0c` | 封面/图片占位底 |
| `--surface` | `#ffffff` | `#1b1a17` | 卡片、按钮、面板 |
| `--surface-2` | `#f7f3ec` | `#221f1a` | 次级块、表头、代码块工具条底 |
| `--ink` | `#1a1815` | `#ece6da` | 正文、标题 |
| `--ink-2` | `#47423a` | `#c8c1b3` | 次级正文、摘要 |
| `--muted` | `#6f685c` | `#938b7d` | 元信息、时间、说明（与纸底 4.99:1，过 AA） |
| `--line` | `#e9e2d6` | `#2b2823` | 分隔线、卡片描边 |
| `--line-2` | `#d8cfbf` | `#3b372f` | 强描边、输入框、禁用态 |
| `--accent` | `#b34527` | `#e08a63` | 朱砂：链接、强调、焦点环 |
| `--accent-strong` | `#8d3319` | `#f0a684` | 链接 hover、行内 code 字色 |
| `--accent-soft` | `#f6eae2` | `rgba(224,138,99,.12)` | 高亮底、选中底、印章底 |
| `--pine` | `#3f6353` | `#8fb8a3` | 成功态（复制成功、ok 提示） |
| `--code-bg` | `#f5f1e8` | `#1f1d19` | 行内 code 与 pre |
| `--grain` | `rgba(26,24,21,.028)` | `rgba(236,230,218,.022)` | 背景纸纹点阵 |

背景由 `body` 两层叠加：顶部 `--accent-soft` 径向光晕 + `--grain` 22px 点阵。

### 实测对比度（WCAG 2.1）

| 组合 | 比值 | 判定 |
|---|---|---|
| 浅色 `--ink` / `--bg` | 16.85 | AAA |
| 浅色 `--ink-2` / `--bg` | 9.47 | AAA |
| 浅色 `--accent` / `--bg` | 5.26 | AA |
| 浅色 `--accent-strong` / `--bg` | 7.62 | AAA |
| 浅色 `--muted` / `--surface` | 4.50 | AA（刚好达标） |
| 浅色 `--muted` / `--bg` | 4.28 | **低于 AA 4.5**，目前用于 12–13px 元信息 |
| 深色 `--ink` / `--bg` | 15.06 | AAA |
| 深色 `--muted` / `--bg` | 5.55 | AA |
| 深色 `--accent` / `--bg` | 7.12 | AAA |
| 白字 / `--accent`（印章） | 5.53 | AA |

`--muted` 落在 `--bg` 上的那 0.22 差距是已知欠账：要么把浅色 `--muted` 提到 `#6f685d` 一档，要么只把 `--muted` 用在 `--surface` 上。改之前先确认 12px 元信息的观感，别顺手做成纯灰。

### 2.1 NES 像素皮肤

`data-skin="nes"` 复用同一套 token 名称，替换为 8-bit 色板与几何语言：

| token | NES 浅色 | NES 深色 | 说明 |
|---|---|---|---|
| `--bg` | `#f2efe4` | `#14161c` | 暖灰纸底 / 深蓝黑底 |
| `--surface` | `#fffdf4` | `#1c2029` | 卡片底 |
| `--surface-2` | `#e8e2d1` | `#262b36` | 次级块 |
| `--ink` | `#1c1e22` | `#f2efe4` | 正文 |
| `--ink-2` | `#383d43` | `#c9cdd5` | 次级正文 |
| `--muted` | `#595e64` | `#a3a9b3` | 元信息 |
| `--line` | `#c7c0ad` | `#353b49` | 分隔线 |
| `--line-2` | `#212529` | `#d7d3c7` | 强描边（像素边框主色） |
| `--accent` | `#a42a1b` | `#ff8573` | 强调 / 链接 |
| `--accent-strong` | `#7a1c11` | `#ffb2a3` | 强调 hover |
| `--accent-soft` | `#f3dcd4` | `rgba(231, 110, 85, 0.16)` | 选中底 |
| `--pine` | `#2f6b32` | `#9ed86b` | 成功态 |
| `--code-bg` | `#f8f3e3` | `#181b23` | 代码底 |
| `--on-accent` | `#fffdf4` | `#14161c` | 实心强调块上的字 |

NES 皮肤把四个圆角 token 归零、阴影换成 `4px 4px 0` / `6px 6px 0` 硬偏移；组件覆盖集中在 `style.css` 的「24b. NES 像素皮肤」、`highlight.css` 的 NES 代码配色与 `admin.css` 的「20. 外观菜单 / NES 像素皮肤」。

像素字体：`--font-pixel` 指向自托管的 Press Start 2P 拉丁子集（`/static/fonts/press-start-2p-latin.woff2`，4.4 KB，SIL OFL 1.1）。只在 NES 皮肤的短标签、日期、代码角标、kbd、按钮等处使用；中文继续走 `--font-sans` / `--font-serif`，不会缺字。默认 `ink` 皮肤没有任何元素引用 `--font-pixel`，浏览器不会请求这个字体。

### 2.2 海岛皮肤（`island`）

`data-skin="island"` 是第三套皮肤，外观菜单里写作「海岛 · 治愈系」。设计语言移植自
[animal-island-ui](https://github.com/guokaigdg/animal-island-ui)（动森风，MIT），一句话概括：
**暖奶油羊皮纸底 + 大地棕文字 + 薄荷青点缀，手感靠大圆角、3D 按键和纸纹做出来，不靠颜色对比**。

它是**照着设计规格用原生 CSS 重新实现的**，不打包上游的 React 组件，也不引入它的构建链。
波点墙纸、糖针、波浪分隔这些纯 CSS 纹理参考并改写了上游的对应样式（MIT 允许，保留署名即可，
署名写在 `style.css` 第 1 节与「24c. island 海岛皮肤」开头的注释里）。

#### 色板

| token | 海岛浅色 | 海岛深色 | 说明 |
|---|---|---|---|
| `--bg` | `#f8f8f0` | `#241f1a` | 页面底（奶油 / 暖褐） |
| `--bg-deep` | `#efe8d8` | `#1c1815` | 页脚底、封面占位 |
| `--surface` | `#f7f3df` | `#2e2822` | 羊皮纸卡片 |
| `--surface-2` | `#f4eddd` | `#3a322a` | 次级块、表头 |
| `--ink` | `#6b4a2a` | `#f4ecdc` | 大地棕正文 / 奶油正文 |
| `--ink-2` | `#6f5738` | `#ddcfb6` | 次级正文 |
| `--muted` | `#6b5636` | `#b8a88c` | 元信息、时间、说明 |
| `--line` | `#e2d9c6` | `#453b31` | 分隔线、卡片描边 |
| `--line-2` | `#c4b89e` | `#5c4f42` | 强描边、输入框、虚线分隔 |
| `--accent` | `#0e7368` | `#4fd8c9` | 链接、强调、焦点环（**压深后的青绿**，见下） |
| `--accent-strong` | `#0a5c54` | `#7ee6da` | 链接 hover、行内 code 字色 |
| `--accent-soft` | `rgba(25,200,185,.14)` | `rgba(79,216,201,.16)` | 薄荷青薄底、选中底 |
| `--pine` | `#39732f` | `#8ed07a` | 成功态（复制成功、ok 提示） |
| `--code-bg` | `#2b2118` | `#1b1713` | 代码底——**两套都是深棕**，浅色主题也不例外 |
| `--code-muted` | `#b09a80` | `#c8b39a` | 代码块工具条文字（不能复用 `--muted`） |
| `--on-accent` | `#ffffff` | `#1c1815` | 实心强调块上的字 |

另有 35 个 `--island-*` 装饰 token 只在 island 作用域内被引用，公共规则里出现就是 bug。
常用的几组：`--island-mint`（原始薄荷青 `#19c8b9`，只做装饰）、`--island-mint-soft` / `-hover` / `-active`、
`--island-brown`（上游正文棕 `#794f27`）、`--island-parchment` / `-cream` / `-panel`（三层纸色）、
`--island-shadow-btn` / `-input`（3D 按键与输入框的实心投影）、`--island-focus`（焦点黄 `#ffcc00`）、
`--island-dots-*`（波点）、`--island-ribbon-*`（燕尾飘带）、`--island-radius-pill`（50px）/ `-card`（20px）、
`--island-ease` / `--island-tap`（动效）。深色块里这些装饰色要**提亮**（薄荷青在深底上本来就够亮），
阴影则换成纯黑系才压得住。

#### 实测对比度（WCAG 2.1）

| 组合 | 浅色 | 深色 | 判定（浅 / 深） |
|---|---|---|---|
| `--ink` / `--bg` | 7.46 | 13.90 | AAA / AAA |
| `--ink-2` / `--bg` | 6.35 | 10.63 | AA / AAA |
| `--muted` / `--bg` | 6.54 | 7.01 | AA / AAA |
| `--accent` / `--bg` | 5.36 | 9.33 | AA / AAA |
| `--accent-strong` / `--bg` | 7.36 | 11.06 | AAA / AAA |
| `--pine` / `--bg` | 5.37 | 8.91 | AA / AAA |
| `--on-accent` / `--accent` | 5.72 | 10.08 | AA / AAA |
| 代码·关键字 / `--code-bg` | 9.00 | 11.37 | AAA / AAA |
| 代码·注释 / `--code-bg` | 6.80 | 8.80 | AA / AAA |
| 代码工具条 / `--code-bg` | 5.83 | 8.80 | AA / AAA |

深色那栏全部 AAA；浅色那栏普遍比 `ink` 低一档（大地棕本身就比墨色淡），但每一对都在 AA 以上。
最紧的是 `--accent` 5.36:1 与 `--pine` 5.37:1，离 4.5 只剩 0.86，改动这两个色值时先看一眼。

`--accent` / `--pine` 的口径是「文字色要在多种纸底上都达标」：`--bg` / `--surface` / `--surface-2` / `--bg-deep` 四种纸底都要过 4.5:1。2.13.0 之前只验了 `--bg`，于是 `--accent` `#0f7a6f` 在 `--bg-deep` 上只有 4.27:1、`--pine` `#3d7a32` 在 `--surface-2` 上只有 4.46:1——链接落在页脚或次级块上就掉到 AA 以下。两个值分别压深成 `#0e7368` / `#39732f` 后四种纸底全部 ≥5.0:1。

另有两处 island 的代码色在 2.13.0 校准过：`--hl-func` 原来与 `--hl-name` 同值（`#f4ecdc` / `#f8f2e6`），函数名只能靠字重区分，改成上游 CodeBlock 同款的 `#61afef`（6.66:1）/ `#7cc0f5`（9.09:1）；行内代码在打印时的字色原来会回落到奶油白 `--island-code-ink`，而打印时 `--code-bg` 被重钉成浅灰，实测只有 1.04:1，现在那条规则包在 `@media screen` 里，打印时交给 `--print-accent-strong`（9.73:1）。

#### 圆角、阴影与 3D 按键

四个圆角 token 全部放大：`--radius-xs` 8px、`--radius-sm` 12px、`--radius` 20px、`--radius-lg` 28px，
按钮与分页步进出额外走 `--island-radius-pill: 50px` 的正圆 pill。
阴影换成上游的暖褐柔影（`rgba(61,52,40,.06/.1)`），**卡片默认不挂阴影**——层次靠边框与纸色分层，
hover 只做 `translateY(-1px)`。

3D「游戏按键」只给主按钮 `.btn--primary`：奶油底 + 棕字 + `0 5px 0 0 var(--island-shadow-btn)` 的
实心堆叠阴影，`:hover` 抬到 6px、`:active` 落回 1px 并 `translateY(2px)`，按下去是真的「陷进去」。
上游的 primary 本来就不是「主色底 + 白字」，照抄才有按键手感。其余按钮只给柔和暖阴影。

#### 纹理

三处纯 CSS 纹理，全部不依赖图片文件：

- **波点墙纸**：`body` 上双层 `radial-gradient`，大点 28px 网格 + 小点 14px 网格错开 7px，
  再压一层极淡的同款避免整页同一密度；`.masthead` 用更实的 `--island-dots-*` 重画一遍。
- **燕尾飘带标题**：`.page-head__title` / `.section-head__title` 正面是亮绿圆角块，
  左右燕尾用 `::before` / `::after` + `clip-path` 画。燕尾刻意放进标题自己的 `padding` 区，
  **不把 `clip-path` 直接切在标题元素上**——标签页 / 搜索页的标题是用户内容，一切就切到文字了。
- **糖针（404）**：三层不同尺寸的 SVG data-URI 平铺（190×170 / 230×195 / 255×215，各自错位）叠出随机散落的糖针。
  另外 `.masthead::after` 是一段 12px 高的波浪 `mask`，整体左移一个波长无缝循环（`prefers-reduced-motion` 下停）。

#### 字体策略与代价

`--font-rounded` 是「自托管 Nunito 拉丁子集 + 系统圆体栈」的混合栈：

```
ui-rounded, "Nunito", "Hiragino Maru Gothic ProN", "Yuanti SC", "YouYuan",
"Hiragino Sans GB", "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC",
system-ui, sans-serif
```

`Nunito` 三个字重（500 / 700 / 900，各约 13 KB，共约 40 KB）以 `@font-face` 自托管在
`app/static/fonts/nunito-latin-{500,700,900}-normal.woff2`，`font-display: swap`，SIL OFL 1.1。
**只有 `[data-skin="island"]` 下的元素引用 `--font-rounded`**（`body` 与 `.admin-body` 两个入口，
加上 24c 第 2 节那一长串小字标签），`ink` / `nes` 皮肤一个字都不会下载。

代价要说清楚：**中文没有圆体**。中文字体就算裁到常用字集（GB2312），单字重也有 1.1 MB 上下
（分享卡用的微米黑子集就是 1.12 MB），而 Nunito 三个字重加起来才 40 KB；为四套皮肤之一付这个体积
不划算，所以中文一律回落到系统字体栈。Linux 上通常退成思源黑体方体，圆体风味主要靠拉丁字母、
数字和圆角 / 3D 按钮体现；macOS / Windows 上有 `Yuanti SC` / `YouYuan` 时中文才是圆的。
想改这个取舍，见 [BACKLOG](BACKLOG.md) 的「刻意不做」。

#### 组件覆盖清单

集中在 `style.css` 的「24c. island 海岛皮肤」（约 850 行），`highlight.css` 的两套 island 代码配色，
`admin.css` 的「外观菜单 / 海岛皮肤」与登录页。24c 内部按 18 组组织：

| 组 | 覆盖什么 |
|---|---|
| 1 | 底纹（双层波点）、选区（黄底深字 8.97:1）、标题圆体、焦点环换黄 |
| 2 | 小字标签组统一走 `--font-rounded`（nes 那组在这里是像素字体） |
| 3 | 品牌区印章 / 站名 |
| 4 | 顶栏、导航下划线（圆头粗线，用装饰薄荷青）、外观菜单 |
| 5 | 按钮：3D 游戏按键只给主按钮；分页页码是「幽灵正圆」 |
| 6 | 标签 / 状态 / 头像 |
| 7 | 报头：波点墙纸 + 会漂移的波浪分隔 |
| 8 | 精选 / 列表项 / 封面图 |
| 9 | 卡片组：默认不挂阴影，靠边框与纸色分层 |
| 10 | 归档 / 标签索引 |
| 11 | 搜索 / 输入：上游的 3D 输入框阴影；多行输入按 Input 延伸 |
| 12 | 文章页 |
| 13 | 正文排版：分隔线换棕色虚线、`kbd` 做成小键盘、图片圆角 |
| 14 | 灯箱 / 相关 / 评论 |
| 15 | 页脚 / 阅读进度条（薄荷青渐变）/ 回到顶部 |
| 16 | 命令面板 |
| 17 | 404：撒一把糖针彩蛋 |
| 18 | 燕尾飘带标题 |

#### 与上游的刻意偏离

上游只有浅色、只有 React 组件、且主色直接当文字色用。本项目照设计规格重做时有四处**有意**的不一样，
改这套皮肤前先看这里，别「顺手改回去」：

1. **薄荷青不能当文字 / 链接色**。上游主色 `#19c8b9` 压在本皮肤的奶油底上只有 1.72:1（对 `--bg-deep`）
   ～1.97:1（对 `--bg`），当文字色等于消失，连大字号都过不了 WCAG AA。所以 `--accent` 改用压深后的
   青绿 `#0e7368`（对 `--bg` 5.36:1，对四种纸底全部 ≥5.0:1），原始薄荷青保留成装饰色 `--island-mint`，
   只用于下划线、波浪、糖针、`404` 数字这类不承担阅读职责的地方。上游的成功绿 `#6fba2c`（2.25:1）
   同理压深成 `--pine: #39732f`。
2. **次级文字色压深**。上游的 `--ai-text-secondary: #9f927d` 在奶油底上只有 2.50–2.86:1，
   同样过不了 4.5:1，`--muted` / `--ink-2` 都往下压到了 AA 以上。
3. **深色是本项目自行扩展的**。上游全文没有 `prefers-color-scheme`，也没有暗色变体；
   `[data-skin="island"][data-theme="dark"]` 那套暖褐深底 + 奶油字 + 提亮薄荷青是自己配的，
   不代表上游设计。四套皮肤都支持浅色 / 深色，所以这一套必须存在。
4. **代码块恒为深棕底**。上游 CodeBlock 就是 `#2b2118`，本项目照搬：浅色主题的页面上代码块也是深的，
   语法高亮色因此是浅色系（`highlight.css` 里 island 那两套）。这也是为什么代码块工具条要单独一个
   `--code-muted`——`--muted` 是给浅色纸面配的，压不住深棕。打印时整套回落到 `print-*` 的深色墨值，
   不会把深棕底印到纸上。

### 2.3 终端皮肤（`bubbletea`）

`data-skin="bubbletea"` 是第四套皮肤，外观菜单里写作「终端 · Bubble Tea」，后台「设置 → 外观 → 主题皮肤」里写作「终端（Bubble Tea）」。设计语言移植自
[charmbracelet/bubbletea](https://github.com/charmbracelet/bubbletea)（Go 的 TUI 框架，MIT）的 examples 与配套库
[bubbles](https://github.com/charmbracelet/bubbles) v2 / [lipgloss](https://github.com/charmbracelet/lipgloss) / [tone](https://github.com/charmbracelet/tone)，
一句话概括：**等宽字体贯穿全站、方中带圆（6px）的面板 + 1.5px 硬边框、不用柔和阴影、底部永远有一条 key-hint 帮助条，动效是「跳变」不是缓动**。

它是**照着上游的渲染假设用原生 CSS 重新实现的**，不打包上游任何代码——上游是终端框架，没有「网页主题」这回事，
下面这些值是把它的排版约定翻译成 CSS 的结果。四条硬规则决定了本皮肤的写法：

1. 终端里 1 列 = 1 个字符，所以字体必须等宽，连标题、按钮、导航都不例外（`--font-term`）。
2. 面板「方中带圆」：圆角只给到 6px，刚好够模拟 lipgloss 的 `╭╮╰╯`；再大就不是终端了。
3. 终端是「跳变」不是缓动：`--bt-ease: steps(1, end)`，所有 transition 硬切。
4. **深色才是主面貌**：经典终端（Pepper 底）是这套皮肤的设计原点，浅色是它的「反相」版本，不是另一个设计。

#### 色板

配色取自 **charmbracelet/tone**（Charm™ 官方配色系统，Apache-2.0，`Copyright 2020-2026 Charmbracelet, Inc.`）。
中性色是 12 级一条带轻微紫调的色带（不是纯灰）：

| 档 | token | 值 | 档 | token | 值 |
|---|---|---|---|---|---|
| 1 | `--bt-pepper` | `#201f26` | 7 | `--bt-steam` | `#a2a0ad` |
| 2 | `--bt-bbq` | `#2d2c36` | 8 | `--bt-smoke` | `#bfbcc8` |
| 3 | `--bt-char` | `#3a3943` | 9 | `--bt-steep` | `#d6d3dc` |
| 4 | `--bt-iron` | `#4d4c57` | 10 | `--bt-sash` | `#ecebf0` |
| 5 | `--bt-oyster` | `#605f6b` | 11 | `--bt-salt` | `#f7f6fb` |
| 6 | `--bt-squid` | `#858392` | 12 | `--bt-soda` | `#f1f0f5` |

Charple ramp 五档（darkest → lightest）：`--bt-jelly` `#4a30d9` → `--bt-darple` `#5b40ec` → `--bt-charple` `#6b50ff` →
`--bt-larple` `#7b62ff` → `--bt-hazy` `#8b75ff`。状态色：`--bt-julep` `#00ffb2`、`--bt-turtle` `#0adcd9`、
`--bt-mustard` `#f5ef34`、`--bt-cherry` `#ff388b`、`--bt-pickle` `#00a475`、`--bt-pom` `#ab2454`。
另有渐变端点（`--bt-grad-a/b`、`--bt-prog-a/b/solid/empty`）、反色标题块（`--bt-title-bg/fg`）、
选中行反色（`--bt-sel-fg/bg`）、`--bt-ease`，以及本站自加的 `--bt-shadow` / `--bt-scan`，合计 **36 个 `--bt-*`**。

纸墨映射（`--bt-*` 是上游原值，`--bg` / `--accent` 这些是本项目的文字安全值，两者分工不同，不要互相覆盖）：

| token | 终端浅色 | 终端深色 | 说明 |
|---|---|---|---|
| `--bg` | `#f7f6fb`（Salt） | `#201f26`（Pepper） | 页面底（浅色终端 / **经典终端**） |
| `--bg-deep` | `#f1f0f5` | `#1a1920` | 页脚底、比面板更底层的一块 |
| `--surface` | `#ecebf0` | `#2d2c36` | 卡片、面板 |
| `--surface-2` | `#d6d3dc` | `#3a3943` | 次级块、表头 |
| `--ink` | `#201f26` | `#f7f6fb` | 正文 |
| `--ink-2` | `#3a3943` | `#d6d3dc` | 次级正文 |
| `--muted` | `#5a5965` | `#a6a4b0` | 元信息、帮助条文字 |
| `--line` | `#bfbcc8` | `#5c5c5c` | 分隔线、1.5px 硬边框 |
| `--line-2` | `#d6d3dc` | `#3c3c3c` | 强描边、输入框 |
| `--accent` | `#5741cf` | `#b397ff` | 链接、强调、焦点环（**为过 AA 调过**，见下） |
| `--accent-strong` | `#4a30d9` | `#b3a4ff` | 链接 hover、行内 code 字色 |
| `--accent-soft` | `rgba(107,80,255,.12)` | `rgba(139,117,255,.16)` | 选中底 |
| `--pine` | `#00784f` | `#00ffb2` | 成功态（复制成功、ok 提示） |
| `--code-bg` | `#201f26` | `#17161c` | 代码底——**两套都是深底** |
| `--code-muted` | `#a2a0ad` | `#b0aeb8` | 代码块工具条文字、行号 |
| `--on-accent` | `#ffffff` | `#1a1920` | 实心强调块上的字 |

#### 实测对比度（WCAG 2.1）

| 组合 | 浅色 | 深色 | 判定（浅 / 深） |
|---|---|---|---|
| `--ink` / `--bg` | 15.19 | 15.19 | AAA / AAA |
| `--ink` / `--surface` | 13.78 | 12.81 | AAA / AAA |
| `--ink-2` / `--bg` | 10.58 | 11.06 | AAA / AAA |
| `--muted` / `--bg` | 6.40 | 6.66 | AA / AA |
| `--muted` / `--surface-2` | 4.66 | 4.64 | AA / AA |
| `--accent` / `--bg` | 6.38 | 6.84 | AA / AA |
| `--accent-strong` / `--bg` | 7.19 | 7.52 | AAA / AAA |
| `--pine` / `--bg` | 5.14 | 12.41 | AA / AAA |
| `--on-accent` / `--accent` | 6.86 | 7.30 | AA / AA |
| 代码·关键字 / `--code-bg` | 9.53 | 13.39 | AAA / AAA |
| 代码·注释 / `--code-bg` | 6.35 | 9.63 | AA / AAA |
| 代码工具条 / `--code-bg` | 6.35 | 8.21 | AA / AAA |

最紧的是 `--muted` 压在 `--surface-2` 上（4.66 / 4.64:1），离 4.5 只剩 0.14。

#### 圆角、边框与阴影

四个圆角 token 收到「方中带圆」：`--radius-xs` 4px、`--radius-sm` 6px、`--radius` 6px、`--radius-lg` 8px。
面板统一 `1.5px solid var(--line)` 硬边框，**不用柔和阴影**：`--shadow-1` / `--shadow-2` 换成 `0 2px 0 0` / `0 4px 0 0`
的硬偏移（颜色 `--bt-shadow`），hover 是 `translate(-1px,-1px)` + `3px 3px 0 0` 的位移，按下时落回原位——
手感像按下一个终端按键，不是浮起来。底纹也没有纸纹：换成 1px 线 / 5px 周期的极淡横向扫描线（`--bt-scan`）。

#### 标志性细节

- **底部 key-hint 帮助条**：终端应用底部永远有一条状态行。纯 CSS 画在 `body.page::before` / `::after` 上
  （不往 `base.html` 加节点），左边是状态文字「就绪」（文章页是「就绪 • 正文」），右边是
  `[/] 搜索 • [esc] 关闭 • [↑/↓] 选择 • [enter] 打开`，用 ` • ` 分隔（bubbles/help 的 `ShortSeparator`）。
  挂在 `.page` 上而不是裸 `body`，否则会跑到后台页面底部去。一个伪元素只能承载一种颜色，所以键名与描述同色。
  窄屏（<700px）只留 `[/] 搜索`。提示里只列真实存在的快捷键。
- **`>` 游标**：报头提示符、搜索框、命令面板的当前项都用 `content: "> "` 表示「光标在这里」。
- **`## ` / `### ` 标题前缀**：`.side-card__title`、`.toc__title`、`.prose h2` / `h3` 前面贴 `## ` / `### `，
  颜色 `--accent`——终端里没有字号层级，层级靠字符数表达。
- **`█` / `░` 块状阅读进度条**：填充用 `mask-image: repeating-linear-gradient(90deg, … 0 5px, transparent 5px 7px)`
  把渐变条切成 5px 方块 + 2px 间隙，空槽由 `.site-main::before` 画一条同周期的虚线轨道（`--bt-prog-empty`）。
  标签权重条同理。
- **` • ` 元信息分隔**：日期、阅读时长、标签之间的分隔符统一是 ` • `（不是 `·`），与帮助条一致。
- **渐变进度条**：`linear-gradient(90deg, var(--accent), var(--bt-grad-b))`，端点取自 bubbles 的 `progress` 组件。
- **跳变式动效**：所有 transition 走 `--bt-ease: steps(1, end)`，0.12–0.16s，观感是「硬切」。
- **反色标题块 / 选中行**：`--bt-title-bg/fg`、`--bt-sel-fg/bg` 是 ANSI 62/230 与 229/57 的近似值。

#### 字体策略

`--font-term` 是系统等宽栈，**不新增任何字体文件**：

```
ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "DejaVu Sans Mono",
"Liberation Mono", "Noto Sans Mono CJK SC", "Sarasa Mono SC", monospace
```

中文没有等宽字体可裁（理由同 §2.2：裁到 GB2312 单字重也有 1.1 MB 上下）。缺等宽 CJK 字体时浏览器会回落到
系统 CJK 字体，**那本来就是终端渲染中文的样子**——终端里中文本来就是双宽、与拉丁字母不齐。
代价是 `█` / `─` / `│` 这类制表符在中文段落里对不齐，所以它们只用在纯拉丁 / 数字的场合（进度条、权重条、角标）。
默认 `ink` 皮肤不引用 `--font-term`，不会因此多任何一个字体请求。

#### 组件覆盖清单

集中在 `style.css` 的「24d. bubbletea 终端皮肤」（约 1140 行）、`highlight.css` 的两套终端代码配色、
`admin.css` 的「21. 终端皮肤（Bubble Tea）覆盖」与登录页。24d 内部按 17 组组织：

| 组 | 覆盖什么 |
|---|---|
| 1 | 字体 / 底纹（横向扫描线）/ 选区 / 虚线焦点环 / 底部帮助条 |
| 2 | 小字标签组统一走 `--font-term`（nes 那组是像素字体、island 是圆体） |
| 3 | 品牌区印章做成 `[砚]` 的终端方块 |
| 4 | 顶栏 / 导航 / 外观菜单 |
| 5 | 按钮：1.5px 硬边框 + 硬偏移阴影，按下去「陷」一格 |
| 6 | 标签 / 状态 / 头像 |
| 7 | 报头：终端面板 + `> ` 提示符 + 闪烁光标 |
| 8 | 精选 / 列表项 / 封面图 |
| 9 | 卡片组：硬边框分层，不用柔和阴影 |
| 10 | 归档 / 标签索引 |
| 11 | 搜索框 / 输入框：终端输入行，`> ` 提示符 + 块状光标 |
| 12 | 文章页 |
| 13 | 正文排版：`## ` / `### ` 标题前缀、等宽表格、`█` 引用条 |
| 14 | 灯箱 / 相关 / 评论 |
| 15 | 页脚 / `████░░░░` 块状进度条 / 回到顶部 |
| 16 | 命令面板：`> ` 游标 + 反色选中行 |
| 17 | 404 / 站点统计 |

24d 末尾另挂了两节与皮肤无关的规则：第 18 节「代码行号」与第 19 节「窄屏：帮助条只留搜索」。
代码高亮在 `highlight.css`：`--hl-keyword` 青色、`--hl-string` 薄荷绿、`--hl-number` 芥末黄、
`--hl-comment` 灰紫、`--hl-builtin` 天蓝 `#4fbefe`、`--hl-error` 亮粉，深色主题把中间调（注释 / 运算符 / 标点）整体提亮一档。

#### 与上游的刻意偏离

上游没有网页主题，本项目照它的渲染假设重做时有五处**有意**的不一样，改这套皮肤前先看这里：

1. **`--accent` 是为过 AA 调过的版本，不是 CharmTone 原值**。上游 `--bt-charple` `#6b50ff` 压在本皮肤的
   `--surface-2` `#d6d3dc` 上只有 3.37:1（深色用 `--bt-hazy` `#8b75ff`，压 `--surface-2` 3.30:1、压 `--surface` 3.99:1），
   当文字 / 链接色用不了。浅色压深成 `#5741cf`、深色提亮成 `#b397ff` 后，四种纸底全部 ≥4.64:1。
   **上游原值保留作 `--bt-charple` / `--bt-hazy`，只用于语法高亮与装饰**，两者分工不同，不要互相覆盖。
2. **上游大量颜色本身不达 AA，我们全部调到达标**。中性色 `--bt-oyster` `#605f6b` 压在 Steep 上只有 4.25:1
   （上游规格文档 §7.2 修正到 `#9a9a9a`，那个值压 Char 又只有 4.04:1，本站再提一档到 `#a6a4b0`）；
   状态色 `--bt-julep` `#00ffb2` / `--bt-pickle` `#00a475` 压浅底也过不了 4.5:1。做法是把它们当**装饰色**用，
   文字色一律另配压深 / 提亮的版本（`--muted` / `--pine` / `--accent`），四套皮肤 × 明暗的全部文字色都由
   `check_tokens.py` 逐对断言。
3. **代码块面板两套主题下都是深的**（`#201f26` / `#17161c`），语法高亮色因此都是浅色系——终端里代码面板常态就是深的。
   打印时会回落到 `print-*` 的深色墨值，不会把深底印到纸上。
4. **中文回落到系统 CJK 字体**，不为其新增字体文件（理由与代价见「字体策略」）。
5. **`‹ 1/3 ›` 分页与 `=` 分隔线没有实现**：这两样在 bubbletea 的 examples 里并不存在（它们来自别处的 TUI 风格图），
   照实际 examples 重做就不该凭空造出来。分页仍是普通页码，分隔线仍是 `1.5px solid var(--line)`。

---

## 3. 字体与字阶

### 字体栈

| token | 值 | 用在哪 |
|---|---|---|
| `--font-sans` | `-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif` | 正文、控件、导航 |
| `--font-serif` | `"Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", "Noto Serif SC", "Iowan Old Style", Palatino, Georgia, serif` | 标题、印章、引言、数字 |
| `--font-mono` | `ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace` | 代码、时间戳、kbd |

### 字号层级

| 场景 | 字号 | 行高 | 说明 |
|---|---|---|---|
| 正文默认 | `1rem`（`--fs-base`） | 1.78 | `body`；`prose` 里改用下一行 |
| 文章正文 | `1.0625rem` | 1.92（移动 1.88） | `.prose`（写的是字面量，`--fs-lg` 同值但没被引用） |
| 大标题（首页报头） | `clamp(1.75rem, 4.2vw, 2.875rem)` | 1.36 | `.masthead__title` |
| 内页标题 | `clamp(1.75rem, 4vw, 2.5rem)` | 1.3 | `.page-head__title` |
| 文章标题 | `clamp(1.75rem, 4.6vw, 2.75rem)` | 1.32 | `.article__title`；移动端固定 1.625rem |
| 精选标题 | `clamp(1.5rem, 2.8vw, 1.9375rem)` | 1.4 | `.feature__title` |
| 正文 h2 | `1.4375rem` | 1.32 | 带下边框 + 左侧朱点（<700px 隐藏圆点） |
| 正文 h3 | `1.1875rem` | 1.32 | |
| 正文 h4 | `1.0625rem` | 1.32 | |
| 列表标题 | `1.25rem` | 1.45 | `.entry__title` |
| 小节标题 | `1.0625rem` | — | `.section-head__title`、`.side-card__name` |
| 小号正文 | `0.9375rem` | 1.78 | 摘要、按钮、输入框、导航 |
| 说明文字 | `var(--fs-sm)`（13px） | 1.7 | 元信息说明、表单标签 |
| 元信息 | `var(--fs-xs)`（12px） | — | 日期、标签、eyebrow |
| 最小字 | `0.6875rem`（11px） | — | mono 时间、kbd、命令面板脚注 |
| 站名 | `1.25rem` | 1.15 | `.brand__name`（衬线） |
| 404 数字 | `clamp(5rem, 18vw, 10rem)` | 1 | 衬线、`--line-2` |

字重只用 400 / 500 / 600，标题统一 600，不引 700+。

---

## 4. 间距、圆角、阴影、动效

### 间距

没有独立的 spacing token，全站按 rem 阶梯取值。新增样式从这张表里挑，别造中间值。

| 值 | 典型用途 |
|---|---|
| `0.25rem` | 图标与文字、`.dot` 两侧、meta 内部 gap |
| `0.35–0.45rem` | 标签间隙、字段标签与输入框 |
| `0.5–0.75rem` | 段落间距、按钮内上下、卡片标题下 |
| `1rem` | 栅格小间隙、卡片内文字块 |
| `1.25rem` | 侧栏卡片之间、表单块之间 |
| `1.5rem` | 列表条目上下内边距、精选内部分隔 |
| `1.75–2rem` | 正文块间距、页头下留白 |
| `2.4em` | 正文 h2/h3 上边距（按字号缩放） |
| `clamp(2.5rem, 6vw, 4rem)` | 内页首屏上留白（`.page-shell`） |
| `clamp(3rem, 8vw, 5.5rem)` | 主体底部留白（`.site-main`） |

### 圆角

| token | 值 | 用途 |
|---|---|---|
| `--radius-xs` | 4px | 行内 code、kbd、焦点环、日期块 |
| `--radius-sm` | 8px | 按钮、输入框、封面缩略图、返回顶部 |
| `--radius` | 12px | 卡片、精选封面、评论表单、空状态、代码块 |
| `--radius-lg` | 18px | 命令面板 |
| `999px` | 胶囊 | `.chip` |
| `50%` | 圆 | 头像、印章圆点 |

### 阴影

| token | 值 | 用途 |
|---|---|---|
| `--shadow-1` | `0 1px 2px rgba(26,24,21,.05)` | 侧栏卡片、搜索框、关于卡、返回顶部 |
| `--shadow-2` | `0 2px 4px rgba(26,24,21,.04), 0 14px 32px -18px rgba(26,24,21,.28)` | 上下篇链接 hover 抬升（`translateY(-2px)`） |
| 命令面板 | `0 32px 80px -24px rgba(20,18,16,.5)` | `.cmdk` 单独写死 |

深色下 `--shadow-1` / `--shadow-2` 换成纯黑版本，透明度上调。

### 动效

统一缓动 `--ease: cubic-bezier(0.22, 0.68, 0.32, 1)`。

| 时长 | 用在哪 |
|---|---|
| 0.16–0.18s | 颜色、边框、背景切换 |
| 0.22–0.28s | 下划线展开、箭头位移 |
| 0.5s | 封面图 hover 缩放（`scale(1.03)` / `1.04`） |

只动 `color` / `background-color` / `border-color` / `transform` / `opacity`，不动 `width`、`height`、`top`。

---

## 5. 布局与断点

| token | 值 | 说明 |
|---|---|---|
| `--shell` | 1120px | 内容最大宽度 |
| `.shell` 内边距 | `clamp(1.125rem, 4vw, 2rem)` | 左右 |
| `--reading` | 680px | 正文与文章头最大宽度（17px 字号下约 38–40 字/行） |
| `--header-h` | 68px | 页头高度、吸顶偏移、锚点滚动补偿 |

断点是三个 `min-width` 加一个移动端覆盖：700、960、1100px 递增，`@media (max-width: 699px)` 处理窄屏。

| 断点 | 变化 |
|---|---|
| `< 700px` | 页头折成两行：品牌与操作同行、导航整行横向滚动（隐藏滚动条，隐藏 RSS 按钮）；隐藏 `.entry__views`；分页换行且页码独占一行；归档月份改单列；标签索引隐藏权重条；正文 h2 圆点隐藏；正文表格改块级横向滚动；触控目标补到 40px（图标按钮/页码/chip/页脚链接）；`background-attachment` 回落 scroll、页头 blur 降到 8px |
| `≥ 700px` | `.brand__sub` 显示；列表条目变两栏（正文 + 148px 封面）；精选变两栏（正文 1fr / 260px 封面）；页脚三栏；关于页两栏；命令面板 kbd 提示显示 |
| `≥ 960px` | 首页变两栏：主栏 + 288px 侧栏，侧栏 `position: sticky; top: calc(var(--header-h) + 2rem)` |
| `≥ 1100px` | 文章页两栏：正文 + 232px 目录，间距 3rem，整体限宽 `calc(var(--reading) + 232px + 3rem)`；`.article__aside` 显示（sticky 侧栏）。**目录从 2.13.0 起在窄屏也有**：`< 1100px` 时同一个 `.article__aside` 变成底部抽屉，触发器是右下角 FAB「目录」（`.toc-fab`，贴在 `.to-top` 正上方），遮罩 `.toc-scrim`；无 JS 时退成正文流里的内联目录。两套逻辑互斥，见 §6 组件清单的「窄屏目录」一行 |

`html` 上设 `scroll-behavior: smooth` 与 `scroll-padding-top: calc(var(--header-h) + 24px)`，锚点跳转不会被吸顶页头盖住。正文 h2/h3 另加 `scroll-margin-top` 同一个补偿值。

打印：`@media print` 隐藏页头、页脚、目录、评论、轨迹条、命令面板、进度条、底部浮动控件，正文转纯黑。

### 5.1 版式 / 内容 / Vim 按键开关

文章页的正文排布由 `<html>` 上的四个属性控制。其中**管排布与侧栏的两个只在 `≥1100px` 生效**：窄屏本来就是单栏，
而且窄屏的 `#post-aside` 是被 `@media (max-width: 1099.98px)` 改造成 FAB 底部抽屉的（§5 断点表、§6「窄屏目录」），
在这里动它等于把手机上的目录一起杀掉。评论区显隐（`data-show-comments`）与 Vim 键（`data-vim-keys`）不受宽度约束。

| `<html>` 属性 | 取值 | 作用 |
|---|---|---|
| `data-layout-width` | `narrow`（620px）/ `normal`（680px，默认）/ `wide`（780px） | 只重定义**文章页**的 `--reading`。不挂 `html` 上：`--reading` 还被 `.about__body` / `.about-page` 引用，挂上去会把关于页一起改宽，那不是「正文宽度」该管的事。宽档只放宽正文，目录栏仍固定 232px |
| `data-layout-toc` | `1`（默认）/ `0` | 宽屏章节侧栏显隐。`0` 时三条规则必须成套：藏 `#post-aside`、`.article__layout` 退回单栏、`.article-wrap` 收窄回 `var(--reading)` —— 少第三条正文栏会被拉宽到 960px，行长爆掉 |
| `data-show-comments` | `1`（默认）/ `0` | 文章页评论区显隐（`html[data-show-comments="0"] .comments { display: none }`）。用属性选择器提特异性压过 `.comments` 自身规则；不做 `visibility` / 高度过渡，评论块可能很长，留着空高度比直接收掉更糟 |
| `data-vim-keys` | `0`（默认）/ `1` | Vim 键绑定开关，见 §6「交互到底做了什么」⑩ |

默认值（`center` / `normal` / `1` / `0`）下这些规则一条都不生效，所以没开 JS、没存偏好的读者看到的排版与改动前逐像素一致。

---

## 6. 组件清单

类名遵循 `block__element` 与 `block--modifier`，状态用 `is-*`。下表按页面从外到内排列。

| 组件 | 根类 | 关键元素 | 修饰 / 状态 | 模板或来源 |
|---|---|---|---|---|
| 骨架 | `.shell` | — | — | base.html |
| 页头 | `.topbar` | `__inner` | `.is-stuck`（滚动 > 8px 时加边框与实底） | base.html + app.js ② |
| 品牌 | `.brand` | `__seal` `__text` `__name` `__sub` | — | base.html |
| 导航 | `.nav` | `.nav__link` | `.is-active`、`.nav__link--admin`、`aria-current="page"` | base.html |
| 图标按钮 | `.btn-icon` | `__kbd` | `--search`、`--rss` | base.html |
| 外观菜单 | `.appearance` | `__trigger` `__panel` `__group` `__group--vim` `__title` `__label` `__choices` `__choices--row` `__option` `__option-name` `__option-desc` `__hint` `__icon` `__keys-head` `__keys-title` `__keys-help` `__keys-tip` `__keys-tip-title` `__keys-note` `__keys-list` `__keys-row` `__keys-alt` | `--front` `--admin` `--login`（变体）× `--theme` `--layout` `--reading`（槽位，登录页只有 `--theme`）；选项用 `aria-pressed`；**三个下拉菜单 / 6 组 / 18 个选项按钮**：外观 = 主题四选（纸墨 / NES 像素 / 海岛 / 终端）× 配色三选（跟随系统 / 浅色 / 深色）；版式 = 正文宽度三选 × 章节侧栏两选 × 代码行号两选（关闭 / 显示）；阅读 = 评论区两选（显示评论 / 隐藏评论）× Vim 键两选（关 / 开）。版式组内两个小标题共用组标题 + 次级小标题 `.appearance__label`，不各占一个 `.appearance__group`；`.appearance__panel` 的 `max-height` 是 `min(70vh, 420px)`（拆成三个菜单后每个面板只剩 2 组，内容高 200~260px），「阅读」面板单独放宽到 `min(78vh, 36rem)` 以容纳 ? 速查浮层。**「Vim 按键」组标题旁有一个问号按钮 `.appearance__keys-help`**（`aria-label="查看 Vim 按键说明"` + `aria-expanded` / `aria-controls`），悬停（纯 CSS 的 `:hover`）/ 键盘聚焦（JS 判 `matches(":focus-visible")`）/ 点击（触屏路径）都靠 `is-open` 类弹出 `.appearance__keys-tip`（`role="tooltip"`，10 行 `<dl>` 速查表，`Esc` / 点浮层外 / 关菜单都会收；键盘那条刻意放 JS 里而不是 CSS 的 `:focus-visible` 兄弟选择器，否则按 `Esc` 后按钮仍握着焦点、浮层立刻弹回来）；浮层挂在 `.appearance__group--vim` 上、`right: 0; top: 100%` **向下展开**，因为面板是 `overflow-y: auto` 的滚动容器、会裁掉里面所有绝对定位后代，而锚点放在整组上才能让浮层从「关 / 开」两个开关下面展开、不盖住它自己说明的开关；「阅读」面板自然高度只有 ~150px，浮层展开时由 `.appearance--reading` 用 `:has()` 给面板补 `padding-bottom` 撑高（撑高向下长、锚点不动，否则 `:hover` 会闪烁）；不用 `position: fixed` + JS 算坐标 | `_appearance.html`（base / admin base / login） |
| 按钮 | `.btn` | — | `--primary` `--ghost` `--sm`、`.is-copied` `.is-failed` | 各页、app.js ⑤⑦ |
| 标签 | `.chips` / `.chip` | `.chip__count` | `.chips--wrap` | `_post_card.html`、index、post、tags |
| 状态徽标 | `.status-tag` | — | — | post.html（草稿预览） |
| 头像 | `.avatar` | — | `--sm` `--lg` `--xl` | post、about、index |
| 报头 | `.masthead` | `__title` `__meta` | — | index.html |
| 首页栅格 | `.home` | `__main` `__side` | — | index.html |
| 精选 | `.feature` | `__text` `__title` `__summary` `__meta` `__cta` `__media` | `.feature-grid`（2–3 篇时的网格容器，`index.html` 按 `featured\|length` 二选一） | index.html |
| 窄屏目录 | `.toc-fab` / `.toc-scrim` | `.toc-fab__label`、`.toc__sheet-head` / `.toc__grip` / `.toc__close` | `html.has-js`（有 JS 才启用抽屉）、`html.toc-open`（锁滚动）、`html.toc-empty`（无小节时藏 FAB）、`.is-open` | post.html + app.js ④/4b |
| 代码行号 | `.code-line` | `::before` 画行号（`counter(code-line)`） | `html[data-line-numbers="on"]` 才 `display: block` | app.js 5.5 + style.css 第 18 节 |
| 单篇提示 | `.feed-tail` | — | — | index.html（只有一篇时替代列表） |
| 文章列表 | `.entry-list` | — | — | index / tag / search |
| 列表条目 | `.entry` | `__body` `__meta` `__title` `__summary` `__foot` `__views` `__media` | `entry--media`（有封面时） | `_post_card.html` |
| 侧栏卡片 | `.side-card` | `__avatar` `__name` `__bio` `__links` `__title` `__more` | `--author` | index.html |
| 侧栏统计 | `.side-stats` | `dt` / `dd` | — | index.html |
| 侧栏列表 | `.side-list` | — | — | index.html |
| 分页 | `.pager` | `__step` `__pages` `__page` `__gap` | `.is-disabled`、`.is-current`（+ `aria-current="page"`） | `_pagination.html` |
| 内页头 | `.page-shell` / `.page-head` | `__title` `__hash` `__sub` | `--list`（首页第 2 页起，自带顶部留白） | index / tags / tag / search / archive / about |
| 归档 | `.archive` | `__year` `__year-title` `__year-num` `__year-count` `__month` `__month-title` `__item` `__link` `__date` `__title` | — | archive.html |
| 标签索引 | `.tag-index` | `__row` `__link` `__name` `__bar` `__bar-fill` `__count` | 权重条宽度是唯一允许的内联 style | tags.html |
| 搜索框 | `.searchbox` | `__icon` `__input` `__btn` | `:focus-within` 加外圈 | search.html |
| 搜索状态 | `.search-status` | — | `role="status" aria-live="polite"` | search.html + app.js ⑧ |
| 关于 | `.about` | `__profile` `__name` `__bio` `__stats` `__body` | — | about.html |
| 面包屑 | `.breadcrumb` | `__sep` | 当前项用 `aria-current="page"` | post.html |
| 文章容器 | `.article-wrap` | — | — | post.html；`max-width: --reading`，≥1100px 放宽到 `--reading + 232px + 3rem` |
| 文章 | `.article` | `__head` `__title` `__lede` `__meta` `__byline` `__layout` `__body` `__foot` `__end` `__foot-row` `__aside` | — | post.html |
| 轨迹条 | `.post-nav` | `__item` `__label` `__title` | `--prev` `--next` | post.html |
| 目录 | `.toc` | `__title` `__list` `__item` `__empty` | `.is-active`、`.toc__item--h3` | post.html + app.js ④ |
| 正文 | `.prose` | 元素级样式（h2–h4、p、ul、ol、blockquote、hr、img、figure、table、code、pre） | — | post / about |
| 代码块 | `.code-block` | `__bar` `__lang` `__copy` `__scroll-hint` | `.is-scrollable`、按钮 `.is-copied` / `.is-failed` | app.js ⑤ 生成 |
| 灯箱 | `.image-lightbox` | `__figure` `__img` `__caption` `__close` | `body.lightbox-open` | app.js ⑥ 生成 |
| 评论 | `.comments` | `.comment-list`、`.comment` `__avatar` `__body` `__meta` `__author` `__time` `__text` | `.is-targeted`（带 `#comments` 打开时闪一次背景） | post.html + app.js |
| 评论表单 | `.comment-form` | `__title` `__hint`、`.form-grid`、`.field` `__label` `__req` `__opt`、`.input` `--area`、`.form-actions` `__hint` | `field--full` | post.html |
| 蜜罐 | `.honeypot` | — | 视觉移出屏幕，`aria-hidden="true"` | post.html |
| 提示条 | `.flash-stack` / `.flash` | `__dot` | `--ok` `--err` | base.html |
| 通知 | `.notice` | — | `--ok` | post.html |
| 空状态 | `.empty` | `__title` | — | 各列表页 |
| 空提示 | `.empty-note` | — | — | post.html 评论区 |
| 404 | `.notfound` | `__code` `__title` `__text` `__actions` | — | 404.html |
| 页脚 | `.site-footer` | `.footer__line` `.footer__meta` `.footer__sep` `.footer__repo`（只有一行：版权文案 · RSS · GitHub，不重复页头导航） | — | base.html |
| 返回顶部 | `.to-top` | — | `.is-visible`（滚动 > 560px） | base.html + app.js ③ |
| 阅读进度 | `.progress-bar` | — | 仅 `.page--article` 生效，`transform: scaleX()` | base.html + app.js ③ |
| 命令面板 | `.cmdk` | `__panel` `__field` `__input` `__esc` `__hint` `__results` `__item` `__item-title` `__item-meta` `__item-snippet` `__empty` `__foot` | `.is-cursor`（键盘高亮） | base.html + app.js ⑨ |
| 搜索高亮 | `mark.hl` | — | — | 搜索页由 Jinja `hl` 过滤器服务端生成；即时搜索与命令面板由 app.js ⑧⑨ 生成 |
| 工具类 | `.sr-only` `.skip-link` `.dot` `.link-quiet` `.eyebrow` `__line` `.kicker` `.section-head` `__title` `__meta` | — | `page--article` 挂在 `<body>` | 各页 |

### 后台设置页的分区导航

2.13.0 起后台「设置」不是五个 `<section>` 平铺在一页，而是**一级分组 + 二级分区**：左侧 `.settings-nav`
（`.settings-nav__group` / `.settings-nav__list`，分组标题复用 `.admin-nav__label`，分区项复用 `.admin-nav__link`，
所以四套皮肤的现成覆盖自动生效），右侧只渲染当前分区（`.settings-form`）。

每个分区一个独立 URL（`?section=basic` / `author` / `about` / `list` / `featured` / `comments` / `skin` / `code` / `password`），
刷新、收藏、分享都停在当前这一节，且不依赖一行 JS。保存后重定向回同一分区，**只覆盖本分区的字段**
（旧版整页覆盖会把没出现在表单里的字段按空值写库——「只改主题皮肤」会清空关于页正文）。
分区清单与字段白名单在 `routes_admin.py` 的 `SETTINGS_SECTION_GROUPS`，模板与 `save_settings` 共用同一份数据；
样式在 `admin.css` 的「12.5 设置页：分区导航」：`< 880px` 时左侧导航摊到表单上方（分组横向并排、组内仍竖排），`< 560px` 时组内也改成横向排列的小标签，避免导航比表单还长。
契约见 [SPEC.md](../SPEC.md) §17.4。

### 交互到底做了什么

| 模块 | 触发 | 结果 |
|---|---|---|
| ① 外观 | `.js-skin-option`（`ink` / `nes` / `island` / `bubbletea`）/ `.js-theme-option` / `.js-linenos-option` / `.js-width-option` / `.js-toc-option` / `.js-comments-option` / `.js-vim-option`；系统主题变化；`storage` 事件 | 写 `localStorage["skin"]` / `["theme"]` / `["linenos"]` / `["showcomments"]` / `["layoutwidth"]` / `["layouttoc"]` / `["vimkeys"]`，切 `html[data-skin]` / `html[data-theme]` / `html[data-line-numbers]` / `html[data-show-comments]` / `html[data-layout-width]` / `html[data-layout-toc]` / `html[data-vim-keys]`、`style.colorScheme` 与 `theme-color`，同步 6 组共 18 个选项的 `aria-pressed`；没手动设置某项时用对应的 `data-default-*`（明暗跟随系统、皮肤用 `data-default-skin`、行号与三个开关只有 `"1"` 才是开）。**只改 `<html>` 属性、不读库**，属性就是前台 CSS 与 JS 之间的唯一契约 |
| ② 吸顶页头 | scroll | 滚动 > 8px 给 `.topbar` 加 `.is-stuck`，rAF 节流 |
| ③ 返回顶部 / 进度 | scroll / 点击 | 560px 后显示 `.to-top`；文章页用 `scaleX` 画进度条 |
| ④ 目录 | 滚动 | 按 h2/h3 的 `offsetTop` 高亮 `.toc__item.is-active`（同时给当前项加 `aria-current="location"`）；无小节时插一句「本文暂无小节」、隐藏 `#post-toc` 并给 `<html>` 加 `toc-empty`（CSS 据此藏掉 FAB） |
| ④b 窄屏目录 | 点 `.toc-fab` / 遮罩 / Esc / 关闭按钮 / 点目录项 / 视口变宽 | `< 1100px` 时把 `.article__aside` 变成底部抽屉：`.is-open` + `html.toc-open`（锁滚动）+ 背景 `inert` + `role="dialog"` / `aria-modal`，焦点进抽屉、关闭后归还；`openToc()` / `closeToc()` 幂等，`openToc` 里有 `matchMedia` 宽度闸防止宽屏下误进模态态；视口变宽时强制收尾 |
| ⑤ 代码块 | JS 初始化 | 包一层 `.code-block`，加语言角标与复制按钮，横向溢出时加 `.is-scrollable` 提示 |
| ⑤b 代码行号 | `html[data-line-numbers="on"]` | 把每个 `.prose .code-block pre code` 递归拆成 `<span class="code-line">`（跨行 token span 各 clone 一个空壳接到新行行首、空行照收、尾随换行不许多收一行、行尾补回 `\n` 保证 `textContent` 与原文逐字节一致）；幂等（`data-lines-ready="1"`）；行号由 CSS `counter()` + `::before` 画，不在 DOM 文本里，所以复制不含行号 |
| ⑥ 灯箱 | 点正文图片 | 原生 `<dialog>` 打开大图，点背景或关闭按钮退出 |
| ⑦ 复制链接 | `[data-share-copy]` | 复制当前 URL，按钮短暂变「已复制链接」 |
| ⑧ 即时搜索 | `/search` 页输入 | 220ms 防抖请求 `/api/search`，重建列表、更新状态文案与地址栏 `q` |
| ⑨ 命令面板 | `/`、`⌘K`、`Ctrl+K`、`#cmdk-open` | `<dialog>` 内检索，↑↓ 移动 `.is-cursor`，回车进文章，Esc 关闭 |
| ⑩ Vim 键绑定 | `html[data-vim-keys="1"]` 下的 `keydown`（**每次按键现读属性**，菜单里随手一按就能开关，不必刷新） | `j`/`k` 一行（40px）、`d`/`u` 半屏、`f`/空格 一屏、`b`/`Shift+Space` 上一屏、`gg`（600ms 内连按两次 `g`）顶 / `G` 底、`0`/`$` 横向两端、`H`/`L` 后退/前进、`/` 复用命令面板、`?` 快捷键帮助浮层（原生 `<dialog>` 套 `.cmdk` 类名，零新增 CSS）、`r` 刷新、`Esc` 关帮助。**三条硬规矩**：① 焦点在 `input` / `textarea` / `select` / `contenteditable` 时一个键都不拦（用 `document.activeElement` 判断，`contenteditable` 里嵌子元素时它才是可编辑容器），空格在聚焦 `button` / `a` / `summary` / `role="button"\|"link"` 时也让给浏览器；② 带 `Ctrl` / `Cmd` / `Alt` 的组合一律放行（`Shift` 不算），否则会抢掉 `Cmd+L` / `Cmd+R` / `Cmd+F`；③ 帮助浮层开着时只认 `Esc` / `?`，命令面板开着时完全不抢键。滚动尊重 `prefers-reduced-motion`（瞬时而非平滑） |

所有增强都是渐进式的：禁用 JS 时表单仍提交到 `/search`，目录为空但正文可读。

---

## 7. 命名与写法约定

| 规则 | 说明 |
|---|---|
| BEM 变体 | 元素用 `block__element`，修饰符用 `block--modifier`（`entry--media`、`btn--ghost`、`toc__item--h3`）；不用 `__` 嵌三层以上 |
| 状态类 | 只用 `is-*`：`is-stuck` `is-active` `is-current` `is-disabled` `is-visible` `is-copied` `is-failed` `is-cursor` `is-zoomable` `is-scrollable` `is-targeted` `is-open`；布尔可见性用 `hidden` 属性 |
| 页面级 | `<body class="page page--article">`，页面差异只挂这一个修饰符 |
| 颜色 | 只用 token；需要透明度时 `color-mix(in srgb, var(--accent) 35%, transparent)`，不写新的十六进制 |
| 内联样式 | 只有标签权重条 `style="width: …%"` 和 JS 算出的 `transform`，其余一律进 CSS |
| 选择器 | 单类选择器为主；后代选择器只用于三类：`.prose` 元素、`[data-theme="dark"]` / `[data-skin="nes"]` / `[data-skin="island"]` / `[data-skin="bubbletea"]` 这类主题切换、以及 `<html>` 上的版式/交互属性（`html[data-show-comments="0"] .comments`、`html[data-layout-toc="0"] #post-aside`） |
| `!important` | 只允许出现在 `prefers-reduced-motion` 与 `@media print` |
| 图标 | 内联 SVG，`stroke="currentColor"`，尺寸由 CSS 给；不加图标字体 |
| 中文排版 | `text-wrap: balance` 给标题、`pretty` 给报头；正文 `overflow-wrap: break-word`；数字用 `font-variant-numeric: tabular-nums` |
| 新增文件 | 前台只有一个 `style.css` 和一个 `app.js`，不要拆多个文件（无构建流程） |

### 7.1 颜色的唯一出处

所有色值只允许出现在 `style.css` 开头的六个 token 块里（`:root`、`[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]`、`[data-skin="island"]`、`[data-skin="island"][data-theme="dark"]`），
其余规则一律 `var()`。需要半透明时用 `color-mix()`，不写新的十六进制。

这条规则由 `scripts/check_tokens.py` 守着，它做这些事（`python scripts/check_tokens.py --list` 看全表）：

1. 解析纸墨 / NES / 海岛 / 终端四套皮肤 × 浅色 / 深色共 **8 种组合**的颜色，按 WCAG 算对比度：正文/次级正文/弱化文字 ≥ 4.5:1，`--accent` 与 `--pine` ≥ 4.5:1（链接是正文级），强调色块上的字 ≥ 4.5:1。`--accent` / `--pine` 这类文字色在**多种纸底**上都要过：`--bg` / `--surface` / `--surface-2` / `--bg-deep`
2. 装饰分隔线只打印比值、不作失败（它们不承担识别控件的职责）
3. 扫描 token 块之外有没有硬编码颜色，有就报行号
4. 打印是独立配色空间：断言 `@media print` 把 15 个正文 token 与 11 个语法 token 全部重钉到 `var(--print-*)`、且打印配色自己也有 11 对对比度断言；重钉选择器必须同时覆盖 `[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]`、`[data-skin="island"]`、`[data-skin="island"][data-theme="dark"]`、`[data-skin="bubbletea"]`、`[data-skin="bubbletea"][data-theme="dark"]`。漏钉一个就失败——深色主题下漏钉 `--ink` 会把正文印成白纸上的浅灰（1.24:1）
5. `@font-face` 的 `font-family` 字面族名豁免字体栈 token 检查；其余 `font-family` 只允许 `var(--font-*)` 或 `inherit`
6. `TOKEN_BLOCKS` 里声明的每个 token 块都必须存在且非空，缺一块直接报错失败。这条是 2.12.0 加的：此前缺块会静默回落到 `:root` 的配色，对比度断言照样全绿，等于「皮肤声明了但一点没生效」也没人发现

四个非主题 token 专门用来收容「不是纸墨朱」的场景：`--on-accent`（朱色块上的字，深色主题里是墨色）、
`--on-overlay`（灯箱遮罩上的字）、`--print-bg` / `--print-ink`（打印强制黑白，`--print-*` 实际是一族 12 个）。
它们**不需要**为海岛单独准备一份：island 的 `--accent` 是压深后的青绿 `#0e7368`，白字压上去 5.72:1，继续用 `:root` 的 `--on-accent: #ffffff` 即可。
另有一个**跟着主题走**的 `--code-muted`（代码块工具条文字色），是 2.12.0 为 island 拆出来的：island 的 `--code-bg` 恒为深棕，而 `--muted` 服务的浅色纸面对亮度的要求方向相反，两者无法共用一个值。

### 7.2 `<html>` 上的 data-* 属性与 localStorage

`<html>` 上的属性是前台 CSS 与 JS 之间的**唯一契约**：后端 `templating.base_context()` 按白名单归一取值后写进属性，
前台 CSS 与 `app.js` 只读属性、不读库。分两类：

| 类别 | 属性 |
|---|---|
| 当前生效值 | `data-skin` / `data-theme` / `data-line-numbers` / `data-show-comments` / `data-layout-width` / `data-layout-toc` / `data-vim-keys` |
| 站点默认镜像 | `data-default-skin` / `data-default-line-numbers` / `data-default-show-comments` / `data-default-layout-width` / `data-default-layout-toc` / `data-default-vim-keys` |

镜像为什么必须存在：属性一旦被本地偏好改写，「站点默认」就看不见了，而 `app.js` 的 `default*()` 要拿它做回落 ——
另一个标签页删掉 `localStorage` 键时，得回到站点默认而不是上一个覆盖值。`_theme_init.html` 在**样式表之前**
先把服务端原值镜像到 `data-default-*`，再把 `localStorage` 里的本地偏好回写到同名属性（不带 `default-`）上：
否则首屏会先按站点默认布局画一帧、再被 `app.js` 改掉，肉眼就是「闪一下才对」。

`localStorage` 键与属性的对应关系（键名全部小写、无分隔符）：

| `localStorage` | `<html>` 属性 | 取值 | 默认 |
|---|---|---|---|
| `skin` | `data-skin` | `ink` / `nes` / `island` / `bubbletea` | 站点设置 `default_skin`（`ink`） |
| `theme` | `data-theme` | `light` / `dark` | 跟随 `prefers-color-scheme` |
| `linenos` | `data-line-numbers` | `on` / `off` | 站点设置 `default_line_numbers`（`off`） |
| `showcomments` | `data-show-comments` | `0` / `1` | `1` |
| `layoutwidth` | `data-layout-width` | `narrow` / `normal` / `wide` | `normal` |
| `layouttoc` | `data-layout-toc` | `0` / `1` | `1` |
| `vimkeys` | `data-vim-keys` | `0` / `1` | `0` |

取值一律按白名单解释（`allowed.indexOf(value) !== -1` 才算数），认不出的本地值当作「没选过」；
后端写库与渲染两处也各归一一次，防的是手改数据库与历史脏数据 —— 非法值会让属性落到第三种分支上，
对齐失效、宽度错乱，而且这种错误在页面上是静默的，看不出哪里坏了。

---

## 8. 可访问性清单

新页面提交前逐条过：

- [ ] `<html lang="zh-CN">`，每页只有一个 `<h1>`，标题层级不跳级
- [ ] 首个可聚焦元素是 `.skip-link`，指向 `#main`；`<main id="main" tabindex="-1">` 保证焦点能落进去
- [ ] 当前导航项带 `aria-current="page"`，并有 `.is-active` 视觉态；外部链接组用 `<nav aria-label="…">`
- [ ] 全局 `:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }`，不许 `outline: none`；自定义输入框用 `box-shadow: 0 0 0 3px var(--accent-soft)`
- [ ] 纯图标按钮有 `aria-label` 与 `title`；装饰性 SVG 加 `aria-hidden="true" focusable="false"`
- [ ] 表单控件有 `<label for>`；确实不能露出的用 `.sr-only` 标签，不靠 placeholder 顶替
- [ ] 蜜罐字段 `aria-hidden="true"` 且 `tabindex="-1"`
- [ ] 异步结果放 `role="status" aria-live="polite"`（flash、搜索状态）
- [ ] 弹层用原生 `<dialog>` + `showModal()`，Esc 可关，关闭按钮有可读名称
- [ ] `prefers-reduced-motion: reduce` 下动画时长归零、`scroll-behavior: auto`
- [ ] 正文对比度：正文与标题 AAA，`--accent` 与 `--muted` 至少 AA（见 §2 的欠账）
- [ ] 触控目标不小于 34×34px（`.btn-icon` 的 `height` / `min-width`），移动端导航可横向滚动不加滚动条
- [ ] 图片有 `alt`；纯装饰封面写 `alt=""` 并 `aria-hidden="true"`
- [ ] 不用颜色单独传递状态（复制成功同时改文案，当前页同时有 `aria-current`）
- [ ] 正文表格由 `_wrap_tables()` 包进 `.table-scroll`（`role="region"`、`tabindex="0"`、`aria-label="表格"`），表格自身保持 `display: table`，不要用 `display: block` 换滚动——那会抹掉行列表头语义
- [ ] 打印可读：`@media print` 只走 `--print-*`，并且 `[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]`、`[data-skin="island"]`、`[data-skin="island"][data-theme="dark"]`、`[data-skin="bubbletea"]`、`[data-skin="bubbletea"][data-theme="dark"]` 也要一起覆盖（`.prose` 显式写 `color: var(--ink)`，只改 `body` 拦不住）
- [ ] 行内代码在**打印**下也要可读：`--hl-*` 只在 `.highlight` 上定义，行内代码不在其中，皮肤专属的字色规则（`[data-skin="x"] .prose code:not(pre code)`）必须包在 `@media screen` 里，否则打印时会回落到浅色的 `--island-code-ink` / `--bt-steep`，变成「浅字印白底」
- [ ] 窄屏目录：FAB 有可读名称（`.toc-fab__label` 用 `clip-path` 隐藏而不是 `display:none`，后者会把文字从无障碍树里摘掉）、`aria-expanded` / `aria-controls` 同步、Esc / 遮罩 / 关闭按钮 / 点目录项都能关、打开时背景 `inert`、关闭后焦点还给触发元素、视口变宽时自动收尾
- [ ] 隐藏但保留占位的元素（如淡出的返回顶部）用 `visibility: hidden` 而不是只改 `opacity`，同步把 `tabIndex` 置 `-1`，否则仍在 Tab 序列里（axe `aria-hidden-focus`）
- [ ] 可滚动容器键盘可达：只有真溢出的 `pre` 才挂 `role="region"` + `tabindex="0"`；表格由服务端带好语义
- [ ] 按钮/链接的可访问名来自可见文字，不要再写一个会与可见文字不一致的 `aria-label`（axe `label-content-name-mismatch`）

---

## 9. 新增页面时怎么复用

1. 新建 `app/templates/<name>.html`，第一行 `{% extends "base.html" %}`。
2. 覆盖 `title`、`meta_description`；需要文章类页面再覆盖 `og_type` 与 `body_class`。
3. 内容骨架固定为 `.page-shell` > `.page-head` > 内容，列表页在内容里用 `.entry-list`。
4. 列表用宏，不手写卡片：

```jinja
{% extends "base.html" %}
{% from "_pagination.html" import render with context %}
{% from "_post_card.html" import card %}

{% block content %}
  <div class="shell page-shell">
    <header class="page-head">
      <p class="eyebrow"><span class="eyebrow__line" aria-hidden="true"></span>Series</p>
      <h1 class="page-head__title">系列</h1>
      <p class="page-head__sub">共 {{ pagination.total_items }} 篇</p>
    </header>

    <div class="entry-list">
      {% for post in posts %}{{ card(post) }}{% endfor %}
    </div>

    {{ render(pagination) }}
  </div>
{% endblock %}
```

5. 后端在 `app/routes_public.py` 里给模板准备 `posts`、`pagination`（用 `_pagination()`）、`page_title` 等上下文；分页 URL 从 `pagination.page_urls` 取，模板里不再拼路由。
6. 需要新组件时，先看 §6 有没有能复用的（卡片、空状态、分页、按钮、标签）；确需新增时按 §7 命名，并在本文 §6 补一行。
7. 新增颜色先加到 §2 的八个 token 块（四套皮肤 × 浅色/深色）里，再在组件里用 `var(--…)`。
8. 自检顺序：1440 / 1024 / 768 / 390 四个宽度，纸墨 / NES / 海岛 / 终端四套皮肤 × 浅色 / 深色共 8 种组合各看一遍；Tab 走一遍焦点；看 `prefers-reduced-motion` 下是否还有位移动画；确认禁用 JS 仍能读到内容。

---

## 10. 已知偏差

以下现状与上面的规范不一致，改代码时顺手处理，别在文档里绕过去：

| 位置 | 现状 | 影响 |
|---|---|---|
| `app/static/admin.css` | 除 `--admin-*` 专用变量外，还写死了一批后台专用颜色常量 | 后台的底色与前台 token 分开维护，改主题时两边都要看 |
| `app/static/admin.css` | 旧版 `.theme-label--to-dark` / `.login-theme-toggle` 样式已无模板引用 | 无害残留，下次清理样式时可删 |
| `style.css` 的 `:root` | `--fs-lg` 定义了但没有一处 `var(--fs-lg)` 引用，`.prose` 写的是 `1.0625rem` 字面量 | 留着无害；改字号时要么统一换成 token，要么删掉这个变量，别让它继续误导 |

---

## 11. 封面比例与图片策略

| 场景 | 比例 / 上限 | 说明 |
|---|---|---|
| `.feature__media`（首页精选） | `aspect-ratio: 8 / 5` | 与 1024×640 的封面源图同比，`object-fit: cover` 不裁内容 |
| `.feature-grid .feature__media`（2–3 篇精选） | `aspect-ratio: 16 / 9` | 网格卡片更矮更宽，摘要压到两行；`.feature-grid` 用 `auto-fit + minmax(min(100%, 13rem), 1fr)`，打印退回单列并按卡片分页 |
| `.entry__media`（列表缩略图） | `aspect-ratio: 8 / 5` | 同上，宽度 148px |
| `.prose > p:first-child > img:only-child`（文章首图） | `max-height: 340px`、`object-position: center 36%` | 当封面用时压高度，避免把正文推离首屏 |
| 深色模式 | `filter: brightness(.88) saturate(.94)` | 纸色封面在深色底上不至于变成亮斑 |

正文图片默认 `max-width: 100%`、圆角 `--radius-sm`、点击进入 `<dialog>` 灯箱（键盘 Tab 可聚焦，Enter/Space 打开，关闭后焦点回到原图）。

## 12. 已知取舍

- 中文标题不做词级避头尾：`text-wrap: pretty` 只优化末行长度，两行标题仍可能在词中断行（如「并/发」）。
- 海岛皮肤的中文没有圆体：`--font-rounded` 只自托管 Nunito 的拉丁子集，中文回落系统字体栈（Linux 上通常是思源黑体方体）。圆体风味主要靠拉丁字母、数字和圆角 / 3D 按钮体现，代价与理由见 §2.2。
- 终端皮肤的中文没有等宽字体：`--font-term` 是纯系统栈，不新增字体文件，中文缺等宽 CJK 时回落到系统 CJK 字体（终端里中文本来就是双宽、与拉丁不齐）。因此 `█` / `─` / `│` 这类制表符只用在纯拉丁 / 数字场合，中文段落里不对齐是预期行为，代价与理由见 §2.3。
- 分页器把全部页码算进 `pagination.page_urls`，文章量上千时应改成窗口式生成。
- `/api/search` 一次最多返回 20 条，完整搜索页最多 50 条，不做分页。
- HTML 页面用弱 ETag（body 的 sha256 前 16 位，gzip 与 identity 共用同一个值）：`max-age=0, must-revalidate` 下第二次导航只回 304、不传正文；但浏览器仍会每次回源校验，且 304 只省带宽不省渲染。后台 `no-store` 页面与 RSS / sitemap 不加校验器。

---

## 13. 正文扩展元素（完整 Markdown 与数学）

渲染器输出的类名是契约，样式按这张表实现。改渲染器时要同步本表与 `scripts/check_markdown.py`。

| 元素 | 类名 / 结构 | 样式要点 |
|---|---|---|
| 行内公式 | `.math .math--inline` > `<math display="inline">` | 字号 `1.14em`、`white-space: nowrap`、显式数学字体栈 |
| 块级公式 | `.math .math--block` > `<math display="block">` | 居中、`margin: 1.5em 0`、容器内横向滚动，内层 `width: max-content` |
| 解析失败 | `.math-error` | 极浅朱砂底 + 虚线下边，`cursor: help`，可复制原文 |
| 脚注引用 | `<sup id="fnref:x"><a class="footnote-ref">` | 上标小字，hover 朱砂 |
| 脚注区 | `.footnote` / `.footnote-backref` | 分隔线、0.9375rem、返回箭头灰字 |
| 提示块 | `.admonition .note/.info/.tip/.warning/.danger` + `.admonition-title` | `--adm` 变量派生色条与浅底，深色提高底色透明度 |
| 折叠块 | `<details class="tip|note|…">` + `<summary>` | 自绘 chevron，`[open]` 旋转 |
| 任务列表 | `.task-list` / `.task-list-item` / `.task-list-indicator` | 原生 input 视觉隐藏，方框自绘，勾选朱砂 |
| 行内语义 | `del`、`mark`、`ins`、`sub`、`sup`、`kbd` | `mark` 是荧光底，与搜索结果 `mark.hl` 区分 |
| 标题锚点 | `.header-anchor` | 绝对定位到标题右侧，默认透明，hover/focus 显现，不挤动排版 |
| 代码块 | `.code-block`（由 app.js 注入到 `.highlight` 或包一层） | 语言角标 + 复制按钮，外壳圆角与底板在 `highlight.css` |
| 代码着色 | `.highlight` 内 Pygments token 类 | 颜色全部来自 `highlight.css` 的 `--hl-*` 变量，深浅自动切换 |

数学字号的经验值：Chrome 的 MathML 走数学字体，光学尺寸比正文小一档，`1.14em`（行内）/ `1.28em`（块级）才和中文正文齐平。修改前先看 `/post/<含公式的文章>` 在 1440 与 390 两个宽度下的效果。

## 14. 页面级 SEO 结构

| 页面 | 结构化数据 | 其它 |
|---|---|---|
| 全站 | `WebSite` JSON-LD（含 `potentialAction` 的 `SearchAction`，指向 `/search?q={search_term_string}`） | canonical、OG、Twitter Card、`/feed.xml`、`/feed.json`、`/manifest.webmanifest` |
| 文章页 | `BlogPosting` + `BreadcrumbList` | `publisher`（Organization，logo 取站点头像、无头像回退 `/static/apple-touch-icon.png`）、author 的 `url`/`image`、`article:tag`、`article:published_time/modified_time`、`rel=prev/next` 不适用；`dateModified` 不得早于 `datePublished` |
| 首页分页 | 无 | `<link rel="prev">` / `<link rel="next">` 指向相邻页 |
| 标签页 | 无 | 每个标签有自己的 RSS：`/tag/<tag>/feed.xml` |
