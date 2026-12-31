# 更新日志

「砚边」（英文标识 `inkstone`）的版本变更记录。项目原名「纸上」，2.0.0 起统一为新名字，下面历史版本按当时的名字照实记录。

## 格式说明

- 结构参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。
- 每一节按需要分四组，没有内容的组直接不写：

  | 分组 | 写什么 |
  |---|---|
  | **Added** | 新功能、新文档、新产物 |
  | **Changed** | 行为、默认值、界面、路径、依赖的变化 |
  | **Fixed** | 修掉的缺陷，写清原来错在哪 |
  | **Docs** | 只动文档的改动 |

- 条目写「做了什么 + 影响谁」，不写「优化体验」这种看不出变化的句子。
- 日期格式 `YYYY-MM-DD`；早期版本没有留发布日，标「未记录具体日期」。
- 每个 tag `vX.Y.Z` 对应这里的一节 `## [X.Y.Z]`，编号必须一致：发布流水线会把这一节正文抽出来拼进 GitHub Release 说明（`.github/workflows/release.yml` 的「汇总发布说明」步骤），抽不到时只发安装方式摘要并在日志里告警。

## 版本号规则

- **主版本（major）**：有破坏性变更。改安装路径、换环境变量、动数据格式，或者用户必须动手迁移的，都进主版本。项目改名属于这一类——包名、镜像名、systemd 单元、安装路径全变，所以记 **2.0.0**，不记 2.1.0。
- **次版本（minor）**：向后兼容的新功能。
- **修订版本（patch）**：向后兼容的修复、打包与 CI 调整、纯文档修订。
- 预发布写成 `X.Y.Z-rc.1` 这类形式，发布流水线会自动标成 prerelease。
- 带破坏性的版本必须在那一节里写清「升级步骤」，别只写「注意兼容」。

## [2.19.0] - 2026-12-31

### Added

