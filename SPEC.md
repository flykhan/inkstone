# 「砚边」博客系统 — 接口契约与实现规范 (SPEC)

> **契约文件。改动接口、表结构或设计 token 前，先与维护者确认，并同步更新本文件。**
> 本文件描述当前实现的契约。2026 年设计改造带来的数据、接口与运行时变更集中在 §14；前台视觉规范见 [docs/DESIGN.md](docs/DESIGN.md)。

## 1. 项目概述

一个自托管单用户博客系统，项目名 **「砚边」**，位于 `/root/dsh_workspace/myblog`。

- **形态**：服务端渲染的多页应用（无需 Node 构建、无 CDN 依赖、可完全离线运行）
- **技术栈**：Python 3.12 (Docker) / 3.9+ (本地) + FastAPI + Jinja2 + SQLite（标准库 sqlite3）
- **功能**：Markdown 文章、草稿/发布、标签、归档、站内搜索、RSS、sitemap、关于页、评论（需审核）、后台登录、站点设置（按 `?section=` 分区）、四套皮肤（纸墨 / NES 像素 / 海岛 / 终端）与深浅色、代码行号开关、宽屏版式开关（宽度 / 章节侧栏）、评论区显隐、Vim 键绑定、首页精选策略、响应式
- **交付**：多阶段 Dockerfile + docker-compose，一条 `docker compose up -d --build` 启动

## 2. 目录结构

```
myblog/
├── SPEC.md                         # 本文件：接口契约与实现规范
├── README.md                       # 部署、运维与使用说明
├── docs/DESIGN.md                  # 前台设计系统（token / 断点 / 组件 / 可访问性）
├── requirements.txt
├── app/
│   ├── __init__.py
│   ├── config.py                   # 环境变量 → Settings
│   ├── db.py                       # 建表、迁移、标签回填、首次种子数据
│   ├── auth.py                     # 会话 Cookie、CSRF、登录与评论限流
│   ├── repo.py                     # 数据访问层
│   ├── utils.py                    # 时间、摘要、搜索词、snippet、flash 文案
│   ├── markdown_render.py          # Markdown → HTML
│   ├── templating.py               # Jinja2 环境、过滤器、base_context()
│   ├── frontmatter.py              # Markdown 导入用的 frontmatter 解析
│   ├── routes_public.py            # 前台路由
│   ├── routes_admin.py             # 后台路由
│   ├── main.py                     # 中间件、静态资源、错误处理
│   ├── templates/                  # 前台 11 个模板 + admin/ 8 个模板
│   └── static/                     # style.css / app.js / admin.css / admin.js / 图标 / og-default.png
├── docker/entrypoint.sh
├── Dockerfile
├── docker-compose.yml
├── docker-compose.release.yml
├── .dockerignore / .env.example / .gitignore / Makefile
├── scripts/
│   ├── dev.sh                      # make dev 的入口：venv + .env + 演示数据 + 热重载
│   ├── smoke_test.sh               # 端到端冒烟测试（会写入数据）
│   ├── verify_site.py              # 全站巡检（只读）
│   ├── seed_demo.py                # 演示数据灌入
│   └── demo_posts.py               # 演示文章与评论内容
└── data/                           # 运行时 SQLite（gitignore，不入库）
```

改动前先确认文件归属。接口、表结构、设计 token 的变更必须同时更新本文件或 `docs/DESIGN.md`。

## 3. 数据模型（SQLite）

时间戳统一为 ISO-8601 UTC 字符串，如 `2026-11-18T09:30:00+00:00`。

```sql
users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
      password_hash TEXT NOT NULL,
      session_version INTEGER NOT NULL DEFAULT 0,
      must_change_password INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL)

posts(id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL UNIQUE,
      title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
      content_md TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'draft', views INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, published_at TEXT,
      tz_offset TEXT,                       -- 导入时原样记录的 UTC 偏移，NULL = 未记录
      featured INTEGER NOT NULL DEFAULT 0)  -- 手动精选标记，见 §17.3
-- status ∈ 'draft' | 'published'
CREATE INDEX idx_posts_status_published ON posts (status, published_at DESC);
CREATE INDEX idx_posts_featured ON posts (status, featured, published_at DESC);

post_tags(post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
          tag TEXT NOT NULL, PRIMARY KEY (post_id, tag))
CREATE INDEX idx_post_tags_tag ON post_tags (tag, post_id);

comments(id INTEGER PRIMARY KEY AUTOINCREMENT,
         post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
         author TEXT NOT NULL, email TEXT NOT NULL DEFAULT '',
         content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
         created_at TEXT NOT NULL, ip TEXT NOT NULL DEFAULT '')
-- status ∈ 'pending' | 'approved'
CREATE INDEX idx_comments_post_status ON comments (post_id, status, created_at DESC);
CREATE INDEX idx_comments_status_created ON comments (status, created_at DESC);

settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)
```

`posts.tags` 仍是展示用的原始标签串（逗号分隔、无空格、去重、最多 10 个），例如 `技术,FastAPI,随笔`。
`post_tags` 是同一份数据的查询索引，写入点只有两处：

| 位置 | 作用 |
|---|---|
| `repo._sync_tags(con, post_id, tags)` | `save_post()` 新建或更新文章时先 `DELETE` 后批量 `INSERT OR IGNORE` |
| `db._backfill_post_tags(con)` | `init_db()` 启动时逐篇比对 `post_tags` 行数与 `posts.tags` 拆分结果，不一致才重建；正常启动不做写入 |

标签页、标签索引、侧栏标签都只查 `post_tags`，不再对 `posts.tags` 做 `LIKE` 扫描。

默认设置键共 20 个：`site_title, site_subtitle, site_description, author_name, author_bio, author_avatar, footer_text, about_md, site_repo_url, posts_per_page, post_order, featured_mode, featured_count, default_skin, default_line_numbers, allow_comments, show_comments, layout_width, layout_toc, vim_keys`。
其中 `featured_mode` / `featured_count` / `default_line_numbers` 是 2.13.0 新增的（见 §17.3、§17.2），`show_comments` / `layout_width` / `layout_toc` / `vim_keys` 是 2.13.4 之后新增的（见 §18.2、§18.3）；`author_avatar` / `site_repo_url` / `post_order` 是更早已有的键。
`footer_text` 中的 `{year}` 由后端替换为当前年份。

## 4. 全局模板上下文与过滤器

所有模板（含后台）渲染时都会注入：

| 变量 | 类型 | 说明 |
|---|---|---|
| `site` | dict[str,str] | 全部站点设置；`allow_comments` 为 `"1"`/`"0"`，`posts_per_page` 为数字字符串 |
| `user` | dict \| None | `{"id":..,"username":..,"must_change_password":bool}`，未登录为 None |
| `csrf` | str | 当前会话 CSRF token；未登录时为空串 |
| `flash` | list[dict] | `[{"kind": "ok"\|"err", "text": "..."}]`，来自 `?ok=` / `?err=` 白名单码 |
| `request` | Request | Starlette Request |
| `now_year` | int | 当前年份 |
| `page_title` | str | 传入 `<title>` |
| `site_url` | str | `settings.site_url_base`，RSS / sitemap / canonical 的绝对链接前缀 |
| `asset_version` | str | 进程启动时间戳，拼在 `/static/style.css?v=` 与 `/static/app.js?v=` 后面 |
| `site_jsonld` | str | 站点级 WebSite JSON-LD，含 `potentialAction.SearchAction`（`</` 已转义为 `<\/`，模板用 `\|safe` 输出） |

Jinja 过滤器（后端已注册，模板直接用）：

| 过滤器 | 用法 | 结果 |
|---|---|---|
| `date` | `{{ post.published_at|date }}` / `{{ p.created_at\|date("%Y-%m") }}` | 默认 `2026年11月18日`；空值返回 `""` |
| `md` | `{{ site.about_md|md }}` | 渲染 Markdown 为安全 HTML（Markup） |
| `taglist` | `{{ post.tags|taglist }}` | `["技术","随笔"]` |
| `excerpt` | `{{ text|excerpt(80) }}` | 纯文本截断 |
| `reading_time` | `{{ post.content_md|reading_time }}` | 整数分钟（最少 1） |
| `footer` | `{{ site.footer_text|footer }}` | 替换 `{year}` 为站点时区当前年份 |
| `clean_summary` | `{{ post.summary|clean_summary }}` | 清洗 Markdown 残留后的纯文本（卡片、导语、RSS、OG 描述共用） |
| `hl` | `{{ post.title\|hl(query) }}` | 把查询串里的词包成 `<mark class="hl">`；输入先转义，多个词命中的区间会合并；`query` 为空时原样转义 |

Jinja 环境：`autoescape=True`、`trim_blocks`、`lstrip_blocks`。**未定义变量会报错**（StrictUndefined），模板只能使用本文档列出的变量和过滤器。不要用自定义 Jinja 扩展/标签。

模板中所有站内链接使用**绝对路径**（`/`、`/post/xxx`、`/admin/...`），静态资源用 `/static/...`。不要假设 `url_for` 之类 helper 存在。

## 5. 公共路由契约

| 方法 | 路径 | 模板 | 说明 |
|---|---|---|---|
| GET | `/` | index.html | 首页第 1 页 |
| GET | `/page/{page}` | index.html | 第 N 页（>1 时 canonical 指向自身） |
| GET | `/post/{slug}` | post.html | 文章详情；已发布对所有人可见，草稿仅登录后预览；已发布且未登录时浏览量 +1 |
| POST | `/post/{slug}/comment` | — | 提交评论→303 到 `/post/{slug}?ok=comment#comments` |
| GET | `/tags` | tags.html | 全部标签 |
| GET | `/tag/{tag}` | tag.html | 标签筛选 |
| GET | `/tag/{tag}/page/{page}` | tag.html | 标签筛选第 N 页；第 1 页 301 回 `/tag/{tag}` |
| GET | `/search` | search.html | `?q=` 关键词检索（标题/摘要/标签/正文，多词 AND，最多 50 条，无分页） |
| GET | `/api/search` | — | JSON 即时搜索，最多 20 条，字段见 §14.4 |
| GET | `/archive` | archive.html | 按年份归档 |
| GET | `/about` | about.html | 关于页 |
| GET | `/feed.xml` | — | RSS 2.0，最近 20 篇，含全文与分类（见 §14.6） |
| GET | `/sitemap.xml` | — | 站点地图，含标签页与最近 500 篇文章（见 §14.6） |
| GET | `/robots.txt` | — | 后端生成 |
| GET | `/healthz` | — | JSON `{"status":"ok"}` |
| GET | `/favicon.ico` | — | 302 到 `/static/favicon.ico` |
| GET/HEAD | `/og/{slug}.png` | — | 文章分享卡（1200×630 PNG，见 §16）；卡片不可用或文章不存在时 404 |

404：`404.html`（公共模板，状态码 404）。500 未捕获错误返回纯文本「服务器开小差了，请稍后再试。」，堆栈只进日志。
`/page/{page}` 超出范围或访问 `/page/1` 时 301 到规范地址；访问量只在「已发布 + 未登录」时 +1。

### 各公共模板上下文

**index.html**
- `posts`: list[dict]，每项为 `posts` 全字段 + `reading_time:int` + `tag_list:list[str]` + `cover_url:str`（正文首图，相对路径原样返回）；**第 1 页不再剔除精选文章**（2.13.0 起精选是额外的高亮，见 §17.3）
- `featured`: list[dict]，仅第 1 页且策略未关闭、且确实取到文章时存在（否则为空列表），元素字段同上，长度 = `featured_count`（1–3）；`featured_mode == "views"` 时按阅读量取，否则按手动标记取
- `featured_mode`: `"manual"|"views"|"off"`，模板用它决定精选区 kicker 文案（手动写「精选」、按阅读量写「最热」）
- `stats`: `{post_count:int（masthead 的「N 篇文章」）, tag_count:int（「N 个标签」）, last_updated:str|None（「最近更新 YYYY-MM-DD」）}`
- `pagination`: `{page:int, total_pages:int, total_items:int, prev_url:str|None, next_url:str|None, page_urls:dict[int,str]}`
- `page_title`: `"首页"` 或 `"第 2 页"`

