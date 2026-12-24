"""给本地开发数据库灌入一套演示数据（文章 + 评论 + 站点设置 + 封面图）。

用法（仓库根目录）：

    DB_PATH=/tmp/zb-demo/blog.db ADMIN_PASSWORD=admin12345 .venv/bin/python scripts/seed_demo.py

脚本是幂等的：slug 已存在的文章直接跳过，跳过文章时也不会再给它加评论，
重复执行只会输出「全部跳过」，不会产生重复数据。

站点信息（标题 / 作者 / 简介 / 页脚 / 关于页 / 仓库地址）一律写成占位值，
演示站不带任何真实作者或域名信息；装好后请在后台「设置」里改成自己的。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for path in (str(ROOT), str(ROOT / "scripts")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import db, repo  # noqa: E402
from app.config import settings  # noqa: E402
from demo_posts import COMMENT_THREADS, POSTS  # noqa: E402

# 站点设置：演示站用的站点标题、副标题与作者信息。
#
# 这里刻意全部用「占位值」：演示站是要发给别人看的模板站，不能带任何真实
# 作者 / 域名 / 账号信息。装好之后请在自己的库里改这几项（后台「设置」页）。
SITE_SETTINGS: dict[str, str] = {
    "site_title": "砚边 · 示例站",
    "site_subtitle": "一个用来演示的博客模板",
    "site_description": "演示站点：一个用 FastAPI 与 SQLite 手工搭起来的博客模板，文章均为示例内容。",
    "author_name": "示例作者",
    "author_bio": "这是演示站的占位简介，装好后请在后台「设置」里改成你自己的。",
    "footer_text": "© {year} 砚边 · 演示站点",
    # 留空：演示站不放任何真实仓库地址（默认值里带的是作者的 GitHub 账号）。
    "site_repo_url": "",
    "posts_per_page": "6",
    # 演示站默认走「手动精选」，并标两篇（见 FEATURED_SLUGS）。
    # 不标的话，全新演示库在 manual 策略下精选区是空的 —— 功能本身看不出来。
    "featured_mode": "manual",
    "featured_count": "2",
    "allow_comments": "1",
    "about_md": (
        "# 关于\n"
        "\n"
        "你好，这是一个演示站点，文章与简介都是占位内容。\n"
        "\n"
        "## 这里放什么\n"
        "\n"
        "- 做过的事：迁移、构建、把一堆 CSV 洗成能看的表\n"
        "- 读过的书：多是纸质书，笔记比书评长\n"
        "- 生活里的边角：阳台、排队、楼下的修车铺\n"
        "\n"
        "## 怎么写的\n"
        "\n"
        "Markdown 存在一个 git 仓库里，发布前隔一天再读一遍，读不下去就撤下来。\n"
        "\n"
        "> 写下来的东西不一定对，但至少是被检查过一次的。\n"
        "\n"
        "## 站本身\n"
        "\n"
        "用 FastAPI 与 SQLite 手工搭的，没有前端框架，样式是一份 CSS。"
        "这一页是演示内容，装好后请改成你自己的介绍。"
    ),
}

# 演示站点的精选文章：刻意挑两篇「不是最新」的带封面文章。
# 这样演示库一开出来就能看到精选区的网格版式，而且一眼能看出
# 「精选 ≠ 最新一篇」—— 正是这次要修掉的旧行为（旧版永远拿最新一篇当精选）。
FEATURED_SLUGS: tuple[str, ...] = (
    "python-douban-export-cleanup",
    "sqlite-concurrency-notes",
)

# 四张封面图：暖赭/米白配色，每张一种几何构图。
COVER_SPECS: list[dict[str, str]] = [
    {"file": "demo-cover-1.svg", "no": "01", "label": "技术 · 迁移与构建", "shape": "rings"},
    {"file": "demo-cover-2.svg", "no": "02", "label": "笔记 · 数据与脚本", "shape": "bands"},
    {"file": "demo-cover-3.svg", "no": "03", "label": "技术 · 并发与延迟", "shape": "arcs"},
    {"file": "demo-cover-4.svg", "no": "04", "label": "随笔 · 一年的账", "shape": "grid"},
]

COVER_PALETTES: list[tuple[str, str, str]] = [
    ("#fbf5ec", "#eddcc4", "#b06a34"),
    ("#f8efe0", "#e8cfa9", "#9c5a2e"),
    ("#fdf8f1", "#efdcc0", "#c2743a"),
    ("#f6eddd", "#e3c9a4", "#a35f31"),
]


def _shapes(shape: str, accent: str) -> str:
    """按构图名生成几何图形片段（全部手写在 1024x640 画布内）。"""
    if shape == "rings":
        return (
            f'<circle cx="742" cy="330" r="222" fill="none" stroke="{accent}"'
            ' stroke-opacity="0.30" stroke-width="1.6"/>\n'
            f'<circle cx="742" cy="330" r="152" fill="none" stroke="{accent}"'
            ' stroke-opacity="0.20" stroke-width="1.4"/>\n'
            f'<circle cx="742" cy="330" r="86" fill="{accent}" fill-opacity="0.13"/>\n'
            f'<line x1="72" y1="472" x2="486" y2="472" stroke="{accent}"'
            ' stroke-opacity="0.38" stroke-width="1.6"/>\n'
            f'<line x1="72" y1="486" x2="392" y2="486" stroke="{accent}"'
            ' stroke-opacity="0.20" stroke-width="1.2"/>'
        )
    if shape == "bands":
        return (
            f'<rect x="596" y="196" width="330" height="248" rx="20" fill="none"'
            f' stroke="{accent}" stroke-opacity="0.32" stroke-width="1.6"'
            ' transform="rotate(-9 761 320)"/>\n'
            f'<rect x="648" y="252" width="230" height="136" rx="14"'
            f' fill="{accent}" fill-opacity="0.12" transform="rotate(-9 763 320)"/>\n'
            f'<line x1="72" y1="452" x2="470" y2="452" stroke="{accent}"'
            ' stroke-opacity="0.36" stroke-width="1.6"/>'
        )
    if shape == "arcs":
        return (
            f'<path d="M 596 470 A 204 204 0 0 1 1004 470" fill="none"'
            f' stroke="{accent}" stroke-opacity="0.30" stroke-width="1.8"/>\n'
            f'<path d="M 656 470 A 144 144 0 0 1 944 470" fill="none" stroke="{accent}"'
            ' stroke-opacity="0.20" stroke-width="1.4"/>\n'
            f'<circle cx="800" cy="470" r="9" fill="{accent}" fill-opacity="0.5"/>\n'
            f'<line x1="72" y1="486" x2="500" y2="486" stroke="{accent}"'
            ' stroke-opacity="0.30" stroke-width="1.4"/>'
        )
    return (
        f'<rect x="620" y="176" width="200" height="200" fill="url(#dots)"/>\n'
        f'<rect x="704" y="248" width="196" height="196" rx="8" fill="none"'
        f' stroke="{accent}" stroke-opacity="0.34" stroke-width="1.6"/>\n'
        f'<circle cx="704" cy="248" r="9" fill="{accent}" fill-opacity="0.45"/>\n'
        f'<line x1="72" y1="452" x2="452" y2="452" stroke="{accent}"'
        ' stroke-opacity="0.34" stroke-width="1.6"/>'
    )


def _cover_svg(spec: dict[str, str], palette: tuple[str, str, str]) -> str:
    """生成一张 1024x640 的抽象渐变封面（纯字符串拼装，无第三方依赖）。"""
    top, bottom, accent = palette
    label = spec["label"]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="640" \
viewBox="0 0 1024 640" role="img" aria-label="{label}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0.6" y2="1">
      <stop offset="0" stop-color="{top}"/>
      <stop offset="1" stop-color="{bottom}"/>
    </linearGradient>
    <radialGradient id="glow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="{accent}" stop-opacity="0.28"/>
      <stop offset="1" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="dots" width="28" height="28" patternUnits="userSpaceOnUse">
      <circle cx="2.5" cy="2.5" r="1.5" fill="{accent}" fill-opacity="0.26"/>
    </pattern>
  </defs>
  <rect width="1024" height="640" fill="url(#bg)"/>
  <ellipse cx="742" cy="326" rx="360" ry="300" fill="url(#glow)"/>
  {_shapes(spec["shape"], accent)}
  <text x="72" y="150" font-family="Helvetica, Arial, sans-serif" font-size="15"
        letter-spacing="4" fill="{accent}" fill-opacity="0.85">DEMO SITE</text>
  <text x="72" y="208" font-family="'Noto Serif CJK SC', 'Songti SC', serif"
        font-size="34" fill="#4d3423">{label}</text>
  <text x="72" y="586" font-family="Helvetica, Arial, sans-serif" font-size="112"
        fill="{accent}" fill-opacity="0.18">{spec["no"]}</text>
  <text x="952" y="588" text-anchor="end" font-family="Helvetica, Arial, sans-serif"
        font-size="16" letter-spacing="2" fill="{accent}"
        fill-opacity="0.6">demo.example</text>
</svg>
"""


