# 「砚边」前台设计系统

本文是前台界面（`app/templates/*.html` + `app/static/style.css` + `app/static/app.js`）的维护规范。
所有 token 名称、类名、断点、状态类都取自当前代码，改样式前先在这里确认归属。

- token 唯一来源：`app/static/style.css` 第 1 节 `:root`、`[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]`
- 交互唯一来源：`app/static/app.js` 顶部注释列出的 9 个模块
- 后台 `/admin` 的功能与路由未变，界面已同步重设计；后台页面先加载 `style.css` 再加载 `admin.css`，颜色与字体沿用这里的 token，`admin.css` 只负责后台专用布局

---

## 1. 设计基调

纸／墨／朱。暖白纸底、墨色正文、朱砂做强调色；衬线字体承担标题，无衬线承担正文与控件。
页面不用外部字体、图标库、CDN，图标一律内联 SVG（`aria-hidden="true" focusable="false"`）。

---

## 2. 颜色 token

浅色写在 `:root`，深色写在 `[data-theme="dark"]`；NES 皮肤的颜色、圆角与阴影写在 `[data-skin="nes"]`，NES 深色写在 `[data-skin="nes"][data-theme="dark"]`。新增颜色时四块一起补。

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
| `--shadow-1` | `0 1px 2px rgba(26,24,21,.05)` | 侧栏卡片、搜索框、关于卡、作者卡、返回顶部 |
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
| `< 700px` | 页头折成两行：品牌与操作同行、导航整行横向滚动（隐藏滚动条，隐藏 RSS 按钮）；隐藏 `.entry__views`；分页换行且页码独占一行；归档月份改单列；标签索引隐藏权重条；正文 h2 圆点隐藏；正文表格改块级横向滚动；作者卡改纵向；触控目标补到 40px（图标按钮/页码/chip/页脚链接）；`background-attachment` 回落 scroll、页头 blur 降到 8px |
| `≥ 700px` | `.brand__sub` 显示；列表条目变两栏（正文 + 148px 封面）；精选变两栏（正文 1fr / 260px 封面）；页脚三栏；关于页两栏；命令面板 kbd 提示显示 |
| `≥ 960px` | 首页变两栏：主栏 + 288px 侧栏，侧栏 `position: sticky; top: calc(var(--header-h) + 2rem)` |
| `≥ 1100px` | 文章页两栏：正文 + 232px 目录，间距 3rem，整体限宽 `calc(var(--reading) + 232px + 3rem)`；`.article__aside` 显示。**目录只在桌面出现，移动端不显示** |

`html` 上设 `scroll-behavior: smooth` 与 `scroll-padding-top: calc(var(--header-h) + 24px)`，锚点跳转不会被吸顶页头盖住。正文 h2/h3 另加 `scroll-margin-top` 同一个补偿值。

打印：`@media print` 隐藏页头、页脚、目录、评论、相关推荐、底部浮动控件，正文转纯黑。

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
| 外观菜单 | `.appearance` | `__trigger` `__panel` `__group` `__title` `__choices` `__option` `__option-name` `__option-desc` `__hint` `__icon` | `--front` `--admin` `--login`；选项用 `aria-pressed` | `_appearance.html`（base / admin base / login） |
| 按钮 | `.btn` | — | `--primary` `--ghost` `--sm`、`.is-copied` `.is-failed` | 各页、app.js ⑤⑦ |
| 标签 | `.chips` / `.chip` | `.chip__count` | `.chips--wrap` | `_post_card.html`、index、post、tags |
| 状态徽标 | `.status-tag` | — | — | post.html（草稿预览） |
| 头像 | `.avatar` | — | `--sm` `--lg` `--xl` | post、about、index |
| 报头 | `.masthead` | `__title` `__meta` | — | index.html |
| 首页栅格 | `.home` | `__main` `__side` | — | index.html |
| 精选 | `.feature` | `__text` `__title` `__summary` `__meta` `__cta` `__media` | — | index.html |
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
| 相关推荐 | `.related` | `__list` `__item` `__link` `__date` `__title` | — | post.html |
| 作者卡 | `.author-box` | `__body` `__name` `__bio` `__links` | — | post.html |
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

### 交互到底做了什么