**post.html**
- `post`: `{id, slug, title, summary, content_md, content_html, tags, status, views, created_at, updated_at, published_at, reading_time}`
- `comments`: list[dict] 已审核评论 `{id, author, content, created_at}`
- `comment_count`: int
- `comments_open`: bool（= `site.allow_comments == "1"`）
- `comment_submitted`: bool（`?ok=comment` 或 `?comment=ok`）
- `prev_post` / `next_post`: dict \| None，`{id, slug, title, published_at, created_at}`
- `og_image`: str，分享卡绝对地址（含 `?v=` 指纹）；卡片不可用时退回正文首图或 `/static/og-default.png`（绝对地址）
- `og_image_is_card`: bool，`og_image` 是否为本站生成的卡片（模板据此输出 `og:image:type/width/height/alt`）
- `article_jsonld`: str，BlogPosting 结构化数据 JSON（含 publisher、author.url）
- `page_title`: 文章标题

**tags.html**：`tags`: list[`{name:str, count:int}`]（按数量降序、名称升序）
**tag.html**：`tag`: str；`posts`: 同 index；`pagination`（`base_url` 为 `/tag/<tag>`，`page_urls` 已含正确路径）；`page_title`: `"标签：<tag>"`
**search.html**：`query`: str（截断到 80 字）；`posts`: list[dict]（最多 50 条，无分页，额外带 `snippet`）；`total`: int
**archive.html**：`groups`: list[`{year:int, count:int, months: list[{month:int, count:int, posts: list[{slug,title,published_at}]}]}`]（年份降序、月份降序、组内时间降序）
**about.html**：`about_md`: str（`site.about_md` 去掉开头与「关于」重复的那行 `# H1` 后传入；层级本身由渲染层的 `_normalize_headings` 收敛，`utils.strip_leading_h1()` 只管去重标题文字）；`post_count`: int；`tag_count`: int。站名与作者信息仍从 `site.*` 取。

> index/tag 的文章卡片统一展示：日期、标题（链接）、摘要、标签、"约 X 分钟"。
> 空状态用 `.empty` 组件，如"还没有文章"。
> 卡片宏签名是 `card(post, query=None)`：传 `query` 时标题与摘要用 `hl` 过滤器高亮命中词，搜索页就是这么用的。

### 评论提交
表单字段：`author`（必填 ≤60）、`email`（选填 ≤120）、`content`（必填 2–2000 字）、`website`（**蜜罐**，必须为空，否则静默丢弃并返回 `?ok=comment`）。
校验失败 → 303 到 `/post/{slug}?err=comment_invalid#comments`；评论关闭 → `?err=comment_closed`。
成功后评论状态为 `pending`，不公开展示，返回 `?ok=comment#comments`（页面提示"评论已提交，审核后显示"）。

## 6. 后台路由契约

未登录访问任何 `/admin/*`（除 login）→ 303 到 `/admin/login`。

本轮设计改造只重做后台界面；2.13.0 起路由、表单字段与 flash 码有增量（`/admin/posts/{id}/feature`、`featured_mode` / `featured_count` / `default_line_numbers`、`featured_set` / `featured_cleared`，见 §17），其余契约继续有效。后台布局与类名以 `app/static/admin.css` 为准，本文不展开。

| 方法 | 路径 | 模板 | 说明 |
|---|---|---|---|
| GET | `/admin/login` | admin/login.html | 若已登录 → 302 `/admin` |
| POST | `/admin/login` | — | 字段 `username,password,csrf_token`；成功 303 `/admin`，失败回显错误 |
| POST | `/admin/logout` | — | 校验 CSRF，清 cookie → 303 `/admin/login?ok=logged_out` |
| GET | `/admin` | admin/dashboard.html | 仪表盘 |
| GET | `/admin/posts` | admin/posts.html | 全部文章，`?status=all\|published\|draft&page=N` |
| GET | `/admin/posts/new` | admin/editor.html | 新建 |
| GET | `/admin/posts/{id}/edit` | admin/editor.html | 编辑 |
| POST | `/admin/posts/save` | — | 新建/更新（`id` 为空则新建） |
| POST | `/admin/posts/{id}/delete` | — | 删除（级联删评论） |
| POST | `/admin/posts/{id}/toggle` | — | 草稿↔发布切换 |
| POST | `/admin/posts/{id}/feature` | — | 精选星标切换（`featured_set` / `featured_cleared`，见 §17.3）；字段 `csrf_token`、`back`（回到原筛选与页码） |
| GET | `/admin/comments` | admin/comments.html | `?status=pending\|approved\|all&page=N` |
| POST | `/admin/comments/{id}/approve` | — | 通过 |
| POST | `/admin/comments/{id}/delete` | — | 删除 |
| GET | `/admin/settings` | admin/settings.html | 站点设置；`?section=` 选分区（见 §17.4），缺失或拼错回落到 `basic` |
| POST | `/admin/settings` | — | 保存站点设置；只覆盖 `section` 对应分区的字段，见 §17.4 |
| POST | `/admin/password` | — | 修改密码 |
| POST | `/admin/preview` | JSON | `{"html": "..."}`，编辑页实时预览 |
| GET | `/admin/import` | admin/import.html | Markdown 批量导入页 |
| POST | `/admin/import` | admin/import.html | multipart 多文件导入 |

后台写操作全部要求 POST + CSRF 隐藏字段 `csrf_token`（与 `csrf` 值一致），不匹配 → 400。
所有 POST 成功后 303 重定向并带 `?ok=`；错误带 `?err=`（或回显 `error` 变量）。

### 后台模板上下文

**admin/base.html**：`active_nav` ∈ `"dashboard"|"posts"|"new"|"comments"|"settings"`；`pending_comments`: int；`page_title`；`csrf`；`flash` 等全局变量。

**login.html**（独立整页，不继承后台导航）：`csrf`（登录 CSRF，来自 cookie，字段名 `csrf_token`）、`username`、`error`: str|None。

**dashboard.html**：
- `stats`: `{published:int, drafts:int, views:int, comments_pending:int, comments_total:int}`
- `posts`: 最近 10 篇，`{id,title,slug,status,views,published_at,updated_at}`
- `recent_comments`: 最近 5 条（任意状态），`{id,author,content,status,created_at,post_title,post_slug}`

**posts.html**：
- `posts`: `{id,title,slug,status,views,created_at,updated_at,published_at}`
- `pagination`: 同公共分页但 URL 为 `/admin/posts?status=..&page=..`
- `status_filter`: `"all"|"published"|"draft"`
- `counts`: `{all:int, published:int, drafts:int}`

**editor.html**：
- `post`: dict|None（字段 `id,title,slug,summary,tags,content_md,status,published_at`）
- `error`: str|None
- `now_local_input`: str，`%Y-%m-%dT%H:%M` 形式的当前站点本地时间，作为「发布时间」输入框的默认值

「发布时间」字段（`name=published_at`，`datetime-local`，按站点时区填写）留空时用保存时刻。
本站没有定时发布：`repo.save_post()` 会把晚于当前时间（容差 `FUTURE_GRACE_SECONDS = 120` 秒）
的发布时间拉回保存时刻并记一条 warning；后台保存后跳转带 `?ok=saved_future` 提示作者，
导入结果里注明「该时间晚于当前时刻，已按导入时刻保存」。

**comments.html**：
- `comments`: `{id,author,email,content,status,created_at,post_title,post_slug}`
- `pagination`: URL `/admin/comments?status=..&page=..`
- `status_filter`: `"pending"|"approved"|"all"`
- `counts`: `{pending:int, approved:int}`

**settings.html**：全局 `site` 即当前设置（字段见 §3）；`error`: str|None。2.13.0 起额外注入 `settings_groups`（分区表）、`current_section`（当前分区 key）、`current_section_meta`（`{key,label,title,sub,fields,standalone?}`）、`settings_editable`（当前分区是否有可保存字段——改密分区是 `standalone`，顶栏不放「保存设置」）。密码表单独立提交到 `/admin/password`。

### 表单字段名（必须完全一致）
- 文章：`id,title,slug,summary,tags,content_md,status,csrf_token`；status 为 `draft|published`
- 文章（发布时间）：`published_at`（`datetime-local`，站点时区；留空即用保存时刻，未来时间会被拉回保存时刻）
- 设置：`section` + 该分区的字段 + `csrf_token`。分区字段白名单：`basic` = `site_title,site_subtitle,site_description,footer_text,site_repo_url`；`author` = `author_name,author_bio,author_avatar`；`about` = `about_md`；`list` = `posts_per_page,post_order`；`featured` = `featured_mode,featured_count`；`comments` = `allow_comments,show_comments`；`skin` = `default_skin`；`code` = `default_line_numbers`；`layout` = `layout_width,layout_toc`；`keys` = `vim_keys`。复选框 `allow_comments` / `default_line_numbers` / `show_comments` / `layout_toc` / `vim_keys` 的 value=`1`，**不提交即视为关**（`_SETTINGS_CHECKBOX_FIELDS`）；`layout_width`（下拉）走白名单归一（`_read_layout_width`），非法值回落 `normal`
- 精选：`featured_mode`（`manual|views|off`，非法值回落 `manual`）、`featured_count`（`1|2|3`，非法值回落 `1`）；文章保存时另有 `featured`（`1|on|true|yes` = 标记为精选）
- 密码：`current_password,new_password,confirm_password,csrf_token`
- 登录：`username,password,csrf_token`

### Markdown 导入

- 请求：`POST /admin/import`，`multipart/form-data`；字段 `files`（可多个，`.md/.markdown/.txt`，单文件 ≤5MB，最多 50 个）、`status`（`published|draft`，默认 published）、`default_tags`（逗号分隔，可空）、`on_conflict`（`skip|overwrite`，默认 skip）、`csrf_token`。
- 每个文件解析 YAML frontmatter（`title/date/tags/slug/summary/status/draft` 等），无 frontmatter 时回退到首个 `# H1` 或文件名；日期支持 ISO、`YYYY-MM-DD HH:MM:SS`、时间戳，无时区按站点时区解释；slug 缺失时由标题生成。
- 日期原样保留（含原文写下的 UTC 偏移，存进 `tz_offset`），但**未来时间会被拉回导入时刻**：`repo.save_post()` 里统一钳制（容差 `FUTURE_GRACE_SECONDS = 120` 秒），结果消息追加「该时间晚于当前时刻，已按导入时刻保存」。本站没有定时发布，一个尚未到来的发布时间只会让文章以未来日期公开显示、排序压住更新的文章，并让 RSS / JSON-LD 出现「修改时间早于发布时间」。
- 结果：渲染 `admin/import.html`，上下文 `results`（list[{filename,status,message,title,slug,edit_url,view_url}]，status ∈ `created|updated|skipped|error`）、`summary`（{total,created,updated,skipped,failed}）、`error`。
- 安全：登录态 + CSRF；请求体上限由 `MAX_IMPORT_BYTES`（默认 25MiB）控制；正文上限 200000 字符。

### 上传图片

迁移/导入后的图片存放在数据目录的 `uploads/`，通过 `GET /uploads/<path>` 只读提供（`/data/uploads`，随数据卷持久化）。