- **原生 Mermaid 图表**：` ```mermaid ` 围栏代码块不再当普通代码块做语法高亮，而是渲染成可交互的流程图 / 时序图 / 饼图等。服务端只产出结构与无障碍名称，真正画图在浏览器里完成。
  - **渲染层**：`pymdownx.superfences` 的 `custom_fences` 把 mermaid 映射到 `<div class="mermaid" role="img" aria-label="Mermaid 流程图">源码</div>`。源码 HTML 转义后作为**文本节点**留在 div 里（浏览器端 mermaid 读 `textContent` 拿原始源码），**JS 没跑起来时读者看到的是源码本身而不是空白**。`aria-label` 按首行声明推断图类型（`flowchart TD` → 「流程图」、`sequenceDiagram` → 「时序图」、`pie` → 「饼图」等，认不出退回「图表」），屏幕阅读器念得出这是个什么图。
  - **渲染库**：mermaid **11.17.2** 的官方预编译 IIFE 单文件（3.5 MB，gzip 后约 957 KB）打包进 `app/static/vendor/mermaid/`，同目录附 LICENSE 与升级步骤。**站点无 CDN 依赖** —— 图表渲染库不允许走外网。
  - **按需加载**：`app/static/mermaid.js` 先看本页有没有 `.mermaid` 元素，没有就**一个字节都不下载**（列表页、标签页、归档页都不受影响），有才动态插入脚本。
  - **主题跟随**：mermaid 的 `theme` 只用自带的 `default` / `dark` 两档跟随站点明暗，皮肤差异（纸墨 / NES / 海岛 / 终端）通过 `themeVariables` 从运行时 CSS 变量现算（`--bg` / `--ink` / `--accent` / `--accent-soft` / `--muted` / `--surface` / `--surface-2` / `--font-sans` / `--font-mono`），**四套皮肤自动跟随，不必为每套皮肤写一份覆盖**；`MutationObserver` 盯 `data-theme` / `data-skin`，切换主题或皮肤时图表跟正文一起重画。
  - **多张图安全**：初始化带 `deterministicIds: true`，保证同一毫秒内渲染多张图时生成的 id 不撞车；mermaid 自带的 `startOnLoad` 被关掉 —— 除了 `initialize({startOnLoad: false})`，还得显式把 `window.mermaid.startOnLoad` 置为 `false`（命名空间上那个属性默认 `true`，`contentLoaded` 会拿它判断并再触发一次渲染），否则会多出一次并发的 `run()`。
  - **坏图降级**：画之前先用 `mermaid.parse()` 预检，语法错误的图保持源码态，**不把 mermaid 的「Syntax error」报错块泄漏到页面**。
  - `nl2br` 不会把 mermaid 源码的换行转成 `<br>`：nl2br 是行内 pattern，而围栏内容在进入行内解析之前已被 superfences stash 成占位符，换行不经过它。这条结论由 `scripts/check_markdown.py` 的断言守住。
- 测试：`scripts/check_markdown.py` 新增 **41 条** mermaid 断言（总数 136 → 177），覆盖容器结构、`aria-label` 的图类型推断、源码 HTML 转义、nl2br 不干扰换行、多张图与坏图等路径。

### Changed

- `app/templates/base.html` 引入 `app/static/mermaid.js`（页面级脚本，与 `about.js` / `admin-extra.js` 同一模式，能吃到 `IMMUTABLE_CACHE`）。
- `app/static/style.css` 新增「16c. mermaid 图表」段。同一个 `.mermaid` 容器有两种状态，靠 JS 打的 `data-mermaid` 属性区分：**未渲染**（无 JS / 脚本还没加载完 / 画图抛错）退化成「源码块」视觉（等宽字 + `--surface-2` 纸底 + 横向滚动，换行与缩进保留），读者至少看得到图怎么画的；**已渲染**（`data-mermaid="rendered"`）撤掉源码块视觉，容器只留排版职责。CSS **不给 SVG 写任何颜色**，配色全交给运行时 `themeVariables`。

## [2.18.0] - 2026-12-24

### Added

- **贡献热力图可交互**：切换年份改成**局部刷新**（`fetch` 日历 JSON 后只重绘热力图，页面其余部分不动、滚动位置不变、URL 用 `replaceState` 更新；年份链接仍然指向 `/about?year=YYYY`，禁用 JS 时照常整页跳转）。**点某一天会在热力图下方列出那天的所有文章**（标题 + 链接 + 阅读时长 + 标签），再点同一天收起。新增两个 JSON 接口：`GET /api/about/calendar?year=YYYY`（复用 `contribution_calendar()`，口径与 SSR 完全一致）与 `GET /api/about/day?date=YYYY-MM-DD`（复用 `posts_on_day()`，同一套时区换算）。键盘可操作：整张图一个 Tab 停靠点，方向键 ±1 天 / ±7 天、Home/End 首尾；格子由 `<span>` 升级为 `<button>`，网格 `role` 从 `img` 换成 `group`（否则 `role="img"` 会把子按钮当装饰吞掉）。交互脚本是新增的 `app/static/about.js`（页面级脚本，与 `admin-extra.js` 同一模式，能吃到 `IMMUTABLE_CACHE`）。
- **Unifont 中文子集**：`unifont-cjk-common-18.0.01.woff2`（99 KB / 3781 字形）—— GB2312 一级字库（3755 字）并上博客自身用到的 CJK 字符（1102 字，其中 25 字不在一级字库）。两个 `@font-face` 都加上 `unicode-range`，让浏览器**只在该范围真的出现字形时才下载**对应文件：`auto` 档一个 Unifont 文件都不请求，切到「等宽」才下载。许可证沿用 `OFL-Unifont.txt`（整份 Unifont 的 OFL 全文，不按子集拆分）。

### Changed

- **外观菜单点选项不再自动收起**：原来点任何一个选项都会调 `closeAppearance()`，用户想在同一面板里连续调「主题 → 配色 → 字体」时每点一次就被打断，得重新打开面板。现在点选项只应用设置，面板只在三种情况下收起：点面板外、按 `Esc`、再点一次触发器按钮。
- 「阅读」菜单的图标从「翻开的书」换成**滑块 / 拨杆**：这个菜单里装的是评论区（显示/隐藏）+ Vim 按键（关/开），两组都是「阅读时的行为开关」，滑块的语义就是「若干开关、停在哪一档」；气泡只表意评论区、键盘只表意 Vim，都只覆盖一半。

## [2.17.0] - 2026-12-24

### Added

- **标签页双视图（列表 / 词云）**：`/tags` 现在有两种显示方式 —— 原来的「标签名 + 进度条 + 文章数」列表，以及按文章数量分 7 档字号的**词云**（`clamp()` 让它在窄屏也合适，字号映射用 min-max 归一而不是 `count/max`，否则标签分布集中时大家会挤在一两档、词云没层次）。页头有一个分段切换控件，后台「设置 → 列表与排序」可以设默认值；访客的选择存 `localStorage["tagsview"]`，由 `_theme_init.html` 在 CSS 之前落到 `<html data-tags-view>` 上，不会先闪一下列表。两种视图都留在 DOM 里、用 CSS 显隐，这样禁用 JS 时切换仍然成立（代价只有几 KB HTML）。
- **关于页新增 GitHub 风格贡献热力图**：53 周 × 7 天的小方块阵，颜色深浅表示当天发了多少篇文章（5 档，直接用站点 `--accent` 逐级调色，四套皮肤自动跟着变）。数据来自 `posts.published_at` 按日聚合（**草稿与评论都不算**），时区口径与归档页的 `archive_groups()` 保持一致（记录里带偏移就用记录偏移，没有才回落站点时区），所以同一篇文章在归档页和贡献图里落在同一天。支持 `?year=YYYY` 切换年份（做成年份链接而不是下拉，因为下拉得挂 `change` 事件、而链接天然无 JS 可用），默认显示最近 52 周。窄屏横向滚动。
- **字体切换**：外观菜单新增「字体」组，六档 —— 跟随皮肤 / 衬线 / 无衬线 / 圆体 / 等宽 / 像素，与皮肤**解耦**（例如在「海岛」皮肤下选「等宽」）。为此把 `body { font-family }` 收敛成 `--font-body` token（原来 island 与 bubbletea 是各自在 `body` 上硬写 `font-family`），`--font-rounded` 也从 island 块提到 `:root`（否则非 island 皮肤选「圆体」会拿到未定义变量、`font-family` 整条作废并静默回落成浏览器默认字体）。后台「设置 → 外观 → 皮肤与字体」可设默认值。
- **自托管 GNU Unifont 18.0.01 拉丁子集**（`unifont-latin-18.0.01.woff2`，15.6 KB / 1490 字形）：[xzos.net](https://xzos.net) 全站用的就是它，页面上那行 `Font: GNU Unifont 18.0.01` 是真的。许可证 **SIL OFL 1.1**（字体同时是 GPLv2+ 字体嵌入例外双许可，本项目取 OFL），许可全文落在 `app/static/fonts/OFL-Unifont.txt`，重裁命令与验证写进 `app/static/fonts/README.md`。**只打包拉丁子集**，中文字形继续走系统字体回退（全量 Unifont 有 5.3 MB）。

### Changed

- `body` 的正文字体改为走 `--font-body` token（原来硬编码 `var(--font-sans)`），后台 `.admin-body` 同样跟随。
- 外观面板 `max-height` 从 `420px` 抬到 `540px`：加了「字体」组之后内容高 534px，420px 会把「代码行号」切成两半。

## [2.16.0] - 2026-12-24

### Changed

- **页头右上角的「外观」面板拆成三个独立菜单**：**外观**（主题 / 配色 / 代码行号）、**版式**（正文宽度 / 章节侧栏）、**阅读**（评论区 / Vim 按键）。原来一个面板塞 6 组 18 个按钮，想改「深色」得先扫过一排不相干的开关，功能边界是糊的；拆开后每个菜单只管一件事，面板也各自变矮（`max-height` 从 640px 收到 420px，阅读面板因为要给 Vim 速查浮层让位保留 576px）。三个 `<details>` 互斥，点开一个会收起另外两个。
  代码行号归到「外观」而不是「版式」：它只切代码块左侧那条行号槽的显隐，不改正文宽度与对齐，跟主题 / 配色同属「看见什么」。
- **后台侧栏只保留「外观」一个菜单**（主题 / 配色 / 代码行号）。原来三个下拉在窄侧栏里会互相遮挡，而且正文宽度 / 章节侧栏 / 评论区 / Vim 按键在后台本来就无处可施（`admin.js` 只接了皮肤 / 配色 / 行号）—— 要改这些走后台「设置」页的对应分区。

### Added

- 外观菜单「Vim 按键」组旁边加了一个**问号速查浮层**：悬停 / Tab 聚焦 / 点击都会展开，列出 `j/k`、`d/u`、`f/b`、`gg/G`、`0/$`、`H/L`、`/`、`?`、`r`、`Esc` 十个键位。浮层向上展开、完整落在面板内（面板的 `overflow` 会裁掉绝对定位后代，所以不能用 `position: fixed` + JS 算坐标）；键盘聚焦用 JS 判 `:focus-visible`，因为 Esc 收起后按钮仍握着焦点，纯 CSS 兄弟选择器会让浮层立刻弹回来。

## [2.15.0] - 2026-12-24

### Added

- **GitHub Pages 在线演示站**：[`flykhan.github.io/inkstone`](https://flykhan.github.io/inkstone/)。新增 `scripts/build_pages.py`（把站点用演示数据爬成纯静态文件：49 个 URL / 89 个文件 / 3.6 MB，URL 改写 1006 处，内置坏链检查 1057 条引用 0 问题）与 `.github/workflows/pages.yml`（`app/` 或导出脚本变动时自动重新构建发布）。演示站里的搜索是**客户端检索**（`search-index.json` + 拦截 `fetch("/api/search")`，匹配与排序规则复刻服务端），与服务端对拍 7 条查询 0 不一致；评论与后台登录在静态站上换成提示条。
- 后台「设置 → 外观 → 版式」新增**正文宽度**与**章节侧栏显隐**两个开关的正式文档（见 `docs/DESIGN.md`）。

### Changed

- 演示数据 `scripts/seed_demo.py` 去个人化：站点名「砚边 · 示例站」、作者「示例作者」、页脚「演示站点」，并**置空 `site_repo_url`**（原来会漏出作者的 GitHub 账号）。新增 `make demo` / `./scripts/demo.sh` 一键起去个人化演示站（独立库 `data/demo/`，不碰真实数据）。

### Removed

- **移除「正文对齐」设置**（`layout_align`，居中 / 靠左 / 靠右）。2.14.0 引入后用户反馈多余，连同 `data-layout-align` 属性、`localStorage["layoutalign"]`、后台 `?section=layout` 里的那一行、以及对应 CSS/JS/文档一并删除。**正文宽度与章节侧栏两个开关保留**；宽屏正文固定居中。

### Fixed

- 海岛报头波浪在动画末尾露出缺口（`right` 从 `calc(clamp(...) - 128px)` 改成 `-128px`；128px 是漂移量、与容器 padding 无关，带 clamp 的写法在 1280px 视口下仍缺 32px）。

## [2.14.0] - 2026-12-24

### Added

- **外观菜单从 3 组扩到 6 组**：新增「版式 / 内容 / 按键」三组，共 **6 组 18 个按钮**。
  - **版式**：正文宽度（窄 620 / 标准 680 / 宽 780px）、章节侧栏（显示 / 隐藏）。两者**只在宽屏 ≥1100px 生效** —— 窄屏本来就是单栏，而且窄屏的目录侧栏是 FAB 底部抽屉，在这里动它等于把手机上的目录一起杀掉。版式组内两个小标题共用组标题 + 次级小标题（`.appearance__label`），不各占一个 `.appearance__group`，否则面板会被组间距撑得更长。
  - **内容**：评论区显隐（`show_comments`）。关掉只是「不显示」，评论数据、待审队列与已有内容都保留，随时可以打开。
  - **按键**：Vim 键绑定开关（`vim_keys`，默认关）。
  - 三组开关的取值以 `<html>` 上的 `data-show-comments` / `data-layout-width` / `data-layout-toc` / `data-vim-keys` 为**唯一契约**：后端按白名单归一后输出，前台 CSS 与 JS 只读属性、不读库（非法值会让属性落到第三种分支上静默失效）。另有 `data-default-*` 镜像，由 `_theme_init.html` 在样式表之前写入 —— 既防首屏闪烁，又让「另一个标签页删掉 `localStorage` 键」时能回落到站点默认而不是上一个覆盖值。偏好分别存 `localStorage["showcomments"|"layoutwidth"|"layouttoc"|"vimkeys"]`。
- **Vim 键绑定**（`vim_keys`，默认关，在「外观 → 按键」里打开）：`j` / `k` 一行（40px）、`d` / `u` 半屏、`f` / 空格 一屏、`b` / `Shift+Space` 上一屏、`gg`（600ms 内连按两次 `g`）顶 / `G` 底、`0` / `$` 横向两端、`H` / `L` 后退 / 前进、`/` 复用命令面板、`?` 快捷键帮助浮层、`r` 刷新、`Esc` 关帮助。三条硬规矩：输入态（`input` / `textarea` / `select` / `contenteditable`）一个键都不拦；带 `Ctrl` / `Cmd` / `Alt` 的组合一律放行（不抢 `Cmd+L` / `Cmd+R` / `Cmd+F`）；帮助浮层与命令面板开着时不抢键。每次按键现读 `<html>` 属性，菜单里随手一按就能开关，不必刷新。
- **后台设置新增两个分区**：`?section=layout`（版式：宽度 / 章节侧栏）与 `?section=keys`（键绑定：Vim 键开关）；`?section=comments` 里多一个「在文章页显示评论区」（`show_comments`）。默认设置键从 16 个增到 **20 个**。

### Changed

- **外观菜单从 3 组扩到 6 组**（18 个按钮），面板 `max-height` 随之从 `min(70vh, 480px)` 放宽到 `min(76vh, 620px)`：6 组内容实测高 791px，480px 只露出 478px。
- **文章页不再渲染「继续阅读」（相关推荐）与「关于作者」**：两块内容下线，页面更短更安静。`prev_post` / `next_post` 的轨迹条（`.post-nav`）保留不动。

### Fixed

- **海岛报头波浪在动画末尾露出 18px 缺口**：`[data-skin="island"] .masthead::after` 的 `right` 原来是 `calc(clamp(1.125rem, 4vw, 2rem) - 128px)`，元素右边缘只到「容器右边缘 + (128px − padding)」，而漂移动画要走满 128px —— 390px 视口下 padding 是 18px，周期末尾右边缘只剩「容器右边缘 − 18px」，右侧露出缺口后瞬间跳回。改成平的 `right: -128px`：这 128px 是**漂移量**、与容器 padding 无关，只有平值在所有宽度下都对（写成 `calc(clamp(...) - 146px)` 在 1280px 视口下又变成缺 14px）。逐相位实测（0 / 1600 / 3200 / 4800 / 6400 / 6900ms）波浪右边缘 518 → 391.8px，**全部 ≥ 容器宽 390px**。
- **外观面板把「正文宽度」那一行按钮从中间切断**：新增三组后内容高 791px，而 `max-height: 480px` 只露出 478px，按钮被切成两半，第一眼像渲染 bug 而不是「下面还有内容」。放宽到 620px 后（900px 高视口下 `clientHeight` 618）整个「版式」组完整可见，滚动量减半；矮视口仍受 76vh 约束，不会顶出屏幕。
- **清掉 `related_posts` 死参数与 `.related` / `.author-box` 死样式**：模板停止渲染后，`routes_public.py` 里那行 `related_posts=repo.related_posts(post, limit=3)` 与 `repo.related_posts()` 已无调用者（`scripts/` 里也没有），一并删除；`style.css` 里两块死样式同步清掉（核查确认已无残留，只剩同名的 `.comment__author` 评论作者名，那是另一个组件）。

## [2.13.4] - 2026-12-24

### Fixed

- **点目录项跳转后，目标标题被吸顶导航栏挡住**：`html { scroll-padding-top }` 用的是写死的 `--header-h: 68px`，但手机顶栏会换成两行（品牌行 + 导航行），实测高 108px —— 于是标题落点比顶栏底边还高 20px，上半截被盖住。桌面端顶栏 69px，所以一直没人发现。
  改成用 JS 量 `.topbar` 的真实高度、把 `scroll-padding-top` 以 inline style 写到 `<html>` 上（`ResizeObserver` 盯顶栏 + `resize` / `orientationchange` 防抖 + `document.fonts.ready` 各触发一次）。之所以不写死一个移动端断点：顶栏高度是**内容**的函数（换行、字号、皮肤），四套皮肤的 `border-bottom` 就不同（实测 108.1 / 108.5 / 109 / 109.7px），写死必然再次失准，而且失准方向永远是「留不够」。
  四套皮肤 × 4 档视口（360 / 390 / 768 / 1280）共 16 种组合实测，标题落点都在顶栏底边下方 20px；`#comments`、`#comment-<id>` 这类横向锚点同样不再被挡；不刷新页面直接把视口从 390 拉到 1280，偏移会跟着从 128px 变成 89px。无 JS 时退回 CSS 的 88px（手机上仍会被挡 20px），属渐进增强的代价。

## [2.13.3] - 2026-12-24

### Fixed

- 首页报头标题只在中文标点处换行（不再从英文单词中间断开）。

## [2.13.2] - 2026-12-24

### Changed

- 首页去掉右侧栏，正文改单列 720px 居中。

## [2.13.1] - 2026-12-24

### Fixed

