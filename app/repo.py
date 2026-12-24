"""数据访问层：文章、评论、设置、用户的全部 SQL 集中在这里。"""

from __future__ import annotations

import logging
import secrets
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta, timezone

from . import db
from .config import settings
from .utils import (
    excerpt,
    is_future,
    normalize_tags,
    normalize_tz_offset,
    parse_iso,
    plain_text,
    reading_time,
    recorded_offset_of,
    search_terms,
    site_offset_at,
    snippet,
    slugify,
    taglist,
    to_utc_iso,
    utc_now_iso,
    tzinfo_from_offset,
)

logger = logging.getLogger("inkstone.repo")

POST_STATUSES = ("draft", "published")

# 列表排序方式：值写到 settings.post_order，给后台「设置」页下拉用。
POST_ORDERS = {
    "published": "发布时间（新 → 旧）",
    "updated": "最近修改",
    "views": "阅读量",
    "heat": "热度（阅读量按发布天数衰减）",
}
DEFAULT_POST_ORDER = "published"
COMMENT_STATUSES = ("pending", "approved")

# 首页精选区策略：值写到 settings.featured_mode，后台「设置 → 内容 → 精选文章」用。
# manual = 作者手工标记（posts.featured = 1）；views = 按阅读量自动取；off = 不显示。
FEATURED_MODES = {
    "manual": "手动精选（在文章列表里点星标）",
    "views": "按阅读量（自动取最高的几篇）",
    "off": "不显示精选区",
}
DEFAULT_FEATURED_MODE = "manual"

# 精选篇数只给 1 / 2 / 3：再多首页第一屏就被精选区占满，
# 读者反而看不到「最新文章」列表的开头了。
FEATURED_COUNTS = ("1", "2", "3")
DEFAULT_FEATURED_COUNT = "1"


_MAX_SQLITE_INT = 9223372036854775807


def valid_id(value) -> bool:
    """SQLite INTEGER 主键范围校验，避免超大整数触发 OverflowError。"""
    return isinstance(value, int) and 0 < value <= _MAX_SQLITE_INT


def _post_dict(row: sqlite3.Row) -> dict:
    post = dict(row)
    post["reading_time"] = reading_time(post.get("content_md") or "")
    post["tag_list"] = taglist(post.get("tags") or "")
    return post


def _order_clause(order: str | None) -> str:
    """返回 ORDER BY 之后的排序子句（不含 ORDER BY 关键字本身）。

    时间列用 julianday() 比较：历史数据里混过 +08:00 与 +00:00 的字符串，
    直接按字符串排序会把不同时区的时间排错。julianday 能正确解析带偏移的 ISO 串。
    """
    mode = (order or "").strip().lower()
    if mode not in POST_ORDERS:
        mode = DEFAULT_POST_ORDER
    time_key = "julianday(COALESCE(published_at, created_at))"
    if mode == "updated":
        return f"julianday(updated_at) DESC, id DESC"
    if mode == "views":
        return "views DESC, id DESC"
    if mode == "heat":
        # 热度 = 阅读量 / (1 + 发布天数)：老文章要持续有阅读才压得住新文章
        return (
            "(CAST(views AS REAL) / (1.0 + MAX(0.0, julianday('now') - "
            f"{time_key}))) DESC, views DESC, id DESC"
        )
    return f"{time_key} DESC, id DESC"


def _current_order() -> str:
    return get_setting("post_order", DEFAULT_POST_ORDER) or DEFAULT_POST_ORDER


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _sync_tags(con: sqlite3.Connection, post_id: int, tags: str) -> None:
    """把文章的标签串同步进 post_tags 表（标签页查询走这张表，不再扫 posts）。"""
    names = taglist(tags)
    con.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
    if names:
        con.executemany(
            "INSERT OR IGNORE INTO post_tags(post_id, tag) VALUES(?, ?)",
            [(post_id, name) for name in names],
        )


# ---------------------------------------------------------------- 设置


# 设置表很小（十几行），但每个页面渲染都会读它。这里做进程内缓存：
# 写入时立即失效，另加 TTL 兜底，多进程部署下最多陈旧 SETTINGS_TTL 秒。
SETTINGS_TTL = 30.0
_settings_lock = threading.Lock()
_settings_cache: dict[str, str] = {}
_settings_cached_at = 0.0


def get_settings() -> dict[str, str]:
    global _settings_cache, _settings_cached_at
    now = time.monotonic()
    with _settings_lock:
        if _settings_cache and now - _settings_cached_at < SETTINGS_TTL:
            return dict(_settings_cache)
    with db.get_conn() as con:
        rows = con.execute("SELECT key, value FROM settings").fetchall()
    values = {row["key"]: row["value"] for row in rows}
    with _settings_lock:
        _settings_cache = values
        _settings_cached_at = now
    return dict(values)


def get_setting(key: str, default: str = "") -> str:
    return get_settings().get(key, default)