### 状态码语义（flash 码）
`?ok=`：`saved`(已保存) `saved_future`(已保存，但发布时间晚于当前时间、已按保存时刻记录) `deleted`(已删除) `published`(已发布) `unpublished`(已转为草稿) `featured_set`(已设为精选) `featured_cleared`(已取消精选) `approved` `comment_deleted` `settings_saved` `password_changed` `login` `logged_out` `comment`(评论已提交，待审核)
`?err=`：`notfound` `invalid`(表单有误) `wrong_password` `rate_limited` `comment_closed` `comment_invalid` `forbidden` `bad_request` `empty`
后端负责把码转成中文文案放进 `flash`；模板只需循环渲染 `flash`。

## 7. 设计系统（前台与后台共用 token）

完整规范在 [docs/DESIGN.md](docs/DESIGN.md)：颜色、字阶、间距、断点、组件、命名、可访问性、新增页面步骤。这里只锁住变量名与取值，改 token 时两处同步。

`style.css` 在 `:root` 定义下列变量，`[data-theme="dark"]` 覆盖深色，`[data-skin="nes"]` / `[data-skin="nes"][data-theme="dark"]` 覆盖 NES 皮肤颜色、圆角与阴影，`[data-skin="island"]` / `[data-skin="island"][data-theme="dark"]` 覆盖海岛皮肤，`[data-skin="bubbletea"]` / `[data-skin="bubbletea"][data-theme="dark"]` 覆盖终端皮肤（颜色、圆角、阴影、`--font-term` 与 36 个 `--bt-*`，见 §17.1 与 `docs/DESIGN.md` §2.3）。`admin.css` 直接用这些变量，不重复声明颜色。

下面这段是**核心 token 的节选**，不是逐字副本：`--font-pixel` / `--font-math` / `--on-accent` / `--on-overlay` / `--print-*`（一族 12 个）与四套皮肤的覆盖块都省略了，完整清单以 `app/static/style.css` 第 1 节为准。

```css
:root{
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  --font-serif: "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC",
    "Noto Serif SC", "Iowan Old Style", Palatino, Georgia, serif;
  --font-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;

  --bg:#fbf9f5; --bg-deep:#f4f0e7; --surface:#ffffff; --surface-2:#f7f3ec;
  --ink:#1a1815; --ink-2:#47423a; --muted:#6f685c;
  --code-muted:#6f685c;   /* 代码块工具条文字与代码行号，压在 --code-bg 上 */
  --line:#e9e2d6; --line-2:#d8cfbf;
  --accent:#b34527; --accent-strong:#8d3319; --accent-soft:#f6eae2;
  --pine:#3f6353; --code-bg:#f5f1e8; --grain:rgba(26,24,21,.028);

  --radius-xs:4px; --radius-sm:8px; --radius:12px; --radius-lg:18px;
  --shadow-1:0 1px 2px rgba(26,24,21,.05);
  --shadow-2:0 2px 4px rgba(26,24,21,.04), 0 14px 32px -18px rgba(26,24,21,.28);

  --shell:1120px; --reading:680px; --header-h:68px;
  --ease:cubic-bezier(.22,.68,.32,1);
  --fs-xs:.75rem; --fs-sm:.8125rem; --fs-base:1rem; --fs-lg:1.0625rem;
}
[data-theme="dark"]{
  --bg:#131210; --bg-deep:#0f0e0c; --surface:#1b1a17; --surface-2:#221f1a;
  --ink:#ece6da; --ink-2:#c8c1b3; --muted:#938b7d;
  --line:#2b2823; --line-2:#3b372f;
  --accent:#e08a63; --accent-strong:#f0a684; --accent-soft:rgba(224,138,99,.12);
  --pine:#8fb8a3; --code-bg:#1f1d19; --grain:rgba(236,230,218,.022);
  --shadow-1:0 1px 2px rgba(0,0,0,.4);
  --shadow-2:0 2px 4px rgba(0,0,0,.3), 0 18px 40px -22px rgba(0,0,0,.8);
}
```

主题约定：`<html data-skin="ink|nes|island|bubbletea" data-default-skin="ink|nes|island|bubbletea" data-theme="light|dark" data-line-numbers="on|off" data-default-line-numbers="0|1" data-show-comments="0|1" data-layout-width="narrow|normal|wide" data-layout-toc="0|1" data-vim-keys="0|1">`。皮肤与明暗是两个独立维度，四套皮肤 × 浅色/深色共 8 种组合。站点默认皮肤来自后台设置 `default_skin`（默认 `ink`，可选 `ink` / `nes` / `island` / `bubbletea`），访客 `localStorage["skin"]` 优先；`localStorage["theme"]` 持久化浅色/深色，无存储时跟随 `prefers-color-scheme`；前台、后台、登录页共用的 `_theme_init.html` 在 CSS 之前执行，负责防闪烁（FOUC）并同步 `color-scheme`、`theme-color`、`data-line-numbers` 与后四个版式/交互属性。

`<html>` 上的属性是**唯一契约**：取值由 `templating.base_context()` 按白名单归一后输出，前台 CSS 与 `app.js` 只读属性、不读库。属性分两类：

- **当前生效值**：`data-skin` / `data-theme` / `data-line-numbers` / `data-show-comments` / `data-layout-width` / `data-layout-toc` / `data-vim-keys`；
- **站点默认镜像 `data-default-*`**：`data-default-skin` / `data-default-line-numbers` / `data-default-show-comments` / `data-default-layout-width` / `data-default-layout-toc` / `data-default-vim-keys`。`_theme_init.html` 在样式表之前把服务端原值镜像到 `data-default-*`，再把 `localStorage` 里的本地偏好回写到同名属性（不带 `default-`）上 —— 属性一旦被本地偏好改写，「站点默认」就看不见了，而 `app.js` 的 `default*()` 要拿它做回落（另一个标签页删掉 `localStorage` 键时，得回到站点默认而不是上一个覆盖值）。

对应的 `localStorage` 键：`skin` / `theme` / `linenos` / `showcomments` / `layoutwidth` / `layouttoc` / `vimkeys`。页头/侧栏/登录页通过 `_appearance.html` 提供**三个下拉菜单**（外观 / 版式 / 阅读，见 §18.1）：**6 组共 18 个按钮**（主题四选 / 配色三选 / 代码行号两选 / 版式两小组 / 评论区两选 / Vim 键两选），按 2/2/2 分到三个菜单里，见 §17.2 与 §18.1。

前台视觉方向：纸／墨／朱。暖白纸底、墨色正文、朱砂强调；衬线标题 + 无衬线正文，正文 17px / 行高 1.92，正文栏宽 `var(--reading)`（680px），断点 700 / 960 / 1100px。禁止外部字体、CDN、图标库；图标用内联 SVG。

后台沿用同一套 token，只做界面重设计；功能与路由见 §6。

## 8. 公共模板必备结构

- `base.html`：`<!doctype html lang="zh-CN">`、`<html>` 上带 `data-*` 主题与版式属性（见 §7 主题约定）、meta viewport/description、`{% block title %}`、RSS link、`/static/style.css`、favicon、主题内联脚本（`_theme_init.html`）、header（站点标题 + 导航：首页/归档/标签/关于 + 搜索入口 + 外观菜单 `_appearance.html` + 已登录时"管理"入口）、`{% block content %}`、footer（`site.footer_text`，处理 `{year}` 已由后端替换）、`/static/app.js`。
- 搜索：`<form action="/search" method="get">`，input `name="q"`，`value="{{ query|default('') }}"`（`query` 仅在 search.html 存在，base.html 不要引用它）。
- 每页 `<title>`：`{% block title %}` 默认站点标题；详情页为 `文章标题 · 站点标题`。
- `post.html`：article + `.prose` 渲染 `post.content_html|safe`；标签、发布时间、阅读时长、浏览量；`prev_post` / `next_post` 轨迹条 `.post-nav`；评论列表 `#comments` + 表单（含蜜罐 `website` 用 `.sr-only` 或 `display:none` 隐藏）；`comment_submitted` 为 true 时显示提示；`flash` 也要显示。**不再渲染「继续阅读」（`.related`）与「关于作者」（`.author-box`）**，对应死样式已从 `style.css` 删除（见 §18.4）。
- `_pagination.html`：`{% macro render(pagination) %}`，输出上一页/下一页/第 X / Y 页，`prev_url`/`next_url` 为空时不渲染链接。调用：`{% from "_pagination.html" import render with context %}`。
- 404 页面：大号 404 + 返回首页。
- `app.js`（原生 JS，无依赖）：皮肤与明暗切换（写 `localStorage["skin"]` / `localStorage["theme"]`，更新外观菜单 `aria-pressed`）、版式/内容/按键开关（写 `localStorage["showcomments"|"layoutwidth"|"layouttoc"|"vimkeys"]`，只改 `<html>` 的 `data-*` 属性）、移动端导航（如需要）、`prefers-color-scheme` 监听（仅未手动设置时）、`storage` 事件跨标签页同步、可选阅读进度条 / 返回顶部、Vim 键绑定（`data-vim-keys="1"` 时生效，见 §18.3）。
- 可访问性：skip link、`aria-label`、`:focus-visible` 明显焦点环、语义化标签、对比度达标。

## 9. 后台模板必备结构

- `admin/base.html`：`<html data-skin data-theme>`、`/static/style.css` + `/static/admin.css`、防闪烁内联脚本（`_theme_init.html`）、侧栏（品牌「砚边」+ 导航：仪表盘/文章/写文章/评论（带待审数量徽标）/设置 + 外观菜单 `_appearance.html` + 退出登录 POST 表单带 `csrf_token`）、`{% block content %}`、`/static/admin.js`。
- `login.html`：独立居中登录卡片（不继承 base，自带 HTML 骨架，引用 style.css + admin.css），用户名/密码/`csrf_token`，显示 `error`，返回首页链接。
- `dashboard.html`：4–5 张统计卡片（文章/草稿/浏览/待审评论）、最近文章表格（标题/状态/时间/操作：编辑、查看、发布切换、删除）、最近评论列表（通过/删除按钮）。
- `posts.html`：状态筛选 tabs（全部/已发布/草稿，带计数）、表格（标题/状态/浏览/更新时间/操作）、分页、新建按钮。
- `editor.html`：标题、slug（placeholder 提示留空自动生成）、标签（逗号分隔）、摘要（可空自动生成）、Markdown textarea（`#content-md`）、状态 select、保存按钮；右侧实时预览 `#preview`（JS debounce 300ms POST `/admin/preview`，`FormData: content_md`，渲染返回 HTML）；字数统计；`Ctrl/Cmd+S` 保存；删除按钮（`confirm` 二次确认）；`post.status == "published"` 时提供"查看"链接 `/post/{slug}`；`error` 展示。
- `comments.html`：tabs（待审/已通过/全部 + 计数）、评论卡片（作者、邮箱、时间、文章链接、内容、通过/删除按钮）、分页、空状态。
- `settings.html`：2.13.0 起改成「一级分组 + 二级分区」的层级导航（左侧 `.settings-nav`，右侧只渲染当前分区），分区清单与字段白名单在 `routes_admin.py` 的 `SETTINGS_SECTION_GROUPS` 里，模板与 `save_settings` 共用同一份数据；每个分区一个独立 URL（`?section=basic` 等，见 §17.4），保存后重定向回同一分区。修改密码是独立分区（`standalone`，走 `/admin/password`）。展示当前值到 `site.*`；保存成功 flash（全局 `flash` 已渲染在 base）。
- `admin.js`：皮肤与明暗切换、预览请求（失败时显示错误提示而非崩溃）、Ctrl/Cmd+S、字数统计、删除确认（`data-confirm` 通用）、移动端导航折叠。
- 所有按钮/输入框 label、`aria`、`:focus-visible` 齐备。

## 10. 基础设施契约