- **终端皮肤下「回到顶部」与「目录」两个浮动按钮在手机上重叠**：`.toc-fab` 的离底偏移是照「`.to-top` 停在 `clamp(0.9rem, 3vw, 2rem)`」算的，但终端皮肤为了躲开底部固定的 key-hint 帮助条把 `.to-top` 抬到了 `calc(2.25rem + 0.75rem)`（48px），FAB 还按 14.4px 算 —— 两个 42px 的按钮在 390px 视口下实测重叠 13.6px。现在引入 `--to-top-bottom` 这个 token 表示 `.to-top` 的离底距离，`.to-top` 与 `.toc-fab` 都从它派生；皮肤要抬高按钮时只改自己 token 块里的这一行，FAB 自动跟着挪。四套皮肤实测间距都是 12px。
- **终端皮肤下品牌方块里的 `[` `]` 与「砚」叠成一团**：方块是 `display: grid`，两个伪元素是格子项，隐式行让 `[` / 砚 / `]` **各占一行**（实测 `grid-template-rows: 16px 16px 16px`），三行共 48px 塞进 30px 高、`overflow` 可见的方块，于是行与行互相压住。改成 `display: flex` + `width: auto; min-width: 2rem; padding-inline: 0.2em`，三个字形横排成 `[砚]`（45.27×30），其余三套皮肤的方块不受影响（它们的 `.brand__seal` 没有这对括号伪元素，仍是 30px 见方）。

## [2.13.0] - 2026-12-24

### Added