def invalidate_settings() -> None:
    global _settings_cache, _settings_cached_at
    with _settings_lock:
        _settings_cache = {}
        _settings_cached_at = 0.0


def update_settings(values: dict[str, str]) -> None:
    with db.get_conn() as con:
        con.executemany(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            list(values.items()),
        )
    invalidate_settings()


# ---------------------------------------------------------------- 文章：公共


def count_published() -> int:
    with db.get_conn() as con:
        return con.execute(
            "SELECT COUNT(*) AS c FROM posts WHERE status = 'published'"
        ).fetchone()["c"]


def total_views() -> int:
    """全站累计阅读量（不含草稿以外的统计口径，仅用于侧栏展示）。"""
    with db.get_conn() as con:
        return int(
            con.execute("SELECT COALESCE(SUM(views), 0) AS v FROM posts").fetchone()["v"]
        )


def list_published(
    limit: int, offset: int = 0, order: str | None = None
) -> list[dict]:
    """已发布文章列表；order 为空时跟随站点设置 post_order。"""
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT * FROM posts WHERE status = 'published' "
            f"ORDER BY {_order_clause(order if order is not None else _current_order())} "
            "LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [_post_dict(row) for row in rows]


def featured_mode() -> str:
    """当前精选策略；手改数据库写错值时回落到默认值（manual）。"""
    value = (get_setting("featured_mode", DEFAULT_FEATURED_MODE) or "").strip()
    return value if value in FEATURED_MODES else DEFAULT_FEATURED_MODE


def featured_limit() -> int:
    """精选区最多几篇（1–3）；非法值一律按 1 篇处理。"""
    raw = (get_setting("featured_count", DEFAULT_FEATURED_COUNT) or "").strip()
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return int(DEFAULT_FEATURED_COUNT)
    return value if str(value) in FEATURED_COUNTS else int(DEFAULT_FEATURED_COUNT)


def list_featured(limit: int) -> list[dict]:
    """手动精选：posts.featured = 1 的已发布文章，按发布时间倒序取前 limit 篇。

    排序键与列表页保持一致（julianday(COALESCE(published_at, created_at))）：
    历史数据里混过带 +08:00 偏移的 ISO 串，直接按字符串排序会把不同时区的时间排错。
    """
    limit = max(0, min(int(limit), 20))
    if limit == 0:
        return []
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT * FROM posts WHERE status = 'published' AND featured = 1 "
            "ORDER BY julianday(COALESCE(published_at, created_at)) DESC, id DESC "
            "LIMIT ?",
            (limit,),
        ).fetchall()
    return [_post_dict(row) for row in rows]


def list_top_viewed(limit: int) -> list[dict]:
    """按阅读量取前 limit 篇已发布文章（views 模式用）。

    阅读量相同时按发布时间倒序、再按 id 兜底，保证同一份数据每次排出来的顺序一样
    （首页带 ETag 缓存，顺序不稳定会让校验值无谓地变化）。
    """
    limit = max(0, min(int(limit), 20))
    if limit == 0:
        return []
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT * FROM posts WHERE status = 'published' "
            "ORDER BY views DESC, "
            "julianday(COALESCE(published_at, created_at)) DESC, id DESC "
            "LIMIT ?",
            (limit,),
        ).fetchall()
    return [_post_dict(row) for row in rows]


def set_featured(post_id: int, value: bool) -> bool:
    """把文章标记为精选 / 取消精选；文章不存在时返回 False。"""
    with db.get_conn() as con:
        cur = con.execute(
            "UPDATE posts SET featured = ? WHERE id = ?",
            (1 if value else 0, post_id),
        )
        return cur.rowcount > 0


def get_post_by_slug(slug: str) -> dict | None:
    with db.get_conn() as con:
        row = con.execute("SELECT * FROM posts WHERE slug = ?", (slug,)).fetchone()
    return _post_dict(row) if row else None


def increment_views(post_id: int) -> None:
    with db.get_conn() as con:
        con.execute("UPDATE posts SET views = views + 1 WHERE id = ?", (post_id,))


# ---------------------------------------------------------------- 文章：相邻 / 相关

_POST_BRIEF_SQL = (
    "SELECT id, slug, title, published_at, created_at, tz_offset FROM posts "
)
_ORDER_KEY_SQL = "COALESCE(published_at, created_at)"


def _post_brief(row: sqlite3.Row) -> dict:
    """相邻/相关文章只需要的最小字段（published_at 用 COALESCE 后的值）。"""
    return {
        "id": int(row["id"]),
        "slug": row["slug"],
        "title": row["title"],
        "published_at": row["published_at"] or row["created_at"],
        "tz_offset": row["tz_offset"],
    }