- **Dockerfile**：多阶段构建（builder `pip install --prefix` → runtime `python:3.12-slim`），非 root 用户运行（UID 10001，用户/组 `app`），`/data` 数据卷（SQLite 持久化），入口脚本修正 `/data` 权限后降权执行，`EXPOSE 8000`，`HEALTHCHECK` 请求 `/healthz`，`CMD uvicorn app.main:app --host 0.0.0.0 --port 8000`。镜像要求：无编译工具残留、体积尽量小、`PYTHONDONTWRITEBYTECODE=1`、`PYTHONUNBUFFERED=1`。
- **入口脚本** `docker/entrypoint.sh`：`set -eu`；确保 `$DATA_DIR`（默认 `/data`）存在；root 时 chown 给 app 用户；用 `setpriv`/`gosu` 或 Python 降权后 `exec "$@"`；信号正常传递。
- **docker-compose.yml**：服务 `blog`，`build: .`，端口默认只绑定本机 `127.0.0.1:${BLOG_PORT:-8080}:8000`，卷 `blog-data:/data`，`restart: unless-stopped`，healthcheck，环境变量（见 §11），可选 `env_file: .env`。**注意**：compose 文件里不要用 `${SECRET_KEY:?...}` 之类强制报错语法，缺省值要能让 `docker compose up` 直接跑通。
- **.env.example**：全部环境变量 + 说明 + 生成 SECRET_KEY 的提示（`python -c "import secrets;print(secrets.token_hex(32))"`）。
- **.dockerignore**：`.git`、`data`、`__pycache__`、`*.pyc`、`.venv`、`README.md`? 保留 README 无妨，排除开发产物与本地数据库。
- **Makefile**：`help/init/dev/build/up/down/restart/logs/ps/smoke/verify/test/shell/clean` 目标；`dev` 走 `scripts/dev.sh`，`verify` 走 `scripts/verify_site.py`。
- **scripts/smoke_test.sh**：纯 curl + bash，参数 `BASE_URL`（默认 `http://localhost:8080`）与 `ADMIN_USER/ADMIN_PASS`（初始密码见日志或 `/data/initial_admin_password.txt`；显式设置 `ADMIN_PASSWORD` 时以该值为准），覆盖：`/healthz`、`/`、登录（cookie jar）、新建文章、文章页可见、RSS、`/admin/settings`、提交评论、后台通过评论、评论出现在文章页、删除文章。每步打印 PASS/FAIL，任一失败退出码非 0。
- **scripts/verify_site.py**：只读巡检，参数 `--base`（默认 `http://127.0.0.1:8099`）、`--cookie`、`--json`、`-v`、`--timeout`；有失败项时退出码 1。
- **scripts/dev.sh**：`make dev` 的实现，`PORT` / `SEED_DEMO=0` 可覆盖；完整流程见 §14.1 与 README「本地开发」。
- **README.md**：项目介绍、功能、截图占位（不需要真截图）、快速开始（Docker）、本地开发、环境变量表、目录结构、数据备份、安全建议（改默认密码、设置 SECRET_KEY、反向代理 HTTPS）、常见问题。中文撰写。

### §11 环境变量（后端实现，运维使用）

| 变量 | 默认 | 说明 |
|---|---|---|
| `SECRET_KEY` | 自动生成并持久化到 `/data/.secret_key` | 会话签名密钥 |
| `DB_PATH` | `./data/blog.db`（容器内 `/data/blog.db`） | SQLite 路径 |
| `ADMIN_USERNAME` | `admin` | 首次初始化管理员 |
| `ADMIN_PASSWORD` | 随机生成 | 首次初始化密码；留空时随机生成并写入 `/data/initial_admin_password.txt` + 日志 |
| `SITE_URL` | `http://localhost:8080` | RSS/sitemap 绝对链接前缀 |
| `SITE_TZ` | `Asia/Shanghai` | 展示时区（存储始终 UTC） |
| `BLOG_PORT` | `8080` | 宿主机端口（compose 用） |
| `ALLOW_COMMENTS` | `true` | 初始化默认值（之后以数据库设置为准） |
| `COOKIE_SECURE` | `false` | HTTPS 部署设为 true |
| `SESSION_MAX_AGE` | `604800`（7 天） | 会话有效期（秒） |
| `TRUST_PROXY` | `false` | 反向代理后从 X-Forwarded-For 取真实 IP（限流用） |
| `MAX_BODY_BYTES` | `1048576` | 单次请求体上限（字节） |
| `MAX_IMPORT_BYTES` | `26214400` | 后台 Markdown 导入请求体上限（多文件上传，默认 25MiB） |
| `OG_CARD` | `true` | 分享卡总开关；false 时 `/og/*.png` 404、模板退回默认图（无需卸载 Pillow） |
| `OG_CACHE_DIR` | 空（= 数据库同目录下 `og-cache`） | 卡片磁盘缓存目录；容器内 `/var/lib/inkstone/og-cache` |
| `OG_FONT_PATH` | 空（= 用仓库自带 `app/static/fonts/og-title.otf`） | 自定义卡片字体，支持 `.ttf/.otf/.ttc`（.ttc 默认取第 3 个 face） |
| `WITH_OG_CARD` | `1` | **仅构建期**（Dockerfile ARG / compose build.args）：1 = 装 Pillow（镜像 +22 MB），0 = 不装 |

## 12. 质量门槛与自检

- 全部 HTML 通过 Jinja2 语法解析；临时验证脚本放 `/tmp`，渲染每个模板时用 `StrictUndefined` + 样例上下文（可 stub 过滤器），确保 0 错误。常驻的巡检脚本放 `scripts/` 并在 §2 登记。
- 无外部网络依赖：不得引用任何 CDN、在线字体、第三方 JS/CSS。
- 响应式：390px、768px、1024px、1440px 四档检查（可用 CSS 逻辑自查，断点说明见 §7 与 `docs/DESIGN.md`）。
- 主题：所有新增组件都要在**四套皮肤 × 浅色/深色共 8 种组合**下验证表现（`:root`、`[data-theme="dark"]`、`[data-skin="nes"]`、`[data-skin="nes"][data-theme="dark"]`、`[data-skin="island"]`、`[data-skin="island"][data-theme="dark"]`、`[data-skin="bubbletea"]`、`[data-skin="bubbletea"][data-theme="dark"]`）。`scripts/check_tokens.py` 的 `TOKEN_BLOCKS` 声明了哪几块（两份样式表各 8 块，共 16 块），就要求哪几块存在且非空：缺一块直接报错失败，不会静默回落到 ink 的配色。
- 代码整洁：CSS 用 2 空格缩进、按区块注释；JS 用 `const/let`、严格模式、无内联事件处理器（除主题防闪烁脚本）。
- 完成后：`team_task_update` 标记自己的任务 `complete`，并用 `send_message` 向 `lead` 汇报（列出交付文件、自检结果、遗留问题/假设）。

## 13. 协作规则

- 只写自己名下文件；需要改别人文件时**报告 Lead**，不要直接改。
- 目录已建好，无需再建；如需要新目录先确认（`mkdir` 了文件归属之外的目录也算越界）。
- 后端由 Lead 同步开发，未完成前不要试图启动整站；用 `/tmp` 渲染自检即可。
- 遇到契约不明或冲突：`send_message` 给 lead，等待回复，不要猜。

## 14. 2026 设计改造：数据、接口与运行时行为

本节记录本轮改造新增或改动的实现细节。所有签名、字段名、常量值都按 `design/2026-refresh` 分支上的代码逐字抄录。

### 14.1 改动范围

| 文件 | 变更 |
|---|---|
| `app/db.py` | 新增 `post_tags` 表与索引、启动时回填 |
| `app/repo.py` | 设置缓存、标签表读写、多词加权搜索、`total_views()` |
| `app/utils.py` | `search_terms()`、`snippet()` |
| `app/templating.py` | 新增 `hl` 过滤器（服务端高亮） |
| `app/config.py` | `load_dotenv()`：启动时读取仓库根目录 `.env`，不覆盖已有环境变量（给 `make dev` 用） |
| `app/routes_public.py` | 分页 `page_urls`、首页侧栏、`/api/search` 增加 `snippet`、feed 全文、sitemap 标签页、关于页去掉重复 h1、robots 增加 `/search` 与 `/api/` 的 Disallow |
| `app/main.py` | GZip、静态资源缓存头、访问日志、公共页缓存头、COOP 安全头 |
| `app/templates/*.html`、`app/static/style.css`、`app/static/app.js` | 前台界面重做；后台界面同步重设计，功能与路由未变 |
| `Makefile`、`scripts/dev.sh`、`scripts/verify_site.py` | 新增 `make dev` / `make verify` 与对应脚本 |

### 14.2 数据访问层签名

```python
# app/repo.py
SETTINGS_TTL = 30.0

def get_settings() -> dict[str, str]
def get_setting(key: str, default: str = "") -> str
def invalidate_settings() -> None
def update_settings(values: dict[str, str]) -> None

def total_views() -> int

def count_posts_by_tag(tag: str) -> int
def list_posts_by_tag(tag: str, limit: int, offset: int = 0) -> list[dict]
def count_search_posts(query: str) -> int
def search_posts(query: str, limit: int = 50, offset: int = 0) -> list[dict]
def all_tags() -> list[dict]

def save_post(
    *,
    post_id: int | None,
    title: str,
    slug: str,
    summary: str,
    tags: str,
    content_md: str,
    status: str,
    published_at: str | None = None,
) -> int | None

# 内部函数
def _sync_tags(con: sqlite3.Connection, post_id: int, tags: str) -> None
def _search_clause(terms: list[str]) -> tuple[str, list[str]]
def _search_rank_sql(terms: list[str]) -> tuple[str, list[str]]

# app/utils.py
def search_terms(query: str, limit: int = 6) -> list[str]
def snippet(summary: str, content_md: str, terms: list[str], width: int = 90) -> str

# app/db.py
def _backfill_post_tags(con: sqlite3.Connection) -> None
def _split_tags(raw: str | None) -> list[str]
```

`total_views()` 返回 `SUM(posts.views)`（含草稿），只用于首页侧栏展示。
`all_tags()` 改为 `post_tags JOIN posts` 后 `GROUP BY t.tag`，按 `count DESC, tag ASC` 排序，单项形如 `{"name": str, "count": int}`。

### 14.3 设置缓存

| 项 | 值 / 行为 |
|---|---|
| 缓存位置 | 进程内模块级字典 `_settings_cache`，配 `threading.Lock` 与 `time.monotonic()` 时间戳 |
| TTL | `SETTINGS_TTL = 30.0` 秒 |
| 失效 | `update_settings()` 写完事务后调用 `invalidate_settings()`；保存站点设置后立即生效 |
| 返回值 | 每次返回 `dict(...)` 拷贝，调用方改字典不会污染缓存 |
| 多进程 | 每个 worker 独立缓存，其他进程的写入最多陈旧 30 秒 |

### 14.4 搜索语义与 `/api/search`

查询串先用 `search_terms()` 处理：按空白切分、去重（`casefold()`）、每词截断到 30 字、最多 6 个词。

每个词都要在 `title` / `summary` / `tags` / `content_md` 之一命中（`LIKE %词% ESCAPE '\'`，词内的 `%`、`_`、`\` 会被转义），词之间是 AND。

排序分按词累加：

| 命中列 | 每个词得分 |
|---|---|
| `title` | 6 |
| `summary` | 3 |
| `tags` | 2 |
| `content_md` | 1 |

`ORDER BY match_score DESC, COALESCE(published_at, created_at) DESC, id DESC LIMIT ? OFFSET ?`。
返回的每篇文章额外带 `snippet: str`：在 `plain_text(content_md)` 里找最早出现的词，截取命中词前 `width // 3` 到词后 `width` 个字符（`width=90`），尽量在 `。！？；\n，空格` 处起断，两端补 `…`；正文没命中时退回 `clean_summary(summary, 90)`。

