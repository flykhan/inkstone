# 待办清单（BACKLOG）

这份文件记录**明知还没做的事**，按「需要人拍板 / 该做但没排期 / 刻意不做 / 运维遗留」分类。
每条都写清：现在是什么状态、为什么停在这、动起手来要改哪儿、怎么验收。
做完就往那一节的条目前加 `~~删除线~~` 或直接删掉，别让清单变成墓志铭。

最后更新：2026-12-24（对应 v2.13.0）

---

## 1. 需要人拍板

### 1.1 八篇文章的发布时间还是「导入时刻」

2026-12-15 批量导入时，这些文章的 frontmatter 和文件名里都没有日期，导入器按当时的时刻记了
`published_at`。渲染、RSS、sitemap、排序都用这个值，所以**站上看到的日期是错的**。

| 当前值（UTC） | 标题 | slug |
|---|---|---|
| 2026-12-15T13:42 | 在 Ubuntu 上用 LNMP 搭 WordPress 环境 | `ji-yu-lnmp-de-wordpress-huan-jing-da-jian-jiao-cheng` |
| 2026-12-15T13:42 | Windows 与 Linux 双系统时间不同步的问题 | `linux-he-windows-shuang-xi-tong-wen-ti` |
| 2026-12-15T13:42 | Ubuntu 完整卸载软件 | `ubuntu-ruan-jian-wan-zheng-xie-zai` |
| 2026-12-15T13:46 | Ubuntu 上配置 Vulkan 开发环境 | `ubuntu-vulkan-kai-fa-huan-jing` |
| 2026-12-15T13:46 | Arch Linux 常用配置包 | `archlinux-pei-zhi-bao` |
| 2026-12-15T13:46 | 升级 OpenSSL（以 Ubuntu 为例） | `sheng-ji-openssl-yi-ubuntu-wei-li` |
| 2026-12-15T13:46 | Ubuntu 20.04 常用软件安装 | `ubuntu20-04lts-e-chang-yong-ruan-jian-an-zhuang` |
| 2026-12-15T13:46 | Ubuntu 用户名完整修改方式 | `ubuntu-yong-hu-ming-wan-zheng-xiu-gai-fang-shi` |

三种处理方式，任选：

1. **后台逐篇改**「发布时间」——8 次操作，最省事，不用写代码。
2. **带日期的源文件重新导入**——文件名写成 `2023-05-12-标题.md` 或 frontmatter 写
   `date: 2023-05-12 10:00 +08:00`，导入器会认（见 `docs/MARKDOWN.md` 的导入一节）。
3. **写个 `scripts/fix_publish_dates.py`**——吃一份 `slug,日期` 的 CSV 批量更新，顺带把
   `tz_offset` 写进去。适合以后再有批量导入的时候复用。

验收：`curl https://flykhan.com/sitemap.xml` 里这 8 篇的 `lastmod` / 页面 `<time datetime>` 不再是 2026-12-15。

### 1.2 打印时长代码行被切掉右边

`@media print` 里 `pre { overflow-x: auto }`，纸面上没有滚动条，横向溢出的部分直接消失
（实测一张 A4 宽的样张 `scrollWidth 2330 / clientWidth 680`，右侧 1650px 丢失）。三条路：

1. `pre { white-space: pre-wrap }`——内容不丢，但代码对齐全毁；
2. 打印时字号降到 ~7pt 并允许 `word-break: break-all`——能多塞一些，仍然会切；
3. 不管——只在「读者打印长代码文章」时发生。

需要人拍板选哪个，选了之后改 `app/static/style.css` 的 `@media print` 块即可。

### 1.3 brotli 压缩：已测量，暂不上

实测 brotli（q11）比 gzip（-9）小 16–20%：首页 HTML 6.4→5.1 KB、`style.css` 16.2→13.4 KB，
首屏合计 32.1→26.6 KB，省约 5.5 KB。

要上得选一条：

- **反代层**（最优）：这台 nginx 没编 `ngx_brotli`，要重编或换 Caddy（`deploy/Caddyfile` 已有 `encode zstd gzip`）；
- **应用层**：给 `app/main.py` 加 brotli 中间件（镜像 +2 MB、每请求多几毫秒 CPU），并让 nginx 停止 gzip 以免两套逻辑打架；
- **挂 CDN**：Cloudflare 之类自动开 brotli，代码零改动。

结论：**先不做**。等挂 CDN 或换 Caddy 时顺手开。

---

## 2. 该做但没排期

### 2.1 老文章的 `tz_offset` 是空的

`tz_offset` 是 2.6.0 加的列，之前的文章都是 NULL，页面上就不显示 `UTC+08:00` 那个标注
（显示本身的兜底是对的，只是少一行标注）。每篇文章在后台保存一次就会写上。
如果嫌麻烦，可以写一条一次性 SQL：

```sql
UPDATE posts SET tz_offset = '+08:00' WHERE tz_offset IS NULL AND published_at IS NOT NULL;
```

前提是确认当年这些文章都写在北京时区。跑之前先备份 `blog.db`。

### 2.2 搜索是 `LIKE '%关键词%'`，全表扫两遍

`app/repo.py` 的 `search_posts` / `count_search_posts` 各扫一遍 `title/summary/tags/content_md`。
16 篇时 0.9 ms，模拟到 1 万篇（库 83 MB）时 **215 ms**。两条路：