def get_adjacent_posts(post: dict | None) -> dict:
    """返回文章页的上一篇（更早）与下一篇（更新）。

    仅统计已发布文章，顺序键为 COALESCE(published_at, created_at)，同一时间按 id 兜底。
    """
    if not post:
        return {"prev": None, "next": None}
    post_id = int(post["id"])
    published = str(post.get("published_at") or post.get("created_at") or "")
    with db.get_conn() as con:
        prev_row = con.execute(
            _POST_BRIEF_SQL
            + "WHERE status = 'published' "
            f"AND ({_ORDER_KEY_SQL} < ? OR ({_ORDER_KEY_SQL} = ? AND id < ?)) "
            f"ORDER BY {_ORDER_KEY_SQL} DESC, id DESC LIMIT 1",
            (published, published, post_id),
        ).fetchone()
        next_row = con.execute(
            _POST_BRIEF_SQL
            + "WHERE status = 'published' "
            f"AND ({_ORDER_KEY_SQL} > ? OR ({_ORDER_KEY_SQL} = ? AND id > ?)) "
            f"ORDER BY {_ORDER_KEY_SQL} ASC, id ASC LIMIT 1",
            (published, published, post_id),
        ).fetchone()
    return {
        "prev": _post_brief(prev_row) if prev_row else None,
        "next": _post_brief(next_row) if next_row else None,
    }


def count_posts_by_tag(tag: str) -> int:
    with db.get_conn() as con:
        return con.execute(
            "SELECT COUNT(*) AS c FROM post_tags t "
            "JOIN posts p ON p.id = t.post_id "
            "WHERE p.status = 'published' AND t.tag = ?",
            (tag,),
        ).fetchone()["c"]


def list_posts_by_tag(
    tag: str, limit: int, offset: int = 0, order: str | None = None
) -> list[dict]:
    time_key = "julianday(COALESCE(p.published_at, p.created_at))"
    mode = (order if order is not None else _current_order()) or DEFAULT_POST_ORDER
    if mode == "updated":
        clause = "julianday(p.updated_at) DESC, p.id DESC"
    elif mode == "views":
        clause = "p.views DESC, p.id DESC"
    elif mode == "heat":
        clause = (
            "(CAST(p.views AS REAL) / (1.0 + MAX(0.0, julianday('now') - "
            f"{time_key}))) DESC, p.views DESC, p.id DESC"
        )
    else:
        clause = f"{time_key} DESC, p.id DESC"
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT p.* FROM posts p "
            "JOIN post_tags t ON t.post_id = p.id "
            "WHERE p.status = 'published' AND t.tag = ? "
            f"ORDER BY {clause} LIMIT ? OFFSET ?",
            (tag, limit, offset),
        ).fetchall()
    return [_post_dict(row) for row in rows]


def _search_clause(terms: list[str]) -> tuple[str, list[str]]:
    """把关键词拆成 AND 条件：每个词都要出现在标题 / 摘要 / 标签 / 正文之一。"""
    clauses = []
    params: list[str] = []
    for term in terms:
        pattern = f"%{_escape_like(term)}%"
        clauses.append(
            "(title LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\' "
            "OR tags LIKE ? ESCAPE '\\' OR content_md LIKE ? ESCAPE '\\')"
        )
        params.extend([pattern, pattern, pattern, pattern])
    return " AND ".join(clauses) or "1 = 0", params


def _search_rank_sql(terms: list[str]) -> tuple[str, list[str]]:
    """相关度排序：标题 > 摘要 > 标签 > 正文，命中词越多越靠前。"""
    parts = []
    params: list[str] = []
    for term in terms:
        pattern = f"%{_escape_like(term)}%"
        parts.append("(CASE WHEN title LIKE ? ESCAPE '\\' THEN 6 ELSE 0 END)")
        parts.append("(CASE WHEN summary LIKE ? ESCAPE '\\' THEN 3 ELSE 0 END)")
        parts.append("(CASE WHEN tags LIKE ? ESCAPE '\\' THEN 2 ELSE 0 END)")
        parts.append("(CASE WHEN content_md LIKE ? ESCAPE '\\' THEN 1 ELSE 0 END)")
        params.extend([pattern, pattern, pattern, pattern])
    return " + ".join(parts) or "0", params


def count_search_posts(query: str) -> int:
    terms = search_terms(query)
    if not terms:
        return 0
    where, params = _search_clause(terms)
    with db.get_conn() as con:
        return con.execute(
            "SELECT COUNT(*) AS c FROM posts WHERE status = 'published' AND " + where,
            params,
        ).fetchone()["c"]


def search_posts(query: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """多关键词 AND 搜索，按「标题 > 摘要 > 正文」加权排序。

    关键词以空白分隔，最多取 6 个；每个词都必须在标题/摘要/正文之一命中。
    返回的文章额外带 `snippet`（首个命中词附近的上下文）。
    """
    terms = search_terms(query)
    if not terms:
        return []
    where, where_params = _search_clause(terms)
    rank_sql, rank_params = _search_rank_sql(terms)
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT *, (" + rank_sql + ") AS match_score FROM posts "
            "WHERE status = 'published' AND " + where + " "
            "ORDER BY match_score DESC, "
            "COALESCE(published_at, created_at) DESC, id DESC LIMIT ? OFFSET ?",
            rank_params + where_params + [limit, offset],
        ).fetchall()
    posts = []
    for row in rows:
        post = _post_dict(row)
        post.pop("match_score", None)
        post["snippet"] = snippet(
            post.get("summary") or "", post.get("content_md") or "", terms
        )
        posts.append(post)
    return posts


