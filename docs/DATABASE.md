# 数据库说明（SQLite）

砚边只用 SQLite 一个文件，没有 ORM、没有迁移框架。本文说明表结构、写入路径、备份与常见操作。
完整 DDL 见 [`schema.sql`](./schema.sql)，源码在 [`app/db.py`](../app/db.py)。

---

## 1. 文件与运行参数

| 项 | 值 |
|---|---|
| 默认路径 | `$DB_PATH`，容器内为 `/data/blog.db`，裸机默认 `./data/blog.db` |
| 日志模式 | `journal_mode = WAL`（启动时设置，持久化在文件里） |
| 外键 | 每个连接 `PRAGMA foreign_keys = ON` |
| 忙等待 | 连接 15s、脚本 5s（`busy_timeout`） |
| 连接方式 | 每个请求一条短连接，请求结束提交并关闭，不做连接池 |
| 时间格式 | 全部存 UTC 的 ISO8601 字符串（`2026-12-16T01:20:33+00:00`）；`posts.tz_offset` 可以额外记录原始偏移，展示时优先按它换算 |

WAL 会在同目录产生 `blog.db-wal`、`blog.db-shm`，备份时三个文件要一起考虑，或者用下面「在线备份」里的安全做法。

---

## 2. 表结构

### `users` — 管理员（单用户）

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INTEGER PK | |
| `username` | TEXT UNIQUE | 登录名，来自 `ADMIN_USERNAME` |
| `password_hash` | TEXT | PBKDF2-SHA256，260000 轮，格式 `pbkdf2_sha256$轮数$salt$hash` |
| `session_version` | INTEGER | 改密码时 +1，旧会话立刻失效 |
| `must_change_password` | INTEGER | 1 表示仍在使用初始化密码，后台会弹提醒 |
| `created_at` | TEXT | |

### `posts` — 文章

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INTEGER PK | |
| `slug` | TEXT UNIQUE | URL 片段，保存时按标题生成并去重（重名加 `-2`） |
| `title` | TEXT | ≤200 字 |
| `summary` | TEXT | 列表页摘要，留空时从正文自动截取 |
| `content_md` | TEXT | Markdown 原文（含 LaTeX），渲染时转 HTML/MathML |
| `tags` | TEXT | 逗号分隔的标签串，供展示与搜索用 |
| `status` | TEXT | `draft` / `published` |
| `views` | INTEGER | 阅读数，公开文章每次访问 +1 |
| `created_at` / `updated_at` | TEXT | |
| `published_at` | TEXT | 首次发布时间；草稿为空，归档与排序用 `COALESCE(published_at, created_at)` |
| `tz_offset` | TEXT | 记录下来的原始 UTC 偏移（`+05:30`），可空；NULL 表示没有记录，展示时按 `SITE_TZ` |

### `posts.tz_offset` — 记录下来的偏移

数据库里所有时刻仍然是 UTC 的 ISO 字符串，`tz_offset` 只保存「作者写这篇文章时所在的偏移」，用来原样回显，不用来排序：

| 来源 | `published_at` | `tz_offset` |
|---|---|---|
| 导入 `date: 2021-03-05T10:00:00+05:30` | `2021-03-05T04:30:00+00:00` | `+05:30` |
| 导入 `date: 2021-03-05`（只有日期） | `2021-03-04T16:00:00+00:00`（按 `SITE_TZ` 解释） | NULL |
| 后台新建/编辑（datetime-local 按站点时区填写） | 换算出的 UTC 串 | `+08:00`（站点时区当前偏移） |
| 老库升级前的历史文章 | 不变 | NULL |

回显规则集中在 `app/utils.py` 的 `format_with_recorded_offset()` / `offset_label()`：有 `tz_offset` 就按它把 UTC 换算成本地时刻并标注 `UTC+05:30`，没有就沿用旧行为（`SITE_TZ` + `UTC+08:00`）。排序仍然走 `julianday()` 比较时刻，与偏移无关。

启动迁移是幂等的：`app/db.py` 的 `_migrate()` 先查 `PRAGMA table_info(posts)`，没有该列才 `ALTER TABLE posts ADD COLUMN tz_offset TEXT`；老数据一律为 NULL，不动原有值。

### `post_tags` — 标签索引

| 字段 | 类型 | 说明 |
|---|---|---|
| `post_id` | INTEGER FK → `posts.id` | `ON DELETE CASCADE` |
| `tag` | TEXT | 标签名，主键是 `(post_id, tag)` |

标签页、标签云走这张表，不再对 `posts.tags` 做 `LIKE '%…%'` 全表扫描。
写入时由 `repo.save_post()` 同步（`_sync_tags`），启动时 `_backfill_post_tags()` 会把旧库补齐。

> 已知取舍：`posts.tags` 与 `post_tags` 是双写。展示与搜索读前者，筛选与计数读后者。
> 如果手工改库，两边都要改，否则标签页与文章正文会对不上。

### `comments` — 评论

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INTEGER PK | |
| `post_id` | INTEGER FK → `posts.id` | `ON DELETE CASCADE` |
| `author` | TEXT | 昵称，1–60 字 |
| `email` | TEXT | 选填，仅后台可见，不输出到页面 |
| `content` | TEXT | 2–2000 字，纯文本，渲染时按原样转义 |
| `status` | TEXT | `pending` / `approved`，默认待审 |
| `created_at` | TEXT | |
| `ip` | TEXT | 提交来源，用于排查刷评论 |