- SQLite FTS5 虚拟表 + 触发器同步（生产级，改动大）；
- 至少把 count 与 list 合成一次查询，去掉 `content_md` 的 LIKE（能省一半）。

### 2.3 首页「按热度」排序用不上索引

`_order_clause()` 的 heat 是 `CAST(views AS REAL) / (1 + julianday('now') - julianday(...))`，
`julianday('now')` 让它在任何索引上都无效：10k 行时 70–75 ms（纯表达式求值，约 6.3 µs/行）。
换成 `ORDER BY published_at DESC, id DESC` + 索引 `(status, published_at DESC, id DESC)` 是 0.03 ms。
但热度排序是产品特性，要么接受它慢，要么改成「按 views 排 + 定期衰减」的可索引写法。

### 2.4 列表查询把正文也拖进来了

`list_published(limit)` 是 `SELECT *`，临时 B 树里每行多带 5 KB 的 `content_md`：
10k 篇时首页 208 ms。修法是把列写死，并在保存时把「阅读时长、首图」预计算成列。

### 2.5 RSS / JSON Feed 每次请求重渲染 20 篇正文

`app/feeds.py` 对每篇调 `render_markdown`，单篇约 25 ms（Pygments 占一半）：
feed 一次 220 ms，20 并发时 4 s。修法：存 `content_html` 列或在 `(post_id, updated_at)` 上加缓存。

### 2.6 其他小缺陷

- **`.code-block__scroll-hint` 是死样式**（`style.css` 有定义，`app.js` 从不创建这个元素），确认没别的用途就删。
- **404 页没有 `Cache-Control`**：只给了 ETag，浏览器每次都要回源校验。
- **`deploy/nginx.conf` 注释里的直出示例仍带 `expires 1d`**，与 `DEPLOYMENT.md` 的「别写 expires」建议矛盾，示例块要么删掉 `expires`，要么写明为什么只在特定场景用。
- **线上 nginx 配置不在仓库里**：`flykhan.com` 的 vhost 在 `/etc/nginx/sites-available/`，这次改的缓存头、HSTS、`Vary` 都只落在服务器上。建议把真实 vhost 也纳入版本管理（`deploy/site/flykhan.com.conf` 或单独的 infra 仓库）。
- **`aria-expanded` 之外，命令面板的焦点归还**已修；但 `dialog` 的关闭动画没有过渡（直接 `display:none`），属打磨项。

---

## 3. 刻意不做

- **自托管中文的像素 / 圆体 / 等宽字体**：动态内容没法按文章做字体子集，中文整包字体动辄 10–20 MB，裁到常用字集（GB2312）单字重也有 1.1 MB 上下。NES 皮肤只自带 Press Start 2P（4.4 KB）、island 皮肤只自带 Nunito 三个字重（共约 40 KB），两者都是**拉丁子集**；终端皮肤（`bubbletea`）更进一步，`--font-term` 是纯系统栈、**一个字体文件都不带**。中文一律回落到系统字体栈（`--font-sans` / `--font-serif` / `--font-rounded` / `--font-term` 各自的回落链）。island 的圆体风味因此主要靠拉丁字母、数字和圆角 / 3D 按钮体现，Linux 上中文会退成思源黑体方体；终端皮肤同理，中文缺等宽 CJK 时回落到系统 CJK 字体，`█` / `─` 这类制表符在中文段落里对不齐是预期行为。
- **多语言 i18n**：单语站不需要。
- **把 `style.css` 拆成多个文件**：前台就一个样式表一个脚本，无构建流程，拆了反而多几个请求。
- **给所有 `pre` 加 `tabindex`**：现在只给真溢出的加，避免制造几十个无意义的 Tab 停靠点。

---

## 4. 运维遗留

- **升级 2.13.0 后首页精选区是空的**：`posts.featured` 是新增列，老库补列后历史文章全是 0，
  而默认策略是 `manual`（只认手工标记）。想要精选区有内容，到后台文章列表点星标（每行那颗星），
  或者把「设置 → 内容 → 精选文章」切成「按阅读量」。`off` 则干脆不显示这一块。
- **本地测试栈的两个容器停着**（2026-12-16 清理内存时停的）：`inkstone`（`127.0.0.1:8093`）、
  `inkstone-demo`（`127.0.0.1:8899`）。要恢复：`cd 仓库 && BLOG_PORT=8093 docker compose start`。
- **`/tmp` 是 tmpfs**（占内存），历史遗留的 `rikkahubplus`（107 MB）、`quickshell`、`mihomo.gz`、
  shellcheck 安装包仍留着；固件构建产物、签名测试目录、打包测试目录已在 2026-12-16 清掉。
- **`.env` 里的 `SITE_URL` 必须是真实域名**：本地用 `127.0.0.1` 起服务时，分享卡的 `og:image`、
  canonical、RSS 链接都会带上它，抓取器会拿到回环地址（启动日志有 WARNING 提醒）。
- **签名密钥**在 Bitwarden 条目 `a2084ab2-270f-40e2-8308-4eab655380cf`，本地 `/tmp` 下的临时副本
  已按要求删除；换机器时要重新导入。