def all_tags() -> list[dict]:
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT t.tag AS tag, COUNT(*) AS count FROM post_tags t "
            "JOIN posts p ON p.id = t.post_id "
            "WHERE p.status = 'published' GROUP BY t.tag"
        ).fetchall()
    return [
        {"name": name, "count": count}
        for name, count in sorted(
            ((row["tag"], row["count"]) for row in rows),
            key=lambda item: (-item[1], item[0]),
        )
    ]


def archive_groups() -> list[dict]:
    """按「年 → 月」聚合已发布文章，年份/月份降序、组内发布时间降序。

    返回 [{"year": int, "count": int, "months": [{"month": int, "count": int, "posts": [...]}]}]；
    排序键与列表页一致（COALESCE(published_at, created_at)），兼容无 published_at 的迁移数据。
    """
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT slug, title, published_at, created_at, tz_offset FROM posts "
            "WHERE status = 'published' "
            "ORDER BY COALESCE(published_at, created_at) DESC, id DESC"
        ).fetchall()

    groups: dict[int, dict[int, list[dict]]] = {}
    for row in rows:
        published_at = row["published_at"] or row["created_at"]
        dt = parse_iso(published_at)
        if dt is not None:
            # 归档的年/月按「记录下来的偏移」算：跨零点时不能拿站点时区重算。
            local = dt.astimezone(tzinfo_from_offset(row["tz_offset"]) or settings.timezone)
            year, month = local.year, local.month
        else:  # 极端脏数据：归入 0 年 0 月，保证模板仍可渲染
            year, month = 0, 0
        groups.setdefault(year, {}).setdefault(month, []).append(
            {
                "slug": row["slug"],
                "title": row["title"],
                "published_at": published_at,
                "tz_offset": row["tz_offset"],
            }
        )

    result: list[dict] = []
    for year in sorted(groups, reverse=True):
        months = groups[year]
        month_groups = [
            {"month": month, "count": len(months[month]), "posts": months[month]}
            for month in sorted(months, reverse=True)
        ]
        result.append(
            {
                "year": year,
                "count": sum(item["count"] for item in month_groups),
                "months": month_groups,
            }
        )
    return result


# ---------------------------------------------------------------- 关于页：贡献热力图

# GitHub 的贡献图固定 53 列（一年 52 周，加上首尾跨年多出来的那一周）。
# 默认的滚动窗口正好是 53 列：从「52 周前的那个周日」到今天所在的那一列。
CONTRIB_WEEKS = 53
CONTRIB_WEEKDAYS = 7
# 颜色只分 5 档（0 / 1 / 2 / 3 / 4+）。再细的梯度在 9px 见方的方块上肉眼分不出来，
# 只会让读者盯着图猜「这格到底比那格多几篇」；4 档足够表达「那天写了三篇」。
CONTRIB_MAX_LEVEL = 4


def activity_by_day() -> dict[str, int]:
    """已发布文章按「发布日」聚合，返回 {"2026-03-14": 2}。

    口径与 archive_groups() 对齐 —— 同一篇文章在归档页和贡献图里必须落在同一天，
    否则读者会把两处对不上的日期当成 bug 报过来：
      * 只算 status = 'published'：草稿是作者还没写完的东西，不算贡献；
        评论更不算 —— 那是读者写的，作者自己的贡献图里不该出现别人的字。
      * 日期字段用 published_at，为空时回落 created_at（兼容老库迁移数据）。
      * 时区：published_at 落库时统一成 UTC（`Z` 结尾，见 utils.to_utc_iso），
        直接切字符串前 10 位拿到的是 UTC 的日子 —— 北京时间凌晨发的文章会被算到
        前一天，图和归档页差一天。所以先按「记录下来的偏移」换算成本地时刻
        （导入的文章保留作者原时区），没记偏移的老数据再回落到站点时区。
    """
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT published_at, created_at, tz_offset FROM posts "
            "WHERE status = 'published'"
        ).fetchall()

    counts: dict[str, int] = {}
    for row in rows:
        dt = parse_iso(row["published_at"] or row["created_at"])
        if dt is None:  # 脏数据：宁可少一格，也不要让整页 500
            continue
        tz = tzinfo_from_offset(row["tz_offset"]) or settings.timezone
        key = dt.astimezone(tz).date().isoformat()
        counts[key] = counts.get(key, 0) + 1
    return counts