`GET /api/search?q=<词>`

| 字段 | 类型 | 说明 |
|---|---|---|
| `query` | str | 截断到 80 字后的查询串；为空时 `""` |
| `total` | int | 命中总数（走 `count_search_posts`，不是本页条数） |
| `results` | list | 最多 20 条，见下表 |

| results[] 字段 | 类型 | 说明 |
|---|---|---|
| `title` | str | 标题 |
| `slug` | str | 文章 slug |
| `summary` | str | `clean_summary(post.summary)` |
| `snippet` | str | 文章 `snippet` 字段；为空时退回 `clean_summary(summary)` |
| `published_at` | str | `published_at or created_at` |
| `reading_time` | int | 分钟 |
| `tags` | str | 原始逗号串，可能为 `""` |
| `cover_url` | str | 正文首图：相对路径原样、`//` 补 `https:`、`http(s)` 原样；`data:` 等协议与无图时 `""` |

无 `q` 时直接返回 `{"query": "", "total": 0, "results": []}`，不查库。

### 14.5 分页与首页统计

`_pagination(page, total_pages, total_items, base_url)` 返回：

| 键 | 类型 | 说明 |
|---|---|---|
| `page` | int | 当前页 |
| `total_pages` | int | 总页数（至少 1） |
| `total_items` | int | 总条数 |
| `prev_url` | str \| None | 第 1 页为 None |
| `next_url` | str \| None | 最后一页为 None |
| `page_urls` | dict[int, str] | `1..total_pages` 每页地址；第 1 页是 `base_url` 本身，第 N 页是 `base_url.rstrip('/') + '/page/N'` |

`_home_stats()` 返回（以 `stats` 注入 `index.html`；原来叫 `_sidebar_sections`、返回 6 个字段。
首页侧栏删掉后 `view_count` / `tags` / `recent` 没有消费者，随之移除 —— 每页少打两次查询：
`total_views()` 一次、`list_published(5, 0)` 降到 `list_published(1, 0)`）：

| 键 | 类型 | 说明 |
|---|---|---|
| `post_count` | int | 已发布文章数（`repo.count_published()`，masthead 的「N 篇文章」） |
| `tag_count` | int | 标签种数（`len(repo.all_tags())`，masthead 的「N 个标签」） |
| `last_updated` | str \| None | 最近一篇的 `published_at`（`repo.list_published(1, 0)`），无文章时 None |

### 14.6 feed 与 sitemap

`/feed.xml`（`application/rss+xml; charset=utf-8`）：

- 根元素声明 `xmlns:content="http://purl.org/rss/1.0/modules/content/"` 与 `xmlns:atom="http://www.w3.org/2005/Atom"`。
- channel 内除 `title/link/description/language/lastBuildDate` 外，增加 `<atom:link href="{SITE_URL}/feed.xml" rel="self" type="application/rss+xml"/>`。
- 取最近 20 篇已发布文章；每个 item 含 `title`、`link`、`guid isPermaLink="true"`、`pubDate`、`description`（清洗后的摘要）、`content:encoded`（正文 HTML 放进 CDATA，正文里的 `]]>` 拆成 `]]]]><![CDATA[>`）以及每个标签一个 `<category>`。
- `pubDate` 用 `email.utils.format_datetime`，带原始时区偏移。

`/sitemap.xml`（`application/xml; charset=utf-8`）：

- 固定页：`/`、`/archive`、`/tags`、`/about`。
- 每个标签一页：`/tag/<quote(tag)>`。
- 最近 500 篇已发布文章；`lastmod` 取 `updated_at or created_at` 换算到 `SITE_TZ` 的 `%Y-%m-%d`。

### 14.7 压缩、缓存与安全头

| 项 | 行为 |
|---|---|
| GZip | `GZipMiddleware(minimum_size=800)`，客户端带 `Accept-Encoding: gzip` 且响应体 ≥800 字节时压缩 |
| 静态资源 | `CachedStaticFiles`：响应查询串含 `v=` 时 `Cache-Control: public, max-age=31536000, immutable`；否则 `public, max-age=86400` |
| 上传目录 | 同样用 `CachedStaticFiles`，`public, max-age=86400` |
| 公共 HTML | 状态 200 且路径不以 `/api/` 开头时补 `Cache-Control: public, max-age=0, must-revalidate` |
| 后台 | `/admin` 与 `/admin/*`：`Cache-Control: no-store, no-cache, must-revalidate, private`、`Pragma: no-cache`、`Vary: Cookie`、`X-Robots-Tag: noindex, nofollow` |
| 安全头 | `X-Content-Type-Options: nosniff`、`X-Frame-Options: SAMEORIGIN`、`Referrer-Policy: strict-origin-when-cross-origin`、`Permissions-Policy: geolocation=(), microphone=(), camera=()`、`Cross-Origin-Opener-Policy: same-origin`、CSP（`default-src 'self'`，允许 `data:`/`https:` 图片与内联样式/脚本） |
| 资源版本号 | `templating.ASSET_VERSION = str(int(time.time()))`，进程启动时确定；`base.html` 用它拼 `?v=` |

### 14.8 访问日志

- 日志器：`logging.getLogger("paper")`，`logging.basicConfig` 格式 `%(asctime)s %(levelname)s %(name)s: %(message)s`，级别 INFO。
- 每个请求一条：`%s %s -> %s %.1fms`（方法、路径、状态码、耗时），耗时用 `time.perf_counter()` 从中间件入口算起。
- 跳过 `/static/`、`/uploads/`、`/healthz`；查询串不记录（只记 `request.url.path`）。
- 未捕获异常走 `logger.exception`，响应体固定为 `服务器开小差了，请稍后再试。`。
- Uvicorn 自己的访问日志仍在，所以一份日志里会出现两行（`paper` 一行带耗时，`uvicorn` 一行带完整 URL）。

### 14.9 核对中发现的偏差

以下与代码注释或旧文档不一致，未在文档里掩盖，也未改动代码：

| 位置 | 现状 |
|---|---|
| `app/main.py` 公共页缓存分支的注释 | 注释说「配合 ETag 得到 304」，但动态 HTML 响应没有 ETag（只有静态文件有），实际每次都是 200；要真拿到 304 得再加 ETag 中间件 |
| `app/templates/admin/base.html`、`admin/login.html` | 引用 `/static/style.css`、`/static/admin.css`、`/static/admin.js` 时没带 `?v={{ asset_version }}`，拿不到 immutable 缓存 |

---

## 15. 2026 增量：完整 Markdown、数学公式、订阅分发

### 15.1 Markdown 渲染管线

入口不变：`app/markdown_render.render_markdown(text) -> Markup`。内部顺序固定，改动时必须保持这个次序：

1. `_extract_display_math()`：抽走块级公式（`$$…$$`、`\[…\]`、独占一段的 `\begin{env}…\end{env}`），替换成 `@@MATHBLOCKn@@` 占位符；
   抽之前先 `_mask_fences()` 把围栏代码块里的 `$`/`\` 换成 `\x00`/`\x01`，避免正则跨过围栏吃掉后面的公式；
2. `markdown.Markdown(...).convert()`：跑一遍扩展；
3. `_add_lazy_images()`：给 `<img>` 补 `loading="lazy"`、`decoding="async"`；
4. `_render_math_blocks()`：占位符与 arithmatex 的行内标记 → MathML；
5. `_flatten_nested_anchors()`：拆掉嵌套 `<a>`（只留最内层标签，外层文字照留）；
6. `_normalize_headings()`：标题层级归一化（正文只留 h2–h4、不跳级、id 唯一）；
7. `_add_heading_anchors()`：h2/h3/h4 末尾追加 `<a class="header-anchor" href="#id">#</a>`；
8. `_fix_tasklist_a11y()`：任务列表复选框补 `aria-label="已完成|未完成"`；
9. `_wrap_tables()`：表格外面包一层可横向滚动的 `role="region"` 容器。

#### 标题层级归一化（`_normalize_headings`）

作者在 Markdown 里用 `#` 写小节是常事，而页面的 `<h1>` 已经被模板拿去放文章标题了。这里统一收敛，不靠作者自觉：

| 规则 | 处理 | 为什么 |
|---|---|---|
| 正文 h1 | 降级成 h2 | 一页只能有一个 `<h1>`（文章标题），否则 TOC 与屏幕阅读器的标题大纲全乱 |
| 最深 h4 | h5/h6 压回 h4 | 正文样式（`.prose h2/h3/h4`）与目录都只到 h4，更深的层级没有样式也没有目录位置 |
| 不许跳级 | 层级 `min(层级, 上一层+1)` | h2 后直接写 h4 会让 axe 的 `heading-order` 报错，屏幕阅读器跳跃读标题 |
| 首个标题 | 一律 h2 | 正文从 h2 起步，与文章标题的 h1 相接 |
| 锚点 id | 有 id 保留，重复的后加 `-2`，没有的按标题文字补 | TOC 点击靠 `#id` 跳转，重复 id 会让「点第二处跳到第一处」 |

归一化只改标题标签本身：`_protected_spans()` 先圈出 `<pre>/<code>/<script>/<style>/<textarea>` 区间，代码块里手写的 `<h1>` 样例保持原样；函数对已归一化的输入再跑一遍输出逐字节不变（幂等），同一次渲染里 `_add_heading_anchors` 之后不会再动 id。

#### 嵌套锚点扁平化（`_flatten_nested_anchors`）

`md_in_html` 会把内联 HTML 原样放行，于是 `[<a>X</a>](同 URL)` 这类写法能产出 `<a href="…"><a href="…">X</a></a>`：外层 `<a>` 里没有文字，浏览器把它算成一个 0 宽、可聚焦、`textContent` 为空的链接，标题的可访问名还会重复成「X X」。

处理方式：用 `html.parser` 走一遍，遇到「`<a>` 里再开 `<a>`」就记住所有外层开始标签的位置，最后从后往前按偏移量删掉这些标签——**只删标签、不删内容**，于是内层链接与外层文字都留着；标签原文取自 `get_starttag_text()`，所以属性里带 `>` 也不会算错边界。孤立的 `</a>`（作者多敲了一个）一并清掉。

不受影响的情形：单个 `<a>`、`<a>` 里包 `<img>`、`<a>` 里包 `<code>`——它们没有嵌套，`html.parser` 连一个 span 都不会产生。

扩展清单（`EXTENSIONS` + `EXTENSION_CONFIGS`）：

| 扩展 | 作用 | 输出要点 |
|---|---|---|
| tables / sane_lists / nl2br / attr_list / md_in_html | 基础与表格 | 表格对齐用内联 `style="text-align:…"` |
| footnotes | 脚注 | `<div class="footnote">`，返回链接 `.footnote-backref`，文案「回到正文第 N 条引用」 |
| def_list / abbr | 定义列表、缩写 | `<dl>/<dt>/<dd>`、`<abbr title>` |
| admonition | `!!! note "标题"` 提示块 | `<div class="admonition note"><p class="admonition-title">` |
| pymdownx.blocks.admonition / blocks.details | `/// note \| 标题` 等价写法 | 同上；`/// details` 为 `<details>` |
| pymdownx.details | `??? tip "标题"` 折叠 | `<details class="tip">`（class 是提示类型） |
| pymdownx.tasklist | `- [x]` 任务列表 | `<ul class="task-list">` + checkbox |
| pymdownx.superfences + highlight | 围栏代码 | `<div class="language-x highlight"><pre>`（Pygments 服务端着色） |
| pymdownx.tilde / caret / mark | `~~删除~~`、`~下~`、`^上^`、`^^下划线^^`、`==高亮==` | `<del>/<sub>/<sup>/<ins>/<mark>` |
| pymdownx.arithmatex | 识别行内公式 | 仅作为识别层，输出由 `markdown_math` 换成 MathML |
| toc | 标题 id | 自定义 `slugify`：保留中文，空格转 `-`；`toc_depth="2-4"`，h2–h4 都进目录（最终层级由 `_normalize_headings` 决定） |