def _write_covers(uploads_dir: Path) -> list[Path]:
    """把 4 张封面图写到数据库同目录的 uploads/ 下，返回写出的路径。"""
    uploads_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for spec, palette in zip(COVER_SPECS, COVER_PALETTES):
        target = uploads_dir / spec["file"]
        target.write_text(_cover_svg(spec, palette), encoding="utf-8")
        written.append(target)
    return written


def _drop_bootstrap_post() -> bool:
    """删掉 init_db 首次建库写入的 hello-world 示例文章。

    只在它独占数据库时删除（即刚建好的空库），已经有演示数据的库不受影响，
    因此重复执行是安全的。
    """
    post = repo.get_post_by_slug("hello-world")
    if not post or repo.count_posts() != 1:
        return False
    return repo.delete_post(int(post["id"]))


def _seed_posts() -> tuple[int, int, list[int]]:
    """插入文章，返回（新增数、跳过数、新增文章 id 列表）。"""
    added = 0
    skipped = 0
    new_ids: list[int] = []
    for post in POSTS:
        if repo.get_post_by_slug(post.slug):
            skipped += 1
            continue
        post_id = repo.save_post(
            post_id=None,
            title=post.title,
            slug=post.slug,
            summary=post.summary,
            tags=post.tags,
            content_md=post.content,
            status="published",
            published_at=post.published_at,
        )
        if post_id is None:
            skipped += 1
            continue
        added += 1
        new_ids.append(post_id)
        _seed_views(post_id, post.slug)
    return added, skipped, new_ids