def _week_start(day: date) -> date:
    """离 day 最近（含当天）的周日。Python 里周一 = 0 … 周日 = 6。"""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def _week_end(day: date) -> date:
    """离 day 最近（含当天）的周六。"""
    return day + timedelta(days=(5 - day.weekday()) % 7)


def contribution_calendar(
    days: dict[str, int] | None = None,
    year: int | None = None,
    today: date | None = None,
) -> dict:
    """关于页贡献热力图的数据模型：53 列 × 7 行的方块、月份标签、年份列表。

    year=None 是 GitHub 的默认行为 —— 最近 52 周的滚动窗口（标题写「过去一年」）；
    给了年份就渲染那一年的 1 月 1 日到 12 月 31 日。year 不在数据里时回落到滚动
    窗口：与其给读者一张全空的图，不如给一张有内容的（比如有人手敲 ?year=1999）。
    """
    by_day = activity_by_day() if days is None else days
    today = today or datetime.now(settings.timezone).date()

    # 年份下拉：数据里出现过的年份 + 今年，新的在前。
    years = sorted(
        {int(key[:4]) for key in by_day if len(key) >= 4} | {today.year}, reverse=True
    )
    if year is not None and year not in years:
        year = None

    if year is None:
        # 滚动窗口：以「今天所在的列」为最后一列，往前数 53 列。
        last_col = _week_start(today)
        grid_start = last_col - timedelta(weeks=CONTRIB_WEEKS - 1)
        grid_end = last_col + timedelta(days=CONTRIB_WEEKDAYS - 1)
        window_start, window_end = grid_start, today
    else:
        window_start = date(year, 1, 1)
        window_end = date(year, 12, 31)
        # 网格总是「周日 → 周六」的整列，7 行才能对齐；窗口首尾多出来的几天
        # 用 blank 格子占位（不填色，也不给 title）。
        grid_start = _week_start(window_start)
        grid_end = _week_end(window_end)

    weeks: list[list[dict]] = []
    months: list[dict] = []
    total = 0
    column = 0
    week_start = grid_start
    while week_start <= grid_end:
        week: list[dict] = []
        for offset in range(CONTRIB_WEEKDAYS):
            day = week_start + timedelta(days=offset)
            count = by_day.get(day.isoformat(), 0)
            # blank：窗口外的补白格 + 今天之后的格子。GitHub 上这两种都是透明的，
            # 填了色会让「还没到的日子」看起来像写过东西。
            blank = day < window_start or day > window_end or day > today
            if not blank:
                total += count
            week.append(
                {
                    "date": day.isoformat(),
                    "count": count,
                    "level": min(count, CONTRIB_MAX_LEVEL),
                    "blank": blank,
                    "label": f"{day.year}年{day.month}月{day.day}日 · {count} 篇",
                }
            )
        # 月份标签：只在「这一列里包含某月 1 号」的那一列上方出现一次。
        # 每列都写月份会挤成一排分不清的字；只在 1 号所在列标注，读者扫一眼
        # 就能把列和月份对上 —— GitHub 就是这么做的。
        # 1 号必须落在窗口内：否则年份视图最右边那一列（含次年 1 月 1 日）
        # 会多出一个「1月」，看起来像这一年有 13 个月。
        for offset in range(CONTRIB_WEEKDAYS):
            day = week_start + timedelta(days=offset)
            if day.day == 1 and window_start <= day <= window_end:
                months.append({"col": column, "label": f"{day.month}月"})
                break
        weeks.append(week)
        week_start += timedelta(days=CONTRIB_WEEKDAYS)
        column += 1

    return {
        "weeks": weeks,
        "months": months,
        "total": total,
        "years": years,
        "year": year,
        "start": window_start.isoformat(),
        "end": window_end.isoformat(),
        "range_label": f"{window_start:%Y年%m月%d日} – {window_end:%Y年%m月%d日}",
    }


def _local_day_key(published_at, created_at, tz_offset) -> str | None:
    """把一条发布记录换算成「作者当地那天」的 YYYY-MM-DD；脏数据返回 None。

    为什么值得单独抽一个函数：activity_by_day()（贡献图上格子的数字）和
    posts_on_day()（点开某天列出来的文章）必须用同一套换算口径。两边只要差
    一天，读者就会看到「格子上写着 2 篇，点开只有 1 篇」—— 这种对不上的数字
    比干脆不做这个功能更伤信任。

    口径与 activity_by_day() 里那段内联换算一字不差（本次改动不许动它的现有
    代码，所以这里是同一份逻辑的镜像；改这边时请顺手核对那边）：
      * published_at 落库时统一成 UTC（`Z` 结尾，见 utils.to_utc_iso），
        直接切字符串前 10 位拿到的是 UTC 的日子 —— 北京时间凌晨发的文章会被
        算到前一天，图和归档页差一天；
      * 所以先按「记录下来的偏移」换算成本地时刻（导入的文章保留作者原时区），
        没记偏移的老数据再回落到站点时区。
    """
    dt = parse_iso(published_at or created_at)
    if dt is None:  # 脏数据：宁可少一格，也不要让整页 500
        return None
    tz = tzinfo_from_offset(tz_offset) or settings.timezone
    return dt.astimezone(tz).date().isoformat()


