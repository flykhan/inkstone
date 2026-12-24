"""SQLite 连接、建表与首次初始化种子数据。"""

from __future__ import annotations

import logging
import os
import pathlib
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .auth import hash_password
from .config import settings
from .utils import site_offset_at, utc_now_iso

logger = logging.getLogger("inkstone.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    session_version INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS posts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    slug         TEXT NOT NULL UNIQUE,
    title        TEXT NOT NULL,
    summary      TEXT NOT NULL DEFAULT '',
    content_md   TEXT NOT NULL DEFAULT '',
    tags         TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'draft',
    views        INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    published_at TEXT,
    -- 导入时原样记录下来的 UTC 偏移（`+05:30`）；NULL 表示没有记录，展示按站点时区。
    tz_offset    TEXT,
    -- 手动精选标记：1 = 作者手工挑中，首页精选区在 manual 策略下只认这个值。
    -- 默认 0 而不是 1：精选是「作者显式表达过」的事，不能靠默认值替作者做决定。
    featured     INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_posts_status_published
    ON posts (status, published_at DESC);

-- 手动精选的索引（idx_posts_featured）故意不写在这里：SCHEMA 是
-- executescript 一次性跑完的，而老库的 featured 列要等 _migrate() 里的
-- ALTER TABLE 才补上 —— 把索引放这里会让老库在「建索引」这一步就报
-- no such column: featured，迁移直接失败。索引改在 _migrate() 末尾建。
-- 标签索引：标签页 / 标签云走这张表，避免对 posts.tags 做 LIKE 全表扫描。
CREATE TABLE IF NOT EXISTS post_tags (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    tag     TEXT NOT NULL,
    PRIMARY KEY (post_id, tag)
);

CREATE INDEX IF NOT EXISTS idx_post_tags_tag ON post_tags (tag, post_id);

CREATE TABLE IF NOT EXISTS comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id    INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    author     TEXT NOT NULL,
    email      TEXT NOT NULL DEFAULT '',
    content    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    ip         TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_comments_post_status
    ON comments (post_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_comments_status_created
    ON comments (status, created_at DESC);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "site_title": "砚边",
    "site_subtitle": "写字的地方",
    "site_description": "一个安静的角落，记录阅读、代码与生活。",
    "author_name": "砚边",
    "author_bio": "写字的人。",
    "author_avatar": "",
    "footer_text": "© {year} 砚边 · 用 FastAPI 与 SQLite 手工打造",
    "about_md": (
        "# 关于\n\n"
        "这里是一个安静的角落，用来存放一些值得留下来的文字。\n\n"
        "## 关于这个站\n\n"
        "- 用 Markdown 写作，专注内容本身\n"
        "- 支持草稿、标签、归档与站内搜索\n"
        "- 评论先进入待审队列，由站长决定是否公开\n\n"
        "> 保持好奇，保持记录。\n"
    ),
    "site_repo_url": "https://github.com/flykhan/inkstone",
    "posts_per_page": "8",
    "post_order": "published",
    # 首页精选区策略：manual（作者手动标记）/ views（按阅读量自动取）/ off（不显示）。
    # 默认 manual 而不是 views：按阅读量自动排会把「最新一篇」以外的文章顶上去，
    # 而旧代码那种「最新一篇自动当精选」恰恰是这次要修掉的无语义行为 ——
    # 精选要么是作者手工标的，要么明确按阅读量排，不能「谁最新谁精选」。
    "featured_mode": "manual",
    # 精选区最多放几篇。默认 1 篇（原来首页 Hero 就是一篇的版式）。
    "featured_count": "1",
    "default_skin": "ink",
    "default_line_numbers": "0",
    # 正文字体：auto（跟随皮肤，即升级前那套行为）/ serif / sans / rounded /
    # mono（xzos 同款终端字体 GNU Unifont）/ pixel。默认 auto 而不是 mono：
    # 字体切换是给访客自己选的，作者没主动改之前不该悄悄换掉全站正文字形。
    "font_family": "auto",
    # 标签页（/tags）的默认显示方式：list（一行一个标签 + 文章数进度条）/
    # cloud（词云，字号按文章数量分档）。默认 list：老访客升级上来看到的就是
    # 原来那套，词云是给想要的人自己切的；访客在页头上点过之后，本地偏好会
    # 覆盖这里（清除本站数据或换设备后才回到这个默认值）。
    "tags_view": "list",
    "allow_comments": "1" if settings.allow_comments else "0",
    # 文章页是否显示评论区。默认 "1"：老站一直在显示评论区，升级后不该
    # 因为多了个开关就悄悄把评论藏起来 —— 「不显示」必须是作者主动选的。
    "show_comments": "1",
    # 宽屏正文宽度：narrow（窄栏，阅读节奏最稳）/ normal（默认）/ wide（宽栏，
    # 代码与表格多的文章更划算）。
    "layout_width": "normal",
    # 宽屏是否显示右侧章节（目录）侧栏。默认 "1"：长文有目录才好跳。
    "layout_toc": "1",
    # 是否启用 Vim 键绑定（j/k 翻页、g/G 首尾等）。默认 "0"：键位会抢走
    # 浏览器与输入框的按键，不开规矩更保险，想要的人自己在外观里打开。
    "vim_keys": "0",
}

WELCOME_MD = """\
# 你好，世界

欢迎来到 **砚边**——一个用 FastAPI + SQLite 手工搭起来的安静博客。

## 你能在这里做什么

- 用 Markdown 写文章，支持代码块、表格和引用
- 先把想法存成草稿，准备好了再发布
- 用标签、归档和搜索整理自己的文字
- 评论会先进入待审核队列，由你决定是否公开

## 一段示例代码

```python
def hello(name: str) -> str:
    return f"你好，{name}"
```

> 写作是整理思绪的方式。愿你在这里留下一些真实的东西。

## 下一步

1. 进入 `/admin` 登录后台（默认账号见 README）
2. 在「设置」里改掉站点标题、副标题和页脚
3. 写第一篇文章，然后把这篇示例删掉

— 砚边
"""

WELCOME_SUMMARY = (
    "欢迎来到砚边——一个用 FastAPI + SQLite 手工搭起来的安静博客。"
    "这里是一个起点，也是一份写作与排版能力的示例。"
)


@contextmanager
def get_conn():
    """每次请求一个短连接；WAL 模式下并发读写足够用。"""
    db_file = Path(settings.db_path).expanduser()
    db_file.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_file), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 15000")
        # WAL 下 synchronous=NORMAL 仍然不会丢已提交的事务，只是少了每次提交的 fsync：
        # 实测「浏览一篇写一次 views」从 10.9ms 降到 0.7ms 量级。
        con.execute("PRAGMA synchronous = NORMAL")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def connect() -> sqlite3.Connection:
    """给需要手动管理生命周期的地方使用（例如后台脚本）。"""
    db_file = Path(settings.db_path).expanduser()
    db_file.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_file), timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 5000")
    return con