- **第四套皮肤「终端 / Bubble Tea」（`bubbletea`）**：外观菜单里写作「终端 · Bubble Tea」，后台「设置 → 外观 → 主题皮肤」里写作「终端（Bubble Tea）」。视觉语言照 [charmbracelet/bubbletea](https://github.com/charmbracelet/bubbletea) 的 examples 与配套库（bubbles / lipgloss / tone）用原生 CSS 重新实现，不打包上游任何代码：等宽字体贯穿全站、方中带圆（6px）的面板 + 1.5px 硬边框、**不用柔和阴影**、底部固定 key-hint 帮助条、`>` 游标表示当前项、`## ` / `### ` 标题前缀、`█` / `░` 块状阅读进度条、` • ` 元信息分隔、渐变进度条、跳变式动效（`steps(1, end)`）。四套皮肤 × 明暗 = **8 种组合**。
- 终端皮肤的两个 token 块（`[data-skin="bubbletea"]` 与 `[data-skin="bubbletea"][data-theme="dark"]`）与配套组件覆盖：`app/static/style.css` 第 1 节与「24d. bubbletea 终端皮肤」、`app/static/highlight.css` 的两套终端代码配色、`app/static/admin.css` 的「21. 终端皮肤（Bubble Tea）覆盖」与登录页。配色取自 **charmbracelet/tone**（Charm™ 官方配色系统，Apache-2.0）：中性色 12 级 Pepper `#201f26` → Salt `#f7f6fb`、Charple ramp 五档（`Jelly` → `Hazy`）、状态色 Julep / Turtle / Mustard / Cherry 等，共 **36 个 `--bt-*`** token。
- **代码行号开关**：页头「外观」菜单新增第三组「代码行号」（关闭 / 显示），偏好写 `localStorage["linenos"]` 并持久化。后台「设置 → 外观 → 代码」有「新访客默认显示代码行号」（`default_line_numbers`，`"0"` / `"1"`）。`<html>` 上同时带 `data-line-numbers="on|off"`（当前生效值）与 `data-default-line-numbers="0|1"`（站点默认），首屏内联脚本在样式表之前落定属性，不会先闪一下无行号。
- **首页精选可配置**：新增 `featured_mode`（`manual` 手动 / `views` 按阅读量 / `off` 关闭，默认 `manual`）与 `featured_count`（1 / 2 / 3，默认 1）。后台三个入口：设置页 `?section=featured`（模式 + 篇数）、文章列表每行的星标切换（`POST /admin/posts/{id}/feature`）、编辑器里的「设为精选」复选框。数据库 `posts` 新增 `featured INTEGER NOT NULL DEFAULT 0`，`_migrate()` 给老库补列并建索引 `idx_posts_featured`。
- **窄屏 / 手机端的文章目录**：`< 1100px` 时右下角出现 FAB「目录」，点开是底部抽屉；`≥ 1100px` 仍走原来的 sticky 侧栏，两套逻辑互斥。

### Changed

- `scripts/check_tokens.py` 从 6 种组合扩到 **8 种组合**（新增 `bubbletea-light` / `bubbletea-dark`），对比度断言从 119 对增到 **155 对**，声明的 token 块从 12 个增到 **16 个**（`style.css` 8 个 + `highlight.css` 8 个）。
- 配色系统做了一次全量复审与校准。起点是 2.12.1 修掉的那个 island 代码块 bug（`.prose pre code` 把 `var(--ink)` 写死，深棕代码底上只有 1.98:1）：既然「皮肤自己的底色」和「正文墨色」能撞成那样，就不只修那一处了，而是把四套皮肤 × 明暗的所有文字色重新压了一遍。`--accent` / `--pine` 这类**文字色**现在的口径是：压在 `--bg` / `--surface` / `--surface-2` / `--bg-deep` 四种纸底上都要过 4.5:1，而不是只验其中一种。
- 后台设置页从「五个 `<section>` 平铺在一页」改成**一级分组 + 二级分区**的层级导航，每个分区一个独立 URL（刷新、收藏、分享都停在当前这一节，且不依赖一行 JS）：

  | 分组 | 分区 URL | 内容 |
  |---|---|---|
  | 站点 | `?section=basic`（默认） | 基本信息：标题、副标题、描述、页脚、项目地址 |
  | 站点 | `?section=author` | 作者信息 |
  | 站点 | `?section=about` | 关于页 Markdown |
  | 内容 | `?section=list` | 列表与排序 |
  | 内容 | `?section=featured` | 精选文章（模式 + 篇数） |
  | 内容 | `?section=comments` | 评论开关 |
  | 外观 | `?section=skin` | 主题皮肤（默认皮肤） |
  | 外观 | `?section=code` | 代码块（新访客默认显示代码行号） |
  | 账号 | `?section=password` | 修改密码（独立端点 `/admin/password`） |

- `save_settings` 从「整页字段全量覆盖」改成**只覆盖本分区字段**：先读现值，按分区的字段白名单覆盖，`repo.update_settings` 只 upsert 传进来的键。复选框类字段（`allow_comments`、`default_line_numbers`）走「没提交 = 关」语义——浏览器不勾选时根本不提交这个键，若沿用文本字段「没出现就保持原值」的做法，评论开关永远关不掉。
- 首页精选区从「自动拿最新一篇」改成按上面的策略取 1–3 篇，**并且不再从「最新文章」列表里摘文章**：精选是额外的高亮，不是替代第一条。首页第 1 页因此从 `per_page - 1` 条变回 `per_page` 条（分页总数仍来自 `count_published()`，不会因为多显示一篇而错页）。1 篇时保持原来的单卡大版式（`.feature`），2–3 篇用 `.feature-grid` 网格。kicker 文案跟着策略走：手动模式写「精选」，按阅读量模式写「最热」。
- 外观菜单从「三选一」的皮肤组扩到四选一，并新增第三组「代码行号」；菜单底部提示改成「主题与代码行号偏好保存在本浏览器；未选择时使用站点默认设置」。
- `scripts/verify_site.py` 的皮肤白名单 `SKIN_IDS` 扩到 `("ink", "nes", "island", "bubbletea")`，「外观」菜单断言从「三套皮肤 × 三种配色」扩到四套（检查项数不变，95 项）。
- `scripts/smoke_test.sh` 的设置页断言改抓 `/admin/settings?section=skin`：分区化之后默认的 `/admin/settings` 落在 `basic` 分区、页面里没有 `default_skin`，照旧抓默认页会把「皮肤选项不见了」误报成 bug。断言同时补上 `value="bubbletea"`。
- 文档同步：`README.md`、`SPEC.md`、`docs/DESIGN.md`、`docs/BACKLOG.md`、`DEPLOYMENT.md`。

### Fixed

- **「只改主题皮肤」会把关于页正文清空、并把评论静默关掉**：旧 `save_settings` 把 13 个设置键**无条件全量写库**，每个键都从表单里 `form.get()` 取值，没提交就按空值或默认值写。这个写法配上旧的「五个 section 平铺在一页」还勉强能跑（表单里什么都有），一旦设置页改成只渲染一个分区，提交「主题皮肤」那一节时表单里就只剩 `default_skin`——另外 12 个键会被一次性覆盖：**7 个清空成空串**（`site_subtitle` / `site_description` / `author_bio` / `author_avatar` / `footer_text` / `site_repo_url` / **`about_md`**），**5 个重置成默认值**（`site_title` / `author_name` → 「砚边」、`posts_per_page` → 8、`post_order` → `published`、**`allow_comments` → `0`，评论被静默关掉**）。这是分区化重构**顺手修掉的潜在事故**：现在每个分区只写自己白名单里的字段，`repo.update_settings` 只 upsert 传进来的键，越权写不到别人。
- **首页「最新文章」的第一条被精选吃掉**：旧逻辑是 `featured = posts[0]` 再 `posts = posts[1:]`，等于「永远拿最新一篇当精选」，而且把它从列表里删掉了。读者在首页反而看不到刚发的那篇（除非点进精选卡片），列表第一条变成了它的上一篇。现在精选区是独立的一层，列表一条都不少。
- **`manual` 模式下一篇都没标记时首页仍会显示精选区**：现在直接不渲染（无占位噪音）。升级后老库补出来的 `featured` 全是 0，首页精选区会空着——这是有意的：宁可空着，也不要再退回「最新一篇自动当精选」那个没有语义的行为。
- **island 打印时行内代码几乎隐形（1.04:1）**：`--hl-name` 只在 `.highlight` 元素上定义，行内代码不在其中，只能回落到 `--island-code-ink`（奶油白）；而打印时 `--code-bg` 被 `@media print` 重钉成浅灰，于是「浅字印白底」。把 `[data-skin="island"] .prose code:not(pre code)` 这条规则包进 `@media screen`，打印时字色交回基础规则再被打印块重钉成 `--print-accent-strong`（9.73:1）。bubbletea 的同一条规则一开始就写在 `@media screen` 里。
- **island 的复制失败态与常态同色**：`.is-failed` 没有 island 专属规则，会被 `--code-muted` 覆盖，点「复制」失败和成功前长得一模一样。直接放开 `--accent` 又压在深棕代码底上只有 3.02:1，改用语法色里的 `--hl-error`（7.27:1 代码底 / 6.49:1 工具条底），与 bubbletea 的写法一致。
- **island 的 `--accent` / `--pine` 在部分纸底上差一点**：`--accent` `#0f7a6f` → `#0e7368`、`--pine` `#3d7a32` → `#39732f`。旧值在 `--bg` 上是 4.88:1（刚好过），但在 `--bg-deep` / `--surface-2` 上只有 **4.27 / 4.46:1**——链接落在页脚或次级块上就掉到 AA 以下。
- **bubbletea 的 `--accent` 在 `--surface-2` 上不够**：浅色 `#6b50ff` → `#5741cf`、深色 `#8b75ff` → `#b397ff`。上游 CharmTone 的原始值压在本皮肤的 `--surface-2` 上只有 **3.37 / 3.30:1**（深色压 `--surface` 是 3.99:1）。
- **ink 深色下后台品牌方块的白字只有 2.59:1**：`admin.css` 把品牌方块的字色硬编码成 `#fffdf8`，而只有 ink 皮肤没有别的皮肤覆盖这条规则；ink 深色下 `--accent` 是 `#e08a63`，白字压上去 2.59:1。改成 `var(--admin-on-accent)`（每个皮肤各自定义，深色下是墨色）。
- **island 的函数名与标识符同色**：`--hl-func` 原来和 `--hl-name` 同值（都是 `#f4ecdc`），函数名只能靠 `font-weight: 600` 区分。改成上游 CodeBlock 同款的 `#61afef`（6.66:1），深色版取更亮一档的 `#7cc0f5`（9.09:1）。这是音色改动不是对比度改动。

### 注意

- **bubbletea 的深色才是主面貌**：经典终端 `#201f26`（Pepper 底）是这套皮肤的设计原点，浅色 `#f7f6fb` 是它的「反相」版本，不是另一套设计。两套主题的代码块面板**都是深的**（`#201f26` / `#17161c`），语法高亮色因此都是浅色系。
- **`--accent` 是为过 AA 调过的版本，上游 CharmTone 原值保留在 `--bt-*`**：`--bt-charple` `#6b50ff`、`--bt-hazy` `#8b75ff` 等原值不动，只用于语法高亮与装饰；`--accent` 与它们分工不同，改皮肤时不要互相覆盖。理由记在 `docs/DESIGN.md` 的「与上游的刻意偏离」一节。
- 上游 CharmTone 里**大量颜色本身不达 AA**（中性色 Oyster `#605f6b` 压在 Steep 上 4.25:1、Julep `#00ffb2` 压浅底过不了 4.5:1……）。本项目的做法是把它们当**装饰色**用（`--bt-*`），文字色一律另配压深/提亮的版本，四套皮肤 × 明暗的全部文字色都由 `check_tokens.py` 逐对断言。
- **终端皮肤的帮助条、`>` 游标、`## ` 前缀、`█` 进度条都是本站按 examples 的渲染假设重画的**，不是上游的网页组件——上游是终端框架，没有「网页主题」这回事。`‹ 1/3 ›` 分页与 `=` 分隔线在 examples 里并不存在，因此没有实现。
- **中文没有等宽字体可裁**：`--font-term` 是系统等宽栈（`ui-monospace` / `SFMono-Regular` / Menlo / Consolas / DejaVu Sans Mono / Liberation Mono / Noto Sans Mono CJK SC / Sarasa Mono SC），**不新增任何字体文件**，默认皮肤零额外字体请求。中文缺等宽字体时浏览器回落到系统 CJK 字体，那本来就是终端渲染中文的样子。
- 代码行号默认**关闭**；行号是 CSS `counter()` + `.code-line::before` 画的，不在 DOM 文本里，所以复制按钮拿到的 `textContent` 与原文逐字节一致（拆行时行尾的 `\n` 会补回去），复制逻辑一行没改。
- 窄屏目录的无 JS 兜底：禁用 JS 时目录变成**正文流里的内联目录**（`order: -1` 提到正文前、`max-height: 60vh` 可滚），不是直接消失。目录 DOM（`#post-aside` / `#post-toc` / `#toc-list`）复用同一份，没有复制第二份。

## [2.12.1] - 2026-12-24

### Fixed

- **海岛皮肤的代码块几乎读不出来**：`.prose pre code` 把颜色写死成 `var(--ink)`，而 island 的代码底是深棕 `#2b2118`、正文墨色是棕 `#6b4a2a`，两者对比度只有 **1.98:1**——纯文本代码块（没有语法着色的那种）整块糊在底色里。改成 `color: inherit`，跟随 `.highlight pre` 的 `--hl-name`；该值与 `--code-bg` 的对比度本来就由 `scripts/check_tokens.py` 逐皮肤校验（island 下 13.41:1）。这个 bug 只影响代码底比正文深的皮肤，纸墨与 NES 因为代码底是浅色所以一直没暴露。

## [2.12.0] - 2026-12-24

### Added

- **海岛皮肤（`island`）**：第三套皮肤，外观菜单里写作「海岛 / 治愈系」。视觉语言照 [animal-island-ui](https://github.com/guokaigdg/animal-island-ui)（动森风）用原生 CSS 重新实现，不打包上游的 React 组件：暖奶油羊皮纸底 + 大地棕文字 + 薄荷青点缀，大圆角 pill、带 3D 按压感的游戏按键主按钮、波点墙纸与燕尾飘带标题。三套皮肤并存后 `ink` / `nes` / `island` 各支持浅色 / 深色，共 6 种组合。
- 前台 `style.css` 新增 island 的两个 token 块（`[data-skin="island"]` 与 `[data-skin="island"][data-theme="dark"]`）和组件覆盖；`app/static/highlight.css` 新增两套 island 代码高亮配色；`app/static/admin.css` 补上后台与登录页的 island 皮肤。
- **自托管圆体字体**：`app/static/fonts/nunito-latin-{500,700,900}-normal.woff2`（Nunito，SIL OFL 1.1，三个字重各约 13 KB，共约 40 KB）与许可文件 `OFL-Nunito.txt`。只在 `data-skin="island"` 下通过 `--font-rounded` 引用，默认 `ink` 与 `nes` 皮肤不会请求；中文没有圆体，回落到 `ui-rounded` / `Yuanti SC` / `YouYuan` 一路的系统字体栈。

### Changed

- `scripts/check_tokens.py` 从 4 种组合扩到 **6 种组合**（`light` / `dark` / `nes-light` / `nes-dark` / `island-light` / `island-dark`），对比度断言从 83 对增到 119 对，声明的 token 块从 8 个增到 12 个。新增硬断言：`TOKEN_BLOCKS` 里声明的每个 token 块都必须存在且非空，缺一块直接报错失败——此前缺块会静默回落到 ink 的配色，对比度断言照样全绿，等于「声明了但一点没生效」也没人发现。
- `scripts/verify_site.py` 的皮肤白名单抽成 `SKIN_IDS = ("ink", "nes", "island")`，「外观」菜单断言从「两种皮肤 × 三种配色」扩到三套皮肤；检查项数不变（95 项）。
- `scripts/smoke_test.sh` 的后台设置页断言补上 `value="island"`。
- 外观菜单与后台「设置 → 主题」的默认主题选项新增海岛，`default_skin` 的合法取值扩到 `ink` / `nes` / `island`（`app/routes_admin.py` 与 `app/templating.py` 两处白名单同步）。
- 文档同步：`README.md`、`SPEC.md`、`docs/DESIGN.md`、`docs/BACKLOG.md`、`app/static/fonts/README.md`。

### 注意

- island 的**深色是本项目自行扩展的**：上游 animal-island-ui 只有浅色，全文没有 `prefers-color-scheme`，深色那套配色是本项目自己配的，不代表上游设计。
- 上游主色薄荷青 `#19c8b9` 压在本皮肤的奶油底上只有 1.72:1（对 `--bg-deep`）～1.97:1（对 `--bg`），上游次级文字色 `#9f927d` 也只有 2.50–2.86:1，两个都远不到 4.5:1，当文字色用等于消失。本项目把 `--accent`（文字 / 链接色）压深成青绿 `#0f7a6f`（对 `--bg` 4.88:1），原始薄荷青保留为装饰色 `--island-mint`，次级文字同样压深。**这是有意的偏离**，理由记在 `docs/DESIGN.md` 的「与上游的刻意偏离」一节。
- island 的代码块是**深棕底**（上游 CodeBlock 就是 `#2b2118`），在浅色主题的页面上也是深的，语法高亮色因此是浅色系；打印时会回落到 `print-*` 的深色墨值，不会把深棕底印到纸上。
- 中文没有圆体可裁：中文字体裁到常用字集（GB2312）单字重就有 1.1 MB 上下——分享卡那套微米黑子集就是 1.12 MB——而 Nunito 三个字重加起来才 40 KB，为三套皮肤之一付中文字体不划算。island 的圆体风味主要靠拉丁字母、数字和圆角 / 3D 按钮体现，Linux 上中文会退成思源黑体方体。

## [2.11.2] - 2026-12-23

### Fixed

- 发布时间可以填成未来时刻。`repo.save_post()` 是后台保存、Markdown 导入与 `import_post.py` 唯一的写库口，现在会把晚于当前时间（容差 `FUTURE_GRACE_SECONDS = 120` 秒）的 `published_at` 拉回保存时刻并记一条 warning。此前三条路径都照单全收，文章立刻公开却显示成未来的日期，按发布时间排序时压住更新的文章，RSS / JSON-LD 里还会出现「修改时间早于发布时间」这种自相矛盾的数据（文章页 JSON-LD 早就做了钳制，`app/feeds.py` 的 JSON Feed 没有，本次一并补上）。
- 后台「写文章」的发布时间默认填当前时间（此前输入框是空的，只靠一句「留空则用当前时间」的提示）；保存后若发布时间被拉回保存时刻，跳转时会提示「发布时间晚于当前时间，已按保存时刻记录」（flash 码 `saved_future`）。
- Markdown 导入的结果里，发布日期落在未来时注明「该时间晚于当前时刻，已按导入时刻保存」。
- `scripts/verify_site.py` 新增两条检查：文章页 JSON-LD 的 `datePublished` 与 `feed.xml` 的 `pubDate` 都不该晚于当前时间。

## [2.11.1] - 2026-12-22

### Fixed

- 自托管像素字体的 MIME 类型：部分 Python 发行版的 `mimetypes` 表里没有 `.woff2`，`StaticFiles` 会把它回落成 `application/octet-stream`，与 `X-Content-Type-Options: nosniff` 同时出现时可能被严格浏览器拒绝。`app/main.py` 启动时显式登记 `font/woff2` / `font/woff`，`verify_site.py` 也断言字体响应的 `Content-Type` 为 `font/woff2`。

## [2.11.0] - 2026-12-22

### Added

- **双主题皮肤**：`data-skin` 与 `data-theme` 拆成两个维度，提供「纸墨（`ink`，默认）」与「NES 像素（`nes`）」两套皮肤，每套都支持浅色 / 深色。NES 皮肤参考 [NES.css](https://github.com/nostalgic-css/NES.css)（MIT）的 8-bit 视觉语言——直角、阶梯像素边框、硬偏移阴影、复古限定色板——但复用现有 DOM 与 token，不整包引入它的 Bootstrap Reboot。
- **后台默认主题设置**：`settings` 表新增 `default_skin`（默认 `ink`），后台「设置 → 主题」可选纸墨或 NES 像素。访客在页头「外观」里手动选择后会写入 `localStorage["skin"]`，本地偏好优先于站点默认；清除本站数据或换设备后按后台默认值显示。
- **统一「外观」菜单**：前台页头、后台侧栏与登录页共用同一个 `<details>` 弹层，包含主题（纸墨 / NES 像素）与配色（跟随系统 / 浅色 / 深色）。原来的太阳/月亮切换按钮被它替代。
- **自托管像素字体**：`app/static/fonts/press-start-2p-latin.woff2`（Press Start 2P，SIL OFL 1.1，裁切后的拉丁子集 4.4 KB）与许可文件 `OFL-PressStart2P.txt`。只在 `data-skin="nes"` 下被 `--font-pixel` 引用，默认 `ink` 主题不会请求这个字体。

### Changed

- 首屏防闪烁脚本抽成 `app/templates/_theme_init.html`，前台、后台、登录页共用：先按 `localStorage["skin"]` / `data-default-skin` 确定 `data-skin`，再按 `localStorage["theme"]` / 系统偏好确定 `data-theme`，并同步 `theme-color`。
- `app/static/style.css` 新增 NES 皮肤 token 块（`[data-skin="nes"]` 与 `[data-skin="nes"][data-theme="dark"]`）和组件覆盖；`app/static/highlight.css` 新增两套 NES 代码高亮配色；`app/static/admin.css` 补充后台与登录页的 NES 皮肤。
- `scripts/check_tokens.py` 扩到 4 种组合（`light` / `dark` / `nes-light` / `nes-dark`），共 83 对对比度断言，并检查打印重钉覆盖 NES 皮肤；`@font-face` 的 `font-family` 字面族名不再被字体栈检查误报。
- `scripts/verify_site.py` 从 89 项扩到 93 项：检查每页 `data-skin` / `data-default-skin` 合法且一致、外观菜单含两种皮肤与三种配色、`style.css` 含 NES 规则与 `@font-face`、像素字体文件可访问且不超过 20 KB。
- 文档同步：`README.md`、`DEPLOYMENT.md`、`SPEC.md`、`docs/DESIGN.md`、`docs/BACKLOG.md`、`app/static/fonts/README.md`。

### Fixed

- 打印配色重钉同时覆盖 `[data-skin="nes"]` 与 `[data-skin="nes"][data-theme="dark"]`，NES 皮肤的像素边框、阴影与底色不会印到纸上。
- 后台 `admin.js` / 前台 `app.js` 的皮肤、配色状态在标签页之间通过 `storage` 事件同步，避免两个标签页状态不一致。

## [2.10.0] - 2026-12-16

### Changed

- 页脚收成一行：`页脚文字 · RSS · GitHub`（后台「页脚文字」原样输出，为空时回落到 `© 年 站名`）。原来的三栏页脚把页头的主导航（首页 / 归档 / 标签 / 关于 / 后台）和站名又列了一遍，还额外硬编码了第二份「FastAPI × SQLite」技术标——同一个信息在一屏里出现两三次。
- `docs/DESIGN.md` 的组件清单同步（`.footer__grid` / `__brand` / `__nav` / `__built` 等类已删除）。

## [2.9.1] - 2026-12-16

### Fixed

- HTML 页面终于有了校验器：新增 `ETagMiddleware`，对 `text/html` 的 200/404 响应算弱 ETag（body 的 sha256 前 16 位），请求带 `If-None-Match` 命中就直接回 304。此前页面发的是 `public, max-age=0, must-revalidate`——要求每次导航回源校验，却没有可校验的指纹，结果每次点开都把整页重新下一遍（首页 22 KB / gzip 后 6 KB）。
  - 中间件注册在 `GZipMiddleware` 内侧，ETag 算在未压缩 body 上，所以发不发 `Accept-Encoding` 得到的都是同一个校验值；弱校验正好表达「两种编码语义等价」。
  - 后台页面（`no-store`）与导出/备份的流式响应不加 ETag；`/feed.xml`、`/sitemap.xml`、`/static/*` 不受影响。
  - 顺带修了两处 304 的细节：`HeadAsGetMiddleware` 不再给 304 补 `Content-Length: 0`（RFC 9110 §8.6），`attach_context` 的公共缓存头从只认 200 放宽到 200/304，否则 304 会丢掉 `Cache-Control`。
- `verify_site.py` 89 项：新增首页 ETag 格式、`If-None-Match` 命中 304 且无实体、改一位 ETag 回 200、`*` 通配、HEAD + 条件请求、404 页有 ETag、后台与 feed/sitemap 无 ETag 等断言。

## [2.9.0] - 2026-12-16

把审计报告剩下的结构化数据与模板语义打磨完，顺手补上正文图片的固有尺寸。

### Added

- 文章页结构化数据改报 `BlogPosting`（`Article` 的子类型，博客场景更具体），补 `publisher`（`Organization` + 站点头像或 180×180 图标作 logo，站点名为空时整段不输出）与 `author.url`/`author.image`；首页 `WebSite` 补 `potentialAction.SearchAction`（`/search?q={search_term_string}`）。搜索引擎与分享卡片解析都吃这几项。
- 正文图片注入 `width`/`height`：站内图（`/uploads/`、`/static/`）读文件头取真实像素并写进 `<img>`，消除首屏抖动（CLS）。PNG/JPEG/WebP/GIF 纯 `struct` 解析，SVG 取 `viewBox`，全部不引入 Pillow；外链、越界路径、缺文件、未知格式一律不加属性并记一条 warning。作者自己写了宽高的不覆盖。
- 正文表格的容器 `aria-label` 改成按出现顺序编号（`表格 1`、`表格 2`），所有 `<th>` 补 `scope`（`<tbody>` 行首推 `row`，其余 `col`）。此前一页两张表就有两个同名 region，读屏软件分不清。

### Changed

- 首页 `<h1>` 改成站名（`sr-only`），标语降为 `<h2 class="masthead__title">`：视觉一字未改，但页面主标题与 `<title>` 对齐了。
- 首页精选卡片的「阅读全文」改成「读《文章标题》」：它原先与同目标的 h2 链接文案重复，读屏软件列链接时三条一模一样的条目。
- `/page/N` 与后台首页链接补 `aria-current="page"`：此前只有 `is-active` 的视觉态，`/page/2` 上「首页」高亮却没告诉辅助技术。
- 表单占位符统一 `color: var(--muted)`（`.input`、命令面板输入框、正文里的 textarea），不再依赖各浏览器 UA 默认色。

### Fixed

- `dateModified` 不早于 `datePublished`：导入的文章 `updated_at` 是导入时刻，可能早于后设的发布时间，结构化数据里这条会被判成数据错误。
- CSP 补 `frame-ancestors 'self'`（点击劫持防护不再只靠 `X-Frame-Options`）。
- HSTS 补 `includeSubDomains`：`deploy/nginx.conf`、`deploy/Caddyfile`、`DEPLOYMENT.md` 一并更新，并写明前提是「所有子域只走 https」——加了就是一年期的承诺。
- `verify_site.py` 79 项、`check_markdown.py` 136 项：新增 `BlogPosting`/publisher/`dateModified`、`SearchAction`、`aria-current`、CSP、表格编号与 `scope`、图片宽高、渲染幂等断言。

## [2.8.0] - 2026-12-16

一波来自线上审计的修复：打印、无障碍、SEO 与 HTTP 语义。审计报告里 36 条（1 条 P0、18 条 P1）主要落在这一版。

### Changed

- `docker-compose.release.yml` 的镜像标签改成 `${INKSTONE_VERSION:-2.7.0}`：不写变量就用这个默认值，想装别的版本 `INKSTONE_VERSION=2.6.0 docker compose ... up -d` 即可，不用改文件。默认值由新增的 `scripts/check_version.py`（`make version`，CI 里也跑）校验必须等于 `CHANGELOG.md` 顶部版本——这个标签此前落后过两次（停在 `2.0.0`、`2.5.1`），照着部署文件起会装回旧版。
- README「已发布镜像」表跟到 `2.7.0`，manifest list digest 换成多架构索引的 `sha256:4f4f68d2…45a52`；`DEPLOYMENT.md` 里写着「当前标签 `1.1.1`」的 `docker run` 示例同步更新。
- `make help` 补上此前漏列的 `tokens` 目标，并新增 `version`。

### Fixed

- 标题层级归一化：文章正文里用 `#` 写小节的时代结束了。渲染层现在把正文 h1 降级成 h2、把 h5/h6 压到 h4、并逐级收敛掉跳级（h2 后直接写 h4 这类），保证一页只有一个 `<h1>`（模板的文章标题）。此前 `da-pei-nginx-cloudflare-…` 一篇有 5 个 `<h1>`，该页目录直接空掉；`virtualbox-…` 从 h1 跳到 h5，屏幕阅读器和 axe 的 `heading-order` 都会报。
- 目录收到 h2–h4：`app/static/app.js` 的目录选择器与 `toc` 扩展的 `toc_depth` 一起放到 h4，标题缩进按 `.toc__item--h2/h3/h4` 分级。此前 h4 小节既没有目录条目也没有锚点，全站漏了 39 个 h4。
- 嵌套锚点扁平化：`md_in_html` 原样放行内联 HTML，`[<a>X</a>](同 URL)` 这类写法会产出 `<a href="…"><a href="…">X</a></a>`，外层锚点变成 0 宽、可聚焦、内容为空的链接，标题可访问名重复成「X X」。渲染后统一拆掉外层 `<a>` 标签、保留外层文字和内层链接，属性里带 `>` 也不会误判。

- 打印有了独立的配色空间：`@media print` 里把 14 个正文 token 与 11 个代码高亮 token 整组重钉到 `var(--print-*)`，并且连 `[data-theme="dark"]` 一起覆盖——此前后台在深色主题下打印，正文是 `#ece6da` 印白纸，对比度 1.24:1，等于打出一张白卷。现在两个主题印出来是同一套墨色（正文 21:1、行内代码 9.73:1、代码语言角标 11.49:1）。
- 打印时隐藏的「返回顶部」按钮彻底退出可达树：`.to-top` 加 `visibility:hidden`（参与过渡，淡出动画不受影响），`app.js` 里同步把 `tabIndex` 切成 `-1`。此前它 `opacity:0` 但仍可 Tab 聚焦，axe 每页报 `aria-hidden-focus`。
- 只有真正横向溢出的代码块才挂 `role="region"` + `tabindex="0"` + `aria-label="代码块，可横向滚动"`，窗口 resize 后重算。此前长 `pre` 不能键盘滚动（axe `scrollable-region-focusable`），而给所有 pre 加 tabindex 又会让短的也进 Tab 序列。
- 命令面板的无障碍结构：结果列表的 `role="listbox"` 只在实际有结果时才挂、空态连 `role` 一起撤；`li` 改 `role="presentation"`（纯排版包裹层）；关闭（含 Esc）统一在 `dialog` 的 `close` 事件里收尾——清 `is-open`、摘列表语义、把焦点还给触发按钮。此前 axe 报 `aria-required-children` / `aria-required-parent` / `listitem`，Esc 关闭后焦点还会掉到 body。
- 页头 `.brand` 与后台 `.admin-brand` 去掉写死的 `aria-label`，名字改由可见文字提供：可见文字随断点变（窄屏隐藏副标题），写死标签必然与之不符，axe 每页报 `label-content-name-mismatch`。
- 代码语言角标的 `opacity:0.9` 换成 `color:var(--muted)`：浅色 4.00:1、深色 4.29:1 都没到 4.5:1，`check_tokens.py` 里补了 `--muted` 对 `--code-bg` 的断言防止再被调淡。
- `scripts/check_tokens.py` 从 34 对扩到 47 对：新增打印配色 11 对，并断言 14 个正文 token、11 个语法 token 在 `@media print` 里都重钉到了 `var(--print-*)`（漏一个就失败，删掉 `--accent` 的映射实测会 `exit=1`）。

### Fixed

- 不存在的标签页返回 404：`/tag/<不存在>` 与 `/tag/<不存在>/feed.xml` 此前都返回 200 的空页面/空订阅源——订阅器会把零条目当合法源，读者端显示「无更新」。现在两者都走 404 handler，canonical 也不再指向站点根。
- 每页的 `<meta name="description">` 不再共用站点描述：新增 `meta_description(text, length=155)` 统一洗文本与限长，meta/og/twitter 三处同源，文案里的数字从库里取（归档「共 14 篇」、标签页「共 10 个标签」）。`/page/N`、`/archive`、`/tags`、`/about`、`/search`、标签页、404 现在各有各的描述。
- 非文章页的 `og:title` 不再恒为站名：`base.html` 的 `og_title` 改为可覆盖 block，默认取页面标题。
- canonical 与 `og:url` 做百分号编码：`/tag/技术` 不再输出裸中文，也不出现 `%25` 二次编码，两个入口（编码/未编码路径）得到同一个值。
- 全站支持 `HEAD`：新增纯 ASGI 的 `HeadAsGetMiddleware`（照 GET 派发、丢掉响应体、`Content-Length` 与 GET 保持一致），此前所有 `@router.get` 对 HEAD 返回 405，链接检查器和监控探针都会误判。
- 尾斜杠 307 不再跳回 `http://`：`Dockerfile`、`docker-compose.yml`、`deploy/inkstone.service`、`packaging/inkstone.service` 统一加上 `--proxy-headers` 与 `--forwarded-allow-ips`（容器用 `*`，systemd 用 `127.0.0.1`）。顺带说明：`TRUST_PROXY` 管不到 scheme，两个开关要一起开。
- `/search` 补 `X-Robots-Tag: noindex, follow`：`robots.txt` 里的 `Disallow` 只防抓取、防不住已经收录的页面被展示。

## [2.7.0] - 2026-12-16

### Added

- 数据库新增 `posts.tz_offset`（可空）：导入文章时把 frontmatter 日期里的原始偏移（`+05:30`、`+0530`、RFC 2822、`Z`）原样记下来，文章页与列表页按它换算并标注真实偏移，不再把 `+05:30` 的文章伪装成 `UTC+08:00`。老库启动时幂等补列，历史文章保持 NULL，展示行为不变。
- `app/utils.py` 新增 `format_with_recorded_offset()` / `offset_label()` / `normalize_tz_offset()` / `site_offset_at()`，模板过滤器为 `recorded_date` / `recorded_tz`；归档的年月分组也改按记录偏移计算，跨零点不会分错组。
- `scripts/check_time.py`：偏移归一、导入解析、回显格式与老库迁移的断言（仅标准库，`make time` 可跑）。
- 每篇文章自动生成社交分享卡：新增 `GET/HEAD /og/<slug>.png`，返回 1200×630 PNG，磁盘缓存按 slug + `updated_at` 归一，文章改过就自动换新图。文章页的 `og:image` / `twitter:image` 改为指向卡片并补上 `og:image:width/height/alt`，`twitter:card` 仍是 `summary_large_image`。实现见 `app/og_card.py`，契约见 `SPEC.md` §16。
- 卡片字体随仓库分发：`app/static/fonts/og-title.otf`（文泉驿微米黑 GB2312 子集，1.12 MB，Apache-2.0），另有 `scripts/build_og_font.py` 用于重新裁剪。运行时不需要 fontTools，也不联网。
- `scripts/check_og.py`（`make og`）：把分享卡排版规范变成断言——6 条真实标题（含逗号、书名号、引号、括号、英文单词、超长截断）逐行校验行首避头、行尾避尾、单行不超宽、截断必带 `…`；另校验页脚域名过滤与一张真 PNG 的尺寸。缺 Pillow 时退出码 2 跳过。

### Changed

- 后台保存文章时，「发布时间」按站点时区解释并同步写入 `tz_offset`（`+08:00`）；草稿转为发布时也会记下当时的站点偏移。
- 导入结果的消息会写明「发布日期按原记录偏移 +05:30 保存」/「没有写时区偏移，按站点时区解释」/「没有找到发布日期，按导入时刻记录」；最后一种同时打印服务端警告，不再静默改日期。
- Markdown 导入文档与 `docs/DATABASE.md` 补充 `tz_offset` 的存储与回显规则。
- SQLite 连接加 `PRAGMA synchronous = NORMAL`：WAL 模式下已提交事务仍然不会丢到「数据库损坏」，只是少了每次提交的 fsync。实测「浏览一篇写一次 views」的落盘等待从 10.9 ms 降到 0.7 ms 量级。
- 品牌源文件从 `app/static/brand/` 移到仓库根的 `brand/`：`/static/brand/build_brand.py` 之前是**公开可下载**的构建脚本（HTTP 200），移出静态目录后随 `app/` 之外不进镜像，产物路径不变（仍是 `app/static/favicon.svg` 等三份）。
- `docker-compose.release.yml` 的镜像标签从落后的 `2.0.0` 跟到 `2.5.1`，避免照着部署文件起回旧版本。
- 后台媒体库的上传说明补一条：只在页面上显示成小图的图片，先在本地缩到 2 倍显示尺寸再传。
- Pillow 变成**可选**依赖，只服务分享卡：`requirements.txt` 里保持注释，Docker 用 `--build-arg WITH_OG_CARD=1`（默认 1）才装（镜像 231 MB → 261 MB），deb/rpm 改成 `Recommends: python3-pillow`。
- 新增环境变量 `OG_CARD`（运行期开关）、`OG_CACHE_DIR`、`OG_FONT_PATH`。缺 Pillow、缺字体或 `OG_CARD=false` 时 `/og/*.png` 返回 404、`og:image` 退回正文首图，站点其余部分不变。
- 分享卡折行按中文排版禁则走：折行前把标点粘进相邻排版单元（`_glue_kinsoku()`），行首不再出现 `，。、；：！？）】…`，行尾不再出现 `（【「《`。截断时也不再出现「英…」这种把标题尾字啃掉一半的样子（英文单词整词保留或整词丢弃）。
- 分享卡两行标题不再出现「尾巴只剩五个字」的孤行：行数够用时按 100%→58% 的可用宽度重排一遍，取「最窄那行最宽」的版式，行数一变就停（截断在三行的标题优先保证信息量，不参与重排）。
- 分享卡页脚只印对外域名：`SITE_URL` 是 `localhost` / `127.0.0.1` / IP 字面量 / `*.local` / 带非 80·443 端口时一律不印，测试机上的 `127.0.0.1:8202` 不会再印到卡上。域名同时进缓存指纹，切生产域名会重新出图。

### Fixed

- 头像图片补 `width` / `height` / `decoding`（首页侧栏 56px 的图此前没设尺寸也没懒加载）；线上那份 3072×4096、4.0 MB 的头像已重新导出为 224×224（5.5 KB），原图备份在数据卷的 `uploads-originals/`，首屏体积从 ≈4.27 MB 降到 ≈96 KB。

### Docs

- `docs/schema.sql` 同步新列；README「Markdown 导入」一节说明偏移的记录方式。

## [2.5.1] - 2026-12-16

### Changed

- `scripts/check_tokens.py` 扩到 `highlight.css`：代码高亮的七个 token（关键字、字符串、数字、注释、函数名、内建、运算符）各自对 `--code-bg` 算对比度，深浅各一遍；检查项从 20 对增到 34 对。深色主题的注释色 4.57:1，最贴近下限。
- 新增「字体栈只走 token」断言：`font-family` 只允许 `var(--font-*)` 或 `inherit`，两份样式表都扫。
- MathML 的数学字体栈收进 `--font-math` token，不再直接写在规则里（带 MATH 表的字体才会拉伸括号，这条注释保留在 token 定义处）。

## [2.5.0] - 2026-12-16

参考 [xzos-blog](https://github.com/xz-dev/xzos-blog) 的做法，补了三处工程护栏（成因见 https://xzos.net 的 README，它的设计规范本身是一份可执行的测试清单）。

### Added

- `scripts/check_tokens.py`（`make tokens`）：解析 `style.css` 的浅色与深色两套 token，按 WCAG 算对比度（正文/次级/弱化/链接色 ≥ 4.5:1），并扫描 token 块之外有没有硬编码颜色。已接入 CI 的 test job。
- 文章页时间精确到分钟，并标出站点时区的偏移量（`UTC+08:00`），避免读者把「21:15」当成自己的本地时间。

### Fixed

- **表格语义被滚动样式抹掉**：此前 `.prose table` 用 `display: block` 换横向滚动，代价是屏幕阅读器拿不到行列与表头关联。现在渲染时把表格包进 `.table-scroll`（`role="region"`、`tabindex="0"`、`aria-label="表格"`），表格保持 `display: table`，容器负责滚动；键盘可聚焦后用方向键横向推。
- 组件里散落的 6 处硬编码 `#fff` / `#000` 收进 token：新增 `--on-accent`（朱色块上的字，深色主题里是墨色）、`--on-overlay`（灯箱遮罩上的字）、`--print-bg` / `--print-ink`（打印强制黑白）。
- 补 `<meta name="color-scheme" content="light dark">` 与 `<meta name="darkreader-lock">`：原生滚动条与表单控件跟随主题，Dark Reader 不再二次改配色；`theme-color` 随主题在 `#fbf9f5` / `#131210` 之间切换。

### Docs

- `docs/DESIGN.md` 新增 §7.1「颜色的唯一出处」与可访问性清单里的表格条目；README 增「配色检查」一节与 `make tokens`。

## [2.4.0] - 2026-12-16

### Changed

- 后台设置把「文章排序」从站点信息里那一长串输入框中拆出来，单列成「列表与排序」卡片：四种排序做成单选卡（发布时间 / 最近修改 / 阅读量 / 热度），每张卡片下面写清楚适合什么场景、会不会影响归档与订阅；「每页文章数」和「允许评论」也一并挪进这张卡片。

### Fixed

- 排序卡片的选中态用 `:has(input:checked)` 描边高亮，此前只能靠原生圆点判断当前生效的是哪一种。

## [2.3.0] - 2026-12-16

### Added

- 站点设置新增「作者头像」：填图片 URL（可先在媒体库上传，再复制 `/uploads/xxx` 地址）。首页侧栏、文章页作者栏与关于页都会换成图片；留空继续用作者名首字拼的印章圆标。

### Docs

- 说明里补一句：建议正方形图片，填外链和站内 `/uploads` 地址都行。

## [2.2.0] - 2026-12-16

### Added

- 后台编辑器新增「发布时间」字段（datetime-local，按站点时区填写），可以修正导入文章的日期；留空表示用当前时间。
- 导入 Markdown 时，frontmatter 没有 `date` 就从**文件名**取日期，支持 `2021-03-05-标题.md`、`20210305_标题.md`、`2021.03.05 标题.md` 三类写法。此前整批导入的文章会全部落在导入当天，把老文章压到列表后面。

### Fixed

- 日期解析补上带时区偏移与 RFC 2822 的写法：`2021-03-05 10:00:00 +0800`、`2021-03-05T10:00:00+08:00`、`Tue, 05 Mar 2021 10:00:00 +0800`，此前这几种会被判成「没有日期」。

### Docs

- 导入说明补一句：文件名里的日期会作为发布日期兜底。

## [2.1.2] - 2026-12-16

### Fixed

- 签名校验步骤改用 `sudo rpm --import`：非 root 导入公钥会因 `/var/lib/rpm/.rpm.lock` 权限失败，导致 2.1.1 的打包 job 仍然中断。
- 2.0.2 起的安装包以 2.1.2 为准。

## [2.1.1] - 2026-12-16

### Fixed

- 签名链路换成**带口令的密钥**：无口令密钥在 Ubuntu runner 的 gpg 2.4 上会被拒绝（空口令文件报 `No passphrase given`，不给文件又报 `Inappropriate ioctl for device`）。新密钥指纹 `6CBB B21B E41B 2295 B6DE 5396 04D2 64FE BC04 9058`，口令存在仓库 secret `GPG_PASSPHRASE`，流水线用 `--pinentry-mode loopback --passphrase-file` 无人值守签名。
- 2.0.2 – 2.1.0 的 Release 都因此没有生成安装包与 Release 页面（镜像已推送），**请以 2.1.1 为准**。

## [2.1.0] - 2026-12-16

### Added

- 站点设置新增「文章排序」，可选 **发布时间（默认）**、最近修改、阅读量、热度（阅读量按发布天数衰减），作用于首页、标签页与侧栏「最近更新」；归档与订阅固定按发布时间。
- 热度的算法是 `阅读量 / (1 + 发布天数)`，老文章需要持续有阅读才能留在前面。

### Fixed

- **排序错乱**：旧实现直接用字符串比较 ISO 时间，库里混着 `+08:00`（导入数据）与 `+00:00`（本地写入）时顺序会错。现在时间比较统一走 `julianday()`，写入时归一为 `Z` 结尾 UTC，启动时把历史数据补齐（只改表示，不改时刻）。
- 后台「最近文章」恢复为按修改时间排序（此前跟随站点排序设置会串味）。

### Docs

- SPEC 增加排序契约，DATABASE 的设置表补 `post_order`。

## [2.0.4] - 2026-12-16

### Fixed

- 签名步骤的第二个坑：无口令时把空的 `_gpg_sign_cmd_extra_args` 传给 rpm，会报 `Macro %_gpg_sign_cmd_extra_args has empty body`；改成按需拼接参数，不传空宏。
- 2.0.2 / 2.0.3 的安装包与 Release 作废（镜像已推送），请以 2.0.4 为准。

## [2.0.3] - 2026-12-16

### Fixed

- 修掉签名步骤在「无口令密钥」下失败的问题：之前无条件给 rpm 传 `--batch`，gpg 以 `Sorry, we are in batchmode - can't get input` 拒绝签名，导致 2.0.2 的安装包 job 失败、Release 没生成；现在只有配置了 `GPG_PASSPHRASE` 才加 `--batch --pinentry-mode loopback --passphrase-file`。
- 2.0.2 的镜像已推送成功，但 Release 与安装包作废，请用 2.0.3。

## [2.0.2] - 2026-12-16

### Changed

- 发布产物启用 GPG 签名：rpm 包内嵌 OpenPGP 签名，另出 `SHA256SUMS.asc` 分离签名，并随 Release 附带公钥 `inkstone-signing-key.asc`；签名密钥指纹 `1BA0 4C51 54B2 AD39 81C4 6E83 FB16 7E17 5EDE E21C`。
- 镜像继续使用 cosign keyless 签名（无需维护私钥），与安装包的 GPG 签名是两条独立链路。

### Docs

- `docs/SIGNING.md` 的校验步骤现在可以照着跑通：`rpm --import inkstone-signing-key.asc` 后 `rpm -Kv` 显示 `Signature ... OK`，`gpg --verify SHA256SUMS.asc SHA256SUMS` 显示 Good signature。
- 发布流程补一条约定：每次发版同时更新 `CHANGELOG.md`；Release 说明由流水线从该文件抽取。

## [2.0.1] - 2026-12-16

### Changed

- 健康检查响应里的服务标识从 `paper-blog` 改为 `inkstone`，日志器名称从 `paper.*` 改为 `inkstone.*`（对外可见的位置只有 `/healthz` 的 `service` 字段；如果监控脚本按旧值匹配，需要同步）。

### Fixed

- 更名漏网：`app/main.py`、`app/db.py`、`app/routes_admin.py`、`app/routes_public.py` 里残留的旧英文标识。

## [2.0.0] - 2026-12-16

**项目改名：纸上 → 砚边，英文标识 `zhishang-blog` → `inkstone`。** 显示名、包名、镜像名、安装路径、systemd 单元一起换，属于破坏性变更，走主版本。

### 兼容性

- **数据卷不变**：容器内 `/data`、SQLite 文件 `blog.db`、`uploads/`、`.secret_key`、`initial_admin_password.txt` 的位置和内容一个字节都没动。用原来那个卷起新镜像即可，不需要迁移脚本、不需要导出再导入。
- **环境变量不变**：`ADMIN_PASSWORD`、`SECRET_KEY`、`SITE_URL`、`DATA_DIR`、`DB_PATH`、`BLOG_PORT`、`DATA_VOLUME`、`SITE_TZ`、`COOKIE_SECURE`、`TRUST_PROXY`、`ALLOW_COMMENTS`、`SESSION_MAX_AGE`、`MAX_BODY_BYTES`、`MAX_IMPORT_BYTES` 名称、含义、默认值全部沿用。
- **库里已有的站点设置不会被改写**：新默认值（标题「砚边」、作者「砚边」、页脚文案）只对新建数据库生效；老站点的 `site_title` / `author_name` / `footer_text` 仍是站长自己设的值。想跟着改名，去后台「设置」里改一处即可。
- **公开 URL 不变**：`/feed.xml`、`/feed.json`、`/tag/<slug>/feed.xml`、`/manifest.webmanifest`、`/sitemap.xml`、`/archives` 等路由一个没删，已订阅的 RSS/JSON Feed 继续可用，只换了频道标题与品牌资产。
- **旧名不再发新版**：`flykhan/zhishang-blog` 的历史镜像与旧 Release 二进制仍留在原处可下载，但 2.0.0 起只构建、只发布 `inkstone`；仓库地址会 301 跳转到 `flykhan/inkstone`。

### 升级步骤

Docker（沿用命名卷 `blog-data`，只换镜像）：

```sh
docker pull ghcr.io/flykhan/inkstone:2.0.0
docker rm -f inkstone
docker run -d --name inkstone -p 127.0.0.1:8080:8000 \
  -v blog-data:/data \
  -e ADMIN_PASSWORD='请替换为强密码' \
  -e SITE_URL=https://blog.example.com \
  ghcr.io/flykhan/inkstone:2.0.0
```

Compose / 源码部署：

```sh
docker compose down          # 只停容器，不动卷
git pull
docker compose up -d --build
```

用安装包部署的，要先把旧包卸掉（包名、路径、单元名都换了），数据要从旧目录搬一次：

```sh
sudo systemctl stop zhishang-blog
sudo mkdir -p /var/lib/inkstone
sudo cp -a /var/lib/zhishang-blog/. /var/lib/inkstone/
sudo dpkg -r zhishang-blog            # RPM 系：sudo rpm -e zhishang-blog
sudo dpkg -i inkstone_2.0.0_amd64.deb  # 或 sudo dnf install ./inkstone-2.0.0-1.x86_64.rpm
sudo systemctl enable --now inkstone
```

旧配置文件 `/etc/zhishang-blog.env` 不会自动搬，把里面的 `SITE_URL`、`SECRET_KEY`、`ADMIN_PASSWORD` 抄到 `/etc/inkstone.env` 即可；不抄 `SECRET_KEY` 的后果是所有登录会话失效，数据本身不受影响。

### Added

- 品牌资产按「砚」字形重新出图：`app/static/favicon.svg`、`apple-touch-icon.png`、`og-default.png` 与 `app/static/brand/build_brand.py`、`og-source.html` 一并更新，浏览器标签、iOS 主屏图标、分享卡片上的名字和图形统一到新品牌。
- 新名字的部署样板：`packaging/inkstone.service`、`deploy/inkstone.service`、`packaging/env.example`（对应 `/etc/inkstone.env`），deb/rpm 装完就是 `systemctl enable --now inkstone`。
- 本文件 `CHANGELOG.md` 与 README 里的发布约定：每个版本必须加一节，tag 与版本号一致。

### Changed

- 显示名换成「砚边」：页面 `<title>`、默认站点设置（`site_title` / `author_name` / `footer_text` / `about_md`）、`manifest.webmanifest` 的 name、RSS 频道标题、404 与错误页文案。新建站点的默认作者是「砚边」。
- 英文标识换成 `inkstone`：deb/rpm 包名 `zhishang-blog` → `inkstone`，Docker 镜像 `ghcr.io/flykhan/inkstone`（多架构）与 Docker Hub `flykhan/inkstone`，容器名与 compose 默认镜像 tag 改为 `inkstone:latest`，systemd 单元 `zhishang-blog.service` → `inkstone.service`，系统用户/组 → `inkstone`，启动器 `/usr/bin/zhishang` → `/usr/bin/inkstone`。
- 安装路径换新：程序 `/opt/inkstone`、配置 `/etc/inkstone.env`、数据 `/var/lib/inkstone`；便携包与 deb/rpm 用的是同一棵目录树，不会出现「包名新、路径旧」的半吊子状态。
- 构建与 CI 全链路同步：`scripts/build_dist.py` 产物名改为 `inkstone-<version>.tar.gz` / `inkstone-<version>-arm64.tar.gz`、软链 `dist/current` 指向 `inkstone-<version>/`；`packaging/nfpm.yaml` 的 `name`、文件映射、`/opt/inkstone` 前缀、数据目录与 pre/post 脚本全部对齐；`ci.yml`、`release.yml` 的镜像名与产物 glob 跟着改。
- 页脚与关于页的默认项目地址改为 `https://github.com/flykhan/inkstone`（`site_repo_url` 仍可在后台改，老站点不受影响）。

### Fixed

- 改名漏网之鱼清干净：`Dockerfile` 注释与 `docker run` 示例、`docker/entrypoint.sh` 头注释、`app/static/*.css`/`*.js` 的头部说明、`scripts/seed_demo.py` / `smoke_test.sh` / `verify_site.py` 里的站点名与镜像名。全仓 `grep -ri zhishang`（排除 `dist/` 历史产物）现在为空，`make demo` 起的演示站也不再有旧名字。

### Docs

- README、DEPLOYMENT.md、docs/PACKAGING.md、docs/SIGNING.md、docs/DATABASE.md、docs/DESIGN.md、docs/MARKDOWN.md、SPEC.md、docs/schema.sql 与 `deploy/` 示例里的路径、镜像名、包名逐一替换。
- README 补 CHANGELOG 链接与发布约定。

## [1.2.2] - 2026-12-16

### Added

- rpm 包 OpenPGP 签名：仓库配了 `GPG_KEY_ID` 时，出包后用 `rpmsign` 给 `.rpm` 加签名段，上传前逐个跑 `rpm -Kv` 自查——出现 `NOKEY`、`NOT OK` 或有 rpm 漏签就直接让流水线失败，避免「看着签了其实没签」。
- `SHA256SUMS.asc`（detached 签名）与公钥 `inkstone-signing-key.asc` 一起挂到 Release；签完立刻在新建的空 keyring 里验一遍再上传，签废的文件发不出去。
- 容器镜像 cosign keyless 签名：签的是 build-push-action 输出的 digest 而不是会移动的 tag；ghcr 的镜像每次发布都签，Docker Hub 配了 secret 才签。
- GitHub 来源证明（`attest-build-provenance`）：tar.gz、deb、rpm 各生成一份，用 `gh attestation verify` 可核对「这个文件由本仓库哪一次 workflow、哪个 commit 构建」。GPG 回答「谁签的」，来源证明回答「谁构建的」。
- `docs/SIGNING.md`：三类签名的分工、维护者生成密钥并配 secret 的步骤、用户侧四条验签命令（`gpg --verify`、`rpm -Kv`、`gh attestation verify`、`cosign verify`）。

### Changed

- 签名保持「可选」：`GPG_PRIVATE_KEY` / `GPG_KEY_ID` / `GPG_PASSPHRASE` 三个 secret 都不配时，rpm 签名与 `SHA256SUMS` 签名两步整体跳过，发布照常成功——fork 用户与没配密钥的人必须能发版，这是硬要求。
- Release 说明补签名与校验段落，写清「附件里没有 `.asc` 不是漏发，是这次没开 GPG」，并给出 `rpm -Kv`、`cosign verify` 的完整命令。
- 演示数据（`scripts/seed_demo.py`）作者统一为 `flykhan`，去掉占位名「何川」，`make demo` 起的站点不再出现假作者。

### Docs

- docs/PACKAGING.md 补安装期版本检查与 `PYTHON=` 逃生口：解释器不是 3.12 时怎么指一个正确的解释器把服务跑起来，而不是卡在启动报错。

## [1.2.1] - 2026-12-16

### Added

- 安装期 Python 版本预警：`bin/inkstone` 启动时先比对解释器版本，不是 3.12 就打印「需要 Python 3.12，当前是 X」加两条补救路径（装一个 3.12 并用 `PYTHON=/usr/bin/python3.12` 指给启动器，或者改用 Docker 镜像）后退出。以前这种不匹配会变成 `_pydantic_core` / `yaml` 的 ImportError，得自己猜 ABI。
- 支持矩阵写进 docs/PACKAGING.md：哪些发行版自带 3.12（Ubuntu 24.04、Fedora 39/40），哪些要另装（Debian 12、Ubuntu 22.04、Ubuntu 24.10+、Fedora 41+），以及为什么 3.13/3.14 装得上却跑不起来。

### Changed

- 产物口径与文档对齐：deb/rpm 的架构后缀（deb 用 `amd64`/`arm64`，rpm 用 `x86_64`/`aarch64`）、ARM 便携包的 `-arm64` 文件名、`SHA256SUMS` 覆盖哪些附件，三处说法统一到流水线的实际输出。
- Docker Hub 的 `flykhan/inkstone` 明确标为早期手工发布的 `linux/amd64` 单架构镜像（停在 1.1.1），ghcr 才是流水线产出的多架构；避免有人按 Docker Hub 的 tag 去拉 arm64 拉不到。

### Docs

- 订正 `--target-python` 缺省值的说明：它是脚本里的常量 3.12，不跟随构建机的解释器版本，所以本机是 3.13/3.14 也能打出 3.12 的包。

## [1.2.0] - 2026-12-16

这一版是项目历史里改动最大的一次：前后台设计全部重做，Markdown 与数学公式补全，订阅分发、媒体库、导出备份、部署文档与发行流水线一起落地。

### Added

- **前台设计系统**：「纸／墨／朱」三色体系收敛为 15 个颜色变量、4 档圆角、700/960/1100px 三个断点；单行吸顶页头（印章 logo + 导航 + 搜索/主题/RSS）、首页改为「报头 + 精选大卡片 + 文章流 + 侧栏」、文章页 680px 正文配右侧粘性目录、归档改年/月时间轴、标签索引画权重条、全站命令面板（`⌘K` / `Ctrl+K` / `/`），深色模式、打印样式、`prefers-reduced-motion` 逐项重做。
- **后台重做**：左侧 248px 固定侧栏 + sticky 工具条 + 卡片化内容，移动端侧栏收成抽屉；仪表盘统计卡、文章表格（≤1080px 自动转卡片）、双栏编辑器 + 实时预览、评论审核、设置分组卡片、导入拖拽区、独立登录页全部换新。
- **完整 Markdown**：渲染器重写，覆盖表格（列对齐）、脚注、定义列表、缩写、属性列表、`[TOC]` 与中文标题锚点、提示块（`!!!`）、折叠块（`???`）、任务列表、删除线/高亮/上下标、围栏代码；配 `docs/MARKDOWN.md` 逐条对照手册与 `scripts/check_markdown.py` 的 79 条渲染断言。
- **LaTeX 数学**：行内 `$…$` / `\(…\)`、块级 `$$…$$` / `\[…\]`、裸 `\begin{env}` 都支持，服务端经 `latex2mathml` 渲染成 MathML——页面不带公式 JS、断网可用、屏幕阅读器能读，RSS 的 `content:encoded` 里也是结构化数学而不是 TeX 原文。矩阵（`pmatrix`/`bmatrix`）、多行对齐（`aligned`）、分段函数（`cases`）都能出。
- **订阅分发**：新增 `app/feeds.py`（纯函数、不读库），输出 RSS 全文、JSON Feed 1.1（≤20 篇，`content_html` 含 MathML）、按标签的 `/tag/<tag>/feed.xml`、`/manifest.webmanifest`；404 页改为「搜索 + 最近文章 + 出口」。
- **媒体库** `/admin/media`：拖拽上传、缩略图列表、一键复制 Markdown 引用，带 SVG XSS 与路径穿越防护。
- **工具页** `/admin/tools`：导出全部文章为 Markdown ZIP；用 `sqlite3.backup()` 生成一致性数据库副本（不是直接拷正在写的 `.db`）。
- **编辑器帮助抽屉**：38 条 Markdown/数学语法，可搜索、可复制，公式即时预览。
- **部署与数据库文档**：DEPLOYMENT.md（三种部署方式、环境变量逐项、Caddy/Nginx 反代、备份恢复、升级、排错）、docs/DATABASE.md（表结构、索引、WAL、常用 SQL）、docs/schema.sql（从真实库导出的 DDL）、docs/DESIGN.md（设计 token 与组件规范）、`deploy/`（Caddyfile、nginx.conf、inkstone.service）。
- **发行链路**：`.github/workflows/ci.yml`、`release.yml`（amd64/arm64 两个打包 job、deb/rpm/便携 tar.gz、多架构镜像、SHA256SUMS）、`scripts/build_dist.py`（按目标平台与目标 Python 交叉 vendoring）、`packaging/`（nfpm.yaml、systemd 单元、pre/post 脚本）、docs/PACKAGING.md。
- 采用 MIT License。

### Changed

- 后端可维护性与性能：新增 `post_tags` 表（启动时回填），标签页与标签云不再对 `posts.tags` 做 LIKE 扫描；站点设置改为进程内缓存（TTL 30 秒，写入即失效，多进程时兜底）；搜索改多关键词 AND + 标题/摘要/标签/正文加权排序并返回上下文摘录，标签也纳入检索；响应启用 GZip；静态资源带 `?v=` 版本号并走 immutable 长缓存；访问日志带耗时。
- 文章页补 `article:tag`、面包屑 JSON-LD、分页 `rel=prev/next`；关于页与页脚显示项目地址（存 `site_repo_url`，后台可改）。
- 显式配置 `ADMIN_PASSWORD` 时不再强制要求改密码；移除未使用的 `Settings.port`。
- 依赖升级：`markdown` 3.7 → 3.11.4，新增 `pymdown-extensions`、`pygments`、`latex2mathml`。

### Fixed

- 公式定界符误判：识别公式前先掩码围栏代码与行内代码，代码块里的 `$$` 不会再把整段当块级公式。
- `aligned` / `align` / `gather` 等环境统一归一为 `align*`，输出正确的 `mtable`，多行公式不再挤成一行。
- 标题锚点保留中文 `id`（`## 中文标题` → `id="中文标题"`），`[TOC]` 跳转可用；任务列表复选框补 `aria-label`。
- 公式解析失败时降级成带原始 TeX 的 `code.math-error`，正文其余部分照常渲染。

### Docs

- README 大改（功能、Markdown 与数学、导入、部署、设计系统、目录结构），SPEC.md 补 15.x 章节（渲染、订阅、新增路由、依赖变更），新增 docs/MARKDOWN.md、docs/DATABASE.md、docs/DESIGN.md、docs/PACKAGING.md、docs/schema.sql 与 DEPLOYMENT.md。

## [1.1.1] - 2026-11-19

### Fixed

- 后台文章/评论表格在窄屏（≤1080px）被裁切、右侧列点不到：改为卡片式布局，字段竖排，操作按钮不再挤出屏幕外。
- 吸顶页头收缩时整页滚动跳动：页头改 `position: fixed`，预留基准高度并加回滞阈值，滚动过程不再抖。

### Changed

- 同步 1.1.1 发布信息：README 的 Docker Hub tag 表更新到 `1.1.1`，`docker-compose.release.yml` 固定到同一个版本号。

### 更早版本

- **1.1.0**（2026-11-18，tag 说明写作「纸砚台」）三波设计升级：排版精修、吸顶页头、OG/Twitter/JSON-LD 与静态缓存；文章目录、代码块增强、图片灯箱、上下篇与相关推荐；首页 Hero/精选、封面卡片、年月归档、标签权重、关于作者卡与即时搜索。
- **1.0.0**（2026-11-18）首个 Docker Hub 发布，镜像 `flykhan/zhishang-blog`；此前的工作包括 Markdown 批量导入（含 Halo 迁移）、`/uploads` 图片服务、安全审查后的加固与部署默认值收紧、`footer_text` 占位符改为渲染时替换。
- 1.1.0 之前的逐条改动没有单独记录，需要时见 `git log`。