def posts_on_day(day: str) -> list[dict]:
    """某一天（YYYY-MM-DD，作者当地日期）发布的文章，按发布时刻倒序。

    给关于页「点热力图上的某一天，在下面列出那天的文章」用。日期口径与
    contribution_calendar() 走的是同一个 _local_day_key()，所以格子上写的
    「N 篇」和这里列出来的篇数必然对得上。

    为什么分两次查：content_md 是整篇文章的正文，而判断「哪篇落在这天」只需要
    三个时间字段。先按时间字段筛出当天那几篇，再只取这几篇的正文算阅读时长 ——
    否则每点一次格子就要把全站正文读进内存，文章多了以后这个接口会比整页渲染
    还慢。
    """
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT id, slug, title, tags, published_at, created_at, tz_offset "
            "FROM posts WHERE status = 'published'"
        ).fetchall()

        matched = [
            row
            for row in rows
            if _local_day_key(row["published_at"], row["created_at"], row["tz_offset"])
            == day
        ]
        if not matched:
            return []

        # 同一天多篇时按发布时刻倒序（新发的排前面），与归档页的读法一致。
        # 落库的 published_at 已被 to_utc_iso 统一成 Z 结尾的 UTC，字符串比较是
        # 安全的；万一老数据带着 +08:00 偏移，也只影响同一天内部的先后，不影响对错。
        matched.sort(
            key=lambda row: str(row["published_at"] or row["created_at"]), reverse=True
        )

        placeholders = ",".join("?" * len(matched))
        bodies = {
            item["id"]: item["content_md"]
            for item in con.execute(
                f"SELECT id, content_md FROM posts WHERE id IN ({placeholders})",
                [row["id"] for row in matched],
            )
        }

    return [
        {
            "slug": row["slug"],
            "title": row["title"],
            "reading_time": reading_time(bodies.get(row["id"]) or ""),
            "tags": taglist(row["tags"] or ""),
        }
        for row in matched
    ]


# ---------------------------------------------------------------- 文章：后台


def _unique_slug(con: sqlite3.Connection, base: str, exclude_id: int | None = None) -> str:
    base = base or "post"
    candidate = base
    suffix = 2
    while True:
        row = con.execute("SELECT id FROM posts WHERE slug = ?", (candidate,)).fetchone()
        if row is None or (exclude_id is not None and row["id"] == exclude_id):
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1
        if suffix > 1000:
            return f"{base}-{secrets.token_hex(3)}"


def _auto_slug(title: str, slug_input: str) -> str:
    return slugify(slug_input) or slugify(title) or ""


# 区分「调用方没传 tz_offset」与「明确传 None（这篇不记录偏移）」。
_UNSPECIFIED = object()


