-- 「砚边」博客系统 · SQLite 结构导出
-- 用法：sqlite3 data/blog.db < docs/schema.sql
-- 说明：应用启动时会自动建表（app/db.py 的 SCHEMA），本文件仅为阅读与手工初始化参考。

-- table: comments
CREATE TABLE comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id    INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    author     TEXT NOT NULL,
    email      TEXT NOT NULL DEFAULT '',
    content    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    ip         TEXT NOT NULL DEFAULT ''
);

-- table: post_tags
CREATE TABLE post_tags (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    tag     TEXT NOT NULL,
    PRIMARY KEY (post_id, tag)
);

-- table: posts
CREATE TABLE posts (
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
    tz_offset    TEXT
);

-- table: settings
CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- table: users
CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    session_version INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

-- index: idx_comments_post_status
CREATE INDEX idx_comments_post_status
    ON comments (post_id, status, created_at DESC);

-- index: idx_comments_status_created
CREATE INDEX idx_comments_status_created
    ON comments (status, created_at DESC);

-- index: idx_post_tags_tag
CREATE INDEX idx_post_tags_tag ON post_tags (tag, post_id);

-- index: idx_posts_status_published
CREATE INDEX idx_posts_status_published
    ON posts (status, published_at DESC);