def init_db() -> None:
    """幂等初始化：建表 + 补默认设置 + 首次创建管理员与示例文章。"""
    with get_conn() as con:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(SCHEMA)
        _migrate(con)
        _seed(con)


def _migrate(con: sqlite3.Connection) -> None:
    """轻量迁移：为旧数据库补齐新增列。"""
    columns = {row["name"] for row in con.execute("PRAGMA table_info(users)").fetchall()}
    if "session_version" not in columns:
        con.execute(
            "ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0"
        )
    if "must_change_password" not in columns:
        con.execute(
            "ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0"
        )

    # 老库没有 tz_offset：补列后历史文章保持 NULL，展示逻辑会退回站点时区。
    post_columns = {
        row["name"] for row in con.execute("PRAGMA table_info(posts)").fetchall()
    }
    if "tz_offset" not in post_columns:
        con.execute("ALTER TABLE posts ADD COLUMN tz_offset TEXT")
        logger.info("已为旧库补上 posts.tz_offset（历史文章的偏移保持 NULL）")

    # 精选标记：老库补列后所有文章 featured = 0，也就是「一篇都没有手动精选」。
    # 升级后首页精选区会空着，这是有意的：宁可空着，也不要再退回
    # 「最新一篇自动当精选」那个没有语义的行为（见 routes_public._index_page 的注释）。
    if "featured" not in post_columns:
        con.execute(
            "ALTER TABLE posts ADD COLUMN featured INTEGER NOT NULL DEFAULT 0"
        )
        logger.info("已为旧库补上 posts.featured（历史文章默认 0，精选区暂空）")

    # 手动精选的取数路径：status + featured 过滤后按发布时间倒序。
    # 必须放在补列之后：老库在 ALTER 之前是没有 featured 这一列的。
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_posts_featured "
        "ON posts (status, featured, published_at DESC)"
    )

    _backfill_post_tags(con)
    _normalize_timestamps(con)