| 模块 | 触发 | 结果 |
|---|---|---|
| ① 外观 | `.js-skin-option` / `.js-theme-option`；系统主题变化；`storage` 事件 | 写 `localStorage["skin"]` / `localStorage["theme"]`，切 `html[data-skin]` / `html[data-theme]`、`style.colorScheme` 与 `theme-color`，同步选项 `aria-pressed`；没手动设置明暗时跟随系统，没手动设置皮肤时用 `data-default-skin` |
| ② 吸顶页头 | scroll | 滚动 > 8px 给 `.topbar` 加 `.is-stuck`，rAF 节流 |
| ③ 返回顶部 / 进度 | scroll / 点击 | 560px 后显示 `.to-top`；文章页用 `scaleX` 画进度条 |
| ④ 目录 | 滚动 | 按 h2/h3 的 `offsetTop` 高亮 `.toc__item.is-active`；无小节时插一句「本文暂无小节」并隐藏目录 |
| ⑤ 代码块 | JS 初始化 | 包一层 `.code-block`，加语言角标与复制按钮，横向溢出时加 `.is-scrollable` 提示 |
| ⑥ 灯箱 | 点正文图片 | 原生 `<dialog>` 打开大图，点背景或关闭按钮退出 |
| ⑦ 复制链接 | `[data-share-copy]` | 复制当前 URL，按钮短暂变「已复制链接」 |
| ⑧ 即时搜索 | `/search` 页输入 | 220ms 防抖请求 `/api/search`，重建列表、更新状态文案与地址栏 `q` |
| ⑨ 命令面板 | `/`、`⌘K`、`Ctrl+K`、`#cmdk-open` | `<dialog>` 内检索，↑↓ 移动 `.is-cursor`，回车进文章，Esc 关闭 |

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
| 选择器 | 单类选择器为主；后代选择器只用于 `.prose` 元素和 `[data-theme="dark"]` / `[data-skin="nes"]` 这类主题切换 |
| `!important` | 只允许出现在 `prefers-reduced-motion` 与 `@media print` |
| 图标 | 内联 SVG，`stroke="currentColor"`，尺寸由 CSS 给；不加图标字体 |
| 中文排版 | `text-wrap: balance` 给标题、`pretty` 给报头；正文 `overflow-wrap: break-word`；数字用 `font-variant-numeric: tabular-nums` |
| 新增文件 | 前台只有一个 `style.css` 和一个 `app.js`，不要拆多个文件（无构建流程） |

### 7.1 颜色的唯一出处

所有色值只允许出现在 `style.css` 开头的 token 块里（`:root`、`[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]`），
其余规则一律 `var()`。需要半透明时用 `color-mix()`，不写新的十六进制。

这条规则由 `scripts/check_tokens.py` 守着，它做这些事（`python scripts/check_tokens.py --list` 看全表）：

1. 解析纸墨 / NES 两套皮肤 × 浅色 / 深色共 4 种组合的颜色，按 WCAG 算对比度：正文/次级正文/弱化文字 ≥ 4.5:1，`--accent` 与 `--pine` ≥ 4.5:1（链接是正文级），强调色块上的字 ≥ 4.5:1
2. 装饰分隔线只打印比值、不作失败（它们不承担识别控件的职责）
3. 扫描 token 块之外有没有硬编码颜色，有就报行号
4. 打印是独立配色空间：断言 `@media print` 把 14 个正文 token 与 11 个语法 token 全部重钉到 `var(--print-*)`、且打印配色自己也有 11 对对比度断言；重钉选择器必须同时覆盖 `[data-skin="nes"]` 与 `[data-skin="nes"][data-theme="dark"]`。漏钉一个就失败——深色主题下漏钉 `--ink` 会把正文印成白纸上的浅灰（1.24:1）
5. `@font-face` 的 `font-family` 字面族名豁免字体栈 token 检查；其余 `font-family` 只允许 `var(--font-*)` 或 `inherit`

四个非主题 token 专门用来收容「不是纸墨朱」的场景：`--on-accent`（朱色块上的字，深色主题里是墨色）、
`--on-overlay`（灯箱遮罩上的字）、`--print-bg` / `--print-ink`（打印强制黑白）。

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
- [ ] 打印可读：`@media print` 只走 `--print-*`，并且 `[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]` 也要一起覆盖（`.prose` 显式写 `color: var(--ink)`，只改 `body` 拦不住）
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
7. 新增颜色先加到 §2 的 token 块（含 NES 两套）里，再在组件里用 `var(--…)`。
8. 自检顺序：1440 / 1024 / 768 / 390 四个宽度，纸墨 / NES 皮肤与浅色 / 深色各看一遍；Tab 走一遍焦点；看 `prefers-reduced-motion` 下是否还有位移动画；确认禁用 JS 仍能读到内容。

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
| `.entry__media`（列表缩略图） | `aspect-ratio: 8 / 5` | 同上，宽度 148px |
| `.prose > p:first-child > img:only-child`（文章首图） | `max-height: 340px`、`object-position: center 36%` | 当封面用时压高度，避免把正文推离首屏 |
| 深色模式 | `filter: brightness(.88) saturate(.94)` | 纸色封面在深色底上不至于变成亮斑 |

正文图片默认 `max-width: 100%`、圆角 `--radius-sm`、点击进入 `<dialog>` 灯箱（键盘 Tab 可聚焦，Enter/Space 打开，关闭后焦点回到原图）。

## 12. 已知取舍

- 中文标题不做词级避头尾：`text-wrap: pretty` 只优化末行长度，两行标题仍可能在词中断行（如「并/发」）。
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
