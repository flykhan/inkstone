# 「砚边」— 自托管 Markdown 博客系统

[English](./README.md) · **简体中文**

> **翻译状态**：本中文版与英文版 [README.md](./README.md) 同批维护，对应 `2.13.4`。两边结构一一对应（标题层级、章节顺序、表格行列数一致），只替换文字；命令、路径、环境变量名、包名、CLI 参数一律不翻译。若发现内容不一致或中文版落后，以英文版为准（GitHub 默认渲染的是英文版）。

**砚边** 是一个自托管的单用户博客系统。服务端渲染、无前端构建、无 CDN 依赖，克隆下来一条 `docker compose up -d --build` 就能拥有一个干净、耐读、完全离线可运行的写作空间。

**在线演示**：[flykhan.github.io/inkstone](https://flykhan.github.io/inkstone/) —— 演示内容的静态导出，`app/` 改动后自动重新构建并发布。

- **形态**：FastAPI + Jinja2 服务端渲染的多页应用，SQLite 单文件存储
- **风格**：纸／墨／朱。暖白纸底、墨色正文、朱砂点缀，衬线标题配无衬线正文
- **交付**：多阶段 Docker 构建，非 root 运行，数据卷持久化，内置健康检查

![砚边首页（纸墨皮肤）](./docs/screenshots/home-ink.png)

*上图：首页默认皮肤 `ink`（纸墨）。本页所有截图都来自 [`make demo`](#演示站去个人化) 起的去个人化演示站，不含任何真实人名、真实域名或真实 GitHub 账号。*

---

## 目录

- [功能特性](#功能特性)
- [界面一览（截图）](#界面一览截图)
- [Markdown 与数学公式](#markdown-与数学公式)
- [Markdown 导入](#markdown-导入)
- [技术栈](#技术栈)
- [快速开始（Docker）](#快速开始docker)
- [已发布镜像（Docker Hub）](#已发布镜像docker-hub)
- [部署](#部署)
- [安装包与发布](docs/PACKAGING.md)（tar.gz / deb / rpm / 镜像）
- [更新日志](CHANGELOG.md)（各版本改动与升级注意事项）
- [待办清单](docs/BACKLOG.md)（已知未做的事：待拍板 / 未排期 / 刻意不做）
- [本地开发](#本地开发)（含[演示站](#演示站去个人化)）
- [设计系统](#设计系统)
- [环境变量](#环境变量)
- [目录结构](#目录结构)
- [数据备份与恢复](#数据备份与恢复)
- [安全建议](#安全建议)
- [常用命令](#常用命令)
- [冒烟测试](#冒烟测试)
- [常见问题（FAQ）](#常见问题faq)

---

## 功能特性

- **Markdown 写作**：标准 Markdown 渲染，编辑页支持实时预览、字数统计、`Ctrl/Cmd+S` 保存
- **完整 Markdown 扩展**：表格（列对齐）、围栏代码（Pygments 服务端着色）、脚注、定义列表、缩写、属性列表、`[TOC]` 与标题锚点、提示块、任务列表、折叠块、删除线 / 高亮 / 上下标；逐条对照见 [docs/MARKDOWN.md](docs/MARKDOWN.md)
- **数学公式**：行内 `$…$` / `\(…\)`、块级 `$$…$$` / `\[…\]`，服务端渲染成 MathML——页面不带公式 JS、断网可用、屏幕阅读器能读，RSS 的 `content:encoded` 里也是结构化数学而不是 TeX 原文
- **草稿 / 发布**：草稿仅后台可见，发布后进入首页、归档、标签、RSS 与 sitemap；发布时间留空即用保存时刻，填成未来时间会被拉回保存时刻（容差 120 秒）并提示作者
- **首页**：站点报头 + 精选区（策略可配：手动标记 / 按阅读量 / 关闭，1–3 篇，自动取正文首图作封面，2 篇以上排成网格）+ 最新文章列表（**精选文章不会被从这里摘走**）+ 侧栏（作者统计、热门标签、最近更新）
- **标签与归档**：标签索引按文章数排序并画出权重条、按年/月归档、按标签翻页
- **站内搜索**：多关键词（空白分隔、最多 6 个）按 AND 匹配，命中权重按标题 > 摘要 > 标签 > 正文排序，结果带正文上下文摘要；搜索页输入即出结果并高亮关键词，`/` 或 `⌘K` 打开命令面板；无 JS 时退回普通表单提交
- **Markdown 导入**：后台上传多个 `.md`（支持 YAML frontmatter），可批量导入、保留原始日期（含 UTC 偏移）与草稿状态；日期落在未来时按导入时刻保存
- **RSS 与 sitemap**：`/feed.xml` 输出全文（`content:encoded`）、文章分类与 `atom:self` 自引用；`/sitemap.xml` 收录首页、归档、标签索引、每个标签页与文章；另生成 `/robots.txt`
- **文章阅读体验**：桌面侧栏目录（≥1100px，滚动高亮当前小节）、**窄屏目录**（<1100px 是右下角 FAB「目录」+ 底部抽屉，无 JS 时退成正文流里的内联目录）、**代码行号开关**（页头「外观」菜单里开关，默认关闭；行号由 CSS 画，不在 DOM 文本里，复制不含行号）、阅读进度条、代码块语言角标与一键复制、图片灯箱、上下篇导航（`.post-nav` 轨迹条保留；「继续阅读」与「关于作者」两块已从文章页下线，页面更短更安静）
- **关于页**：作者卡（头像首字、简介、文章/标签统计）+ 独立 Markdown 正文
- **分享与 SEO**：Open Graph / Twitter Card / JSON-LD；**每篇文章自动生成 1200×630 分享卡**（`/og/<slug>.png`，按 slug + 修改时间缓存，改文章就换新图），文章页 `og:image` 指向它，抓取器不支持时退回正文首图 / `/static/og-default.png`；卡片依赖 Pillow，可关、缺失即降级
- **评论系统**：匿名评论，**默认需要后台审核**后才公开；内置蜜罐字段防垃圾评论
- **后台管理**：登录、仪表盘、文章管理（含精选星标）、评论审核、Markdown 导入、层级导航的站点设置、修改密码；界面已同步重设计
- **站点设置（分区导航）**：一级分组（站点 / 内容 / 外观 / 账号）+ 二级分区，共 **11 个分区**，每个分区一个独立 URL（`?section=basic` / `author` / `about` / `list` / `featured` / `comments` / `skin` / `code` / `layout` / `keys` / `password`），不依赖一行 JS（这个项目是服务端渲染，能不用 JS 就不用），能收藏、能分享、刷新不丢。保存后回到同一分区、且**只覆盖本分区的字段**——不会像旧版那样「只改主题皮肤就把关于页正文清空」。字段包括标题、副标题、描述、作者信息、头像、页脚、关于页、项目地址、每页文章数、排序方式、精选策略、评论开关、默认主题、代码行号默认值、版式三件套与 Vim 键开关（默认设置键从 16 个增到 **21 个**）
- **版式设置（外观菜单「版式 / 内容 / 按键」三组）**：正文宽度（窄 620 / 标准 680 / 宽 780px）、章节侧栏显隐、评论区显隐、Vim 键绑定开关——外观菜单从 3 组扩到 **6 组 18 个按钮**（主题 / 配色 / 代码行号 / 版式 / 内容 / 按键）。其中宽度、章节侧栏**只在宽屏 ≥1100px 生效**：窄屏本来就是单栏，窄屏的目录侧栏是 FAB 底部抽屉，在这里动它等于把手机上的目录一起杀掉。这几组开关的取值以 `<html>` 上的 `data-show-comments` / `data-layout-width` / `data-layout-toc` / `data-vim-keys` 为唯一契约，偏好分别存 `localStorage["showcomments"|"layoutwidth"|"layouttoc"|"vimkeys"]`
- **Vim 键绑定**（`vim_keys`，默认关，在「外观 → 按键」里打开）：`j` / `k` 一行（40px）、`d` / `u` 半屏、`f` / 空格 一屏、`b` / `Shift+Space` 上一屏、`gg`（600ms 内连按两次 `g`）顶 / `G` 底、`0` / `$` 横向两端、`H` / `L` 后退 / 前进、`/` 复用命令面板、`?` 快捷键帮助浮层、`r` 刷新、`Esc` 关帮助。三条硬规矩：输入态（`input` / `textarea` / `select` / `contenteditable`）一个键都不拦；带 `Ctrl` / `Cmd` / `Alt` 的组合一律放行（不抢 `Cmd+L` / `Cmd+R` / `Cmd+F`）；帮助浮层与命令面板开着时不抢键。每次按键现读 `<html>` 属性，菜单里随手一按就能开关，不必刷新
- **四套皮肤**：纸墨（`ink`，默认）、NES 像素（`nes`）、海岛（`island`，菜单里写作「海岛 · 治愈系」）与终端（`bubbletea`，菜单里写作「终端 · Bubble Tea」）四套并存，各支持浅色 / 深色，共 8 种组合。海岛那套照 [animal-island-ui](https://github.com/guokaigdg/animal-island-ui) 的动森风重做：暖奶油羊皮纸底 + 大地棕文字 + 薄荷青点缀，大圆角 pill、带 3D 按压感的游戏按键主按钮、波点墙纸与燕尾飘带标题；它的深色是本项目自行扩展的（上游只有浅色）。终端那套照 [charmbracelet/bubbletea](https://github.com/charmbracelet/bubbletea) 的 TUI 全家桶（bubbles / lipgloss / tone）重做：等宽字体贯穿全站、方中带圆（6px）的面板 + 1.5px 硬边框、不用柔和阴影、底部固定 key-hint 帮助条、`>` 游标表示当前项、`## ` / `### ` 标题前缀、`█` / `░` 块状阅读进度条、` • ` 元信息分隔，配色取自 Charm™ 官方配色系统 tone；**深色（经典终端 `#201f26`）才是它的主面貌**，浅色是「浅色终端」。访客在页头「外观」菜单本地切换，后台「设置 → 外观 → 主题皮肤」定站点默认值，`localStorage` 持久化，首屏内联脚本防闪烁
- **像素、圆体与终端字体**：NES 皮肤的 Press Start 2P（4.4 KB）与 island 皮肤的 Nunito（三个字重共约 40 KB）都只自带拉丁子集，均 SIL OFL，只在对应 `data-skin` 下通过 `--font-pixel` / `--font-rounded` 引用，其它皮肤不会下载；终端皮肤用系统等宽栈 `--font-term`，**不新增字体文件**。默认纸墨主题零额外字体请求。中文没有圆体或等宽可裁（中文字体裁到常用字集单字重就 1.1 MB 上下，比拉丁子集大两个数量级），回落到系统字体栈：圆体风味主要靠拉丁字母、数字和圆角/3D 按钮体现，终端风味则靠字符本身——中文缺等宽字体时浏览器回落到系统 CJK 字体，那本来就是终端渲染中文的样子
- **响应式**：360px 起自适应，断点 700 / 960 / 1100px
- **性能**：GZip 压缩（≥800 字节的响应）、带 `?v=` 的静态资源 `immutable` 长缓存、设置表进程内缓存（30 秒 TTL，写入即失效）、访问日志带耗时
- **可访问性**：跳转正文链接、`:focus-visible` 焦点环、`aria-current`、`prefers-reduced-motion`、评论表单蜜罐
- **无外部依赖**：不引用任何 CDN、在线字体、第三方 JS/CSS，可完全离线运行
- **容器友好**：非 root（UID 10001）、`/data` 数据卷、`HEALTHCHECK`、优雅停机

---

## 界面一览（截图）

下面所有图都来自同一个**去个人化的演示站**（[`make demo`](#演示站去个人化)，见「本地开发」一节）：站点标题是「砚边 · 示例站」，副标题「一个用来演示的博客模板」，作者「示例作者」，页脚「© {year} 砚边 · 演示站点」，关于页与仓库地址都是占位内容——**不含任何真实人名、真实域名或真实 GitHub 账号**。桌面端统一 1280×900，手机端统一 390×844，全部 PNG。重拍脚本与逐条参数记在 [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md)。

### 主题皮肤

四套皮肤并存，各支持浅色 / 深色，共 8 种组合。同一张首页切过去的样子：

<table>
<tr><th>纸墨 <code>ink</code>（默认）</th><th>NES 像素 <code>nes</code></th></tr>
<tr><td><img src="./docs/screenshots/home-ink.png" width="420" alt="纸墨皮肤首页"></td><td><img src="./docs/screenshots/home-nes.png" width="420" alt="NES 像素皮肤首页"></td></tr>
<tr><th>海岛 <code>island</code>（菜单里写作「海岛 · 治愈系」）</th><th>终端 <code>bubbletea</code>（菜单里写作「终端 · Bubble Tea」）</th></tr>
<tr><td><img src="./docs/screenshots/home-island.png" width="420" alt="海岛皮肤首页"></td><td><img src="./docs/screenshots/home-bubbletea.png" width="420" alt="终端 Bubble Tea 皮肤首页"></td></tr>
</table>

访客在页头「外观」菜单里本地切换，后台「设置 → 外观 → 主题皮肤」定站点默认值，`localStorage` 持久化，首屏内联脚本防闪烁。

### 文章页与排版

三张都是同一篇文章（《前端构建从 webpack 换到 Vite》），视口滚动到代码块位置，所以标题、正文与代码块同时可见：

<table>
<tr><th>纸墨 <code>ink</code></th><th>海岛 <code>island</code></th><th>终端 <code>bubbletea</code></th></tr>
<tr><td><img src="./docs/screenshots/post-ink.png" width="280" alt="纸墨皮肤文章页"></td><td><img src="./docs/screenshots/post-island.png" width="280" alt="海岛皮肤文章页"></td><td><img src="./docs/screenshots/post-bubbletea.png" width="280" alt="终端皮肤文章页"></td></tr>
</table>

代码高亮由 Pygments 在服务端完成，行号由 CSS 画（可开关），复制代码不含行号。

### 深色模式

每套皮肤都有浅色 / 深色两副配色，跟随系统或手动指定都行：

<table>
<tr><th>首页 · 海岛 <code>island</code></th><th>文章页 · 终端 <code>bubbletea</code></th></tr>
<tr><td><img src="./docs/screenshots/home-dark-island.png" width="420" alt="深色模式首页（海岛皮肤）"></td><td><img src="./docs/screenshots/post-dark-bubbletea.png" width="420" alt="深色模式文章页（终端皮肤）"></td></tr>
</table>

### 移动端

360px 起自适应，断点 700 / 960 / 1100px。窄屏（<1100px）下文章目录不再占侧栏，改成右下角 FAB「目录」+ 底部抽屉；没有 JS 时退成正文流里的内联目录：

<table>
<tr><th>首页（390×844）</th><th>文章目录抽屉</th></tr>
<tr><td><img src="./docs/screenshots/mobile-home.png" width="220" alt="手机端首页"></td><td><img src="./docs/screenshots/mobile-toc-drawer.png" width="220" alt="手机端文章目录抽屉"></td></tr>
</table>

### 后台管理

后台需要登录（演示站账号 `admin` / `demo12345`）。界面与前台共用同一套设计 token，移动端侧栏收成抽屉：

<table>
<tr><th>仪表盘</th><th>文章管理</th></tr>
<tr><td><img src="./docs/screenshots/admin-dashboard.png" width="420" alt="后台仪表盘"></td><td><img src="./docs/screenshots/admin-posts.png" width="420" alt="后台文章列表"></td></tr>
<tr><th>站点设置（分区导航）</th><th>编辑器（Markdown + 实时预览）</th></tr>
<tr><td><img src="./docs/screenshots/admin-settings.png" width="420" alt="后台设置页"></td><td><img src="./docs/screenshots/admin-editor.png" width="420" alt="后台编辑器"></td></tr>
</table>

---

## Markdown 与数学公式

正文支持标准 Markdown 加一组扩展语法，完整对照手册在 [docs/MARKDOWN.md](docs/MARKDOWN.md)（每条语法都附实际渲染结果，文末有一份可整段复制的示例文章）。几个最常用的入口：

- **数学公式**：行内 `$a^2+b^2=c^2$` 或 `\(a^2+b^2=c^2\)`；块级用独占一行的 `$$ … $$` 或 `\[ … \]`。渲染在服务端完成，输出 MathML，页面里没有 KaTeX / MathJax 之类的 JS，也不下载公式字体。
- **提示块**：`!!! note "标题"` + 缩进四格正文，类型可用 `note` / `tip` / `warning` / `danger` / `info`。
- **折叠块**：`??? tip "标题"`（`???+` 默认展开）。
- **脚注**：正文写 `[^1]`，文末写 `[^1]: 注释内容`。
- **任务列表与表格**：`- [ ]` / `- [x]`；管道表格用 `:---` / `:---:` / `---:` 控制列对齐。
- **标题锚点**：`## 中文标题` 自动生成 `id="中文标题"` 与可点击的 `#` 锚点，`[TOC]` 输出二级、三级标题目录。

LaTeX 一侧走 `latex2mathml`，支持分式、根号、上下标、希腊字母、求和与积分、矩阵（`pmatrix` / `bmatrix`）、多行对齐（`aligned`，内部转成 `align*`）、分段函数（`cases`）、`\text{}` 混排。`\require` 宏包加载、TikZ 绘图、`equation` / `align` 的自动编号不在支持范围内，解析失败时降级成带原始 TeX 的 `code.math-error`，不影响正文其余部分。

---

## Markdown 导入

后台导航「导入」（`/admin/import`），可拖拽或选择多个 Markdown 文件批量导入：

- **支持格式**：`.md` / `.markdown` / `.txt`，单文件 ≤5MB，单次最多 50 个文件；正文 ≤200000 字符。
- **frontmatter（可选）**：`title`、`date`、`tags`、`slug`、`summary`、`status` / `draft`。
  缺省时标题回退到正文首个 `# H1` 或文件名，`slug` 由标题生成，摘要自动截取正文。
- **日期**：支持 `2024-04-17T11:52:50+08:00`、`2024-04-17 11:52:50`、`2024-04-17`、Unix 时间戳；
  带偏移的写法（`+05:30`、`+0530`、RFC 2822、`Z`）会把偏移原样记进 `posts.tz_offset`，
  页面按这个偏移回显（例如 `10:00` + `UTC+05:30`）；没写偏移的按 `SITE_TZ` 解释，
  只在导入结果里提示「没有时区偏移」，不伪造一个偏移。
- **选项**：默认发布状态（frontmatter 中的 `status`/`draft` 优先）、默认标签、slug 冲突策略（跳过 / 覆盖）。
- **结果**：逐条显示新建 / 更新 / 跳过 / 失败，并附文章编辑链接。

```markdown
---
title: 我的第一篇文章
date: 2024-04-17 11:52:50
tags: [随笔, 技术]
slug: my-first-post
summary: 一句话摘要
status: published
---

# 正文标题

正文内容……
```

**从 Halo / Hexo / Hugo 等博客迁移**：先从原博客导出 Markdown（保留 frontmatter），再批量导入；
图片建议上传到数据卷的 `/data/uploads/`，Markdown 中用 `/uploads/图片名` 引用即可随站点一起提供。

> 安全提示：文章内容按「管理员可信内容」处理，Markdown 中的内联 HTML 会被原样渲染；导入第三方来源的 HTML 前请先自行清洗。

---

## 技术栈

| 层 | 选型 |
|---|---|
| Web 框架 | FastAPI + Uvicorn |
| 模板 | Jinja2（`StrictUndefined`，服务端渲染） |
| 存储 | SQLite（Python 标准库 `sqlite3`） |
| Markdown | `markdown`（Python） |
| 前端 | 原生 HTML / CSS / JavaScript，无构建步骤 |
| 传输 | Starlette `GZipMiddleware` + 自定义 `StaticFiles` 缓存头 |
| 运行时 | Python 3.12（镜像与安装包）；源码部署需 3.11.5+ |
| 部署 | Docker 多阶段构建 + Docker Compose |

---

## 快速开始（Docker）

### 前置要求

- Docker 24+
- Docker Compose **v2.24+**（使用 `env_file.required: false` 需要该版本；更低版本请先手动创建 `.env`）

### 一条命令启动

```bash
git clone <仓库地址> myblog
cd myblog

# 可选：准备环境变量（不创建也能直接启动，全部有默认值）
cp .env.example .env
# 按需修改 .env，重点：ADMIN_PASSWORD、SECRET_KEY、SITE_URL

docker compose up -d --build
```

不想碰 Docker、也不想自己配 Python 环境的话，可以直接下载 Release 里的 deb / rpm 或便携 tar.gz（包内自带依赖，目标机要有 `python3.12`），安装步骤见 [docs/PACKAGING.md](docs/PACKAGING.md)。

启动后访问：

| 页面 | 地址 |
|---|---|
| 前台首页 | http://localhost:8080 |
| 后台登录 | http://localhost:8080/admin/login |

> 容器端口默认只绑定 `127.0.0.1`，公网访问请按[安全建议](#安全建议)用 Nginx / Caddy 反向代理并启用 HTTPS。

> **首次启动管理员**：默认用户名 `admin`；若未设置 `ADMIN_PASSWORD`，系统会**生成随机初始密码**：
> - 启动日志：`docker compose logs blog | grep 初始密码`
> - 或容器内文件：`docker compose exec blog cat /data/initial_admin_password.txt`
>
> 登录后请立即在「后台 → 设置」修改密码（后台也会显示醒目提醒）。
> 想固定初始密码，可在 `.env` 中设置 `ADMIN_PASSWORD=你的强密码` 后首次启动。
> 若未设置 `SECRET_KEY`，后端会自动生成并保存到 `/data/.secret_key`，重启后会话不会失效。

### 检查状态

```bash
docker compose ps          # STATUS 一列显示 healthy 即正常
docker compose logs -f     # 查看日志
curl http://localhost:8080/healthz   # {"status":"ok"}
```

停止服务（**保留数据**）：

```bash
docker compose down
```

需要升级版本时：

```bash
git pull
docker compose up -d --build   # 数据卷 blog-data 会保留
```

---

## 已发布镜像（Docker Hub）

镜像：`flykhan/inkstone`（linux/amd64 + linux/arm64 多架构），manifest list digest：

```
sha256:c51f4d06b5432d42b27d45782961134e81828dccac782d50555c2e6ba4192645
```


| Tag | 说明 |
|---|---|
| `2.19.0` | 固定版本（当前最新：原生 Mermaid 图表——本地打包、按需加载、跟随主题） |
| `2.18.0` | 固定版本（当前最新：贡献热力图可交互、Unifont 中文子集、面板选完不收起） |
| `2.17.0` | 标签页词云视图、关于页贡献热力图、字体切换 |
| `2.16.0` | 外观菜单拆成「外观 / 版式 / 阅读」三个独立菜单 |
| `2.15.0` | GitHub Pages 在线演示站、正文宽度/章节侧栏开关、Vim 键绑定、双语 README |
| `2.14.0` | 版式设置、Vim 键绑定、评论区开关、文章页精简、双语 README、演示站 |
| `2.13.4` | 目录跳转偏移修复（标题不再被吸顶栏挡住） |
| `2.13.3` | 首页报头标题只在中文标点处换行 |
| `2.13.2` | 首页去掉右侧栏 |
| `2.13.1` | 终端皮肤手机端错位修复 |
| `2.13.0` | 终端皮肤 + 代码行号 + 精选可配置 + 设置分层级 + 8 种组合配色校验 |
| `2.12.1` | 海岛皮肤的代码块字色修正（`.prose pre code` 不再跟着正文墨色走） |
| `2.12.0` | 固定版本（海岛皮肤 + 圆体字体 + 6 种组合配色校验） |
| `2.11.2` | 发布时间晚于当前时刻时拉回保存时刻 |
| `2.11.1` | 像素字体 MIME 修正 |
| `2.11.0` | 双主题皮肤 + 后台默认主题 |
| `2.10.0` | 页脚收成一行 |
| `2.9.1` | HTML 页面 ETag 与条件请求 |
| `2.9.0` | 结构化数据、表格语义与图片固有尺寸 |
| `2.8.0` | 打印配色、无障碍与 SEO/HTTP 修复 |
| `2.7.0` | 每篇文章自动生成分享卡 |
| `2.6.0` | 导入保留原始时区偏移、首屏瘦身 |
| `2.5.1` | 配色护栏、表格语义与滚动容器 |
| `2.0.0` | 更名砚边 + 设计重做 + 完整 Markdown/数学 + 安装包与签名 |
| `1.1.0` | 上一代（保留） |
| `1.1` | 1.1.x 版本线 |
| `1.0.0` | 更早版本（保留） |
| `latest` | 最新构建 |

```bash
docker pull flykhan/inkstone:2.13.0

# 使用仓库内 release compose（不构建，直接拉镜像）
docker compose -f docker-compose.release.yml up -d

# 想装别的版本不用改文件
INKSTONE_VERSION=2.6.0 docker compose -f docker-compose.release.yml up -d
```

镜像不含站点数据与密钥；首次启动会自动初始化 SQLite，并按 `ADMIN_PASSWORD` 环境变量创建管理员（未设置时生成随机密码写入 `/data/initial_admin_password.txt`）。升级前请先备份数据卷。

---

## 部署

完整步骤在 [DEPLOYMENT.md](DEPLOYMENT.md)：环境变量逐项说明、Caddy / Nginx 反向代理、数据备份与恢复、升级、运维检查、常见问题。反向代理与 systemd 示例文件在 [deploy/](deploy/)（`Caddyfile`、`nginx.conf`、`inkstone.service`）。

三条路径，挑一条：

| 路径 | 命令 |
|---|---|
| 从源码构建 | `cp .env.example .env` → 改 `ADMIN_PASSWORD` / `SITE_URL` → `docker compose up -d --build` |
| 用已发布镜像 | `docker run -d --name inkstone -p 127.0.0.1:8080:8000 -v blog-data:/data -e ADMIN_PASSWORD='请替换为强密码' -e SITE_URL=https://blog.example.com flykhan/inkstone:2.13.0` |
| 裸机 venv | `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`，`uvicorn app.main:app --host 127.0.0.1 --port 8000` 起服务，托管用 [deploy/inkstone.service](deploy/inkstone.service) |

不想自己搭这套，用第二条 `docker run` 拉已发布镜像，环境变量都在命令行里给完，数据落在命名卷 `blog-data`。

也可以直接用发版产物：Release 里的 `.deb` / `.rpm` 与便携 `tar.gz`，或者 `ghcr.io/flykhan/inkstone` 上的多架构镜像（`linux/amd64`、`linux/arm64`）。安装、升级、卸载的完整步骤见 [docs/PACKAGING.md](docs/PACKAGING.md)。

每个版本改了什么、升级要不要动手，记在 [CHANGELOG.md](CHANGELOG.md)（含 2.0.0 更名的兼容性与升级步骤）。

> **发布约定**：每个版本必须在 `CHANGELOG.md` 增加一节 `## [<版本号>]`，且与 git tag 的版本号一致（tag `v1.2.2` ↔ `## [1.2.2]`）。发布流水线会把这一节正文抽出来拼进 GitHub Release 说明；没写这一节时发布仍会成功，但 Release 只有安装方式摘要，并在流水线日志里留下 `::warning::`。

---

## 本地开发

本地开发不依赖 Docker，需要 Python 3.11.5+（推荐 3.12）。最省事的是：

```bash
make dev              # 建 .venv、装依赖、生成 .env、灌演示数据、启动热重载
PORT=8099 make dev    # 换端口
SEED_DEMO=0 make dev  # 不灌演示数据
```

`make dev` 调用 `scripts/dev.sh`：没虚拟环境就建，没 `.env` 就从 `.env.example` 复制，缺演示文章时补一遍（已有则跳过），最后用 `uvicorn --reload` 起在 `127.0.0.1:8000`。

`.env.example` 里的 `DATA_DIR` / `DB_PATH` 是容器内路径（`/data`）。裸机上如果直接用了这份配置，启动会报写 `/data` 没有权限；把这两行改成 `./data` 和 `./data/blog.db`，或临时覆盖：

```bash
DB_PATH=./data/blog.db make dev
```

也可以手动来（下面这段显式 export 了本地路径，不受 `.env` 里的容器路径影响）：

```bash
python3 -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 使用本地数据目录（默认 ./data/blog.db，首次启动自动建表并创建管理员）
export DB_PATH=./data/blog.db
export SITE_URL=http://localhost:8000
export ADMIN_USERNAME=admin
export ADMIN_PASSWORD=admin123

uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

打开 <http://localhost:8000>。首次启动日志中会出现默认管理员密码的提示警告。

> 本地 SQLite 文件位于 `./data/blog.db`（已被 `.gitignore` 忽略），删除它即可重置全站数据。
> 应用启动时也会读取仓库根目录的 `.env`（不覆盖已存在的环境变量），所以 `cp .env.example .env` 后直接跑 `uvicorn` 就行，不必每次 export。

### 演示数据

`make dev` 会自动灌一次演示数据。想指定别的数据库或单独重灌，用演示脚本：往空库里灌 12 篇文章、10 条已审核评论、4 张封面图和一套站点设置。脚本按 slug 去重，重复执行只会输出「全部跳过」：

```bash
DB_PATH=/tmp/zb-demo/blog.db ADMIN_PASSWORD=admin12345 .venv/bin/python scripts/seed_demo.py

# 用同一个数据库起服务
DB_PATH=/tmp/zb-demo/blog.db SITE_URL=http://127.0.0.1:8099 \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8099
```

演示内容在 `scripts/demo_posts.py`（文章正文与评论线程），灌数据逻辑在 `scripts/seed_demo.py`。脚本会删掉首次建库写入的 `hello-world` 示例文章，并把站点标题、副标题、作者信息、每页篇数改成演示值。

### 演示站（去个人化）

想先看看成品、或者要重拍截图，不必动真实数据：

```bash
make demo                 # 等价于 ./scripts/demo.sh，起在 http://127.0.0.1:8090
PORT=8091 make demo       # 换端口
DEMO_RESET=1 make demo    # 先删掉 data/demo/ 再重建
```

脚本做的事：

- 数据库、封面图与 `.secret_key` 全部落在独立的 `data/demo/` 下，**不碰真实的 `data/blog.db` 与 `data/uploads/`**；
- 端口独立（默认 8090）。`.env` 里的 `DB_PATH=/data/blog.db` 是容器内路径，脚本显式 `export` 覆盖它——`config.load_dotenv` 不会覆盖已存在的环境变量，所以不会被带偏；
- 灌一份演示数据（12 篇文章、10 条已审核评论、4 张封面图），站点信息全部换成占位值：标题「砚边 · 示例站」、副标题「一个用来演示的博客模板」、作者「示例作者」、页脚「© {year} 砚边 · 演示站点」，关于页与仓库地址留空；
- 后台 <http://127.0.0.1:8090/admin>，默认账号 `admin` / 密码 `demo12345`（可用 `ADMIN_USERNAME` / `ADMIN_PASSWORD` 覆盖）。

可覆盖的环境变量：`PORT`（默认 8090）、`HOST`（默认 `127.0.0.1`）、`DEMO_DIR`（默认 `./data/demo`）、`SEED_DEMO=0`（不灌演示数据，起空站）、`RELOAD=1`（带 `--reload`）、`DEMO_RESET=1`（重置演示目录；带护栏，`DEMO_DIR` 不像 `data/` 下的路径时拒绝执行）。依赖只在 `requirements.txt` 变化后重装一次，避免每次起演示站都等网络。

本 README 里的全部截图就是从这个演示站用 headless Chrome 拍的（`cdp_shot.py`，支持 `--skin` / `--theme` / `--width` / `--height` / `--eval` / `--login`），逐条命令记在 [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md)。重拍时**必须显式带上 `--theme`**：浏览器 profile 会记住上一次的明暗选择，漏了就会拍到错误的主题。

---

## 设计系统

前台样式集中在 `app/static/style.css`，设计规范写在 [docs/DESIGN.md](docs/DESIGN.md)。改界面前先看那份文档，里面有：

- 纸／墨／朱、NES 像素、海岛与终端四套皮肤的颜色 token 取值、实测对比度（四套皮肤 × 浅色/深色共 8 种组合）
- 字体栈、字号层级、间距、圆角、阴影、动效时长
- 三个 `min-width` 断点（700 / 960 / 1100px）加一个 `max-width: 699px` 移动端覆盖下各组件的变化
- 组件清单（类名、关键元素、修饰与状态类）与对应的模板文件
- 状态类命名（`is-stuck` / `is-active` / `is-current` / `is-cursor` 等）和可访问性检查清单
- 新增页面时的复用步骤与模板骨架

约定三条：

1. 颜色、字体、圆角、断点只从 token 块取值，新增颜色时四套皮肤 × 浅色/深色共八个块一起补（`check_tokens.py` 缺任一块会直接报错）。
2. 前台不拆多个 CSS/JS 文件，不引外部字体、图标库、CDN；像素字体与圆体都随仓库自托管（各只带拉丁子集），只在对应皮肤下加载，终端皮肤走系统等宽栈、不加载字体。
3. 后台 `/admin` 先加载 `style.css` 再加载 `admin.css`，沿用同一套 token；界面跟着重做，设置页从 2.13.0 起按 `?section=` 分区，路由与字段契约见 [SPEC.md](SPEC.md) §6 与 §17。

---

## 环境变量

所有变量均有安全缺省值，**缺少 `.env` 也能直接启动**。`docker compose` 会自动读取项目根目录的 `.env` 用于变量插值，并注入容器。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SECRET_KEY` | 自动生成并持久化到 `/data/.secret_key` | 会话签名密钥。生产环境建议显式设置随机值，更换后所有登录会话失效 |
| `DB_PATH` | `./data/blog.db`（容器内 `/data/blog.db`） | SQLite 数据库路径；compose 中固定为 `/data/blog.db` |
| `ADMIN_USERNAME` | `admin` | 首次初始化管理员用户名（仅数据库为空时生效） |
| `ADMIN_PASSWORD` | 随机生成 | 首次初始化管理员密码；留空时随机生成并写入 `/data/initial_admin_password.txt`、打印到启动日志 |
| `TRUST_PROXY` | `false` | 反向代理后设为 `true`，从 `X-Forwarded-For` 取真实客户端 IP（限流用）；直连时保持 `false` 防伪造 |
| `MAX_BODY_BYTES` | `1048576` | 单次请求体大小上限（字节），超限返回 413 |
| `MAX_IMPORT_BYTES` | `26214400` | 后台 Markdown 多文件导入的请求体上限（默认 25MiB） |
| `SITE_URL` | `http://localhost:8080` | RSS / sitemap 绝对链接前缀，部署公网时改成真实域名 |
| `SITE_TZ` | `Asia/Shanghai` | 展示时区（数据库始终以 UTC 存储） |
| `BLOG_PORT` | `8080` | 宿主机映射端口（容器内固定 8000） |
| `ALLOW_COMMENTS` | `true` | 评论功能的初始化默认值（之后以后台设置为准） |
| `COOKIE_SECURE` | `false` | HTTPS 部署时设为 `true`，Cookie 带 Secure 标记 |
| `SESSION_MAX_AGE` | `604800`（7 天） | 会话有效期（秒） |
| `OG_CARD` | `true` | 文章分享卡开关。设 `false` 后 `/og/<slug>.png` 返回 404，文章页 `og:image` 退回正文首图 |
| `OG_CACHE_DIR` | 空（数据库同目录下 `og-cache`；容器内 `/var/lib/inkstone/og-cache`） | 分享卡磁盘缓存目录 |
| `OG_FONT_PATH` | 空（用仓库自带 `app/static/fonts/og-title.otf`） | 自定义分享卡字体，支持 `.ttf/.otf/.ttc` |
| `WITH_OG_CARD` | `1` | 仅构建期：`docker compose build` 时是否装 Pillow（镜像 +22 MB）。`0` 则不装，卡片自动降级 |

生成 `SECRET_KEY` 的方法：

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

示例 `.env`：

```dotenv
SECRET_KEY=替换为上面命令生成的随机字符串
ADMIN_PASSWORD=替换为强密码
SITE_URL=https://blog.example.com
BLOG_PORT=8080
COOKIE_SECURE=true
```

修改环境变量后重新应用：

```bash
docker compose up -d
```

---

## 目录结构

```text
myblog/
├── SPEC.md                  # 接口契约与实现规范（开发文档）
├── CHANGELOG.md             # 版本变更记录（Keep a Changelog 风格，发布说明从这里抽）
├── DEPLOYMENT.md            # 部署指南（三种方式、环境变量、反代、备份、排错）
├── deploy/                  # Caddyfile / nginx.conf / inkstone.service 示例
├── docs/
│   ├── BACKLOG.md           # 待办清单（待拍板 / 未排期 / 刻意不做 / 运维遗留）
│   ├── DATABASE.md          # 数据库说明（表结构、索引、备份恢复、常用 SQL）
│   ├── DESIGN.md            # 前台设计系统（token、断点、组件、可访问性）
│   ├── MARKDOWN.md          # Markdown 与 LaTeX 数学语法手册
│   ├── PACKAGING.md         # 安装包与发布（tar.gz / deb / rpm / 镜像）
│   └── schema.sql           # 从真实库导出的 DDL，可手工建空库
├── requirements.txt         # Python 依赖
├── app/                     # 应用源码
│   ├── main.py              # FastAPI 入口（app.main:app）
│   ├── config.py            # 环境变量与配置
│   ├── db.py                # SQLite 初始化与连接
│   ├── auth.py              # 登录会话 / CSRF
│   ├── repo.py              # 数据访问层
│   ├── utils.py             # 通用工具
│   ├── markdown_render.py   # Markdown 渲染
│   ├── templating.py        # Jinja2 环境、过滤器与渲染辅助
│   ├── frontmatter.py       # Markdown frontmatter 解析（导入用）
│   ├── routes_public.py     # 前台路由
│   ├── routes_admin.py      # 后台路由
│   ├── og_card.py           # 文章分享卡渲染（Pillow 可选，缺失即降级）
│   ├── templates/           # Jinja2 模板
│   └── static/              # CSS / JS / favicon / 分享图 / 卡片字体（无外部依赖）
├── docker/
│   └── entrypoint.sh        # 容器入口：修正 /data 权限后降权 exec
├── packaging/               # deb/rpm 打包：nfpm.yaml、systemd unit、env 示例、安装脚本
├── .github/workflows/       # ci.yml（测试/巡检/构建镜像）、release.yml（打 tag 发版）
├── scripts/
│   ├── dev.sh               # make dev 的入口：venv + .env + 演示数据 + 热重载
│   ├── smoke_test.sh        # 端到端冒烟测试（bash + curl，会写入数据）
│   ├── verify_site.py       # 全站巡检（只读，检查页面、SEO、RSS、缓存头）
│   ├── check_markdown.py    # Markdown/数学渲染断言（136 项）
│   ├── check_tokens.py      # 配色对比度与硬编码颜色检查（离线，不起服务）
│   ├── check_og.py          # 分享卡折行禁则/页脚域名/真图断言（需要 Pillow）
│   ├── build_og_font.py     # 裁剪分享卡字体子集（构建期用，需要 fontTools）
│   ├── seed_demo.py         # 灌演示数据
│   ├── demo_posts.py        # 演示文章与评论内容
│   └── build_dist.py        # 打便携 tar.gz（deb/rpm 复用它的目录树）
├── Dockerfile               # 多阶段构建
├── docker-compose.yml       # 一键部署
├── .dockerignore
├── .env.example             # 环境变量示例
├── Makefile                 # 常用命令封装
├── README.md                # 英文自述文件（GitHub 默认渲染这个）
├── README.zh-CN.md          # 简体中文自述文件（本文件）
└── data/                    # 本地运行时 SQLite（已被 git 忽略）
```

容器内的数据布局：

```text
/data/
├── blog.db          # SQLite 数据库（文章、评论、设置、用户）
├── .secret_key      # 未显式设置 SECRET_KEY 时自动生成
└── initial_admin_password.txt  # 未设置 ADMIN_PASSWORD 时生成的随机初始密码
```

---

## 数据备份与恢复

数据全部保存在 Docker 卷 `blog-data` 中，核心是单文件 SQLite 数据库 `/data/blog.db`。

表结构、索引、WAL 参数、常用 SQL 与已知限制见 [docs/DATABASE.md](docs/DATABASE.md)，其中第 5 节专门讲备份与恢复；完整 DDL 在 [docs/schema.sql](docs/schema.sql)，可以 `sqlite3 data/blog.db < docs/schema.sql` 手工建一个空库。下面留在 README 的是最常用的几条命令。

### 方式一：在线备份数据库（推荐，无需停机）

利用 Python 标准库 `sqlite3.backup()` 做一致性快照，再复制到宿主机：

```bash
# 1. 在容器内生成一致性快照
docker compose exec -T blog python -c \
  "import sqlite3; s=sqlite3.connect('/data/blog.db'); d=sqlite3.connect('/data/blog.db.bak'); s.backup(d); d.close(); s.close()"

# 2. 复制到宿主机
docker compose cp blog:/data/blog.db.bak "./blog-backup-$(date +%Y%m%d-%H%M%S).db"

# 3. 清理容器内临时快照
docker compose exec -T blog rm -f /data/blog.db.bak
```

### 方式二：备份整个数据卷（含 SECRET_KEY）

停机后打包整个卷更彻底，适合迁移服务器：

```bash
docker compose stop blog
docker run --rm -v blog-data:/data -v "$PWD":/backup alpine \
  tar czf "/backup/blog-data-$(date +%Y%m%d).tar.gz" -C /data .
docker compose start blog
```

> 未设置 `SECRET_KEY` 时，密钥保存在 `/data/.secret_key`。迁移或恢复时一并保留可避免所有用户被强制重新登录。

### 恢复

**恢复数据库文件**（服务已停止，避免覆盖正在使用的数据库）：

```bash
docker compose stop blog

# 用备份覆盖容器卷中的数据库（--entrypoint 绕过降权入口，以 root 写入卷）
docker compose run --rm --no-deps --entrypoint sh blog \
  -c 'cat > /data/blog.db' < blog-backup-20261118-093000.db
docker compose run --rm --no-deps --entrypoint sh blog \
  -c 'chown 10001:10001 /data/blog.db'

docker compose start blog
```

**恢复整个数据卷**：

```bash
docker compose down
docker volume rm blog-data
docker volume create blog-data
docker run --rm -v blog-data:/data -v "$PWD":/backup alpine \
  sh -c 'tar xzf /backup/blog-data-20261118.tar.gz -C /data && chown -R 10001:10001 /data'
docker compose up -d
```

> 备份文件包含站点全部内容，请妥善保管并避免提交到版本库（`.gitignore` 已忽略 `*.db` 与 `backups/`）。

---

## 安全建议

1. **立即修改初始密码**：登录后进入「后台 → 设置 → 修改密码」。未设置 `ADMIN_PASSWORD` 时密码是随机生成的，但仍建议改成只有你知道的强密码。
2. **显式设置 `SECRET_KEY`**：在 `.env` 中使用随机值（`python -c "import secrets; print(secrets.token_hex(32))"`），并妥善保管 `.env`。
3. **生产环境务必启用 HTTPS**：通过 Nginx / Caddy 等反向代理终止 TLS，并设置 `COOKIE_SECURE=true`、`SITE_URL=https://你的域名`。
4. **不要直接暴露后台端口到公网**：仅将 8080 映射到本机（如 `127.0.0.1:8080:8000`），由反向代理对外提供服务；或使用防火墙 / 内网访问。
5. **限制管理入口**：如需更高安全性，可在反向代理层对 `/admin` 增加 IP 白名单或额外认证。
6. **定期备份**：按上文方案定期备份数据库与 `.secret_key`，并验证恢复流程。
7. **及时更新**：关注基础镜像与应用依赖的安全更新，升级后重新构建镜像。
8. **评论默认审核**：保持评论审核开启，避免垃圾内容直接公开。

### 反向代理示例

Caddy（自动申请证书）：

```caddyfile
blog.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

Nginx（TLS 由 certbot 等管理）：

```nginx
server {
    listen 443 ssl;
    http2 on;
    server_name blog.example.com;

    ssl_certificate     /etc/letsencrypt/live/blog.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/blog.example.com/privkey.pem;

    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

此时修改 `.env`：

```dotenv
SITE_URL=https://blog.example.com
COOKIE_SECURE=true
# 反向代理后启用，限流才能拿到真实客户端 IP
TRUST_PROXY=true
# 公网部署时建议改成只绑定本机，由反向代理访问
# BLOG_PORT=8080（配合 compose 端口改为 127.0.0.1:8080:8000）
```

---

## 常用命令

项目提供 Makefile 封装：

```bash
make help      # 查看所有目标
make init      # 从 .env.example 生成 .env
make dev       # 本地开发：venv + 演示数据 + 热重载（不需要 Docker）
make build     # 构建镜像
make up        # 后台启动（首次自动构建）
make down      # 停止并移除容器（保留数据卷）
make restart   # 重启服务
make logs      # 跟踪日志
make ps        # 查看状态
make shell     # 进入容器 shell
make smoke     # 执行冒烟测试
make verify    # 全站巡检（只读）
make test      # smoke 的别名
make clean     # 停止并删除容器、数据卷与镜像（危险：删除所有数据）
```

不习惯 make 时直接用 compose：

```bash
docker compose up -d --build
docker compose logs -f
docker compose down
```

---

## 冒烟测试

`scripts/smoke_test.sh` 使用纯 bash + curl（不需要 jq / Python），对运行中的实例执行端到端验证：

```bash
# 密码默认值仅适用于显式设置了 ADMIN_PASSWORD=admin123 的实例；
# 随机初始密码请从日志或 /data/initial_admin_password.txt 获取后传入。
BASE_URL=http://localhost:8080 ADMIN_USER=admin ADMIN_PASS=你的密码 ./scripts/smoke_test.sh
./scripts/smoke_test.sh http://localhost:8080 admin 你的密码
```

覆盖链路：

1. `GET /healthz` 健康检查
2. 登录（cookie jar，从登录页解析 `csrf_token`）
3. 新建并发布文章（`status=published`）
4. 首页与文章详情页可见
5. `/feed.xml` RSS 可访问且包含新文章
6. 后台设置页可访问
7. 匿名提交评论（应进入待审核状态、暂不公开）
8. 后台审核通过评论
9. 文章页出现已审核评论
10. 删除文章，文章页返回 404
11. 退出登录，后台访问被重定向到登录页

每一步输出 `[PASS]` / `[FAIL]`，结束时汇总；存在失败时退出码为 `1`，可直接接入 CI：

```bash
docker compose up -d --build
make smoke
```

### 全站巡检（只读）

`scripts/verify_site.py` 用 Python 标准库检查一个正在运行的实例，不写数据：

```bash
make verify                                   # 默认检查 http://localhost:8080
make verify BASE_URL=http://127.0.0.1:8099

.venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099

# 机器可读输出（JSON 走 stdout，人类可读输出走 stderr）
.venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 --json > report.json

# 带登录 Cookie 时顺带检查 /admin 页面
.venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 --cookie "blog_session=..."
```

### 配色检查（离线）

`scripts/check_tokens.py` 不需要起服务，直接解析 `app/static/style.css`：

```bash
.venv/bin/python scripts/check_tokens.py          # 断言对比度并扫描硬编码颜色
.venv/bin/python scripts/check_tokens.py --list   # 顺带打印每对配色的比值
```

纸墨 / NES 像素 / 海岛 / 终端四套皮肤 × 浅色 / 深色共 **8 种组合**各算一遍，合计 155 对对比度（含打印配色 11 对）：正文、次级正文、弱化文字、链接色对底色要求 ≥ 4.5:1，其中 `--accent` / `--pine` 这类文字色要在 `--bg` / `--surface` / `--surface-2` / `--bg-deep` 四种纸底上都达标；装饰分隔线只打印比值，不计入失败。`TOKEN_BLOCKS` 里声明的 16 个 token 块（`style.css` 8 个 + `highlight.css` 8 个）必须都存在且非空——缺一套皮肤的块会直接报错，而不是静默回落到 ink 的配色（那样对比度断言照样全绿，等于「声明了但一点没生效」也没人发现）。token 块之外出现十六进制颜色、字体栈没走 `--font-*` token，同样报行号并失败——颜色与字体只能有一个出处。CI 的 test job 会跑它。

检查五类：页面可达性（含 404、`/feed.xml`、`/sitemap.xml`、未登录访问 `/admin` 应 303）、HTML 结构（h1 数量、title、`html lang`、图片 alt、表单命名、站内资源是否可取、主题皮肤标记与外观菜单——四套皮肤 × 三种配色都要在）、SEO（OG 标签、canonical、文章页 JSON-LD）、RSS/sitemap 是否合法 XML、HTTP 头（静态资源 `immutable`、HTML `Cache-Control`、CSP、`/healthz`、像素字体文件）。有失败项时退出码为 `1`。

---

## 常见问题（FAQ）

### 1. 端口 8080 被占用 / 想换端口

在 `.env` 中修改 `BLOG_PORT`，然后 `docker compose up -d`：

```dotenv
BLOG_PORT=9090
```

容器内始终监听 8000，只有宿主机映射端口变化。

### 2. 忘记管理员密码怎么办

系统目前不提供邮件找回。建议：

- 若有数据库备份，按[恢复](#恢复)流程回滚到修改密码前；
- 若已无可用密码且数据可以接受丢失，可删除数据卷重新初始化：
  ```bash
  docker compose down -v
  docker compose up -d --build
  ```
  随后使用 `.env` 中的 `ADMIN_USERNAME` / `ADMIN_PASSWORD` 首次初始化（**会丢失全部文章与评论**，务必先备份）。

### 3. 修改 `.env` 后不生效

环境变量在容器创建时注入，修改后需要重建容器：

```bash
docker compose up -d --force-recreate
```

### 4. 启动后容器状态一直是 `unhealthy`

```bash
docker compose logs --tail=200 blog
docker compose exec blog python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/healthz').read())"
```

常见原因是应用启动异常（如依赖缺失、端口被占、数据库权限问题），日志会给出具体堆栈。

### 5. 数据库权限错误 / `unable to open database file`

入口脚本会以 root 修正 `/data` 所有权后降权到 UID 10001。如果手动拷贝过数据导致属主异常，可执行：

```bash
docker compose run --rm --no-deps --entrypoint sh blog -c 'chown -R 10001:10001 /data'
docker compose restart blog
```

### 6. 修改 `SECRET_KEY` 后所有人都要重新登录

这是预期行为：`SECRET_KEY` 用于签名会话 Cookie，更换后旧会话全部失效。

### 7. 评论提交成功但前台看不到

评论默认需要审核。登录后台 → 「评论」→ 待审列表 → 点击「通过」，刷新文章页即可看到。若站点设置中关闭了评论，前台将不显示评论表单。

### 8. 时区/日期显示不对

设置 `SITE_TZ`（如 `Asia/Shanghai`）后重建容器。数据库中的时间始终以 UTC 保存，仅展示时区不同。

### 9. 能离线/内网部署吗

可以。页面不引用任何外部 CDN、在线字体或第三方脚本，镜像构建完成后可完全离线运行。首次构建需要能访问 PyPI 拉取 Python 依赖。

### 10. 支持 ARM64 / 树莓派吗

基础镜像 `python:3.12-slim` 提供多架构版本，`docker compose build` 会在本机架构上正常构建。

### 11. 如何升级并保留数据

```bash
git pull
docker compose up -d --build
```

数据保存在命名卷 `blog-data` 中，重建镜像不会影响文章、评论与设置。升级前建议先备份。

### 12. README 为什么有两个版本

GitHub **不支持**按访客浏览器语言自动切换 README——仓库首页只渲染根目录那一个 `README.md`（放在 `.github/` 或 `docs/` 下的同名文件反而会盖掉它）。所以这里用主流做法：`README.md` 是英文（默认），[README.zh-CN.md](./README.zh-CN.md) 是简体中文，两份文件顶部各放一行语言切换链接，当前语言加粗、不带链接。

两份文件的标题层级、章节顺序与表格行列数保持一一对应，只替换文字，这样 `diff README.md README.zh-CN.md` 能直接看出哪一段还没同步。中文版顶部另有一行「翻译状态」提示对应版本；发现中文版落后于英文版时，以英文版为准。

---

## 许可

- **程序代码**：以 [MIT License](LICENSE) 开源。可自由使用、修改、分发、商用，保留版权与许可声明即可；Docker 镜像也已在 OCI 元数据中声明 `licenses=MIT`。
- **站点内容**（数据库/`/data` 中的文章、上传图片、站点文案等）：版权归作者所有，默认保留所有权利；未经作者许可请勿转载。如果你希望文章也采用开放许可，可自行改为 CC BY / CC BY-NC-SA 等。
- **第三方依赖**（FastAPI、Jinja2、python-markdown、PyYAML 等）：遵循各自的开源许可证。