def _seed_views(post_id: int, slug: str) -> None:
    """给演示文章一个稳定的阅读数，让后台统计和卡片不全是 0。

    repo 只提供自增的 increment_views，这里用一次定点 UPDATE 写入固定值，
    数值由 slug 推导，重复建库结果一致。
    """
    views = 60 + (sum(ord(char) for char in slug) * 7) % 900
    with db.get_conn() as con:
        con.execute("UPDATE posts SET views = ? WHERE id = ?", (views, post_id))


def _seed_comments(new_ids: list[int]) -> int:
    """给新增文章加评论并全部置为 approved；只处理本次新插入的文章。"""
    total = 0
    for post in POSTS:
        thread = COMMENT_THREADS.get(post.slug)
        if not thread:
            continue
        row = repo.get_post_by_slug(post.slug)
        if row is None or int(row["id"]) not in new_ids:
            continue
        for author, email, content in thread:
            comment_id = repo.create_comment(int(row["id"]), author, email, content)
            repo.set_comment_status(comment_id, "approved")
            total += 1
    return total


def _seed_featured() -> int:
    """给演示文章打上精选标记；幂等，重复执行结果一样。"""
    marked = 0
    for slug in FEATURED_SLUGS:
        post = repo.get_post_by_slug(slug)
        if post is None:
            continue
        if repo.set_featured(int(post["id"]), True):
            marked += 1
    return marked


def main() -> int:
    db_path = Path(settings.db_path).expanduser().resolve()
    uploads_dir = db_path.parent / "uploads"

    db.init_db()
    dropped = _drop_bootstrap_post()
    covers = _write_covers(uploads_dir)
    added, skipped, new_ids = _seed_posts()
    comment_count = _seed_comments(new_ids)
    featured_count = _seed_featured()
    repo.update_settings(SITE_SETTINGS)

    print(f"数据库：{db_path}")
    if dropped:
        print("已移除首次建库写入的示例文章 hello-world")
    print(
        f"文章：新增 {added} 篇，跳过 {skipped} 篇（共 {len(POSTS)} 篇演示稿）"
        f"，库内已发布 {repo.count_published()} 篇"
    )
    print(f"评论：新增 {comment_count} 条（均置为 approved），库内共 {repo.count_comments()} 条")
    print(f"精选：标记 {featured_count} 篇（{'、'.join(FEATURED_SLUGS)}），策略 manual / 显示 2 篇")
    print(f"封面图：{len(covers)} 张 → {uploads_dir}")
    for cover in covers:
        print(f"  - {cover.name} {cover.stat().st_size} 字节")
    print("设置：站点标题/副标题/描述/作者/页脚/关于页/仓库地址 已写成占位值")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