def _clamp_future_published_at(value: str | None, title: str, now: str) -> str | None:
    """把晚于当前时间的发布时间拉回当前时刻；不在未来时原样返回。

    本站没有定时发布，未来时间只会在前台显示成「还没发生」，并让排序、
    RSS 与结构化数据自相矛盾。这里在唯一的写库口收口，后台保存、Markdown
    导入与 import_post.py 都走这条路径，不会各写各的。
    """
    if not value or not is_future(value):
        return value
    logger.warning(
        "文章《%s》的发布时间 %s 晚于当前时间，已按 %s 保存", title, value, now
    )
    return now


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
    tz_offset=_UNSPECIFIED,
) -> int | None:
    """新建或更新文章，返回文章 id。

    published_at 用于导入场景保留原始发布时间；为空时回退到当前时间。
    晚于当前时间（容差 FUTURE_GRACE_SECONDS）的发布时间会被拉回当前时刻，
    因为本站没有定时发布——未来的发布时间只会让文章显示成「还没发生」。
    tz_offset 是「记录下来的原始 UTC 偏移」（`+05:30`）。导入与后台保存显式传入；
    不传时从 published_at 原文里取（演示数据写成 `+08:00` 会自动记下）；
    显式传 None 表示这篇没有可记录的偏移（例如 frontmatter 只写了日期）。
    """
    title = (title or "").strip()[:200]
    content_md = content_md or ""
    tags = normalize_tags(tags)
    summary = (summary or "").strip()[:500]
    if not summary:
        summary = excerpt(plain_text(content_md), 150)
    status = status if status in POST_STATUSES else "draft"
    raw_published_at = (published_at or "").strip() or None
    if tz_offset is _UNSPECIFIED:
        offset_specified = False
        offset_value = recorded_offset_of(raw_published_at) if raw_published_at else None
    else:
        offset_specified = True
        offset_value = normalize_tz_offset(tz_offset)
    now = utc_now_iso()
    explicit_published_at = (
        _clamp_future_published_at(to_utc_iso(raw_published_at), title, now)
        if raw_published_at
        else None
    )

    with db.get_conn() as con:
        if post_id:
            row = con.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
            if row is None:
                return None
            base = _auto_slug(title, slug) or f"post-{post_id}"
            new_slug = _unique_slug(con, base, exclude_id=post_id)
            if status == "published":
                # 历史数据里可能还留着未来时间（修复前导入的），编辑保存时一并纠正。
                effective_published_at = _clamp_future_published_at(
                    explicit_published_at or row["published_at"], title, now
                )
            else:
                effective_published_at = row["published_at"]
            if effective_published_at is None:
                effective_offset = None
            elif offset_specified:
                # 调用方明确给了偏移（导入的原始偏移 / 后台的站点时区）就以它为准。
                effective_offset = offset_value
            elif explicit_published_at:
                # 换了日期但没给偏移：按站点时区解释，和后台编辑器同一套规则。
                effective_offset = offset_value or site_offset_at(effective_published_at)
            else:
                # 只改标题或正文：原样保留这篇已经记录过的偏移。
                effective_offset = row["tz_offset"]
            con.execute(
                "UPDATE posts SET slug = ?, title = ?, summary = ?, content_md = ?, "
                "tags = ?, status = ?, updated_at = ?, published_at = ?, tz_offset = ? "
                "WHERE id = ?",
                (
                    new_slug,
                    title,
                    summary,
                    content_md,
                    tags,
                    status,
                    now,
                    effective_published_at,
                    effective_offset,
                    post_id,
                ),
            )
            _sync_tags(con, int(post_id), tags)
            return int(post_id)

        base = _auto_slug(title, slug) or (
            "post-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        )
        new_slug = _unique_slug(con, base)
        if status == "published":
            final_published_at = explicit_published_at or now
            if offset_specified:
                final_offset = offset_value
            elif explicit_published_at:
                # 带偏移的原文由 recorded_offset_of 取；没写偏移就按站点时区解释。
                final_offset = offset_value or site_offset_at(final_published_at)
            else:
                # 「用当前时间发布」：当前时间就是站点时区的本地时刻。
                final_offset = site_offset_at(now)
        else:
            final_published_at = None
            final_offset = None
        cur = con.execute(
            "INSERT INTO posts(slug, title, summary, content_md, tags, status, views,"
            " created_at, updated_at, published_at, tz_offset)"
            " VALUES(?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)",
            (
                new_slug,
                title,
                summary,
                content_md,
                tags,
                status,
                now,
                now,
                final_published_at,
                final_offset,
            ),
        )
        new_id = int(cur.lastrowid)
        _sync_tags(con, new_id, tags)
        return new_id


def get_post_by_id(post_id: int) -> dict | None:
    with db.get_conn() as con:
        row = con.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    return _post_dict(row) if row else None


def count_posts(status: str | None = None) -> int:
    with db.get_conn() as con:
        if status in POST_STATUSES:
            return con.execute(
                "SELECT COUNT(*) AS c FROM posts WHERE status = ?", (status,)
            ).fetchone()["c"]
        return con.execute("SELECT COUNT(*) AS c FROM posts").fetchone()["c"]


def list_posts(limit: int = 20, offset: int = 0, status: str | None = None) -> list[dict]:
    with db.get_conn() as con:
        if status in POST_STATUSES:
            rows = con.execute(
                "SELECT * FROM posts WHERE status = ? "
                "ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                (status, limit, offset),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM posts ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
    return [_post_dict(row) for row in rows]


def post_counts() -> dict[str, int]:
    with db.get_conn() as con:
        total = con.execute("SELECT COUNT(*) AS c FROM posts").fetchone()["c"]
        published = con.execute(
            "SELECT COUNT(*) AS c FROM posts WHERE status = 'published'"
        ).fetchone()["c"]
    return {"all": total, "published": published, "drafts": total - published}


def recent_posts(limit: int = 10, order: str | None = "updated") -> list[dict]:
    """后台「最近文章」：默认按修改时间，草稿与已发布都算。"""
    clause = _order_clause(order or "updated")
    with db.get_conn() as con:
        rows = con.execute(
            f"SELECT * FROM posts ORDER BY {clause} LIMIT ?", (limit,)
        ).fetchall()
    return [_post_dict(row) for row in rows]


def delete_post(post_id: int) -> bool:
    with db.get_conn() as con:
        cur = con.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        return cur.rowcount > 0


def toggle_post_status(post_id: int) -> str | None:
    with db.get_conn() as con:
        row = con.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return None
        new_status = "draft" if row["status"] == "published" else "published"
        now = utc_now_iso()
        published_at = _clamp_future_published_at(row["published_at"], row["title"], now)
        tz_offset = row["tz_offset"]
        if new_status == "published" and not published_at:
            published_at = now
            # 这一刻是站点时区的本地时间，记下偏移，回显时不再靠进程时区猜。
            tz_offset = site_offset_at(now)
        con.execute(
            "UPDATE posts SET status = ?, published_at = ?, tz_offset = ?, "
            "updated_at = ? WHERE id = ?",
            (new_status, published_at, tz_offset, now, post_id),
        )
        return new_status


# ---------------------------------------------------------------- 评论


def create_comment(
    post_id: int, author: str, email: str, content: str, ip: str = ""
) -> int:
    with db.get_conn() as con:
        cur = con.execute(
            "INSERT INTO comments(post_id, author, email, content, status, created_at, ip)"
            " VALUES(?, ?, ?, ?, 'pending', ?, ?)",
            (post_id, author, email, content, utc_now_iso(), ip),
        )
        return int(cur.lastrowid)


def list_approved_comments(post_id: int) -> list[dict]:
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT id, author, content, created_at FROM comments "
            "WHERE post_id = ? AND status = 'approved' ORDER BY created_at ASC, id ASC",
            (post_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def count_approved_comments(post_id: int) -> int:
    with db.get_conn() as con:
        return con.execute(
            "SELECT COUNT(*) AS c FROM comments WHERE post_id = ? AND status = 'approved'",
            (post_id,),
        ).fetchone()["c"]


def list_comments(status: str | None = None, limit: int = 20, offset: int = 0) -> list[dict]:
    sql = (
        "SELECT c.*, p.title AS post_title, p.slug AS post_slug "
        "FROM comments c JOIN posts p ON p.id = c.post_id "
    )
    params: tuple = ()
    if status in COMMENT_STATUSES:
        sql += "WHERE c.status = ? "
        params = (status,)
    sql += "ORDER BY c.created_at DESC, c.id DESC LIMIT ? OFFSET ?"
    with db.get_conn() as con:
        rows = con.execute(sql, params + (limit, offset)).fetchall()
    return [dict(row) for row in rows]


def count_comments(status: str | None = None) -> int:
    with db.get_conn() as con:
        if status in COMMENT_STATUSES:
            return con.execute(
                "SELECT COUNT(*) AS c FROM comments WHERE status = ?", (status,)
            ).fetchone()["c"]
        return con.execute("SELECT COUNT(*) AS c FROM comments").fetchone()["c"]


def comment_counts() -> dict[str, int]:
    with db.get_conn() as con:
        pending = con.execute(
            "SELECT COUNT(*) AS c FROM comments WHERE status = 'pending'"
        ).fetchone()["c"]
        approved = con.execute(
            "SELECT COUNT(*) AS c FROM comments WHERE status = 'approved'"
        ).fetchone()["c"]
    return {"pending": pending, "approved": approved}


def set_comment_status(comment_id: int, status: str) -> bool:
    if status not in COMMENT_STATUSES:
        return False
    with db.get_conn() as con:
        cur = con.execute(
            "UPDATE comments SET status = ? WHERE id = ?", (status, comment_id)
        )
        return cur.rowcount > 0


def delete_comment(comment_id: int) -> bool:
    with db.get_conn() as con:
        cur = con.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
        return cur.rowcount > 0


def recent_comments(limit: int = 5) -> list[dict]:
    with db.get_conn() as con:
        rows = con.execute(
            "SELECT c.*, p.title AS post_title, p.slug AS post_slug "
            "FROM comments c JOIN posts p ON p.id = c.post_id "
            "ORDER BY c.created_at DESC, c.id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------- 统计 / 用户


def dashboard_stats() -> dict[str, int]:
    with db.get_conn() as con:
        published = con.execute(
            "SELECT COUNT(*) AS c FROM posts WHERE status = 'published'"
        ).fetchone()["c"]
        drafts = con.execute(
            "SELECT COUNT(*) AS c FROM posts WHERE status = 'draft'"
        ).fetchone()["c"]
        views = con.execute("SELECT COALESCE(SUM(views), 0) AS v FROM posts").fetchone()["v"]
        comments_pending = con.execute(
            "SELECT COUNT(*) AS c FROM comments WHERE status = 'pending'"
        ).fetchone()["c"]
        comments_total = con.execute("SELECT COUNT(*) AS c FROM comments").fetchone()["c"]
    return {
        "published": published,
        "drafts": drafts,
        "views": views,
        "comments_pending": comments_pending,
        "comments_total": comments_total,
    }


def get_user_by_username(username: str) -> dict | None:
    with db.get_conn() as con:
        row = con.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id: int) -> dict | None:
    with db.get_conn() as con:
        row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def update_user_password(user_id: int, password_hash: str) -> int | None:
    """更新密码，清除首次改密标记并递增会话版本（使旧会话立即失效）。"""
    with db.get_conn() as con:
        cur = con.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 0, "
            "session_version = session_version + 1 WHERE id = ?",
            (password_hash, user_id),
        )
        if cur.rowcount == 0:
            return None
        row = con.execute(
            "SELECT session_version FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return int(row["session_version"]) if row else None