`nl2br` 是刻意保留的：单换行即换行，符合中文写作习惯；要严格 CommonMark 语义就从 `EXTENSIONS` 里删掉它。

### 15.2 数学公式

| 项 | 约定 |
|---|---|
| 行内定界符 | `$…$`、`\(…\)` |
| 块级定界符 | `$$…$$`、`\[…\]`、独占一段的 `\begin{env}…\end{env}` |
| 渲染方式 | 服务端 LaTeX → MathML（`latex2mathml`），**零前端 JS、零字体文件**，RSS 与复制正文都保留结构化公式 |
| 行内输出 | `<span class="math math--inline" data-tex="…"><math display="inline">` |
| 块级输出 | `<div class="math math--block" data-tex="…"><math display="block">` |
| 解析失败 | `<code class="math-error" title="公式解析失败：…">$原文$</code>`，不抛异常、不吞后文 |
| 环境归一 | `aligned / align / alignedat / gather / gathered / eqnarray` → `align*`（latex2mathml 只有它输出正确的 `<mtable>`，且不带编号） |
| 反斜杠转义 | `\$` 输出字面 `$`；`$5 与 $10` 这类金额不会被误判（arithmatex `smart_dollar`） |
| 不支持 | KaTeX 宏包扩展（`\require`、自定义宏）、TikZ、依赖 amsmath 自动编号的 `equation` |
| 依赖 | `latex2mathml==3.81.1` |

### 15.3 代码高亮

- `pymdownx.highlight` 用 Pygments 服务端着色，输出 `<div class="language-python highlight">`；
- 配色在 `app/static/highlight.css`（独立文件，前台与后台都引用），token 颜色全部从 `style.css` 的变量派生，四套皮肤 × 浅色/深色共 8 种组合各自一份覆盖，自动跟随；
- 语言角标与「复制」按钮由 `app.js` 注入：如果 `<pre>` 的父元素是 `.highlight`，直接把工具条挂进去，不再套一层（避免内边距翻倍）。

### 15.4 新增路由与模块

| 路由 | 说明 |
|---|---|
| `GET /feed.json` | JSON Feed 1.1，≤20 篇，`content_html` 为渲染后正文（含 MathML） |
| `GET /tag/{tag}/feed.xml` | 按标签订阅，`atom:self` 指向自身，`item` 数等于该标签文章数 |
| `GET /manifest.webmanifest` | 动态读取站点设置（名称、描述），图标指向 `/static/apple-touch-icon.png` 与 `/static/favicon.svg` |
| `GET /` 的 404 分支 | `render(..., recent_posts=repo.list_published(5, 0))`，模板用 `recent_posts|default([])` 兜底 |

`app/feeds.py` 是订阅内容的唯一构造处，公开 `build_rss()`、`build_json_feed()`、`build_manifest()`，纯函数、不读库；`routes_public.py` 只负责取数与响应头。

### 15.5 依赖变更

```
markdown==3.11.4            # 原 3.7
pymdown-extensions==14.0    # 新增
pygments==2.21.0            # 新增
latex2mathml==3.81.1        # 新增
```

三者都是纯 Python，Dockerfile 的多阶段构建不需要额外系统包。

### 15.6 验收命令

```bash
.venv/bin/python scripts/check_markdown.py                 # 渲染断言 136 项
.venv/bin/python scripts/verify_site.py --base <站点>       # 全站 95 项（含第 6 节渲染检查）
BASE_URL=<站点> ADMIN_PASS=<密码> ./scripts/smoke_test.sh   # 端到端 35 项
```

### 15.7 文章排序（post_order）

`settings.post_order` 控制首页、标签页与侧栏「最近更新」的排序，归档与订阅始终按发布时间。

| 值 | 排序 | 说明 |
|---|---|---|
| `published`（默认） | 发布时间新 → 旧 | 博客读者的默认预期 |
| `updated` | 修改时间新 → 旧 | 适合持续维护的笔记站 |
| `views` | 阅读量高 → 低 | 热门优先 |
| `heat` | 阅读量 / (1 + 发布天数) | 老文章要持续有阅读才压得住新文章 |

实现要点：
- 时间比较一律走 `julianday()`，不用字符串比较——历史数据里混过 `+08:00` 与 `+00:00`，字典序会排错；
- 写入时用 `utils.to_utc_iso()` 归一成 `Z` 结尾的 UTC，启动时 `_normalize_timestamps()` 把旧数据补齐；
- `repo.list_published()` / `repo.list_posts_by_tag()` 接受 `order` 参数，缺省读站点设置。

## 16. 2026 增量：每篇文章的分享卡（og:image）

站点原本只有文本级 OG 标签，`og:image` 固定指向 `static/og-default.png`，每篇文章在社交平台里长得一模一样。本节定义「请求时生成、按文章缓存」的卡片，实现见 `app/og_card.py`。

### 16.1 路由契约

| 方法 | 路径 | 响应 |
|---|---|---|
| GET / HEAD | `/og/{slug}.png` | 200 + `image/png`（1200×630，RGB）+ `Cache-Control: public, max-age=604800` + `ETag`；`If-None-Match` 命中返回 304 |

- 未知 slug、草稿（未登录）、`OG_CARD=false`、缺 Pillow、缺字体 → **404**（不是 500）。HEAD 与 GET 同源，返回 0 字节体。
- 路由不写 `og:image` 反向依赖：文章页由 `routes_public._post_og_image()` 决定用卡片还是退回正文首图，二者共用 `_absolute_image_url()`。
- 卡片地址带 `?v=<指纹前 16 位>`，模板与 `og:image`/`twitter:image` 同步；`?v=` 只是缓存破坏参数，路由本身忽略它。

### 16.2 缓存

- 缓存键 = `sha256(CACHE_VERSION + slug + updated_at + title + site_title)`，所以改标题、改时间、改站名都会自动换键；旧文件留待清理，不会被读到。
- 文件名为键前 24 位 + `.png`，写入走 `os.replace()` 原子替换，渲染进程崩溃不会留下半个文件。
- 清理：每次出图最多每 600 秒扫一次目录，删掉 mtime 超过 180 天的文件（`CACHE_MAX_AGE`）。缓存目录不可写时只打告警，仍返回图片。

### 16.3 版式与字体

- 1200×630，边距 88：左上「朱砂印章 + 站名/副标题」，中间标题（≤16 字 82px、≤30 字 68px、更长 56px，最多 3 行 + 省略号），页脚朱色短线 + 作者/日期 + 域名。
- 配色全部取自 `style.css` 的 token（纸 `#fbf9f5`、墨 `#1a1815`、朱砂 `#b34527`、发丝线 `#e9e2d6`）。
- 字体随仓库分发：`app/static/fonts/og-title.otf`，文泉驿微米黑子集（GB2312 一级+二级 6763 字 + ASCII + 常用标点，12 572 字形 / 1.12 MB，Apache-2.0）。子集不含西里尔、希腊、emoji，这些字符会显示成方框。
- 折行以「英文整词、中文逐字」为最小单元，单个超宽 token 才逐字劈开；折行前先按中文排版禁则把标点粘到相邻单元（`_glue_kinsoku()`）：**行首不出现** `，。、；：！？）】…—` 这类闭合标点，**行尾不出现** `（【「《` 这类开启标点。截断时末行加 `…`，且不会把英文单词截成半截。
- 行数够用（未截断）且超过一行时，按 100%→58% 的可用宽度重排，取「最窄行最宽」的版式，避免第二行只剩几个字的孤行；截断的标题不参与重排（信息量优先）。
- 页脚域名只印「对外可识别的裸域名」：`SITE_URL` 是回环地址（`localhost` / `127.0.0.1` / `::1`）、IP 字面量、`*.local` 或带非 80/443 端口时**不印**（测试机上的 `127.0.0.1:8202` 不会跑到卡片上）。域名参与缓存指纹，换 `SITE_URL` 会重新出图。

### 16.4 降级

三条独立路径，任一命中即视为「卡片不可用」，其余功能不受影响：

1. `OG_CARD=false`（运行期开关）；
2. Pillow import 失败（`import` 在 `available()` 里 try/except，并 `logger.warning`）；
3. 找不到字体（`OG_FONT_PATH` 指向的文件不存在，且仓库自带字体也不在）。

降级后 `/og/*.png` 一律 404，文章页 `og:image` 回到「正文首图 → `static/og-default.png`」的老逻辑，`og:image:type/width/height/alt` 不再输出。

### 16.5 依赖与体积

| 项 | 代价 |
|---|---|
| Pillow 13.0.0（`WITH_OG_CARD=1` 时构建期安装） | site-packages 净增 21.8 MB（PIL 7.1 + pillow.libs 14.0）；镜像实测 231 MB → 261 MB |
| 字体子集（进仓库、进镜像） | 1.12 MB |
| 构建期工具 `scripts/build_og_font.py` | 需要 fontTools，**不进运行时依赖** |

`requirements.txt` 里 Pillow 保持注释状态；deb/rpm 用 `Recommends: python3-pillow`。

### 16.6 验收

```bash
curl -s -D - http://<站点>/og/<slug>.png -o /tmp/c.png   # 200 / image/png / 1200×630
curl -sI http://<站点>/og/<slug>.png                     # HEAD 也 200
```

```bash
.venv/bin/python scripts/check_og.py    # 折行禁则 + 页脚域名 + 真图，60 项（缺 Pillow 时退出码 2 跳过）
```

再加上 §12 的五套脚本：`check_markdown.py` 136 项、`check_tokens.py` 155 对（四套皮肤 × 明暗 8 种组合、16 个 token 块）、`check_time.py` 40 项、`verify_site.py` 95 项（SEO 节会校验 `og:image` 非空且主机与 `--base` 一致）、`smoke_test.sh` 35 项。`check_og.py` 把分享卡的排版规范变成可执行断言：样本标题里含逗号、书名号、引号、括号、英文单词与超长截断，逐行断言行首不在避头集合、行尾不在避尾集合、每行不超宽、截断必带 `…`。

---

## 17. 2.13.0 增量：终端皮肤、代码行号、精选策略、设置分区、窄屏目录

本节记录 2.13.0 新增或改动的实现细节。视觉规范见 [docs/DESIGN.md](docs/DESIGN.md) §2.3（终端皮肤）、§6（设置分区、窄屏目录、代码行号）。

### 17.1 终端皮肤（`bubbletea`）

- 皮肤 id `bubbletea`，外观菜单显示「终端 · Bubble Tea」，后台「设置 → 外观 → 主题皮肤」显示「终端（Bubble Tea）」。
- 四套皮肤 × 明暗 = **8 种组合**：`light` / `dark` / `nes-light` / `nes-dark` / `island-light` / `island-dark` / `bubbletea-light` / `bubbletea-dark`。`check_tokens.py` 的 `TOKEN_BLOCKS` 在 `style.css` 与 `highlight.css` 里各声明 8 块，共 **16 块**，缺一块即失败。
- token 块：`[data-skin="bubbletea"]`（浅色终端 = Salt 底 + Pepper 字）与 `[data-skin="bubbletea"][data-theme="dark"]`（经典终端 = Pepper 底，**主面貌**）。深色与浅色都完整定义颜色，浅色不是「另一个设计」而是反相版本。
- 配色来源是 **charmbracelet/tone**（Charm™ 官方配色系统，Apache-2.0）：中性色 12 级（Pepper `#201f26` → Salt `#f7f6fb`）、Charple ramp 五档、状态色（Julep / Turtle / Mustard / Cherry / Pickle / Pom）等，共 **36 个 `--bt-*`** token，供 `highlight.css` / `admin.css` / `style.css` 的「24d.」节引用。
- **`--accent` 不是上游原值**：上游 `--bt-charple` `#6b50ff`（浅色）/ `--bt-hazy` `#8b75ff`（深色）压在 `--surface-2` 上只有 3.37 / 3.30:1，过不了 AA。`--accent` 分别压深/提亮成 `#5741cf` / `#b397ff`；`--bt-*` 保持上游原值不动，两者分工不同（`--accent` 是文字色，`--bt-*` 是装饰色与语法色）。
- 字体：`--font-term` 是系统等宽栈，**不新增字体文件**。中文缺等宽字体时浏览器回落到系统 CJK 字体。