没有嵌套回复，也没有邮件通知：评论只做「待审 → 通过」两态。

### `settings` — 站点设置

键值表，值为字符串。首次启动写入默认值，后台「设置」页整体覆盖。

| 键 | 说明 |
|---|---|
| `site_title` / `site_subtitle` / `site_description` | 站点名称、副标题、一句介绍 |
| `author_name` / `author_bio` | 作者信息，出现在文章页与关于页 |
| `footer_text` | 页脚文案，支持 `{year}` 占位符 |
| `about_md` | 关于页正文（Markdown） |
| `site_repo_url` | 项目地址，显示在页脚与关于页；留空则不显示 |
| `posts_per_page` | 每页文章数，1–50 |
| `post_order` | 列表排序：`published`（默认）/ `updated` / `views` / `heat` |
| `allow_comments` | `1` / `0`，关闭后前台不再显示评论表单 |

---

## 3. 索引

| 索引 | 用途 |
|---|---|
| `idx_posts_status_published (status, published_at DESC)` | 首页 / 归档 / 标签页的已发布文章排序 |
| `idx_post_tags_tag (tag, post_id)` | 按标签筛文章、标签云计数 |
| `idx_comments_post_status (post_id, status, created_at DESC)` | 文章页取已通过评论 |
| `idx_comments_status_created (status, created_at DESC)` | 后台按状态翻页 |

## 4. 初始化、种子与迁移

启动时 `db.init_db()` 依次做四件事，重复执行安全：

1. `executescript(SCHEMA)`：`CREATE TABLE IF NOT EXISTS` 建全部表与索引；
2. `_migrate()`：给旧库补列（`users.session_version`、`must_change_password`），并回填 `post_tags`；
3. `_seed()`：补齐缺失的 `settings` 键；库里没有用户时创建管理员；
4. 首次建库还会写一篇 `hello-world` 示例文章。

管理员密码规则：

- 设置了 `ADMIN_PASSWORD` 就用它（同时写入 `must_change_password=1`，登录后提示修改）；
- 没设置就生成随机密码，写进 `/data/initial_admin_password.txt`（权限 600）并打印到启动日志。

数据目录里还有 `.secret_key`（会话签名密钥，600 权限），**换机器时要一起迁移**，否则所有登录会话失效（文章数据不受影响）。

## 5. 备份与恢复

三种方式，按场景选：

```bash
# ① 后台「工具」页：下载数据库备份（服务端用 sqlite3 backup API 生成一致性副本）
# ② 宿主机在线备份（WAL 模式下也安全）
sqlite3 /data/blog.db ".backup '/backup/blog-$(date +%F).db'"

# ③ 容器里备份到宿主机
docker compose exec blog sh -c 'sqlite3 /data/blog.db ".backup /data/backup.db"'
docker compose cp blog:/data/backup.db ./blog-backup.db
```

恢复：停服务 → 用备份覆盖 `blog.db` → 删掉残留的 `blog.db-wal` / `blog.db-shm` → 启动。
上传的图片在 `/data/uploads/`，需要单独备份（`tar czf uploads.tgz -C /data uploads`）。

后台「工具」页还能把全部文章导出成带 frontmatter 的 Markdown ZIP，换系统或迁移到别的博客时用这个。

## 6. 常用 SQL

```sql
-- 各状态文章数
SELECT status, COUNT(*) FROM posts GROUP BY status;

-- 标签分布
SELECT tag, COUNT(*) AS n FROM post_tags t JOIN posts p ON p.id = t.post_id
WHERE p.status = 'published' GROUP BY tag ORDER BY n DESC;

-- 阅读数前 10
SELECT title, views FROM posts WHERE status = 'published' ORDER BY views DESC LIMIT 10;

-- 待审评论
SELECT id, author, substr(content, 1, 40) FROM comments WHERE status = 'pending';

-- 把某篇文章的标签改成「技术,笔记」（两边一起改，见第 2 节）
BEGIN;
UPDATE posts SET tags = '技术,笔记' WHERE id = 42;
DELETE FROM post_tags WHERE post_id = 42;
INSERT INTO post_tags(post_id, tag) VALUES (42, '技术'), (42, '笔记');
COMMIT;

-- 清空阅读数
UPDATE posts SET views = 0;
```

## 7. 演示数据

`scripts/seed_demo.py` 会灌 14 篇中文演示文章（含 LaTeX、表格、代码、提示块）、10 条评论和 4 张 SVG 封面，幂等，重复执行只跳过：

```bash
DB_PATH=./data/blog.db .venv/bin/python scripts/seed_demo.py
```

文章正文在 `scripts/demo_posts.py`，想改成自己的站可以直接改这个文件再跑一次（slug 冲突会跳过，改 slug 才会新增）。

## 8. 边界与已知限制

- 没有文章版本历史，保存即覆盖；
- 阅读数是简单计数，不做去重，也没有按天统计；
- 评论不做嵌套回复、不发邮件；
- 单用户，`users` 表只放一行；多人协作需要自己扩展权限模型；
- SQLite 适合个人站：单进程写入、WAL 下读不阻塞写。文章上千篇、日 PV 上万时再考虑换 PostgreSQL。
