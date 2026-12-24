# 截图清单（README 用）

本文档列出 `docs/screenshots/` 下每一张截图的用途、内容，以及建议放在 README 的哪一节。
README 本身的引用由另一份子任务负责，这里只给「文件名 ↔ 用途 ↔ 建议位置」的对照表。

## 这些截图是怎么来的

全部来自**去个人化的演示站**，不是线上真实站点：

```sh
make demo                 # 等价于 ./scripts/demo.sh
# 或换端口：
PORT=8091 ./scripts/demo.sh
```

- 站点标题：`砚边 · 示例站`；副标题：`一个用来演示的博客模板`
- 作者：`示例作者`；页脚：`© {year} 砚边 · 演示站点`
- 关于页与仓库地址都是占位内容，**不含任何真实人名、真实域名或真实 GitHub 账号**
- 数据库是独立的 `data/demo/blog.db`，不会碰到真实的 `data/blog.db`

规格：桌面端统一 **1280×900**，手机端统一 **390×844**，全部 PNG。

## 首页 × 四套皮肤

| 文件 | 内容 | 建议放在 README |
| --- | --- | --- |
| `home-ink.png` | 首页默认皮肤 `ink`（纸墨风）：顶部品牌区 + 三行站点描述 hero + 两篇精选卡片 + 封面图 | 「首页 / 特性总览」首屏图，**默认放这张** |
| `home-nes.png` | 同一首页切到 `nes` 皮肤（红白机像素风） | 「四套皮肤」小节，与下面三张并排 |
| `home-island.png` | 同一首页切到 `island` 皮肤（海岛 / 圆角卡片风） | 「四套皮肤」小节 |
| `home-bubbletea.png` | 同一首页切到 `bubbletea` 皮肤（奶茶 / 柔和暖色风） | 「四套皮肤」小节 |

## 文章页（含代码块）

三张都是同一篇文章（`前端构建从 webpack 换到 Vite`），视口滚动到代码块位置，
所以**标题、正文与代码块同时可见**，用来展示代码高亮与排版。

| 文件 | 内容 | 建议放在 README |
| --- | --- | --- |
| `post-ink.png` | 文章页 `ink` 皮肤，正文中间的 `js` 代码块（带行内高亮） | 「文章页 / 排版」小节 |
| `post-island.png` | 文章页 `island` 皮肤，同一位置 | 「文章页 / 排版」小节，可与 ink 版并排 |
| `post-bubbletea.png` | 文章页 `bubbletea` 皮肤，同一位置 | 「文章页 / 排版」小节 |

## 深色模式

| 文件 | 内容 | 建议放在 README |
| --- | --- | --- |
| `home-dark-island.png` | 首页 `island` 皮肤 + 深色模式 | 「深色模式」小节首图 |
| `post-dark-bubbletea.png` | 文章页 `bubbletea` 皮肤 + 深色模式，可见代码块在深色下的配色 | 「深色模式」小节，与首页深色版并排 |

## 手机端（390×844）

| 文件 | 内容 | 建议放在 README |
| --- | --- | --- |
| `mobile-home.png` | 手机宽度的首页：品牌区、导航折叠、精选卡片单列排布 | 「响应式 / 移动端」小节 |
| `mobile-toc-drawer.png` | 手机宽度文章页点开右下角「目录」悬浮按钮后的抽屉：目录列表 + 遮罩 | 「响应式 / 移动端」小节，展示文章目录抽屉 |

## 后台（需登录）

后台截图用演示站自带账号登录后拍摄（`admin` / `demo12345`），不含任何真实数据。

| 文件 | 内容 | 建议放在 README |
| --- | --- | --- |
| `admin-dashboard.png` | 后台仪表盘：统计卡片与概览 | 「后台管理」小节首图 |
| `admin-posts.png` | 后台文章列表：标题 / 状态 / 标签 / 阅读量 / 操作 | 「后台管理」小节 |
| `admin-settings.png` | 后台设置页：站点信息、外观、评论等表单 | 「后台管理 / 可配置项」小节 |
| `admin-editor.png` | 后台编辑器（载入一篇已有文章）：Markdown 编辑区与侧边属性栏 | 「后台管理 / 写作体验」小节 |

## 复现与重拍

截图由 CDP 驱动 headless Chrome 生成（`cdp_shot.py`，支持 `--skin / --theme / --width / --height / --eval / --login`）。
重拍时**必须显式带上 `--theme`**：浏览器 profile 会记住上一次的明暗选择，漏了就会拍到错误的主题。

```sh
# 首页（皮肤 + 明暗都要显式给）
python3 cdp_shot.py http://127.0.0.1:8091/ docs/screenshots/home-ink.png \
  --skin ink --theme light --width 1280 --height 900

# 文章页：滚动到代码块
python3 cdp_shot.py http://127.0.0.1:8091/post/webpack-to-vite docs/screenshots/post-ink.png \
  --skin ink --theme light --width 1280 --height 900 \
  --eval "document.querySelector('div.language-js.highlight').scrollIntoView({block:'center'})"

# 手机端目录抽屉
python3 cdp_shot.py http://127.0.0.1:8091/post/webpack-to-vite docs/screenshots/mobile-toc-drawer.png \
  --skin ink --theme light --width 390 --height 844 \
  --eval "document.getElementById('toc-fab').click()"

# 后台（先登录建立会话）
python3 cdp_shot.py http://127.0.0.1:8091/admin/settings docs/screenshots/admin-settings.png \
  --login admin:demo12345 --skin ink --theme light --width 1280 --height 900
```