"""应用配置：全部来自环境变量，带安全缺省值。"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_DB_PATH = "./data/blog.db"
DEFAULT_SITE_URL = "http://localhost:8080"


def load_dotenv(path: str = ".env") -> None:
    """本地开发用：启动时读取仓库根目录的 .env（不覆盖已存在的环境变量）。

    容器里由 docker compose 的 env_file 负责，这里只是让 `make dev` 也能读到同一份配置。
    支持 KEY=VALUE、# 注释、成对的引号；不处理变量展开。
    """
    env_path = Path(path)
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, _, value = text.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv()


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def resolve_secret_key(db_path: str) -> str:
    """优先使用环境变量；否则生成并持久化到数据库同目录的 .secret_key。

    持久化可以保证容器重启后会话仍然有效。
    """
    configured = os.environ.get("SECRET_KEY", "").strip()
    if configured:
        return configured

    key_file = Path(db_path).expanduser().resolve().parent / ".secret_key"
    try:
        existing = key_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    except OSError:
        pass

    generated = secrets.token_hex(32)
    try:
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(generated + "\n", encoding="utf-8")
        os.chmod(key_file, 0o600)
    except OSError:
        # 只读文件系统等场景：退化为每次启动随机（会话不跨重启）
        pass
    return generated


@dataclass(frozen=True)
class Settings:
    db_path: str
    secret_key: str
    admin_username: str
    admin_password: str
    site_url: str
    site_tz: str
    allow_comments: bool
    cookie_secure: bool
    session_max_age: int
    trust_proxy: bool
    max_body_bytes: int
    max_import_bytes: int
    # 社交分享卡（/og/<slug>.png）：Pillow 与字体都是可选件，缺了就降级
    og_card_enabled: bool
    og_cache_dir: str
    og_font_path: str

    @property
    def timezone(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.site_tz)
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo("UTC")

    @property
    def site_url_base(self) -> str:
        return self.site_url.rstrip("/")


_DB_PATH = os.environ.get("DB_PATH", DEFAULT_DB_PATH)

settings = Settings(
    db_path=_DB_PATH,
    secret_key=resolve_secret_key(_DB_PATH),
    admin_username=os.environ.get("ADMIN_USERNAME", "admin").strip() or "admin",
    admin_password=os.environ.get("ADMIN_PASSWORD", "").strip(),
    site_url=os.environ.get("SITE_URL", DEFAULT_SITE_URL),
    site_tz=os.environ.get("SITE_TZ", "Asia/Shanghai"),
    allow_comments=_env_bool("ALLOW_COMMENTS", True),
    cookie_secure=_env_bool("COOKIE_SECURE", False),
    session_max_age=_env_int("SESSION_MAX_AGE", 604800),
    trust_proxy=_env_bool("TRUST_PROXY", False),
    max_body_bytes=_env_int("MAX_BODY_BYTES", 1_048_576),
    max_import_bytes=_env_int("MAX_IMPORT_BYTES", 26_214_400),
    # 默认开着：真缺 Pillow / 字体时路由自己会降级，不需要用户改配置
    og_card_enabled=_env_bool("OG_CARD", True),
    # 空 = 用数据库同目录的 og-cache（本地 data/og-cache，容器 /var/lib/inkstone/og-cache）
    og_cache_dir=os.environ.get("OG_CACHE_DIR", "").strip(),
    og_font_path=os.environ.get("OG_FONT_PATH", "").strip(),
)
