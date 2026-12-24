#!/usr/bin/env python3
"""把「砚边」整站导出成一套纯静态文件，托管到 GitHub Pages 当在线演示站。

为什么需要它
------------
站点是服务端渲染的：模板里全是 `/post/xxx`、`/static/style.css` 这样的
**根相对**路径，CSS 里有 `url("/static/fonts/...")`，JS 里有
`fetch("/api/search?q=")`。而 GitHub Pages 的 project site 挂在
`https://<user>.github.io/<repo>/` 下 —— 多一层 `/inkstone` 前缀，
直接丢上去所有链接都会 404。

这个脚本自己起一个 uvicorn（用独立的演示库，不碰 data/blog.db），把整站
爬下来，逐处给站内绝对路径加上 `--base-path` 前缀，再关掉服务。产物是
一套可以直接交给 Pages 的静态文件。

用法
----
    python scripts/build_pages.py --out site
    python scripts/build_pages.py --out site --base-path /inkstone
    python scripts/build_pages.py --out site --port 8099 --keep-server   # 调试

退出码 0 表示导出成功且坏链检查通过；有坏链 / 缺资源时非 0 并打印清单。

依赖
----
beautifulsoup4 —— 构建期工具，**不进 requirements.txt**（生产镜像用不到）。
Pillow 是可选的：装了会顺带下载真分享卡（/og/<slug>.png），没装文章页的
og:image 会退回正文首图，两种都能正常导出。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover - 构建机没装 bs4
    sys.exit("需要 beautifulsoup4：pip install beautifulsoup4（构建期依赖，不在 requirements.txt 里）")

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent

# 线上地址：写进 SITE_URL 后，canonical / og:url / sitemap / feed 全都自动指向它，
# 不需要在导出产物里再做一次「绝对 URL → 带前缀」的替换。
SITE_URL = "https://flykhan.github.io/inkstone"

DEFAULT_BASE_PATH = "/inkstone"
DEFAULT_OUT = "site"
DEFAULT_PORT = 8099
DEFAULT_DEMO_DIR = Path("/tmp/inkstone-pages")

# 演示站账号：只为让 seed_demo 能建库，导出产物里不会出现它。
DEMO_ADMIN_PASSWORD = "demo12345"

USER_AGENT = "inkstone-build-pages/1.0 (+https://github.com/flykhan/inkstone)"

# 这几个路径的产物名不能按通用规则推：404 页要叫 404.html（Pages 的约定），
# 后台登录页是静态展示页，放在站点根下而不是 admin/ 目录里。
SPECIAL_OUTPUTS = {
    "/admin/login": "admin-login.html",
    "/nonexistent-404": "404.html",
}

# 主动爬的种子页面。其余页面（文章 / 标签 / 分页）从这些页面的链接里 BFS 出来。
# feed / sitemap / robots / manifest 不在任务清单里，但每个页面 <head> 都链到
# feed.xml、feed.json、manifest.webmanifest —— 不导出它们坏链检查就过不去。
SEED_PAGES = (
    "/",
    "/archive",
    "/tags",
    "/about",
    "/search",
    "/admin/login",
    "/nonexistent-404",
    "/feed.xml",
    "/feed.json",
    "/sitemap.xml",
    "/robots.txt",
    "/manifest.webmanifest",
)

# 后缀白名单：只有这些后缀才当「文件」，否则一律当目录页（`.../index.html`）。
# 不用「最后一段有没有点」来判断 —— 标签叫 Node.js 时会被误判成文件。
FILE_EXTS = {
    ".xml", ".json", ".txt", ".webmanifest", ".html", ".md",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".avif",
    ".css", ".js", ".map", ".woff", ".woff2", ".otf", ".ttf", ".pdf",
}

# 这些前缀下的路径是「附件」而不是「页面」：整目录下载，不做页面发现。
ASSET_PREFIXES = ("/static/", "/uploads/", "/og/")

# 站内 JS 里可能出现的根相对路径字面量。只认这几个首段，避免误伤
# `"//cdn.example.com/x"` 之外的普通字符串（比如 `"/apiary"` 这种）。
JS_PATH_RE = re.compile(
    r"""(?P<quote>["'])(?P<path>/(?:api|static|uploads|post|tag|search|admin"""
    r"""|archive|tags|about|page)(?=[/"'?#]|$))"""
)

# CSS 里的 url("/static/...")。只匹配以 / 开头的 —— data: URI 天然不匹配，
# 不会被误改写（那是最容易踩的坑）。
CSS_URL_RE = re.compile(r"""url\(\s*(?P<quote>["']?)(?P<url>/[^)"']*)(?P=quote)\s*\)""")

# XML / JSON / webmanifest 里的引号包裹路径：`src="/uploads/x.svg"`、`"start_url":"/"`。
QUOTED_PATH_RE = re.compile(r"""(?P<quote>["'])(?P<path>/(?!/)[^"']*)(?P=quote)""")

# robots.txt 的 Allow / Disallow 行：路径不带引号，得单独处理。
ROBOTS_LINE_RE = re.compile(r"^(?P<key>Allow|Disallow):\s*(?P<path>/\S*)\s*$")


# ---------------------------------------------------------------------------
# 搜索 shim：静态站没有后端，用客户端检索顶替 /api/search
# ---------------------------------------------------------------------------

SHIM_JS = r"""/* 砚边 · 静态演示站搜索 shim（构建期由 scripts/build_pages.py 注入）
 *
 * 静态站没有后端，/api/search 不存在。这里拦住 app.js 发出的
 * fetch("<BASE>/api/search?q=...")，改从同目录的 search-index.json 里做
 * 客户端匹配，返回与后端同构的 JSON：
 *   {query, total, results:[{title,slug,summary,snippet,published_at,
 *                            reading_time,tags,cover_url}]}
 *
 * 匹配与排序规则对齐 app/repo.py 的 search_posts()：
 * 关键词按空白切分、最多 6 个、AND 语义；标题 6 分 > 摘要 3 分 > 标签 2 分
 * > 正文 1 分；结果最多 20 条，total 是全部命中数。
 */
(function () {
  "use strict";
  var BASE = "<BASE>";
  var API = BASE + "/api/search";
  var INDEX_URL = BASE + "/search-index.json";
  var MAX_RESULTS = 20;
  var MAX_TERMS = 6;
  var SNIPPET_WIDTH = 90;

  var indexPromise = null;

  function loadIndex() {
    if (!indexPromise) {
      indexPromise = window.fetch(INDEX_URL, { headers: { Accept: "application/json" } })
        .then(function (response) {
          if (!response.ok) {
            throw new Error("search index " + response.status);
          }
          return response.json();
        });
    }
    return indexPromise;
  }

  function splitTerms(query) {
    var terms = [];
    var seen = {};
    var parts = String(query || "").split(/\s+/);
    for (var i = 0; i < parts.length && terms.length < MAX_TERMS; i++) {
      var term = parts[i].slice(0, 30);
      var key = term.toLowerCase();
      if (!term || seen[key]) {
        continue;
      }
      seen[key] = true;
      terms.push(term);
    }
    return terms;
  }

  function makeSnippet(text, summary, terms) {
    var lowered = text.toLowerCase();
    var position = -1;
    var hitLength = 0;
    for (var i = 0; i < terms.length; i++) {
      var found = lowered.indexOf(terms[i].toLowerCase());
      if (found !== -1 && (position === -1 || found < position)) {
        position = found;
        hitLength = terms[i].length;
      }
    }
    if (position === -1) {
      return (summary || "").slice(0, SNIPPET_WIDTH) || text.slice(0, SNIPPET_WIDTH);
    }
    var start = Math.max(0, position - Math.floor(SNIPPET_WIDTH / 3));
    var end = Math.min(text.length, position + hitLength + SNIPPET_WIDTH);
    if (start > 0) {
      var marks = ["。", "！", "？", "；", "\n", "，", " "];
      for (var m = 0; m < marks.length; m++) {
        var cut = text.indexOf(marks[m], start);
        if (cut !== -1 && cut < position) {
          start = cut + 1;
          break;
        }
      }
    }
    var piece = text.slice(start, end).replace(/^\s+|\s+$/g, "");
    if (start > 0) {
      piece = "…" + piece;
    }
    if (end < text.length) {
      piece = piece + "…";
    }
    return piece;
  }

  function search(posts, query) {
    var terms = splitTerms(query);
    if (!terms.length) {
      return { query: "", total: 0, results: [] };
    }
    var hits = [];
    for (var i = 0; i < posts.length; i++) {
      var post = posts[i];
      var title = String(post.title || "").toLowerCase();
      var summary = String(post.summary || "").toLowerCase();
      var tags = String(post.tags || "").toLowerCase();
      var text = String(post.text || "").toLowerCase();
      var score = 0;
      var matched = true;
      for (var j = 0; j < terms.length; j++) {
        var term = terms[j].toLowerCase();
        var part = 0;
        if (title.indexOf(term) !== -1) { part += 6; }
        if (summary.indexOf(term) !== -1) { part += 3; }
        if (tags.indexOf(term) !== -1) { part += 2; }
        if (text.indexOf(term) !== -1) { part += 1; }
        if (!part) {
          matched = false;
          break;
        }
        score += part;
      }
      if (matched) {
        hits.push({ post: post, score: score });
      }
    }
    hits.sort(function (a, b) {
      if (b.score !== a.score) {
        return b.score - a.score;
      }
      var left = a.post.published_at || "";
      var right = b.post.published_at || "";
      if (left === right) {
        return 0;
      }
      return left < right ? 1 : -1;
    });
    var results = hits.slice(0, MAX_RESULTS).map(function (hit) {
      var post = hit.post;
      return {
        title: post.title,
        slug: post.slug,
        summary: post.summary,
        snippet: makeSnippet(String(post.text || ""), post.summary || "", terms),
        published_at: post.published_at,
        reading_time: post.reading_time,
        tags: post.tags,
        cover_url: post.cover_url
      };
    });
    return { query: query, total: hits.length, results: results };
  }

  // 拦截 fetch：只接管搜索接口，其它请求原样透传给原生 fetch。
  // 第二种写法（"/api/search" 开头）是兜底：万一某个版本的 app.js 还没带前缀。
  if (typeof window.fetch === "function") {
    var nativeFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      var url = typeof input === "string" ? input : (input && input.url) || "";
      if (url.indexOf(API) !== 0 && url.indexOf("/api/search") !== 0) {
        return nativeFetch(input, init);
      }
      var query = "";
      var mark = url.indexOf("?");
      if (mark !== -1 && typeof URLSearchParams === "function") {
        query = new URLSearchParams(url.slice(mark + 1)).get("q") || "";
      }
      return loadIndex().then(function (index) {
        var payload = search((index && index.posts) || [], query);
        return {
          ok: true,
          status: 200,
          headers: { get: function () { return "application/json"; } },
          json: function () { return Promise.resolve(payload); }
        };
      });
    };
  }

  // /search?q=xxx 直接落地时补跑一次检索。静态页是按「没有查询串」渲染的，
  // 输入框的 value 是空的 —— 查询串只在 URL 里，得自己读出来填回去。
  // 不补这一段的话，命令面板回车跳到 /search?q=... 会看到空结果。
  function autoRun() {
    var input = document.getElementById("search-q");
    var form = document.querySelector("form[data-instant-search]");
    if (!input || !form) {
      return;
    }
    if (!input.value) {
      var query = "";
      try {
        query = new URLSearchParams(window.location.search).get("q") || "";
      } catch (error) {
        query = "";
      }
      if (!query) {
        return;
      }
      input.value = query;
    }
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", autoRun);
  } else {
    autoRun();
  }
})();
"""


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def log(message: str = "") -> None:
    print(message, flush=True)


def human_size(num_bytes: int) -> str:
    """把字节数写成 K / M 的形式，用在最后的体积汇总里。"""
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


def normalize_base_path(raw: str) -> str:
    """把 `--base-path` 归一成「以 / 开头、不以 / 结尾」的形式；根部署返回空串。"""
    text = (raw or "").strip()
    if not text or text == "/":
        return ""
    if not text.startswith("/"):
        text = "/" + text
    return text.rstrip("/")


def local_rel_path(url_path: str) -> str:
    """把站内路径映射成 site/ 下的相对文件路径。

    规则：有后缀白名单里的后缀 → 就是那个文件；否则当目录页 → `.../index.html`。
    这样 `/post/x` 在 Pages 上会 301 到 `/post/x/` 然后正常出页。
    """
    special = SPECIAL_OUTPUTS.get(url_path)
    if special:
        return special
    path = urllib.parse.unquote(url_path)
    if path.endswith("/"):
        path += "index.html"
    elif Path(path).suffix.lower() not in FILE_EXTS:
        path += "/index.html"
    return path.lstrip("/")


def resolve_local(url: str, out_dir: Path, base_path: str) -> Path:
    """把产物里的站内 URL 还原成 site/ 下的文件路径（坏链检查用）。"""
    path = url.split("#", 1)[0].split("?", 1)[0]
    if base_path and path.startswith(base_path):
        path = path[len(base_path):]
    path = urllib.parse.unquote(path)
    if path in ("", "/"):
        path = "/index.html"
    elif path.endswith("/"):
        path += "index.html"
    elif Path(path).suffix.lower() not in FILE_EXTS:
        path += "/index.html"
    return out_dir / path.lstrip("/")


def http_get(url: str, timeout: float = 20.0) -> tuple[int, str, bytes]:
    """取一个 URL，返回 (状态码, Content-Type, 响应体)。4xx/5xx 也当正常返回。"""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read()


# ---------------------------------------------------------------------------
# URL 改写
# ---------------------------------------------------------------------------


class UrlRewriter:
    """给站内根相对路径加 base-path 前缀，并统计改写处数。"""

    def __init__(self, base_path: str) -> None:
        self.base_path = base_path
        self.counts: Counter[str] = Counter()

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def _already_prefixed(self, value: str) -> bool:
        base = self.base_path
        return (
            value == base
            or value.startswith(base + "/")
            or value.startswith(base + "?")
            or value.startswith(base + "#")
        )

    def path(self, value: str, kind: str = "html 属性") -> str:
        """改写单个路径。非站内路径（绝对 URL / 协议相对 / data:）原样返回。"""
        if not self.base_path:
            return value
        if not value.startswith("/") or value.startswith("//"):
            return value
        if self._already_prefixed(value):
            return value
        self.counts[kind] += 1
        return self.base_path + value

    def srcset(self, value: str) -> str:
        """srcset 是「URL 描述符, URL 描述符」的列表，只改每一段的第一个 token。"""
        parts: list[str] = []
        for chunk in value.split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            bits = chunk.split(None, 1)
            bits[0] = self.path(bits[0], kind="srcset")
            parts.append(" ".join(bits))
        return ", ".join(parts)

    def css_text(self, text: str) -> str:
        """改写 CSS 里的 url("/static/...")。data: URI 不会被匹配到。"""

        def repl(match: re.Match[str]) -> str:
            url = match.group("url")
            if not self.base_path or self._already_prefixed(url):
                return match.group(0)
            self.counts["css url()"] += 1
            quote = match.group("quote")
            return f"url({quote}{self.base_path}{url}{quote})"

        return CSS_URL_RE.sub(repl, text)

    def js_text(self, text: str) -> str:
        """改写 JS 字符串字面量里的站内路径："/post/" → "/inkstone/post/"。"""

        def repl(match: re.Match[str]) -> str:
            path = match.group("path")
            if not self.base_path or self._already_prefixed(path):
                return match.group(0)
            self.counts["js 字面量"] += 1
            return f"{match.group('quote')}{self.base_path}{path}"

        return JS_PATH_RE.sub(repl, text)

    def quoted_text(self, text: str) -> str:
        """改写 XML / JSON / webmanifest 里被引号包住的站内路径。"""

        def repl(match: re.Match[str]) -> str:
            path = match.group("path")
            if not self.base_path or self._already_prefixed(path):
                return match.group(0)
            self.counts["feed/manifest"] += 1
            return f"{match.group('quote')}{self.base_path}{path}{match.group('quote')}"

        return QUOTED_PATH_RE.sub(repl, text)

    def robots_text(self, text: str) -> str:
        """robots.txt 的 Allow / Disallow 路径不带引号，按行处理。"""
        lines: list[str] = []
        for line in text.splitlines():
            match = ROBOTS_LINE_RE.match(line)
            if match and self.base_path:
                path = match.group("path")
                if not self._already_prefixed(path):
                    self.counts["robots.txt"] += 1
                    path = self.base_path + path
                line = f"{match.group('key')}: {path}"
            lines.append(line)
        result = "\n".join(lines)
        if text.endswith("\n"):
            result += "\n"
        return result


def make_notice(soup: BeautifulSoup, text: str):
    """造一个 `.notice` 提示块，替换掉静态站里不可能工作的表单。"""
    node = soup.new_tag("div")
    node["class"] = "notice"
    node["role"] = "status"
    node.string = text
    return node


def neutralize_forms(soup: BeautifulSoup) -> int:
    """把 POST 到后端的表单换成提示：静态站没有后端，点了只会 404。

    涉及两个：文章页的评论表单（POST /post/<slug>/comment）与后台登录页
    （POST /admin/login）。搜索表单是 GET，静态站能接住，不动它。
    """
    replaced = 0
    for form in soup.find_all("form"):
        action = form.get("action") or ""
        if action.endswith("/comment"):
            form.replace_with(make_notice(soup, "这是静态演示站，评论功能不可用。"))
            replaced += 1
        elif action.endswith("/admin/login"):
            form.replace_with(make_notice(soup, "这是静态演示站，后台登录不可用。"))
            replaced += 1
    return replaced


def rewrite_html(text: str, rewriter: UrlRewriter, shim: str) -> str:
    """改写一页 HTML：属性 / srcset / style / 内联样式与脚本，再注入搜索 shim。"""
    soup = BeautifulSoup(text, "html.parser")

    for tag in soup.find_all(True):
        for name in list(tag.attrs):
            value = tag.attrs[name]
            if isinstance(value, list) or not isinstance(value, str):
                continue
            if name == "srcset":
                new_value = rewriter.srcset(value)
            elif name == "style":
                new_value = rewriter.css_text(value)
            else:
                new_value = rewriter.path(value)
            if new_value != value:
                tag.attrs[name] = new_value

    for style in soup.find_all("style"):
        if style.string:
            style.string = rewriter.css_text(style.string)

    for script in soup.find_all("script"):
        if script.get("src"):
            continue
        if (script.get("type") or "").lower() == "application/ld+json":
            continue
        if script.string:
            script.string = rewriter.js_text(script.string)

    neutralize_forms(soup)

    html = soup.decode()
    if shim and "</head>" in html:
        html = html.replace("</head>", shim + "</head>", 1)
    return html


def discover_links(soup: BeautifulSoup) -> set[str]:
    """从一页 HTML 里收集站内路径（含绝对地址形态的站内 URL）。"""
    raw: set[str] = set()
    for tag in soup.find_all(True):
        for name in ("href", "src", "poster"):
            value = tag.get(name)
            if isinstance(value, str):
                raw.add(value)
        if tag.name == "form":
            # 只有 GET 表单才是「点得开的页面」；POST 表单指向后端接口
            # （/post/<slug>/comment、/admin/login），静态站没有后端，不爬。
            if (tag.get("method") or "get").lower() == "get":
                action = tag.get("action")
                if isinstance(action, str):
                    raw.add(action)
        srcset = tag.get("srcset")
        if isinstance(srcset, str):
            for chunk in srcset.split(","):
                chunk = chunk.strip()
                if chunk:
                    raw.add(chunk.split()[0])
        if tag.name == "meta":
            value = tag.get("content")
            if isinstance(value, str):
                raw.add(value)

    paths: set[str] = set()
    for value in raw:
        value = value.strip()
        if not value:
            continue
        if value.startswith(SITE_URL):
            value = value[len(SITE_URL):] or "/"
        if not value.startswith("/") or value.startswith("//"):
            continue
        path = value.split("#", 1)[0].split("?", 1)[0]
        if path:
            paths.add(path)
    return paths


# ---------------------------------------------------------------------------
# 本地服务
# ---------------------------------------------------------------------------


def port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def wait_for_server(base_url: str, process: subprocess.Popen, timeout: float = 45.0) -> None:
    """轮询 /healthz，最多等 timeout 秒；进程提前退出就直接报错。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"uvicorn 提前退出（退出码 {process.returncode}）")
        try:
            status, _, _ = http_get(base_url + "/healthz", timeout=2.0)
            if status == 200:
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.25)
    raise RuntimeError(f"{timeout:.0f} 秒内 /healthz 仍未就绪")


def build_env(demo_dir: Path) -> dict[str, str]:
    """起服务用的环境变量：独立库 + 独立密钥 + 线上 SITE_URL。

    SITE_URL 必须是 GitHub Pages 的最终地址：模板里的 canonical / og:url /
    sitemap / feed 全部由它拼出来，这样产物里那些「已经是全 URLs」的链接
    天然就是对的，不需要再做一次「绝对 URL 加前缀」的替换。
    """
    env = dict(os.environ)
    env["DB_PATH"] = str(demo_dir / "blog.db")
    env["SITE_URL"] = SITE_URL
    env["ADMIN_USERNAME"] = "admin"
    env["ADMIN_PASSWORD"] = DEMO_ADMIN_PASSWORD
    env["OG_CACHE_DIR"] = str(demo_dir / "og-cache")
    env["OG_CARD"] = "1"
    return env


def seed_demo(demo_dir: Path, env: dict[str, str]) -> None:
    """用 scripts/seed_demo.py 灌一套演示数据（每次重建，保证可重复）。"""
    if demo_dir.exists():
        shutil.rmtree(demo_dir)
    demo_dir.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "seed_demo.py")],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "演示数据写入失败：\n" + (completed.stderr or completed.stdout)[-2000:]
        )


# ---------------------------------------------------------------------------
# 爬取
# ---------------------------------------------------------------------------


def crawl(
    base_url: str,
    out_dir: Path,
    rewriter: UrlRewriter,
    shim: str,
    verbose: bool,
) -> tuple[list[str], set[str], list[str]]:
    """BFS 爬页面，边爬边改写落盘。返回（页面清单, 附件清单, 错误清单）。"""
    queue: deque[str] = deque(SEED_PAGES)
    seen: set[str] = set()
    assets: set[str] = set()
    pages: list[str] = []
    errors: list[str] = []

    while queue:
        url_path = queue.popleft()
        if url_path in seen:
            continue
        seen.add(url_path)

        status, content_type, body = http_get(base_url + url_path)
        if verbose:
            log(f"  · {status} {url_path}  ({content_type or '?'})")

        # 404 探针是刻意要 404 的：它的响应体就是 404.html 的素材。
        if status >= 400 and url_path != "/nonexistent-404":
            errors.append(f"抓取失败 {status} {url_path}")
            log(f"  ! {status} {url_path}")
            continue

        is_html = content_type.startswith("text/html")
        if is_html:
            text = body.decode("utf-8", "replace")
            soup = BeautifulSoup(text, "html.parser")
            for found in sorted(discover_links(soup)):
                if found.startswith("/api/"):
                    continue
                if found.startswith("/admin"):
                    # 后台需要登录，导出了也没用；/admin/login 是单独种子。
                    continue
                if found.startswith(ASSET_PREFIXES):
                    assets.add(found)
                elif found not in seen:
                    queue.append(found)
            html = rewrite_html(text, rewriter, shim)
            rel = local_rel_path(url_path)
            write_text(out_dir / rel, html)
            pages.append(url_path)
            log(f"  [页面] {url_path} → {rel}")
        else:
            # feed.xml / feed.json / manifest.webmanifest 这些文本附件也要改写：
            # feed 的 content:encoded 里带着 `src="/uploads/..."`，不改线上就是 404。
            rel = save_asset(out_dir, url_path, body, rewriter)
            pages.append(url_path)
            log(f"  [文件] {url_path} → {rel}")

    return pages, assets, errors


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def rewrite_asset_body(url_path: str, body: bytes, rewriter: UrlRewriter):
    """按扩展名改写文本类附件，返回改写后的 str；二进制附件原样返回 bytes。"""
    lowered = url_path.lower()
    if lowered.endswith(".css"):
        return rewriter.css_text(body.decode("utf-8", "replace"))
    if lowered.endswith(".js"):
        return rewriter.js_text(body.decode("utf-8", "replace"))
    if lowered.endswith(".txt"):
        return rewriter.robots_text(body.decode("utf-8", "replace"))
    if lowered.endswith((".xml", ".json", ".webmanifest")):
        return rewriter.quoted_text(body.decode("utf-8", "replace"))
    return body


def save_asset(out_dir: Path, url_path: str, body: bytes, rewriter: UrlRewriter) -> str:
    """按 URL 落盘一个附件，文本类顺手改写。返回 site/ 下的相对路径。"""
    rel = local_rel_path(url_path)
    result = rewrite_asset_body(url_path, body, rewriter)
    if isinstance(result, bytes):
        write_bytes(out_dir / rel, result)
    else:
        write_text(out_dir / rel, result)
    return rel


def download_assets(
    base_url: str,
    out_dir: Path,
    assets: set[str],
    rewriter: UrlRewriter,
    log_fn,
) -> list[str]:
    """下载 /static/**、/uploads/**、/og/**。CSS / JS / manifest 顺带改写。"""
    errors: list[str] = []
    for url_path in sorted(assets):
        status, content_type, body = http_get(base_url + url_path)
        if status >= 400:
            errors.append(f"资源缺失 {status} {url_path}")
            log_fn(f"  ! {status} {url_path}")
            continue
        rel = save_asset(out_dir, url_path, body, rewriter)
        log_fn(f"  [资源] {url_path} → {rel}")
    return errors


def local_static_paths() -> list[str]:
    """按本地目录列出 /static/** 的全部文件（HTTP 没有目录列表可爬）。"""
    static_dir = ROOT / "app" / "static"
    if not static_dir.is_dir():
        return []
    return sorted(
        "/static/" + path.relative_to(static_dir).as_posix()
        for path in static_dir.rglob("*")
        if path.is_file()
    )


# ---------------------------------------------------------------------------
# 搜索索引
# ---------------------------------------------------------------------------


def build_search_index(out_dir: Path, demo_dir: Path, base_path: str) -> dict:
    """从演示库生成 site/search-index.json。

    字段与 `/api/search` 的返回结构对齐：每篇带 title / slug / summary /
    snippet / published_at / reading_time / tags / cover_url，额外多一个
    `text`（正文纯文本）—— 静态站没有后端，匹配与摘要截取只能在浏览器里做，
    没有正文就没法命中「只出现在正文里」的关键词。

    这里直接复用 app 里的实现（repo / utils / routes_public._card_cover），
    而不是重写一遍：搜索是同一个站点的两种形态，两边结果允许有差异，
    但不该因为复制粘贴而越差越远。
    """
    sys.path.insert(0, str(ROOT))
    os.environ["DB_PATH"] = str(demo_dir / "blog.db")
    os.environ["SITE_URL"] = SITE_URL

    from app import repo  # noqa: PLC0415  延迟导入：必须等环境变量就位
    from app.routes_public import _card_cover  # noqa: PLC0415
    from app.utils import clean_summary, plain_text, snippet  # noqa: PLC0415

    posts: list[dict] = []
    for post in repo.list_published(1000, 0):
        content_md = post.get("content_md") or ""
        cover = _card_cover(post)
        if cover.startswith("/") and not cover.startswith("//") and base_path:
            cover = base_path + cover
        posts.append(
            {
                "title": post["title"],
                "slug": post["slug"],
                "summary": clean_summary(post.get("summary") or ""),
                "snippet": snippet(post.get("summary") or "", content_md, []),
                "published_at": post.get("published_at") or post.get("created_at") or "",
                "reading_time": post.get("reading_time") or 1,
                "tags": post.get("tags") or "",
                "cover_url": cover,
                "text": plain_text(content_md),
            }
        )

    document = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "site_url": SITE_URL,
        "base_path": base_path,
        "count": len(posts),
        # 与 /api/search 的 results[] 同构；`text` 是静态站特有的匹配语料。
        "fields": [
            "title", "slug", "summary", "snippet",
            "published_at", "reading_time", "tags", "cover_url", "text",
        ],
        "posts": posts,
    }
    write_text(
        out_dir / "search-index.json",
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
    )
    return document


# ---------------------------------------------------------------------------
# 坏链检查
# ---------------------------------------------------------------------------


def verify(out_dir: Path, base_path: str, log_fn) -> tuple[list[str], int]:
    """检查 site/ 下所有 HTML 的 href/src 等引用，返回 (问题清单, 检查条数)。

    规则：`#anchor`、`mailto:`、`data:`、`javascript:`、`tel:` 与站外
    http(s) 链接跳过；站内路径必须带 base-path 前缀，且对应文件必须存在。
    已经是全 URLs 的站内地址（canonical / og:url / og:image）也一并核对 ——
    它们指向的页面或图片在产物里也得有，否则线上就是 404。
    """
    problems: list[str] = []
    checked = 0
    html_files = sorted(out_dir.rglob("*.html"))

    for html_file in html_files:
        rel_html = html_file.relative_to(out_dir).as_posix()
        try:
            soup = BeautifulSoup(html_file.read_text(encoding="utf-8"), "html.parser")
        except OSError as exc:
            problems.append(f"{rel_html}: 读不出内容（{exc}）")
            continue

        refs: list[tuple[str, str]] = []
        for tag in soup.find_all(True):
            for name in ("href", "src", "action", "poster"):
                value = tag.get(name)
                if isinstance(value, str):
                    refs.append((f"{tag.name}[{name}]", value))
            srcset = tag.get("srcset")
            if isinstance(srcset, str):
                for chunk in srcset.split(","):
                    chunk = chunk.strip()
                    if chunk:
                        refs.append((f"{tag.name}[srcset]", chunk.split()[0]))
            if tag.name == "meta":
                value = tag.get("content")
                if isinstance(value, str):
                    refs.append(("meta[content]", value))

        for label, url in refs:
            url = url.strip()
            if not url or url.startswith("#"):
                continue
            if url.startswith(("mailto:", "javascript:", "data:", "tel:", "ftp:", "blob:")):
                continue
            if url.startswith("//"):
                continue
            site_absolute = False
            if url.startswith(("http://", "https://")):
                if not url.startswith(SITE_URL):
                    continue  # 站外链接不查
                url = url[len(SITE_URL):] or "/"
                # 全 URLs 已经含 base-path（SITE_URL 就是线上地址），剥掉之后
                # 剩下的就是站内路径本身，不再走「加前缀」那一套。
                site_absolute = True
            if not url.startswith("/"):
                continue

            checked += 1
            if not site_absolute and base_path and not (
                url == base_path
                or url.startswith(base_path + "/")
                or url.startswith(base_path + "?")
                or url.startswith(base_path + "#")
            ):
                problems.append(f"{rel_html}  {label} 未加前缀：{url}")
                continue

            target = resolve_local(url, out_dir, "" if site_absolute else base_path)
            if not target.is_file():
                problems.append(
                    f"{rel_html}  {label} 缺文件：{url} → "
                    f"{target.relative_to(out_dir).as_posix()}"
                )

    # 去重（同一个缺失文件会被很多页面引用），但保留首次出现的上下文。
    seen: set[str] = set()
    unique: list[str] = []
    for problem in problems:
        key = problem.split("  ", 1)[-1]
        if key in seen:
            continue
        seen.add(key)
        unique.append(problem)

    log_fn(f"  检查 {len(html_files)} 个 HTML、{checked} 条站内引用")
    return unique, checked


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="把「砚边」导出成 GitHub Pages 可用的纯静态站点。",
    )
    parser.add_argument("--out", default=DEFAULT_OUT, help=f"产物目录（缺省 {DEFAULT_OUT}）")
    parser.add_argument(
        "--base-path",
        default=DEFAULT_BASE_PATH,
        help=f"站点在域名下的子路径（缺省 {DEFAULT_BASE_PATH}）",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="临时 uvicorn 端口")
    parser.add_argument("--host", default="127.0.0.1", help="临时 uvicorn 监听地址")
    parser.add_argument(
        "--demo-dir",
        default=str(DEFAULT_DEMO_DIR),
        help=f"演示库目录（缺省 {DEFAULT_DEMO_DIR}）",
    )
    parser.add_argument(
        "--keep-server",
        action="store_true",
        help="爬完不关 uvicorn，方便手动调试产物",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="打印每个请求")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    base_path = normalize_base_path(args.base_path)
    out_dir = Path(args.out).expanduser().resolve()
    demo_dir = Path(args.demo_dir).expanduser().resolve()

    # 护栏：这两个目录删错了很难恢复，先把明显危险的目标挡掉。
    for label, target in (("产物目录", out_dir), ("演示库目录", demo_dir)):
        if target == Path("/") or target == ROOT or target in ROOT.parents:
            log(f"! {label} {target} 看着不像可写的临时目录，拒绝继续")
            return 2

    if not port_is_free(args.host, args.port):
        log(f"! 端口 {args.host}:{args.port} 已被占用，换一个 --port")
        return 2

    shim = "<script>\n" + SHIM_JS.replace("<BASE>", base_path or "/") + "\n</script>"
    rewriter = UrlRewriter(base_path)

    log("=" * 64)
    log("导出「砚边」静态演示站")
    log(f"  产物目录   {out_dir}")
    log(f"  base-path  {base_path or '(根路径)'}")
    log(f"  站点地址   {SITE_URL}")
    log(f"  演示库     {demo_dir / 'blog.db'}")
    log("=" * 64)

    # 1) 干净的产物目录：重复运行不残留旧文件
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 2) 演示库（独立于 data/blog.db，每次重建）
    log("\n[1/6] 准备演示数据")
    env = build_env(demo_dir)
    seed_demo(demo_dir, env)
    log(f"  演示库已重建：{demo_dir / 'blog.db'}")

    # 3) 起服务
    log(f"\n[2/6] 启动临时服务 {args.host}:{args.port}")
    log_path = demo_dir / "uvicorn.log"
    log_handle = open(log_path, "w", encoding="utf-8")  # noqa: SIM115  进程结束前一直开着
    process = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "app.main:app",
            "--host", args.host, "--port", str(args.port), "--log-level", "warning",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
    )
    base_url = f"http://{args.host}:{args.port}"
    try:
        wait_for_server(base_url, process)
        log(f"  服务已就绪：{base_url}")

        # 4) 爬页面 + 静态资源
        log("\n[3/6] 爬取页面")
        pages, assets, errors = crawl(
            base_url, out_dir, rewriter, shim, verbose=args.verbose
        )

        log("\n[4/6] 下载资源")
        for static_path in local_static_paths():
            assets.add(static_path)
        asset_errors = download_assets(
            base_url, out_dir, assets, rewriter, log
        )
        errors.extend(asset_errors)

        # 5) 搜索索引（静态站没有后端，用客户端检索顶替 /api/search）
        log("\n[5/6] 生成搜索索引")
        index = build_search_index(out_dir, demo_dir, base_path)
        log(f"  收录 {index['count']} 篇文章 → search-index.json")

        # 6) 坏链检查
        log("\n[6/6] 坏链检查")
        problems, checked = verify(out_dir, base_path, log)

    except Exception as exc:  # noqa: BLE001  构建脚本：把原因打印清楚再退出
        log(f"\n✗ 导出中断：{exc}")
        try:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
        except OSError:
            tail = ""
        if tail.strip():
            log(f"\nuvicorn 日志（{log_path}）末尾：\n{tail}")
        return 1
    finally:
        log_handle.flush()
        if args.keep_server:
            log(f"\n· --keep-server：服务保留在 {base_url}（pid {process.pid}）")
            log(f"· 日志：{log_path}")
        else:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
            log_handle.close()
            log("  临时服务已关闭")

    # 汇总
    total_files = sum(1 for path in out_dir.rglob("*") if path.is_file())
    total_bytes = sum(
        path.stat().st_size for path in out_dir.rglob("*") if path.is_file()
    )
    html_count = sum(1 for path in out_dir.rglob("*.html") if path.is_file())

    log("")
    log("=" * 64)
    log("导出完成")
    log(f"  页面 / 文件   {len(pages)} 个 URL（HTML {html_count} 个）")
    log(f"  静态资源      {len(assets)} 个（/static、/uploads、/og）")
    log(f"  URL 改写      {rewriter.total} 处")
    for kind, count in sorted(rewriter.counts.items()):
        log(f"    - {kind:<14} {count}")
    log(f"  坏链检查      {checked} 条站内引用，{len(problems)} 个问题")
    log(f"  产物          {out_dir}  {human_size(total_bytes)} / {total_files} 个文件")
    log("=" * 64)

    if errors:
        log("\n抓取阶段的错误：")
        for item in errors:
            log(f"  ! {item}")

    if problems:
        log("\n坏链 / 缺失资源清单：")
        for item in problems[:40]:
            log(f"  ! {item}")
        if len(problems) > 40:
            log(f"  …… 另有 {len(problems) - 40} 条")
        log(f"\n✗ 导出失败：{len(problems)} 个坏链问题")
        return 1

    if errors:
        log(f"\n✗ 导出失败：{len(errors)} 个资源抓取失败")
        return 1

    log("\n✓ 导出成功，产物可以直接交给 GitHub Pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