### 17.2 代码行号开关

| 项 | 约定 |
|---|---|
| 前台开关 | 页头「外观」菜单第三组「代码行号」（关闭 / 显示），按钮类名 `js-linenos-option`，值 `data-linenos-value="off"\|"on"` |
| 本地偏好 | `localStorage["linenos"]`，只认 `"on"` / `"off"`，其余值当作「没选过」 |
| 站点默认 | 后台设置 `default_line_numbers`（`"0"` / `"1"`，默认 `"0"` = 关闭），后台「设置 → 外观 → 代码」 |
| `<html>` 属性 | `data-line-numbers="on\|off"`（当前生效值）+ `data-default-line-numbers="0\|1"`（站点默认）；`_theme_init.html` 在样式表之前落定 `data-line-numbers`，不闪 |
| DOM | JS 把每个 `.prose .code-block pre code` 按行拆成 `<span class="code-line">`（`app.js` 的「5.5 代码块按行拆分」） |
| CSS | `style.css` 第 18 节：`[data-line-numbers="on"]` 下 `.code-line` 才 `display: block`，行号由 `counter(code-line)` + `.code-line::before` 画，颜色 `--code-muted`，不在 DOM 文本里 |
| 复制 | 拆行时行尾的 `\n` 会补回每个 `.code-line` 内部，`code.textContent` 与原文逐字节一致，复制按钮逻辑不变 |
| 幂等 | 拆过的 `code` 打 `data-lines-ready="1"`；已经含 `.code-line` 的直接认领标记后跳过 |
| 关行号 | 不拆 DOM，只把 `.code-line` 退回 `inline`，反复开关不会重复拆 |
| 默认 | **关闭** |

拆行必须递归遍历 DOM 而不是 `innerHTML.split("\n")`：Pygments 的多行字符串 / 多行注释会把 `\n` 包在 token `<span>` 里，直接切字符串会把标签切成两半。遍历时维护 `lines` / `current` / `tail` / `stack` 四样东西，换行时按祖先栈各 clone 一个空壳接到新行行首，语法着色不丢。

### 17.3 首页精选策略

| 设置键 | 取值 | 默认 | 说明 |
|---|---|---|---|
| `featured_mode` | `manual` / `views` / `off` | `manual` | 手动标记 / 按阅读量 / 关闭精选区；非法值回落 `manual` |
| `featured_count` | `1` / `2` / `3` | `1` | 精选区最多几篇；非法值回落 `1` |

- 数据库：`posts.featured INTEGER NOT NULL DEFAULT 0`。`db._migrate()` 给老库 `ALTER TABLE` 补列（历史文章默认 0 = 一篇都没标，升级后精选区空着，这是有意的），并在补列之后建索引 `idx_posts_featured ON posts (status, featured, published_at DESC)`。索引不能写进 `SCHEMA`：`executescript` 一次性跑完，老库在 ALTER 之前没有这一列，会把迁移整段跑失败。
- 取数：`repo.list_featured(limit)`（`status='published' AND featured=1`，按 `julianday(COALESCE(published_at, created_at)) DESC, id DESC`）、`repo.list_top_viewed(limit)`（按 `views DESC` 再按时间、id 兜底，保证同一份数据顺序稳定——首页带 ETag，顺序抖动会让校验值无谓变化）、`repo.set_featured(post_id, value) -> bool`。
- `_featured_posts()`：`off` 或取不到文章时返回 `[]`，模板不渲染精选区（不显示「暂无精选」占位）。
- **精选不再从「最新文章」列表里移除**：旧逻辑 `featured = posts[0]` + `posts = posts[1:]` 等于「最新一篇自动当精选」，还把它从列表里摘走，于是列表第一条变成了它的上一篇。现在 `posts` 一条都不少（首页第 1 页因此是 `per_page` 条，不是 `per_page - 1`；分页总数仍来自 `count_published()`）。
- 三个入口：设置页 `?section=featured`（模式 + 篇数）、文章列表每行的星标切换 `POST /admin/posts/{id}/feature`（字段 `csrf_token`、`back`；flash `featured_set` / `featured_cleared`）、编辑器里的「设为精选」复选框（随 `POST /admin/posts/save` 一起提交，字段 `featured`）。
- 非 `manual` 策略下星标仍然可点（写了库），但文章列表顶部会用 `.admin-alert` 提示「当前策略不是手动精选，星标不改变首页」，避免作者以为点了没反应。
- 版式：1 篇走原来的单卡大版式 `.feature`；2–3 篇用 `.feature-grid` 网格（`style.css` 末尾，`auto-fit + minmax(min(100%, 13rem), 1fr)`，打印退回单列并按卡片分页）。kicker 文案：`manual` 写「精选」，`views` 写「最热」。

### 17.4 设置页分区

`SETTINGS_SECTION_GROUPS`（`routes_admin.py`）是唯一的分区表，模板与 `save_settings` 共用同一份数据，不会漂移：

| 分组 | 分区 key | 字段 | 端点 |
|---|---|---|---|
| 站点 | `basic`（默认） | `site_title, site_subtitle, site_description, footer_text, site_repo_url` | `/admin/settings` |
| 站点 | `author` | `author_name, author_bio, author_avatar` | `/admin/settings` |
| 站点 | `about` | `about_md` | `/admin/settings` |
| 内容 | `list` | `posts_per_page, post_order` | `/admin/settings` |
| 内容 | `featured` | `featured_mode, featured_count` | `/admin/settings` |
| 内容 | `comments` | `allow_comments, show_comments` | `/admin/settings` |
| 外观 | `skin` | `default_skin` | `/admin/settings` |
| 外观 | `code` | `default_line_numbers` | `/admin/settings` |
| 外观 | `layout` | `layout_width, layout_toc` | `/admin/settings` |
| 外观 | `keys` | `vim_keys` | `/admin/settings` |
| 账号 | `password` | （无，`standalone: True`） | `/admin/password` |

- `_resolve_section(raw)`：`?section=` 缺失 / 拼错 / 手改一律回落到 `SETTINGS_DEFAULT_SECTION = "basic"`。
- `save_settings` **只覆盖本分区字段**：`form["section"]`（缺省读 query）→ 白名单字段 → `repo.update_settings` 只 upsert 传进来的键。完全没有 `section` 时按老式整页表单处理（`_ALL_SETTINGS_FIELDS`），兼容旧书签与外部脚本。
- 复选框字段走「没提交 = 关」：`_SETTINGS_CHECKBOX_FIELDS = {"allow_comments", "default_line_numbers", "show_comments", "layout_toc", "vim_keys"}`，`_read_checkbox()` 把 `1/on/true/yes` 记成 `"1"`，其余（含缺键）记成 `"0"`。文本字段则是「没出现就保持原值」——两者不能混用，否则评论开关永远关不掉。漏登记一个「1 / 0」开关的表现是「勾掉保存后还是 1」，页面上完全看不出来。
- `layout_width`（`narrow|normal|wide`，下拉）走白名单归一（`_read_layout_width`），非法值回落 `normal`。渲染时 `templating.base_context()` 再归一一次（`_whitelist_setting`），挡住手改数据库与历史脏数据 —— 写库与渲染是「双保险」而不是冗余。
- 保存后 `303 /admin/settings?section=<当前分区>&ok=settings_saved`（改密走 `?section=password&ok=password_changed`）。
- 顶部「保存设置」按钮只在 `settings_editable`（分区有字段且非 `standalone`）时渲染，否则点下去会提交一个不存在的表单。

### 17.5 窄屏目录（FAB + 底部抽屉）

- 断点与 `.article__layout` 的两列断点严格对齐：`≥1100px` 走原来的 sticky 侧栏（`.article__aside`），`<1100px` 才启用 FAB + 抽屉。两套逻辑互斥。
- DOM 复用同一份（`#post-aside` / `#post-toc` / `#toc-list`），没有复制第二份；新增的只有 FAB `#toc-fab`、遮罩 `#toc-scrim`、抽屉头 `.toc__sheet-head`（小横杠 + 关闭按钮 `#toc-close`）。FAB 与遮罩放在 `.article__layout` 外面，避免多占一个 grid item。
- 状态机只有「收起 / 打开」两个状态，所有入口（FAB、遮罩、Esc、关闭按钮、点目录项、视口变宽）都收敛到 `openToc()` / `closeToc()`，两者幂等。`openToc` 里还有一道 `matchMedia("(max-width: 1099.98px)")` 宽度闸：宽屏下 aside 是 sticky 侧栏，绝不能进模态状态（否则整页 inert + 锁滚动，页面直接卡死）。
- a11y：`aria-expanded` / `aria-controls="post-aside"`；打开时给 aside 加 `role="dialog"` + `aria-modal="true"`（**只在有 JS 且真的打开时加**，无 JS 时它是内联普通区域）；焦点隔离用 `inert`（把 aside 祖先链上每一层的兄弟节点全部 `inert`），关闭后统一 `removeAttribute`；焦点进抽屉优先当前高亮项、其次第一项、最后关闭按钮；关闭后焦点还给触发元素；Esc 挂在 `document` 上（焦点可能落在抽屉内任意一项）。
- 滚动锁：`html.toc-open, html.toc-open body { overflow: hidden }`。点目录项时**先关抽屉再滚动**，顺序反了会被 `overflow:hidden` 吃掉 `scrollIntoView`。
- 视口从窄变宽时必须收尾（本方案最容易漏、后果最重的一条）：`closeToc()` + 摘 `is-open`，否则宽屏侧栏会带着 `role=dialog` / 背景 inert / `overflow:hidden`，整页点不动滚不动。
- 无 JS 兜底：`_theme_init.html` 给 `<html>` 加 `has-js`（在样式表之前，避免先渲染成内联目录再被 JS 改成抽屉的闪烁）。没有 `has-js` 时目录变成正文流里的内联目录（`order: -1` 提到正文前、`max-height: 60vh` 可滚、关掉内层 `.toc__list` 的滚动以免两层滚动打架）。
- 文章没有小节时 `app.js` 给 `<html>` 加 `toc-empty`，CSS 藏掉 FAB（不出现「点了只弹空盒子」的按钮）；同时目录项补 `aria-current="location"` 给读屏。
- `prefers-reduced-motion: reduce` 下抽屉过渡降到 1ms（不是 0——0 会让 `transitionend` 不触发）。

### 17.6 验收命令

```bash
.venv/bin/python scripts/check_tokens.py --list    # 155 对对比度、16 个 token 块、8 种组合
.venv/bin/python scripts/verify_site.py --base <站点>   # 全站 95 项（皮肤白名单含 bubbletea）
BASE_URL=<站点> ADMIN_PASS=<密码> ./scripts/smoke_test.sh   # 端到端 35 项
python3 scripts/check_version.py                   # CHANGELOG 顶部 ↔ docker-compose.release.yml 默认标签
```

---

## 18. 2.13.4 之后增量：外观菜单 6 组、版式开关、Vim 键绑定