def _normalize_timestamps(con: sqlite3.Connection) -> None:
    """把历史数据里的 ISO 时间统一成 UTC（Z 结尾）。

    旧版本写库时混用了 `+00:00` 与导入数据里的 `+08:00`，字典序排序会出错。
    这里只改表示、不改时刻，且幂等：已经是 Z 结尾的行会被跳过。
    """
    from .utils import to_utc_iso

    changed = 0
    for table, columns in (
        ("posts", ("published_at", "created_at", "updated_at")),
        ("comments", ("created_at",)),
    ):
        rows = con.execute(f"SELECT id, {', '.join(columns)} FROM {table}").fetchall()
        for row in rows:
            updates = {}
            for column in columns:
                value = row[column]
                if not value or str(value).endswith("Z"):
                    continue
                normalized = to_utc_iso(value)
                if normalized and normalized != value:
                    updates[column] = normalized
            if updates:
                assignments = ", ".join(f"{k} = ?" for k in updates)
                con.execute(
                    f"UPDATE {table} SET {assignments} WHERE id = ?",
                    (*updates.values(), row["id"]),
                )
                changed += 1
    if changed:
        logger.info("已把 %d 行历史时间统一为 UTC 表示", changed)


def _backfill_post_tags(con: sqlite3.Connection) -> None:
    """把 posts.tags 回填进 post_tags（旧库升级或历史数据修复）。

    只有在标签数量对不上时才重建，正常启动几乎没有开销。
    """
    rows = con.execute(
        "SELECT p.id AS id, p.tags AS tags, "
        "(SELECT COUNT(*) FROM post_tags t WHERE t.post_id = p.id) AS tag_count "
        "FROM posts p"
    ).fetchall()
    stale = [
        row
        for row in rows
        if int(row["tag_count"]) != len(_split_tags(row["tags"]))
    ]
    if not stale:
        return
    for row in stale:
        con.execute("DELETE FROM post_tags WHERE post_id = ?", (row["id"],))
        names = _split_tags(row["tags"])
        if names:
            con.executemany(
                "INSERT OR IGNORE INTO post_tags(post_id, tag) VALUES(?, ?)",
                [(int(row["id"]), name) for name in names],
            )


def _split_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [tag.strip() for tag in str(raw).split(",") if tag.strip()]


def _seed(con: sqlite3.Connection) -> None:
    for key, value in DEFAULT_SETTINGS.items():
        con.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (key, value)
        )

    if con.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 0:
        password = settings.admin_password
        generated = False
        if not password:
            # 安全默认：未配置 ADMIN_PASSWORD 时生成随机初始口令，并写入数据目录供查看。
            password = secrets.token_urlsafe(12)
            generated = True
        # 只有随机生成的初始密码才强制要求修改；显式配置了 ADMIN_PASSWORD 就视为
        # 作者已经想清楚要用这个密码，后台不再反复提示。
        con.execute(
            "INSERT INTO users(username, password_hash, must_change_password, created_at)"
            " VALUES(?, ?, ?, ?)",
            (
                settings.admin_username,
                hash_password(password),
                1 if generated else 0,
                utc_now_iso(),
            ),
        )
        logger.info("已创建管理员账号：%s", settings.admin_username)
        if generated:
            logger.warning(
                "未设置 ADMIN_PASSWORD，已生成随机初始密码：%s（请登录后立即修改）", password
            )
            try:
                password_file = (
                    pathlib.Path(settings.db_path).expanduser().parent
                    / "initial_admin_password.txt"
                )
                password_file.write_text(password + "\n", encoding="utf-8")
                os.chmod(password_file, 0o600)
            except OSError:
                pass

    if con.execute("SELECT COUNT(*) AS c FROM posts").fetchone()["c"] == 0:
        now = utc_now_iso()
        con.execute(
            "INSERT INTO posts(slug, title, summary, content_md, tags, status, views,"
            " created_at, updated_at, published_at, tz_offset)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "hello-world",
                "你好，世界",
                WELCOME_SUMMARY,
                WELCOME_MD,
                "随笔,公告",
                "published",
                0,
                now,
                now,
                now,
                site_offset_at(now),
            ),
        )
        logger.info("已写入示例文章 hello-world")
