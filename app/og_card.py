"""文章社交分享卡（og:image）渲染与磁盘缓存。

设计取舍
--------
* **Pillow 是可选依赖**：模块顶层不 import PIL，只有真正要画图时才加载；
  Pillow 缺失 / 字体缺失 / 缓存目录不可写时，`available()` 返回 False，
  路由回 404、模板不输出卡片地址——整站照常工作。
* **渲染不联网、不做外部进程调用**：只在进程内用 Pillow 画字和几何图形。
* **磁盘缓存按「slug + 更新时间」失效**：文件名是这几项的哈希，文章改一次
  自然换一个文件，旧文件由 `_prune_cache()` 按 mtime 清理。
* **字体可配置**：`OG_FONT_PATH` 显式指定；不指定时先用仓库自带的子集字体
  （`app/static/fonts/og-title.otf`），再回落到本机常见中文字体，都没有就降级。
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from .config import settings
from .utils import format_date

logger = logging.getLogger("inkstone.og")

# 卡片规格：1200×630 是 Facebook / Twitter / 微信 都认的 1.91:1
CARD_WIDTH = 1200
CARD_HEIGHT = 630

# 视觉参数变化（改版式）时 +1，让旧缓存自然失效
CACHE_VERSION = 1

# 缓存文件最长保留 180 天；每 10 分钟最多清理一次
CACHE_MAX_AGE = 180 * 24 * 3600
PRUNE_INTERVAL = 600

# 配色取自 app/static/style.css 的 :root token（纸 / 墨 / 朱）
PAPER = "#fbf9f5"
INK = "#1a1815"
INK_2 = "#47423a"
MUTED = "#6f685c"
LINE = "#e9e2d6"
ACCENT = "#b34527"

MARGIN = 88

# 仓库自带的字体（子集化后的标题字体）；缺失时再找本机字体
BUNDLED_FONT = Path(__file__).resolve().parent / "static" / "fonts" / "og-title.otf"

# 本机常见中文字体：只用于开发机 / 未打进字体的发行包，找不到就降级
SYSTEM_FONTS = (
    "/usr/share/fonts/google-noto-serif-cjk-vf-fonts/NotoSerifCJK-VF.ttc",
    "/usr/share/fonts/google-noto-sans-cjk-vf-fonts/NotoSansCJK-VF.ttc",
    "/usr/share/fonts/wqy-microhei-fonts/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "C:/Windows/Fonts/msyh.ttc",
)

_lock = threading.Lock()
_last_prune = 0.0
_state: dict[str, object] = {"checked": False, "ok": False, "font": None}


# ---------------------------------------------------------------- 可用性


def _resolve_font() -> str | None:
    """按「显式配置 → 仓库自带 → 本机常见字体」的顺序找一份能用的字体。"""
    configured = (settings.og_font_path or "").strip()
    if configured:
        path = Path(configured).expanduser()
        if path.is_file():
            return str(path)
        logger.warning("OG_FONT_PATH 指向的字体不存在：%s", configured)
    if BUNDLED_FONT.is_file():
        return str(BUNDLED_FONT)
    for candidate in SYSTEM_FONTS:
        if Path(candidate).is_file():
            return candidate
    return None


def available() -> bool:
    """Pillow 与字体是否都就绪。结果缓存，避免每个请求都去 stat 字体文件。"""
    if not settings.og_card_enabled:
        return False
    with _lock:
        if _state["checked"]:
            return bool(_state["ok"])
        _state["checked"] = True
        try:
            import PIL  # noqa: F401  仅探测，真正 import 在 _load_font 里
        except Exception as exc:  # pragma: no cover - 只在缺 Pillow 时触发
            logger.warning("未安装 Pillow（%s），社交分享卡已降级为默认图。", exc)
            _state["ok"] = False
            return False
        font = _resolve_font()
        if not font:
            logger.warning(
                "找不到中文字体（可用 OG_FONT_PATH 指定），社交分享卡已降级为默认图。"
            )
            _state["ok"] = False
            return False
        _state["font"] = font
        _state["ok"] = True
        return True


def font_path() -> str | None:
    """当前选用的字体路径；未就绪时为 None。"""
    if not available():
        return None
    return _state["font"]  # type: ignore[return-value]


# ---------------------------------------------------------------- 缓存


def cache_dir() -> Path:
    configured = (settings.og_cache_dir or "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path(settings.db_path).expanduser().resolve().parent / "og-cache"


def repo_site_title() -> str:
    # 延迟 import：避免 og_card ↔ repo 的循环依赖（repo 不依赖本模块，安全）
    from . import repo

    return repo.get_setting("site_title", "砚边")


def fingerprint(post: dict) -> str:
    """缓存指纹：slug + 更新时间 + 标题 + 站点名 + 页脚域名 + 版式版本。

    域名也算在内：同一个库换了 `SITE_URL`（从测试域名切到生产域名），
    页脚那行字会变，缓存键必须跟着变，否则拿到旧图。
    """
    raw = "\x00".join(
        [
            str(CACHE_VERSION),
            str(post.get("slug") or ""),
            str(post.get("updated_at") or ""),
            str(post.get("title") or ""),
            str(repo_site_title()),
            _card_host(settings.site_url),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cache_stamp(post: dict) -> str:
    """短版本戳（16 位），直接挂在 `?v=` 上做浏览器缓存穿透。"""
    return fingerprint(post)[:16]


def cache_file(post: dict) -> Path:
    return cache_dir() / f"{fingerprint(post)[:24]}.png"


def _prune_cache(directory: Path) -> None:
    """按 mtime 清理过期缓存；失败只记日志，不影响出图。"""
    global _last_prune
    now = time.time()
    with _lock:
        if now - _last_prune < PRUNE_INTERVAL:
            return
        _last_prune = now
    cutoff = now - CACHE_MAX_AGE
    try:
        for item in directory.iterdir():
            if item.suffix == ".png" and item.stat().st_mtime < cutoff:
                item.unlink(missing_ok=True)
    except OSError:
        logger.debug("清理分享卡缓存失败（忽略）", exc_info=True)


# ---------------------------------------------------------------- 绘制


def _load_font(size: int, bold: bool = False):
    """加载字体，返回 (font, 描边宽度)。

    可变字体（Noto CJK VF）直接取 600 字重；静态字体没有字重轴，用 1px 描边
    冒充半粗——大字号下这点描边正好补上中文字体的粗细层次，不会糊。
    """
    from PIL import ImageFont

    path = font_path()
    if path is None:
        raise RuntimeError("分享卡字体未就绪")
    index = 0
    if path.endswith(".ttc"):
        # Noto CJK VF 的 .ttc 里第 3 个 face 是简体中文（JP/KR/SC/TC/HK）
        index = 2
    font = ImageFont.truetype(path, size, index=index)
    if not bold:
        return font, 0
    try:
        font.set_variation_by_axes([600])
        return font, 0
    except Exception:
        return font, 1  # 静态字体：用描边加粗


# 这些 ASCII 字符算「单词内部」，不在这里断开——否则 "sitemap" 会被劈成 "s"+"itemap"。
_WORD_CHARS = frozenset("-+.'_@/#&%=")

# 中文排版禁则：这两类字符不能出现在行的开头 / 结尾。
# 做法是把它们和相邻的排版单元「粘」成一个 token（见 _glue_kinsoku），
# 折行时自然不会从中间断开——比「先切再回头修」稳，不会牵出超宽行。
_NO_LINE_START = frozenset(
    "，。、；：！？）］｝〕〉》」』】〗…‥—～·%,.;:!?)]}"
    "”’·〞々〟∶"
)
_NO_LINE_END = frozenset("（［｛〔〈《「『【〖“‘([{〝")


def _wrap_tokens(text: str) -> list[str]:
    """切成折行用的最小单元：英文/数字整词一个 token，中日韩逐字一个 token，
    空格作为可断点保留成一个 token。"""
    tokens: list[str] = []
    word = ""
    for char in text:
        if char.isascii() and (char.isalnum() or char in _WORD_CHARS):
            word += char
            continue
        if word:
            tokens.append(word)
            word = ""
        tokens.append(" " if char.isspace() else char)
    if word:
        tokens.append(word)
    return tokens


def _glue_kinsoku(tokens: list[str]) -> list[str]:
    """按中文排版禁则把 token 粘成更大的排版单元。

    * 避头（行首禁则）：`，。、；：！？）】…` 等不能起行，粘到前一个单元上；
    * 避尾（行尾禁则）：`（【「` 等不能收行，连同后一个单元一起粘。

    粘完之后贪心折行就自动满足禁则，不需要事后回头修——回头挪字会把下一行
    顶宽，反而要再修一次。
    """
    glued: list[str] = []
    index = 0
    total = len(tokens)
    while index < total:
        unit = tokens[index]
        index += 1
        # 避头：后随的闭合标点并进来（中间的空格也一起吞掉，避免行首出现空格）
        while index < total:
            nxt = tokens[index]
            if nxt == " ":
                # 空格后面紧跟避头标点时才并，否则空格仍留作断点
                if index + 1 < total and tokens[index + 1] in _NO_LINE_START:
                    unit += nxt
                    index += 1
                    continue
                break
            if nxt in _NO_LINE_START:
                unit += nxt
                index += 1
                continue
            break
        # 避尾：单元末尾是开启标点时，把后面的内容一起粘上（最多 3 个，防跑飞）
        guard = 0
        while index < total and unit.rstrip() and unit.rstrip()[-1] in _NO_LINE_END:
            unit += tokens[index]
            index += 1
            guard += 1
            if guard >= 3:
                break
        glued.append(unit)
    return glued


def _greedy_lines(draw, tokens: list[str], font, width: int) -> list[str]:
    """按给定宽度贪心排布，返回排好的行。token 已经是禁则粘过的单元。"""
    lines: list[str] = []
    current = ""
    for token in tokens:
        if token == " ":
            if current and not current.endswith(" "):
                current += " "
            continue
        if draw.textlength((current + token).rstrip(), font=font) <= width:
            current += token
            continue
        if current.strip():
            lines.append(current.rstrip())
            current = ""
        if draw.textlength(token, font=font) <= width:
            current = token
            continue
        # 单个单词就超宽：只能逐字断
        for char in token:
            if draw.textlength(current + char, font=font) <= width or not current:
                current += char
            else:
                lines.append(current)
                current = char
    if current.strip():
        lines.append(current.rstrip())
    return lines


def _balance_lines(draw, tokens: list[str], font, max_width: int, line_count: int) -> list[str]:
    """行数不变的前提下把行排匀，避免「第二行只剩五个字」的孤行。

    做法：按 100%、94%、88%… 的可用宽度各排一遍，只要行数没变多就留下，
    评分取「最窄那行尽量宽」。中文标题两行时最常见的就是这种尾巴，排匀之后
    观感差很多；行数变了说明宽度压太狠，直接停。
    """
    best: list[str] | None = None
    best_fill = -1.0
    for factor in (1.0, 0.94, 0.88, 0.82, 0.76, 0.70, 0.64, 0.58):
        width = max(1, int(max_width * factor))
        candidate = _greedy_lines(draw, tokens, font, width)
        if len(candidate) != line_count:
            continue
        fill = min(draw.textlength(line, font=font) for line in candidate)
        if fill > best_fill:
            best, best_fill = candidate, fill
    return best or _greedy_lines(draw, tokens, font, max_width)


def _wrap(draw, text: str, font, max_width: int, max_lines: int) -> list[str]:
    """按像素宽度折行；超出 max_lines 时在末行加省略号。

    中文没有词边界，逐字走；英文单词整体不拆（真的比整行还宽时才逐字劈开）。
    折行单元已经按禁则粘过（见 _glue_kinsoku），所以行首不会出现 `，。、`，
    行尾不会出现 `（《「`。
    """
    text = " ".join((text or "").split())
    if not text:
        return []
    tokens = _glue_kinsoku(_wrap_tokens(text))
    lines = _greedy_lines(draw, tokens, font, max_width)
    if 1 < len(lines) <= max_lines:
        # 行数够用，才有资格谈排匀（截断标题优先保证信息量）
        lines = _balance_lines(draw, tokens, font, max_width, len(lines))
    lines = _fix_orphan_marks(draw, lines, font, max_width)
    if len(lines) <= max_lines:
        return lines

    # 行数用尽：截断末行并加省略号
    lines = lines[:max_lines]
    last = lines[-1].rstrip()
    while last and draw.textlength(last + "…", font=font) > max_width:
        last = last[:-1]
    # 别把英文单词截成半截（"sitem…"）：退回最近的 ASCII 词边界
    while last and last[-1].isascii() and last[-1].isalnum():
        last = last[:-1]
    lines[-1] = last.rstrip() + "…"
    return lines


def _fix_orphan_marks(draw, lines: list[str], font, max_width: int) -> list[str]:
    """兜底：粘单元之外仍可能出现「行首标点」（超宽单词被逐字劈开时）。

    能把标点并回上一行就并（并完不超宽才并），否则把上一行末字挪下来，
    最多修 3 轮。正常标题走不到这里——这是给病态输入留的后路。
    """
    lines = [line for line in (item.strip() for item in lines) if line]
    for _ in range(3):
        changed = False
        for index in range(1, len(lines)):
            head = lines[index][0]
            if head not in _NO_LINE_START:
                continue
            merged = lines[index - 1] + head
            if draw.textlength(merged, font=font) <= max_width:
                lines[index - 1] = merged
                lines[index] = lines[index][1:].lstrip()
                changed = True
                break
            if len(lines[index - 1]) > 1:
                tail = lines[index - 1][-1]
                lines[index - 1] = lines[index - 1][:-1].rstrip()
                lines[index] = tail + lines[index]
                changed = True
                break
        for index in range(len(lines) - 1):
            tail = lines[index][-1]
            if tail not in _NO_LINE_END:
                continue
            merged = lines[index] + lines[index + 1]
            if draw.textlength(merged, font=font) <= max_width:
                lines[index] = merged
                lines[index + 1] = ""
                changed = True
                break
            lines[index + 1] = lines[index][-1] + lines[index + 1]
            lines[index] = lines[index][:-1].rstrip()
            changed = True
            break
        lines = [line for line in lines if line]
        if not changed:
            break
    return lines


def _card_host(url: str) -> str:
    """卡片页脚印的域名：只印对外看得懂的裸域名。

    回环地址、内网 IP、带非标准端口的调试地址一律不印——`127.0.0.1:8202`
    这种东西印在分享卡上是纯噪声，生产域名（如 `flykhan.com`）才印。
    """
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return ""
    host = (parts.hostname or "").strip().lower()
    if not host or host == "localhost" or host.endswith(".local"):
        return ""
    try:
        ipaddress.ip_address(host)
        return ""  # IPv4/IPv6 字面量：测试机或内网，不印
    except ValueError:
        pass
    if parts.port and parts.port not in (80, 443):
        return ""
    return host


def _title_layout(title: str) -> tuple[int, int]:
    """按标题长度选字号与行高：长标题缩小字号，最多 3 行。"""
    length = len(" ".join((title or "").split()))
    if length <= 16:
        return 82, 104
    if length <= 30:
        return 68, 88
    return 56, 72


def _seal(draw, text: str) -> None:
    """左上角朱砂印章：圆角方块 + 白色首字，和站头的 .brand__seal 同源。"""
    size = 76
    radius = 13  # 17% 圆角，与 favicon / 站头印章一致
    draw.rounded_rectangle(
        (MARGIN, 72, MARGIN + size, 72 + size), radius=radius, fill=ACCENT
    )
    glyph = (text or "砚")[0]
    font, _ = _load_font(42)
    box = draw.textbbox((0, 0), glyph, font=font)
    x = MARGIN + (size - (box[2] - box[0])) / 2 - box[0]
    y = 72 + (size - (box[3] - box[1])) / 2 - box[1]
    draw.text((x, y), glyph, font=font, fill="#ffffff")


def _draw_card(title: str, site_title: str, subtitle: str, byline: str, host: str):
    """画一张 1200×630 的卡片，返回 PIL.Image。"""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (CARD_WIDTH, CARD_HEIGHT), PAPER)
    draw = ImageDraw.Draw(image)

    # 页眉：印章 + 站名 + 副标题
    _seal(draw, site_title)
    name_font, name_stroke = _load_font(34, bold=True)
    draw.text(
        (MARGIN + 76 + 24, 84),
        site_title,
        font=name_font,
        fill=INK,
        stroke_width=name_stroke,
        stroke_fill=INK,
    )
    if subtitle:
        sub_font, _ = _load_font(22)
        draw.text((MARGIN + 76 + 24, 128), subtitle, font=sub_font, fill=MUTED)

    # 发丝线
    draw.line((MARGIN, 204, CARD_WIDTH - MARGIN, 204), fill=LINE, width=2)

    # 标题：最多 3 行，超出加省略号
    size, line_height = _title_layout(title)
    title_font, title_stroke = _load_font(size, bold=True)
    max_width = CARD_WIDTH - MARGIN * 2
    lines = _wrap(draw, title, title_font, max_width, 3)
    y = 244
    for line in lines:
        draw.text(
            (MARGIN, y),
            line,
            font=title_font,
            fill=INK,
            stroke_width=title_stroke,
            stroke_fill=INK,
        )
        y += line_height

    # 页脚：朱色短线 + 作者/日期 + 域名
    rule_y = min(y + 34, 500)
    draw.rectangle((MARGIN, rule_y, MARGIN + 56, rule_y + 5), fill=ACCENT)

    foot_y = rule_y + 26
    byline_font, _ = _load_font(26)
    draw.text((MARGIN, foot_y), byline, font=byline_font, fill=INK_2)
    if host:
        host_font, _ = _load_font(22)
        width = draw.textlength(host, font=host_font)
        draw.text(
            (CARD_WIDTH - MARGIN - width, foot_y + 4), host, font=host_font, fill=MUTED
        )
    return image


def render(post: dict, site: dict) -> bytes:
    """渲染一张卡片并返回 PNG 字节（不写缓存）。"""
    site_title = (site.get("site_title") or "砚边").strip()
    subtitle = (site.get("site_subtitle") or "").strip()
    author = (site.get("author_name") or "").strip()
    date_text = format_date(post.get("published_at") or post.get("created_at"))
    byline = " · ".join([part for part in (author, date_text) if part])
    host = _card_host(settings.site_url)

    image = _draw_card(
        title=post.get("title") or "",
        site_title=site_title,
        subtitle=subtitle,
        byline=byline,
        host=host,
    )

    import io

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


# ---------------------------------------------------------------- 对外接口


def card_for(post: dict, site: dict) -> bytes:
    """取卡片：命中磁盘缓存直接返回，否则渲染 + 原子写入。"""
    path = cache_file(post)
    try:
        return path.read_bytes()
    except OSError:
        pass

    data = render(post, site)

    directory = path.parent
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(directory), prefix=".og-", suffix=".png")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        _prune_cache(directory)
    except OSError:
        # 只读文件系统 / 目录不可写：照样返回图片，只是下次还要重算
        logger.warning("分享卡缓存写入失败（目录 %s）", directory, exc_info=True)
    return data
