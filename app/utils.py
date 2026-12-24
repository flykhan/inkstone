"""通用工具：时间、摘要、标签、Markdown 纯文本、flash 文案。"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from .config import settings

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
WORD_RE = re.compile(r"[A-Za-z0-9_]+")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utc_now_iso() -> str:
    """当前时间，统一用 Z 结尾的 UTC 表示（与历史数据的归一格式一致）。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def to_utc_iso(value) -> str:
    """把任意 ISO 时间串归一成 UTC（秒精度），无法解析时原样返回。

    站内排序、RSS 与归档都依赖「同一时区表示」；数据库里混着 +08:00 与 +00:00
    的字符串做字典序比较会排错序。
    """
    dt = parse_iso(value)
    if dt is None:
        return str(value) if value else ""
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def local_input_to_utc_iso(value: str) -> str | None:
    """把后台 datetime-local 输入（站点时区的本地时间）转成 UTC ISO（Z 结尾）。

    输入形如 2026-12-16T11:20；解析失败返回 None，由调用方决定回退。
    """
    text = (value or "").strip().replace(" ", "T")
    if not text:
        return None
    try:
        naive = datetime.fromisoformat(text)
    except ValueError:
        return None
    if naive.tzinfo is None:
        naive = naive.replace(tzinfo=settings.timezone)
    return naive.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# 未来发布时间的容差（秒）：判定与保存之间本来就有时间差，再加上机器时钟漂移，
# 这点误差不该被当成「填错了」。
FUTURE_GRACE_SECONDS = 120


def is_future(value, grace_seconds: int = FUTURE_GRACE_SECONDS) -> bool:
    """时间是否晚于当前时刻（含容差）；解析不出来时返回 False。

    本站没有「定时发布」，一个尚未到来的发布时间没有对应语义：文章会立刻公开，
    却显示成未来的日期；按时间排序时压住更新的文章；RSS / JSON-LD 里还会出现
    「修改时间早于发布时间」这种自相矛盾的数据。所以发布时间应当落在过去。
    """
    dt = parse_iso(value)
    if dt is None:
        return False
    return dt > datetime.now(timezone.utc) + timedelta(seconds=grace_seconds)


