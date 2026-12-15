#!/usr/bin/env python3
"""时区偏移「记录 → 落库 → 回显」的断言（仅标准库，不依赖 pytest）。

覆盖六件事：
1. 偏移串归一：`+05:30` / `+0530` / `UTC-04:00` / 非法值
2. 从 ISO 时间串里取出「记录下来的偏移」（`Z` 记作 `+00:00`）
3. `format_with_recorded_offset()` / `offset_label()` 的回显结果
4. frontmatter 日期解析：带偏移的 ISO、`+0530`、RFC 2822、只写日期
5. 导入落库：`repo.save_post()` 同时写 UTC 与 `tz_offset`
6. 老库迁移：没有 `tz_offset` 列的旧库启动后补列、数据不变、可重复执行

用法：
    .venv/bin/python scripts/check_time.py
    .venv/bin/python scripts/check_time.py --verbose

退出码：0 全过，1 有失败。
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
# 测试库放在临时目录：不碰仓库里的 data/，也不依赖调用方当前目录。
WORKDIR = Path(tempfile.mkdtemp(prefix="inkstone-time-"))
os.environ["DB_PATH"] = str(WORKDIR / "blog.db")
os.environ["SITE_TZ"] = "Asia/Shanghai"
os.environ["ADMIN_PASSWORD"] = "time-check-pass"
os.environ.setdefault("SECRET_KEY", "time-check-secret")

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import db, frontmatter, repo  # noqa: E402
from app.utils import (  # noqa: E402
    format_with_recorded_offset,
    normalize_tz_offset,
    offset_label,
    recorded_offset_of,
    site_offset_at,
)

PASS = 0
FAIL = 0


def check(name: str, actual, expected) -> None:
    global PASS, FAIL
    if actual == expected:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}\n         期望：{expected!r}\n         实际：{actual!r}")


def section(title: str) -> None:
    print(f"\n== {title} ==")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="打印临时库路径等细节")
    args = parser.parse_args()
    if args.verbose:
        print(f"临时目录：{WORKDIR}")

    section("1. 偏移串归一")
    for raw, expected in (
        ("+05:30", "+05:30"),
        ("+0530", "+05:30"),
        ("UTC-04:00", "-04:00"),
        ("GMT+08:00", "+08:00"),
        ("-00:00", "+00:00"),
        ("+14:00", "+14:00"),
        ("+25:00", None),
        ("", None),
        ("不是偏移", None),
        (None, None),
    ):
        check(f"normalize_tz_offset({raw!r})", normalize_tz_offset(raw), expected)

    section("2. 从时间串里取原始偏移")
    check(
        "带 +05:30 的 ISO",
        recorded_offset_of("2021-03-05T10:00:00+05:30"),
        "+05:30",
    )
    check("Z 结尾记作 +00:00", recorded_offset_of("2021-03-05T04:30:00Z"), "+00:00")
    check("无偏移的日期串", recorded_offset_of("2021-03-05 10:00:00"), None)
    check("只有日期", recorded_offset_of("2021-03-05"), None)

    section("3. 回显：按记录偏移换算并标注")
    utc = "2021-03-05T04:30:00Z"
    check(
        "有 +05:30 记录 → 10:00",
        format_with_recorded_offset(utc, "+05:30"),
        "2021年03月05日 10:00",
    )
    check(
        "无记录 → 站点时区 12:30（旧行为）",
        format_with_recorded_offset(utc),
        "2021年03月05日 12:30",
    )
    check(
        "自定义格式串",
        format_with_recorded_offset(utc, "+05:30", "%Y-%m-%d %H:%M"),
        "2021-03-05 10:00",
    )
    check("偏移标注用记录值", offset_label(utc, "+05:30"), "UTC+05:30")
    check("偏移标注退回站点时区", offset_label(utc), "UTC+08:00")
    check("站点偏移在 2021 年仍是 +08:00", site_offset_at(utc), "+08:00")

    section("4. frontmatter 日期解析")
    for text, want_utc, want_offset in (
        ("2021-03-05T10:00:00+05:30", "2021-03-05T04:30:00+00:00", "+05:30"),
        ("2021-03-05 10:00 +0530", "2021-03-05T04:30:00+00:00", "+05:30"),
        ("Fri, 05 Mar 2021 10:00:00 +0530", "2021-03-05T04:30:00+00:00", "+05:30"),
        ("2021-03-05T10:00:00Z", "2021-03-05T10:00:00+00:00", "+00:00"),
        ("2021-03-05", "2021-03-04T16:00:00+00:00", None),
        ("2021-03-05 10:00", "2021-03-05T02:00:00+00:00", None),
    ):
        check(
            f"split_date_offset({text!r})",
            frontmatter.split_date_offset(text),
            (want_utc, want_offset),
        )

    # 走一遍真实的 YAML frontmatter：PyYAML 会把带偏移的时间解析成 datetime。
    data, _ = frontmatter.split_frontmatter(
        "---\ntitle: 偏移\ndate: 2021-03-05T10:00:00+05:30\n---\n正文\n"
    )
    check(
        "YAML frontmatter 取发布日期与偏移",
        frontmatter.extract_published_at_with_offset(data),
        ("2021-03-05T04:30:00+00:00", "+05:30"),
    )
    data, _ = frontmatter.split_frontmatter(
        "---\ntitle: 只有日期\ndate: 2021-03-05\n---\n正文\n"
    )
    check(
        "只写日期不记录偏移",
        frontmatter.extract_published_at_with_offset(data),
        ("2021-03-04T16:00:00+00:00", None),
    )

    section("5. 落库与取回")
    db.init_db()
    repo.save_post(
        post_id=None,
        title="偏移测试",
        slug="tz-offset-probe",
        summary="",
        tags="",
        content_md="正文",
        status="published",
        published_at="2021-03-05T10:00:00+05:30",
        tz_offset="+05:30",
    )
    post = repo.get_post_by_slug("tz-offset-probe")
    check("published_at 存 UTC", post["published_at"], "2021-03-05T04:30:00Z")
    check("tz_offset 原样保存", post["tz_offset"], "+05:30")
    check(
        "取回后按记录偏移回显",
        format_with_recorded_offset(post["published_at"], post["tz_offset"]),
        "2021年03月05日 10:00",
    )

    repo.save_post(
        post_id=None,
        title="站点时区文章",
        slug="site-offset-probe",
        summary="",
        tags="",
        content_md="正文",
        status="published",
        published_at="2022-01-02T10:00:00+08:00",
    )
    post = repo.get_post_by_slug("site-offset-probe")
    check("不传偏移时从原文取（+08:00）", post["tz_offset"], "+08:00")

    repo.save_post(
        post_id=None,
        title="只写日期",
        slug="date-only-probe",
        summary="",
        tags="",
        content_md="正文",
        status="published",
        published_at="2021-03-04T16:00:00+00:00",
        tz_offset=None,
    )
    post = repo.get_post_by_slug("date-only-probe")
    check("显式不记录偏移 → NULL", post["tz_offset"], None)

    section("6. 老库迁移（无 tz_offset 列）")
    old_path = WORKDIR / "legacy.db"
    legacy = sqlite3.connect(old_path)
    legacy.executescript(
        """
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
            published_at TEXT
        );
        """
    )
    legacy.execute(
        "INSERT INTO posts(slug, title, summary, content_md, tags, status, views,"
        " created_at, updated_at, published_at)"
        " VALUES(?, ?, '', '旧正文', '', 'published', 7, ?, ?, ?)",
        (
            "legacy-post",
            "旧文章",
            "2021-03-04T16:00:00Z",
            "2021-03-04T16:00:00Z",
            "2021-03-05T10:00:00+05:30",
        ),
    )
    legacy.commit()
    before = legacy.execute(
        "SELECT COUNT(*) FROM posts WHERE slug = 'legacy-post'"
    ).fetchone()[0]
    legacy.close()

    original_settings = db.settings
    db.settings = dataclasses.replace(db.settings, db_path=str(old_path))
    try:
        db.init_db()
        db.init_db()  # 第二次启动：迁移必须幂等
    finally:
        db.settings = original_settings

    migrated = sqlite3.connect(old_path)
    migrated.row_factory = sqlite3.Row
    columns = [row["name"] for row in migrated.execute("PRAGMA table_info(posts)")]
    check("迁移后存在 tz_offset 列", "tz_offset" in columns, True)
    check("重复启动不会加出第二列", columns.count("tz_offset"), 1)
    row = migrated.execute(
        "SELECT * FROM posts WHERE slug = 'legacy-post'"
    ).fetchone()
    check("旧数据仍在", row is not None and before, 1)
    check("标题未被改动", row["title"] if row else None, "旧文章")
    check("阅读数未被改动", row["views"] if row else None, 7)
    # 既有启动迁移会把 +05:30 的表示归一成 Z（只改表示不改时刻），偏移列不猜测。
    check("旧时间被归一为 UTC", row["published_at"] if row else None, "2021-03-05T04:30:00Z")
    check("旧数据 tz_offset 保持 NULL", row["tz_offset"] if row else None, None)
    migrated.close()

    print(f"\n共 {PASS + FAIL} 项：通过 {PASS}，失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())