本节记录 2.13.4 之后（`CHANGELOG.md` 的 `Unreleased`）新增或改动的实现细节。视觉规范见 [docs/DESIGN.md](docs/DESIGN.md) §6（组件清单、交互）。

### 18.1 外观菜单：一个面板 6 组 → 三个菜单（外观 / 版式 / 阅读）

原来是一个 `<details class="appearance">` 塞 6 组 18 个按钮，主题、行号、正文宽度、评论区、Vim 按键混在一起，想改「深色」得先扫过一排不相干的开关。现在拆成**三个独立的下拉菜单**，都放在页头右上角，每个菜单只管一件事：

| 菜单 | 图标 | 组 | 小标题 | 按钮（类名 / 值） | 来源 |
|---|---|---|---|---|---|
| 外观 `appearance--theme` | 调色盘 | 主题 | 主题皮肤 | `.js-skin-option` `data-skin-value="ink\|nes\|island\|bubbletea"`（4 个） | 2.13.0 |
| 外观 | | 配色 | 配色模式 | `.js-theme-option` `data-theme-value="system\|light\|dark"`（3 个） | 2.13.0 |
| 版式 `appearance--layout` | 三栏栅格 | 版式 | 正文宽度 | `.js-width-option` `data-width-value="narrow\|normal\|wide"`（3 个） | 本轮新增 |
| 版式 | | 版式 | 章节侧栏 | `.js-toc-option` `data-toc-value="1\|0"`（显示 / 隐藏，2 个） | 本轮新增 |
| 版式 | | 代码行号 | 代码行号 | `.js-linenos-option` `data-linenos-value="off\|on"`（2 个） | 2.13.0 |
| 阅读 `appearance--reading` | 滑块 / 拨杆 | 评论区 | 评论区 | `.js-comments-option` `data-comments-value="1\|0"`（显示评论 / 隐藏评论，2 个） | 本轮新增 |
| 阅读 | | Vim 按键 | Vim 键绑定（标题旁有问号说明浮层） | `.js-vim-option` `data-vim-value="0\|1"`（关 / 开，2 个） | 本轮新增 |

共 **6 组 / 18 个选项按钮**（`.appearance__option`，全部走 `aria-pressed`，与前三组共用同一套样式；「Vim 按键」组标题旁那个问号说明按钮 `.appearance__keys-help` 不计入）。

- **分组理由**：外观 = 主题 + 配色（「长什么样」，纯视觉皮肤）；版式 = 正文宽度 + 章节侧栏 + 代码行号（「字怎么摆」，全是几何排布）；阅读 = 评论区 + Vim 按键（「怎么读」，都是阅读时的交互行为）。代码行号留在「版式」而不是挪进「阅读」：它改的是代码块的几何（左侧多一条行号槽、正文可用宽度随之变化），和正文宽度 / 侧栏是同一类排布问题。
- **结构复用**：三个菜单都是 `<details class="appearance appearance--<变体> appearance--<槽位>">`，类名与 `data-*` 取值一个没改 —— `app.js` 的 `syncAppearance()` 走全局选择器（`$$(".js-skin-option")` 之类），多面板不会破坏按钮状态同步；三个 `<details>` 的互斥收起也早就在 `app.js` / `admin.js` 里按 `details.appearance` 集合实现了（某个 `toggle` 打开时关掉其余兄弟），拆分没有新增任何 JS。
- **登录页只渲染「外观」一个菜单**：登录页没有文章，`admin.js` 也只接了皮肤 / 配色 / 行号，另两个菜单的按钮在登录页全是死的。后台侧栏（`appearance--admin`）三个都渲染，作为三条导航项。
- **「Vim 按键」组标题旁多一个问号按钮**：`.appearance__keys-help`（`aria-label="查看 Vim 按键说明"` + `aria-expanded` / `aria-controls`），悬停（纯 CSS 的 `:hover`，无 JS 也成立）或键盘聚焦（JS 判 `matches(":focus-visible")` 后加 `is-open`）弹出 `.appearance__keys-tip`（`role="tooltip"`，10 行 `<dl>` 速查表），点击切换 `is-open`（触屏没有 hover），`Esc` / 点浮层外 / 关掉菜单都会收起。键盘那条刻意放在 JS 里而不是 CSS 的 `:focus-visible` 兄弟选择器：聚焦后按 `Esc` 收浮层时按钮仍握着焦点，`:focus-visible` 一直命中，浮层会立刻弹回来。浮层的定位锚点是整个 `.appearance__group--vim`（不是标题行）、`right: 0; top: 100%` **向下展开**：面板 `.appearance__panel` 是 `overflow-y: auto` 的滚动容器，会裁掉里面所有绝对定位后代，浮层必须完整落在面板盒子里；锚点放在整组上，浮层才从「关 / 开」两个开关下面展开，不会盖住它自己说明的那两个开关。拆成三个菜单后「阅读」面板只剩两组、自然高度 ~150px，比速查表（实测 357px）矮得多，所以浮层展开时由 `.appearance--reading` 给面板补一段 `padding-bottom` 把它撑高（用 `:has()` 同时覆盖 CSS 的 `:hover` 路径和 JS 的 `is-open` 路径；撑高是向下长、锚点不动，否则 `:hover` 会立刻失效、面板缩回、按钮又回到鼠标下，形成闪烁死循环）。不用 `position: fixed` + JS 算坐标（面板/页面滚动、窗口缩放都要重算，且 fixed 会浮到面板外面盖住正文）。
- **版式组内部不再各占一个 `.appearance__group`**：两个小标题（正文宽度 / 章节侧栏）共用一个组标题 + 次级小标题 `.appearance__label`（`.appearance__choices--row` 让按钮排成一行），视觉上才是一个板块，否则面板会被组间距撑得更长。
- **面板高度**：`.appearance__panel` 的 `max-height` 从 `min(78vh, 640px)` 收回 `min(70vh, 420px)` —— 拆成三个菜单后每个面板只剩 2 组，内容高从 791px 降到 200~260px，640px 的限高只会剩一大片空白。「阅读」面板是例外：它要装下 ? 速查浮层，单独放宽到 `min(78vh, 36rem)`（576px），浮层展开时面板实测 527px。
- **「版式」组的两行设置只在宽屏 ≥1100px 看得出差别**（「阅读」的评论区显隐与「Vim 按键」的 Vim 开关不受宽度约束）：窄屏本来就是单栏，而且窄屏的 `#post-aside` 是被 `@media (max-width: 1099.98px)` 改造成 FAB 底部抽屉的（见 §17.5），在这里动它等于把手机上的目录一起杀掉。「版式」面板底部提示行已写明「版式偏好只在宽屏看得出差别」。

### 18.2 版式 / 内容开关的契约

| 设置键 | 取值 | 默认 | `<html>` 属性 | `localStorage` | 说明 |
|---|---|---|---|---|---|
| `show_comments` | `1` / `0` | `1` | `data-show-comments` | `showcomments` | 文章页评论区显隐；`0` 时 `html[data-show-comments="0"] .comments { display: none }` |
| `layout_width` | `narrow` / `normal` / `wide` | `normal` | `data-layout-width` | `layoutwidth` | 只在文章页重定义 `--reading`：620 / 680（默认）/ 780px；宽档只放宽正文，目录栏仍固定 232px |
| `layout_toc` | `1` / `0` | `1` | `data-layout-toc` | `layouttoc` | 宽屏章节侧栏显隐；`0` 时三条规则必须成套（藏 `#post-aside`、`.article__layout` 退回单栏、`.article-wrap` 收窄回 `var(--reading)`），少一条都会露馅 |
| `vim_keys` | `0` / `1` | `0` | `data-vim-keys` | `vimkeys` | Vim 键绑定开关，见 §18.3 |

- 取值三处必须一致：保存时归一（`routes_admin._read_layout_width` / `_read_checkbox`）、渲染时兜底（`templating.base_context()` 的 `_whitelist_setting`）、前台 CSS / `app.js` 认的取值。非法值一律回落默认，不会让属性落到第三种分支上静默失效。
- `show_comments` / `layout_toc` / `vim_keys` 都是「1 / 0」语义，必须登记进 `_SETTINGS_CHECKBOX_FIELDS`，否则「勾掉保存后还是 1」（静默失败，页面上完全看不出来）。
- `<html>` 上同时有 `data-default-*` 镜像（见 §7 主题约定）：`_theme_init.html` 在 CSS 之前落定本地偏好，既防首屏闪烁，又让 `app.js` 的 `default*()` 能在「另一个标签页删掉 `localStorage` 键」时回落到站点默认。
- 默认值（`normal` / `1` / `0`）下新增的 CSS 规则一条都不生效，所以没开 JS、没存偏好的读者看到的排版与改动前逐像素一致。

### 18.3 Vim 键绑定（`vim_keys`，默认关）

开关：`<html data-vim-keys="1">` 才生效。**每次按键现读属性** —— 菜单里随手一按就能开/关，不必刷新页面。

「阅读」菜单里这一组叫「**Vim 按键**」（§18.1），组标题旁有个问号按钮 `.appearance__keys-help`：悬停 / 键盘聚焦 / 点击都会弹出同一份速查表（`.appearance__keys-tip`，`role="tooltip"`；悬停那一条是纯 CSS，键盘聚焦 / 点击 / `Esc` 由 `app.js` 管），下面那张表就是它的内容来源。按 `?` 打开的则是另一份（命令面板样式的原生 `<dialog>`，§18.3 第 3 条），两者内容一致、形态不同。

| 键 | 行为 | 键 | 行为 |
|---|---|---|---|
| `j` / `k` | 向下 / 向上滚动一行（40px） | `0` / `$` | 横向滚到最左 / 最右 |
| `d` / `u` | 向下 / 向上滚动半屏 | `H` / `L` | 浏览器后退 / 前进 |
| `f` / `Space` | 向下滚动一屏 | `/` | 打开站内搜索（复用命令面板） |
| `b` / `Shift+Space` | 向上滚动一屏 | `?` | 打开快捷键帮助浮层 |
| `gg` | 跳到页面顶部（**600ms 内连按两次 `g`**） | `r` | 刷新页面 |
| `G` | 跳到页面底部 | `Esc` | 关闭帮助浮层 |

三条硬规矩（少一条就会咬人）：

1. **输入态一个键都不拦**：焦点在 `input` / `textarea` / `select` / `contenteditable` 时（用 `document.activeElement` 判断 —— `contenteditable` 里嵌了子元素时它才是那个可编辑容器），`j` / `k` / `f` 都是正常字符，拦了用户就打不出字（搜索框里按 `j` 必须出 `j`）。空格在聚焦 `button` / `a` / `summary` / `role="button"|"link"` 时也让给浏览器：那是「激活这个控件」，不是「翻一屏」。
2. **带 `Ctrl` / `Cmd` / `Alt` 的组合一律放行**（`Shift` 不算 —— `G` / `$` / `?` / `Shift+Space` 都要它），否则会抢掉 `Cmd+L`（地址栏）、`Cmd+R`（刷新）、`Cmd+F`（查找）这些浏览器快捷键。
3. 复用现有的命令面板与原生 `<dialog>`（帮助浮层套用 `.cmdk` 那套类名，零新增 CSS 就能跟上四套皮肤）；帮助浮层开着时只认 `Esc` / `?`，命令面板开着时完全不抢键；滚动尊重 `prefers-reduced-motion`（瞬时而非平滑）。

### 18.4 文章页下线了两块

- 「继续阅读」（相关推荐 `.related`）与「关于作者」（`.author-box`）不再渲染，`style.css` 里对应的死样式一并删除。
- 路由里 `related_posts=repo.related_posts(post, limit=3)` 与 `repo.related_posts()` 一并删除（模板停止渲染后已无调用者，`scripts/` 里也没有）。`prev_post` / `next_post` 的轨迹条 `.post-nav` 保留不动。