def parse_iso(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def format_date(value, fmt: str = "%Y年%m月%d日") -> str:
    """Jinja 过滤器：把 ISO 时间串按站点时区格式化。"""
    dt = parse_iso(value)
    if dt is None:
        return "" if not value else str(value)
    return dt.astimezone(settings.timezone).strftime(fmt)


# 偏移串的统一写法：`+05:30` / `-04:00`。`UTC+05:30`、`+0530` 这类变体只出现在输入侧。
_TZ_OFFSET_RE = re.compile(
    r"^\s*(?:UTC|GMT)?\s*([+-])(\d{1,2}):?(\d{2})\s*$", re.IGNORECASE
)


def _offset_text(total_minutes: int) -> str:
    """分钟数 → `±HH:MM`（`-00:00` 归一成 `+00:00`）。"""
    sign = "+" if total_minutes >= 0 else "-"
    hours, minutes = divmod(abs(total_minutes), 60)
    return f"{sign}{hours:02d}:{minutes:02d}"


def normalize_tz_offset(value) -> str | None:
    """把记录下来的偏移归一成 `±HH:MM`；空值或非法写法返回 None。

    数据库里只存这一种写法，页面上的 `UTC+05:30` 由 `offset_label()` 拼接。
    合法范围是 ±14:00（现实中最东的 UTC+14:00 到最西的 UTC-12:00 都覆盖得到）。
    """
    if value is None:
        return None
    match = _TZ_OFFSET_RE.match(str(value))
    if match is None:
        return None
    sign, hours, minutes = match.group(1), int(match.group(2)), int(match.group(3))
    if hours > 14 or minutes > 59:
        return None
    total_minutes = hours * 60 + minutes
    return _offset_text(-total_minutes if sign == "-" else total_minutes)


def tzinfo_from_offset(value) -> timezone | None:
    """`±HH:MM` → `timezone` 对象；没记录或写法非法时返回 None。"""
    offset = normalize_tz_offset(value)
    if offset is None:
        return None
    minutes = int(offset[1:3]) * 60 + int(offset[4:6])
    if offset[0] == "-":
        minutes = -minutes
    return timezone(timedelta(minutes=minutes))


def recorded_offset_of(value) -> str | None:
    """取出时间串里明确写下的偏移；`Z` 记作 `+00:00`，没写偏移返回 None。

    与 `parse_iso()` 的区别：解析不出时区时不会默认成 UTC，而是老实返回 None，
    这样调用方才能区分「作者写了 +05:30」和「作者什么都没写」。
    """
    if isinstance(value, datetime):
        dt: datetime | None = value
    elif value:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    else:
        return None
    offset = dt.utcoffset()
    if offset is None:
        return None
    return _offset_text(int(offset.total_seconds() // 60))


def site_offset_at(value=None) -> str:
    """站点时区在某一时刻的偏移（`+08:00`）；不传时刻就取当前。

    后台保存文章时「发布时间」按站点时区填写，所以记录下来的偏移就是它。
    """
    dt = parse_iso(value) or datetime.now(timezone.utc)
    offset = dt.astimezone(settings.timezone).utcoffset()
    if offset is None:
        return "+00:00"
    return _offset_text(int(offset.total_seconds() // 60))


def format_with_recorded_offset(
    value, tz_offset=None, fmt: str = "%Y年%m月%d日 %H:%M"
) -> str:
    """按「记录下来的偏移」格式化 UTC 时间串；没有记录时沿用站点时区。

    这是本次「导入文章保留原时区」的核心：有 `tz_offset` 就用它把 UTC 换算成本地
    时刻（例如 `+05:30` 的 04:30Z 显示为 10:00），不再用进程时区重算——后者会把
    一篇写于 `+05:30` 的文章伪装成 `+08:00`。
    """
    dt = parse_iso(value)
    if dt is None:
        return "" if not value else str(value)
    tz = tzinfo_from_offset(tz_offset) or settings.timezone
    return dt.astimezone(tz).strftime(fmt)


def offset_label(value, tz_offset=None) -> str:
    """`UTC+05:30` 形式的偏移标注：有记录用记录值，否则按站点时区重算。"""
    recorded = normalize_tz_offset(tz_offset)
    if recorded:
        return f"UTC{recorded}"
    dt = parse_iso(value)
    if dt is None:
        return ""
    offset = dt.astimezone(settings.timezone).utcoffset()
    if offset is None:
        return ""
    return "UTC" + _offset_text(int(offset.total_seconds() // 60))


def utc_offset_label(value) -> str:
    """Jinja 过滤器：给出该时刻在站点时区里的偏移量，例如 `UTC+08:00`。

    页面上的时间是按站点时区渲染的，读者未必在同一个时区；把偏移量标出来，
    免得把「05:27」误读成自己本地的时间。
    """
    return offset_label(value)


def local_year(value) -> int:
    dt = parse_iso(value)
    if dt is None:
        return 0
    return dt.astimezone(settings.timezone).year


def plain_text(markdown_text: str) -> str:
    """把 Markdown 粗略转成纯文本（用于摘要与字数统计）。"""
    if not markdown_text:
        return ""
    text = re.sub(r"```.*?```", " ", markdown_text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[*_~]+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def excerpt(text: str, length: int = 160) -> str:
    """纯文本截断；传入的 markdown 会先被转成纯文本。"""
    clean = plain_text(text)
    if len(clean) <= length:
        return clean
    return clean[:length].rstrip() + "…"


def reading_time(markdown_text: str) -> int:
    """估算阅读时长（分钟）：中文 350 字/分钟，英文 200 词/分钟。"""
    if not markdown_text:
        return 1
    cjk_chars = len(CJK_RE.findall(markdown_text))
    latin_words = len(WORD_RE.findall(CJK_RE.sub(" ", markdown_text)))
    minutes = math.ceil(cjk_chars / 350 + latin_words / 200)
    return max(1, minutes)


def slugify(value) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text[:80].strip("-")


def normalize_tags(raw) -> str:
    """逗号（含中文逗号/顿号）分隔 → 去空、去重、限长。"""
    if not raw:
        return ""
    parts = re.split(r"[,，、]", str(raw))
    seen: list[str] = []
    lowered: set[str] = set()
    for part in parts:
        tag = part.strip()[:30]
        if not tag:
            continue
        key = tag.lower()
        if key in lowered:
            continue
        lowered.add(key)
        seen.append(tag)
        if len(seen) >= 10:
            break
    return ",".join(seen)


def taglist(raw) -> list[str]:
    if not raw:
        return []
    return [tag.strip() for tag in str(raw).split(",") if tag.strip()]


_LEADING_H1_RE = re.compile(r"\A\s*#[ \t]+(?P<text>[^\n#][^\n]*)\n?")


def strip_leading_h1(markdown_text: str, title: str = "") -> str:
    """去掉正文开头那一行「与文章标题重复」的一级标题。

    职责已经收窄，只做一件事：**去重标题文字**。文章页顶部已经有
    `<h1 class="article__title">{{ post.title }}</h1>`，作者又在正文开头补一行
    `# 同一个标题` 时，页面上会把同一句话读两遍。

    标题的**层级**不归这里管了：`app/markdown_render.render_markdown()` 的
    `_normalize_headings()` 已经把正文里所有 h1 降级到 h2，页面上永远只有模板
    那一个 h1。两处分工写在各自 docstring 里，不要在这里再补结构处理。

    只有在开头这行与文章标题一致（或不传标题）时才删，避免误删作者真的想保留的
    小节标题——现在就算误删了层级也不会乱，但文字不能丢。
    """
    if not markdown_text:
        return markdown_text
    match = _LEADING_H1_RE.match(markdown_text)
    if not match:
        return markdown_text
    heading = match.group("text").strip()
    if title and heading.casefold() != str(title).strip().casefold():
        return markdown_text
    return markdown_text[match.end():]


def search_terms(query: str, limit: int = 6) -> list[str]:
    """把搜索串拆成去重后的关键词列表（空白分隔，最多 limit 个）。"""
    if not query:
        return []
    terms: list[str] = []
    seen: set[str] = set()
    for part in str(query).split():
        term = part.strip()[:30]
        key = term.casefold()
        if not term or key in seen:
            continue
        seen.add(key)
        terms.append(term)
        if len(terms) >= limit:
            break
    return terms


def snippet(summary: str, content_md: str, terms: list[str], width: int = 90) -> str:
    """搜索结果的上下文摘要：优先在正文里截取命中词前后的一段。

    没有命中（例如只命中标题）时退回清洗后的摘要。
    """
    text = plain_text(content_md)
    lowered = text.casefold()
    position = -1
    hit_length = 0
    for term in terms:
        found = lowered.find(term.casefold())
        if found != -1 and (position == -1 or found < position):
            position = found
            hit_length = len(term)
    if position == -1:
        return clean_summary(summary, width) or text[:width]

    start = max(0, position - width // 3)
    end = min(len(text), position + hit_length + width)
    # 尽量在标点处断开，避免半个词。
    if start > 0:
        for mark in ("。", "！", "？", "；", "\n", "，", " "):
            cut = text.find(mark, start, position)
            if cut != -1:
                start = cut + 1
                break
    piece = text[start:end].strip()
    if start > 0:
        piece = "…" + piece
    if end < len(text):
        piece = piece + "…"
    return piece


_WIKI_LINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\](?:\[\1\])?")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_HR_RE = re.compile(r"^[ \t]*([-*_=])(?:[ \t]*\1){2,}[ \t]*$", re.M)
_QUOTE_RE = re.compile(r"^[ \t]*>[ \t]?", re.M)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_EMPHASIS_RE = re.compile(r"[*_~`]+")


def clean_summary(text: str, length: int = 0) -> str:
    """把自动摘要里的 Markdown 残留清洗成适合展示的纯文本。

    用于首页卡片、文章导语、RSS description、OG/JSON-LD description；
    不修改数据库里的原始 summary，后台编辑仍看到原文。
    """
    if not text:
        return ""
    cleaned = str(text)
    cleaned = _WIKI_LINK_RE.sub(lambda m: m.group(2) or m.group(1), cleaned)
    cleaned = _MD_IMAGE_RE.sub(" ", cleaned)
    cleaned = _MD_LINK_RE.sub(r"\1", cleaned)
    cleaned = re.sub(r"\[([^\[\]]+)\]", r"\1", cleaned)  # 残留的单层方括号
    cleaned = _HR_RE.sub(" ", cleaned)
    cleaned = _QUOTE_RE.sub("", cleaned)
    cleaned = re.sub(r"(?:^|\s)>\s+", " ", cleaned)  # 行内引用符（如 “> 内容”）
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = _EMPHASIS_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = cleaned.lstrip(" -—–·*>|")
    if length and len(cleaned) > length:
        cleaned = cleaned[:length].rstrip() + "…"
    return cleaned


# 搜索结果摘要的常见上限是 155 字符（按字符数算，中文同样适用）；
# 页面 description、og:description、twitter:description 共用这一份文本。
DESCRIPTION_MAX = 155


def meta_description(text: str, length: int = DESCRIPTION_MAX) -> str:
    """把任意来源压成合规的页面描述：纯文本、无 Markdown/HTML 残留、长度可控。

    为什么统一在这里做：描述文本来自站点设置、作者简介、文章摘要与各页拼出来的
    句子，来源不同、质量不一。若不集中清洗，分享卡上可能冒出半个 <a> 标签，或者
    三处（meta / og / twitter）各截各的，同一页面出现三种描述。
    """
    cleaned = clean_summary(text or "")
    if len(cleaned) > length:
        # 省略号本身占一位，所以正文只取 length-1；rstrip 防止「词尾 + 空格 + …」。
        cleaned = cleaned[: length - 1].rstrip() + "…"
    return cleaned


def format_footer(text: str) -> str:
    year = datetime.now(settings.timezone).year
    return (text or "").replace("{year}", str(year))


def comment_email_valid(email: str) -> bool:
    return bool(EMAIL_RE.match(email))


OK_MESSAGES = {
    "saved": "文章已保存",
    "saved_future": "文章已保存；发布时间晚于当前时间，已按保存时刻记录",
    "deleted": "文章已删除",
    "published": "文章已发布",
    "unpublished": "已转为草稿",
    # 文章列表的精选星标：两个方向各给一句话，否则点下去只有页面刷新，
    # 看不出标记到底加上了还是摘掉了。
    "featured_set": "已设为精选",
    "featured_cleared": "已取消精选",
    "approved": "评论已通过，现已公开",
    "comment_deleted": "评论已删除",
    "settings_saved": "设置已保存",
    "password_changed": "密码已修改，下次登录请使用新密码",
    "login": "欢迎回来",
    "logged_out": "已退出登录",
    "comment": "评论已提交，审核通过后显示",
}

ERR_MESSAGES = {
    "notfound": "内容不存在或已被删除",
    "invalid": "表单填写有误，请检查后重试",
    "wrong_password": "当前密码不正确",
    "rate_limited": "操作过于频繁，请稍后再试",
    "comment_closed": "该文章已关闭评论",
    "comment_invalid": "评论内容不合法（昵称 1–60 字，内容 2–2000 字）",
    "forbidden": "没有权限执行该操作",
    "bad_request": "请求无效",
    "empty": "请填写完整信息",
}


def build_flash(ok_code, err_code) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    if ok_code and ok_code in OK_MESSAGES:
        messages.append({"kind": "ok", "text": OK_MESSAGES[ok_code]})
    if err_code and err_code in ERR_MESSAGES:
        messages.append({"kind": "err", "text": ERR_MESSAGES[err_code]})
    return messages

# 中文标点后是天然的可断行点。标题在窄版心里换行时，浏览器只认这些位置，
# 不会把「记录」「生活」这类词从中间劈开。
CJK_BREAK_AFTER = "。，、；：！？）】》」』”…"
CJK_ZWSP = "\u200b"


def cjk_breaks(text: str) -> str:
    """在中文标点后面插入零宽空格，配合 `word-break: keep-all` 控制换行点。

    只影响显式换行机会，不改变可见文本；`keep-all` 让 CJK 字符之间不断行，
    于是断行只会落在标点后。没有标点的长句靠 `overflow-wrap: anywhere` 兜底，
    不会溢出容器。
    """
    if not text:
        return text
    return "".join(ch + (CJK_ZWSP if ch in CJK_BREAK_AFTER else "") for ch in text)
