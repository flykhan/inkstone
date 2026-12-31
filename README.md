# Inkstone — A self-hosted Markdown blog

**English** · [简体中文](./README.zh-CN.md)

> **Language note**: This English README is the default one — it is what GitHub renders on the repository page. [简体中文](./README.zh-CN.md) is kept section-for-section in sync with it (same heading levels, same order, same table shapes, translated text only). If the two ever drift, this file is authoritative.

Inkstone is a self-hosted, single-user blogging system. Server-side rendered, no frontend build step, no CDN dependency — one `docker compose up -d --build` gives you a clean, readable, fully offline-capable writing space.

**Live demo**: [flykhan.github.io/inkstone](https://flykhan.github.io/inkstone/) — a static export of the demo content, automatically rebuilt and republished when `app/` changes.

- **Form**: FastAPI + Jinja2 server-rendered multi-page app, SQLite single-file storage
- **Style**: Paper / ink / cinnabar. Warm off-white background, ink-colored body text, cinnabar accents, serif headings with a sans-serif body
- **Delivery**: Multi-stage Docker build, runs as non-root, persistent data volume, built-in health check

![Inkstone homepage, ink skin](./docs/screenshots/home-ink.png)

*The default `ink` (paper-and-ink) skin on the homepage. Every screenshot on this page comes from the de-personalized demo site started by [`make demo`](#demo-site-de-personalized) — no real names, real domains or real GitHub accounts appear anywhere in them.*

---

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Markdown & Math](#markdown--math)
- [Markdown Import](#markdown-import)
- [Tech Stack](#tech-stack)
- [Quick Start (Docker)](#quick-start-docker)
- [Published Images (Docker Hub)](#published-images-docker-hub)
- [Deployment](#deployment)
- [Packaging & Releases](docs/PACKAGING.md) (tar.gz / deb / rpm / images)
- [Changelog](CHANGELOG.md) (changes and upgrade notes per release)
- [Backlog](docs/BACKLOG.md) (known unfinished work: pending decisions / not scheduled / deliberately not doing)
- [Local Development](#local-development) (including the [demo site](#demo-site-de-personalized))
- [Design System](#design-system)
- [Environment Variables](#environment-variables)
- [Directory Structure](#directory-structure)
- [Data Backup & Restore](#data-backup--restore)
- [Security Notes](#security-notes)
- [Common Commands](#common-commands)
- [Smoke Tests](#smoke-tests)
- [FAQ](#faq)

---

## Features

- **Markdown writing**: standard Markdown rendering; the editor has live preview, a word count and `Ctrl/Cmd+S` to save
- **Full Markdown extensions**: tables (with column alignment), fenced code (Pygments server-side highlighting), footnotes, definition lists, abbreviations, attribute lists, `[TOC]` and heading anchors, admonitions, task lists, collapsibles, strikethrough / highlight / sub- and superscript; item-by-item reference in [docs/MARKDOWN.md](docs/MARKDOWN.md)
- **Math**: inline `$…$` / `\(…\)` and block `$$…$$` / `\[…\]`, rendered server-side to MathML — no formula JS on the page, works offline, readable by screen readers, and the RSS `content:encoded` carries structured math instead of raw TeX
- **Draft / publish**: drafts are visible in the admin only; once published they show up on the homepage, archive, tags, RSS and sitemap. Leave the publish time empty and the save moment is used; a future time is pulled back to the save moment (120-second tolerance) with a note to the author
- **Homepage**: site masthead + a featured block (strategy configurable: manually marked / by view count / off, 1–3 posts, first in-body image used as the cover, a grid when there are 2+) + the latest-posts list (**featured posts are never taken out of it**) + a sidebar (author stats, popular tags, recent updates)
- **Tags & archive**: tag index sorted by post count with weight bars, archive by year/month, paginated per tag
- **On-site search**: multiple keywords (whitespace-separated, at most 6) matched with AND, ranked by title > summary > tags > body, results carry a body-context snippet; the search page shows results as you type and highlights the keywords, `/` or `⌘K` opens the command palette; without JS it degrades to a plain form submission
- **Markdown import**: upload several `.md` files at once in the admin (YAML frontmatter supported), keeping the original date (including UTC offset) and draft status; a date in the future is saved as the import moment
- **RSS & sitemap**: `/feed.xml` emits full content (`content:encoded`), post categories and an `atom:self` link; `/sitemap.xml` lists the homepage, archive, tag index, every tag page and every post; `/robots.txt` is generated too
- **Reading experience**: desktop sidebar table of contents (≥1100px, highlights the current section while scrolling), **narrow-screen TOC** (below 1100px it becomes a bottom-right "TOC" FAB plus a bottom drawer, and without JS it degrades to an inline TOC inside the body flow), a **line-number toggle** (in the header "Appearance" menu, off by default; line numbers are drawn by CSS, not part of the DOM text, so copying never includes them), a reading progress bar, a code-block language badge with one-click copy, an image lightbox, previous/next post navigation (the `.post-nav` trail stays; the "keep reading" and "about the author" blocks were removed from post pages — shorter and quieter)
- **About page**: an author card (avatar initial, bio, post/tag stats) plus a standalone Markdown body
- **Sharing & SEO**: Open Graph / Twitter Card / JSON-LD; **every post gets a generated 1200×630 share card** (`/og/<slug>.png`, cached by slug + modification time, so editing a post produces a new card), the post page's `og:image` points at it, and scrapers that cannot fetch it fall back to the first in-body image or `/static/og-default.png`; the cards need Pillow, can be disabled, and degrade gracefully when it is missing
- **Comments**: anonymous comments, **hidden behind admin approval by default**; a built-in honeypot field fights spam
- **Admin**: login, dashboard, post management (with featured stars), comment moderation, Markdown import, sectioned site settings, password change; the UI was redesigned along with the frontend
- **Site settings (sectioned navigation)**: top-level groups (Site / Content / Appearance / Account) plus second-level sections — **11 sections** in total, each with its own URL (`?section=basic` / `author` / `about` / `list` / `featured` / `comments` / `skin` / `code` / `layout` / `keys` / `password`) and not a line of JS required (this is a server-rendered app; JS is avoided wherever possible), so a section can be bookmarked, shared and survives a reload. Saving returns you to the same section and **only overwrites the fields in that section** — unlike the old version, changing just the theme skin no longer wipes the about-page body. Fields: title, subtitle, description, author info, avatar, footer, about page, project URL, posts per page, ordering, featured strategy, comment switches, default theme, default code line numbers, the layout trio and the Vim key switch (default setting keys grew from 16 to **21**)
- **Layout settings (the "Layout / Content / Keys" groups in the appearance menu)**: body width (narrow 620 / standard 680 / wide 780px), section sidebar show/hide, comment section show/hide, Vim keybinding on/off — the appearance menu grew from 3 groups to **6 groups, 18 buttons** (Theme / Color / Code line numbers / Layout / Content / Keys). Width and the section sidebar **only take effect on wide screens ≥1100px**: narrow screens are single-column anyway, and there the TOC sidebar is the FAB bottom drawer — changing it here would kill the TOC on phones too. The values of these groups use the attributes on `<html>` (`data-show-comments` / `data-layout-width` / `data-layout-toc` / `data-vim-keys`) as the **single contract**; preferences are stored in `localStorage["showcomments"|"layoutwidth"|"layouttoc"|"vimkeys"]`
- **Vim keybindings** (`vim_keys`, off by default, turned on under "Appearance → Keys"): `j` / `k` one line (40px), `d` / `u` half a screen, `f` / space a full screen, `b` / `Shift+Space` the previous screen, `gg` (two `g` within 600ms) top / `G` bottom, `0` / `$` the two horizontal ends, `H` / `L` back / forward, `/` reuses the command palette, `?` opens the shortcut help overlay, `r` reloads, `Esc` closes the help. Three hard rules: while typing (`input` / `textarea` / `select` / `contenteditable`) not a single key is intercepted; any combination with `Ctrl` / `Cmd` / `Alt` is passed through untouched (so `Cmd+L` / `Cmd+R` / `Cmd+F` stay the browser's); while the help overlay or the command palette is open, keys are not captured. The `<html>` attributes are read on every keypress, so toggling it in the menu takes effect immediately — no reload needed
- **Four skins**: paper-and-ink (`ink`, default), NES pixel (`nes`), island (`island`, labelled "Island · cozy" in the menu) and terminal (`bubbletea`, labelled "Terminal · Bubble Tea" in the menu) coexist, each with a light and a dark variant — 8 combinations. The island skin was rebuilt after [animal-island-ui](https://github.com/guokaigdg/animal-island-ui)'s Animal Crossing look: warm cream parchment background, earth-brown text, mint accents, large pill radii, game-button primary buttons with a 3D press feel, polka-dot wallpaper and swallowtail ribbon headings; its dark variant is our own extension (upstream only ships light). The terminal skin was rebuilt after [charmbracelet/bubbletea](https://github.com/charmbracelet/bubbletea) and its TUI family (bubbles / lipgloss / tone): a monospace stack across the whole site, panels that are square-ish (6px) with 1.5px hard borders, no soft shadows, a fixed key-hint help bar at the bottom, a `>` cursor for the current item, `## ` / `### ` heading prefixes, a `█` / `░` block reading progress bar, ` • ` as the meta separator, colors taken from Charm™'s tone palette; **the dark variant (classic terminal `#201f26`) is its true face**, the light one is "a light terminal". Visitors switch locally from the header "Appearance" menu, the admin ("Settings → Appearance → Theme skin") sets the site default, `localStorage` persists it, and an inline first-paint script prevents a flash
- **Pixel, rounded and terminal fonts**: the NES skin's Press Start 2P (4.4 KB) and the island skin's Nunito (three weights, ~40 KB) ship Latin subsets only, both SIL OFL, referenced only under their matching `data-skin` via `--font-pixel` / `--font-rounded`, so no other skin downloads them; the terminal skin uses the system monospace stack `--font-term` and adds **no font files at all**. The default paper-and-ink theme makes zero extra font requests. Chinese has no round or monospace variant worth subsetting (subsetting a Chinese typeface to the common character set costs about 1.1 MB per weight, two orders of magnitude more than a Latin subset), so it falls back to the system font stack: the rounded feel comes mostly from the Latin letters, digits and the rounded/3D buttons, while the terminal feel comes from the characters themselves — when no monospace CJK font exists the browser falls back to the system CJK font, which is exactly what a terminal looks like when rendering Chinese
- **Responsive**: adapts from 360px up, breakpoints at 700 / 960 / 1100px
- **Performance**: GZip compression (responses ≥800 bytes), `immutable` long caching on static assets via `?v=`, in-process settings cache (30s TTL, invalidated on write), access logs with timings
- **Accessibility**: skip-to-content link, `:focus-visible` focus rings, `aria-current`, `prefers-reduced-motion`, comment-form honeypot
- **No external dependencies**: no CDN, no online fonts, no third-party JS/CSS — runs fully offline
- **Container-friendly**: non-root (UID 10001), `/data` volume, `HEALTHCHECK`, graceful shutdown

---

## Screenshots

All of these come from the same **de-personalized demo site** ([`make demo`](#demo-site-de-personalized), see "Local Development"): the site title is "砚边 · 示例站", the subtitle is "一个用来演示的博客模板", the author is "示例作者", the footer is "© {year} 砚边 · 演示站点", and the about page and repository URL are placeholders — **no real names, real domains or real GitHub accounts appear anywhere**. Desktop shots are 1280×900, mobile shots 390×844, all PNG. The capture script and the exact command for every shot are recorded in [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md).

### Theme skins

Four skins coexist, each with a light and a dark variant — 8 combinations. The same homepage switched between them:

<table>
<tr><th>Paper & ink <code>ink</code> (default)</th><th>NES pixel <code>nes</code></th></tr>
<tr><td><img src="./docs/screenshots/home-ink.png" width="420" alt="Homepage, ink skin"></td><td><img src="./docs/screenshots/home-nes.png" width="420" alt="Homepage, NES pixel skin"></td></tr>
<tr><th>Island <code>island</code> (labelled "Island · cozy")</th><th>Terminal <code>bubbletea</code> (labelled "Terminal · Bubble Tea")</th></tr>
<tr><td><img src="./docs/screenshots/home-island.png" width="420" alt="Homepage, island skin"></td><td><img src="./docs/screenshots/home-bubbletea.png" width="420" alt="Homepage, terminal Bubble Tea skin"></td></tr>
</table>

Visitors switch locally from the header "Appearance" menu; the admin ("Settings → Appearance → Theme skin") sets the site default, `localStorage` persists the choice, and an inline first-paint script prevents a flash.

### Article pages & typography

All three show the same post (《前端构建从 webpack 换到 Vite》 — "Frontend builds: from webpack to Vite"), scrolled to the code block, so the title, the body and the code block are visible together:

<table>
<tr><th>Paper & ink <code>ink</code></th><th>Island <code>island</code></th><th>Terminal <code>bubbletea</code></th></tr>
<tr><td><img src="./docs/screenshots/post-ink.png" width="280" alt="Article page, ink skin"></td><td><img src="./docs/screenshots/post-island.png" width="280" alt="Article page, island skin"></td><td><img src="./docs/screenshots/post-bubbletea.png" width="280" alt="Article page, terminal skin"></td></tr>
</table>

Code highlighting is done server-side by Pygments; line numbers are drawn by CSS (toggleable) and are not part of the copied text.

### Dark mode

Every skin ships a light and a dark palette, following the system or set by hand:

<table>
<tr><th>Homepage · island <code>island</code></th><th>Article · terminal <code>bubbletea</code></th></tr>
<tr><td><img src="./docs/screenshots/home-dark-island.png" width="420" alt="Dark mode homepage, island skin"></td><td><img src="./docs/screenshots/post-dark-bubbletea.png" width="420" alt="Dark mode article page, terminal skin"></td></tr>
</table>

### Mobile

Adapts from 360px up, breakpoints at 700 / 960 / 1100px. Below 1100px the article TOC stops occupying a sidebar and becomes a bottom-right "TOC" FAB plus a bottom drawer; without JS it degrades to an inline TOC inside the body flow:

<table>
<tr><th>Homepage (390×844)</th><th>Article TOC drawer</th></tr>
<tr><td><img src="./docs/screenshots/mobile-home.png" width="220" alt="Mobile homepage"></td><td><img src="./docs/screenshots/mobile-toc-drawer.png" width="220" alt="Mobile article TOC drawer"></td></tr>
</table>

### Admin

The admin requires a login (demo site credentials `admin` / `demo12345`). It shares the same design tokens as the frontend, and the sidebar collapses into a drawer on small screens:

<table>
<tr><th>Dashboard</th><th>Post management</th></tr>
<tr><td><img src="./docs/screenshots/admin-dashboard.png" width="420" alt="Admin dashboard"></td><td><img src="./docs/screenshots/admin-posts.png" width="420" alt="Admin post list"></td></tr>
<tr><th>Site settings (sectioned navigation)</th><th>Editor (Markdown + live preview)</th></tr>
<tr><td><img src="./docs/screenshots/admin-settings.png" width="420" alt="Admin settings page"></td><td><img src="./docs/screenshots/admin-editor.png" width="420" alt="Admin editor"></td></tr>
</table>

---

## Markdown & Math

The body supports standard Markdown plus a set of extensions. The full reference is [docs/MARKDOWN.md](docs/MARKDOWN.md) — every syntax there comes with its actual rendered output, and the end of the file has a sample article you can copy wholesale. The most-used entry points:

- **Math**: inline `$a^2+b^2=c^2$` or `\(a^2+b^2=c^2\)`; block form uses `$$ … $$` or `\[ … \]` on its own line. Rendering happens on the server and outputs MathML — there is no KaTeX / MathJax JS on the page and no formula fonts are downloaded.
- **Admonitions**: `!!! note "Title"` followed by the body indented four spaces; types are `note` / `tip` / `warning` / `danger` / `info`.
- **Collapsibles**: `??? tip "Title"` (`???+` starts expanded).
- **Footnotes**: write `[^1]` in the body and `[^1]: note text` at the end.
- **Task lists and tables**: `- [ ]` / `- [x]`; pipe tables use `:---` / `:---:` / `---:` for column alignment.
- **Heading anchors**: `## 中文标题` automatically produces `id="中文标题"` and a clickable `#` anchor; `[TOC]` emits a table of contents of level-2 and level-3 headings.

On the LaTeX side the renderer is `latex2mathml`, which supports fractions, roots, sub/superscripts, Greek letters, sums and integrals, matrices (`pmatrix` / `bmatrix`), multi-line alignment (`aligned`, converted internally to `align*`), piecewise functions (`cases`) and mixed `\text{}`. `\require` package loading, TikZ drawing and automatic numbering for `equation` / `align` are out of scope; a parse failure degrades to a `code.math-error` element containing the raw TeX, and the rest of the post is unaffected.

---

## Markdown Import

The admin's "Import" nav item (`/admin/import`) accepts drag-and-drop or multi-select of several Markdown files at once:

- **Formats**: `.md` / `.markdown` / `.txt`, ≤5MB per file, at most 50 files per request, body ≤200000 characters.
- **frontmatter (optional)**: `title`, `date`, `tags`, `slug`, `summary`, `status` / `draft`.
  When missing, the title falls back to the first `# H1` in the body or the filename, `slug` is generated from the title, and the summary is excerpted from the body.
- **Dates**: `2024-04-17T11:52:50+08:00`, `2024-04-17 11:52:50`, `2024-04-17` and Unix timestamps are all accepted;
  forms that carry an offset (`+05:30`, `+0530`, RFC 2822, `Z`) record that offset verbatim into `posts.tz_offset`,
  and the page echoes it back (e.g. `10:00` + `UTC+05:30`); a date with no offset is interpreted in `SITE_TZ`,
  and the import result merely notes "no timezone offset" instead of inventing one.
- **Options**: default publish status (frontmatter `status` / `draft` wins), default tags, slug-conflict strategy (skip / overwrite).
- **Result**: each row reports created / updated / skipped / failed, with a link to edit the post.

```markdown
---
title: 我的第一篇文章
date: 2024-04-17 11:52:50
tags: [随笔, 技术]
slug: my-first-post
summary: 一句话摘要
status: published
---

# 正文标题

正文内容……
```

**Migrating from Halo / Hexo / Hugo**: export Markdown from the old blog (keeping the frontmatter), then import in bulk. Upload images to `/data/uploads/` on the data volume and reference them as `/uploads/<name>` in the Markdown — they will be served with the site.

> Security note: article content is treated as **trusted admin content**, so inline HTML in Markdown is rendered as-is. Sanitize HTML from third-party sources yourself before importing it.

---

## Tech Stack

| Layer | Choice |
|---|---|
| Web framework | FastAPI + Uvicorn |
| Templates | Jinja2 (`StrictUndefined`, server-side rendering) |
| Storage | SQLite (Python standard library `sqlite3`) |
| Markdown | `markdown` (Python) |
| Frontend | Plain HTML / CSS / JavaScript, no build step |
| Transport | Starlette `GZipMiddleware` + a custom `StaticFiles` cache header |
| Runtime | Python 3.12 (images and packages); source installs need 3.11.5+ |
| Deployment | Docker multi-stage build + Docker Compose |

---

## Quick Start (Docker)

### Requirements

- Docker 24+
- Docker Compose **v2.24+** (needed for `env_file.required: false`; on older versions create `.env` by hand first)

### Start with one command

```bash
git clone <repo-url> myblog
cd myblog

# Optional: prepare environment variables (startable without it, everything has a default)
cp .env.example .env
# Edit .env as needed — the ones that matter: ADMIN_PASSWORD, SECRET_KEY, SITE_URL

docker compose up -d --build
```

If you would rather not touch Docker or set up a Python environment, download the deb / rpm or the portable tar.gz from the Releases page (dependencies are bundled; the target machine needs `python3.12`). Installation steps are in [docs/PACKAGING.md](docs/PACKAGING.md).

Then open:

| Page | URL |
|---|---|
| Site homepage | http://localhost:8080 |
| Admin login | http://localhost:8080/admin/login |

> The container port is bound to `127.0.0.1` only by default; for public access put Nginx / Caddy in front of it and enable HTTPS, as described in [Security Notes](#security-notes).

> **First-start admin**: the default username is `admin`; if `ADMIN_PASSWORD` is not set, the system **generates a random initial password**:
> - Startup log: `docker compose logs blog | grep 初始密码`
> - Or the file inside the container: `docker compose exec blog cat /data/initial_admin_password.txt`
>
> Change it immediately under "Admin → Settings" after logging in (the admin also shows a prominent reminder).
> To pin the initial password, set `ADMIN_PASSWORD=<your strong password>` in `.env` before the first start.
> If `SECRET_KEY` is unset, the backend generates one and saves it to `/data/.secret_key`, so sessions survive restarts.

### Check status

```bash
docker compose ps          # STATUS column shows healthy when all is well
docker compose logs -f     # follow the logs
curl http://localhost:8080/healthz   # {"status":"ok"}
```

Stop the service (**keeping data**):

```bash
docker compose down
```

When upgrading:

```bash
git pull
docker compose up -d --build   # the blog-data volume is kept
```

---

## Published Images (Docker Hub)

Image: `flykhan/inkstone` (linux/amd64 + linux/arm64 multi-arch), manifest list digest:

```
sha256:c51f4d06b5432d42b27d45782961134e81828dccac782d50555c2e6ba4192645
```


| Tag | Notes |
|---|---|
| `2.19.0` | Pinned version (current latest: native Mermaid diagrams — local bundle, lazy load, theme-aware) |
| `2.18.0` | Pinned version (current latest: interactive contribution heatmap, Unifont CJK subset, panel stays open while you pick) |
| `2.17.0` | Tag cloud view, contribution heatmap, font switcher |
| `2.16.0` | Appearance split into three menus (theme / layout / reading) |
| `2.15.0` | GitHub Pages live demo, layout width/sidebar toggles, Vim keys, bilingual README |
| `2.14.0` | Layout settings, Vim keys, comments toggle, article page trimmed, bilingual README, demo site |
| `2.13.4` | TOC jump offset fix (headings no longer hide under the sticky header) |
| `2.13.3` | Masthead title wraps only at Chinese punctuation |
| `2.13.2` | Homepage sidebar removed |
| `2.13.1` | Terminal skin mobile misalignment fix |
| `2.13.0` | Terminal skin + code line numbers + configurable featured block + sectioned settings + 8-combination color validation |
| `2.12.1` | Island skin code-block text color fix (`.prose pre code` no longer inherits the body ink color) |
| `2.12.0` | Pinned version (island skin + rounded font + 6-combination color validation) |
| `2.11.2` | Publish times later than "now" are pulled back to the save moment |
| `2.11.1` | Pixel font MIME fix |
| `2.11.0` | Dual-theme skins + admin default theme |
| `2.10.0` | Footer collapsed to one line |
| `2.9.1` | HTML page ETag and conditional requests |
| `2.9.0` | Structured data, table semantics and intrinsic image sizes |
| `2.8.0` | Print colors, accessibility and SEO/HTTP fixes |
| `2.7.0` | Per-post generated share cards |
| `2.6.0` | Import preserves the original timezone offset, slimmer first paint |
| `2.5.1` | Color guardrails, table semantics and scroll containers |
| `2.0.0` | Renamed to Inkstone + design rework + full Markdown/math + packages and signing |
| `1.1.0` | Previous generation (kept) |
| `1.1` | The 1.1.x line |
| `1.0.0` | Older releases (kept) |
| `latest` | Latest build |

```bash
docker pull flykhan/inkstone:2.13.0

# Use the in-repo release compose (no build, pulls the image)
docker compose -f docker-compose.release.yml up -d

# Another version without editing the file
INKSTONE_VERSION=2.6.0 docker compose -f docker-compose.release.yml up -d
```

The image contains no site data or secrets; the first start initializes SQLite and creates the admin from the `ADMIN_PASSWORD` environment variable (when unset, a random password is generated and written to `/data/initial_admin_password.txt`). Back up the data volume before upgrading.

---

## Deployment

The full walkthrough is [DEPLOYMENT.md](DEPLOYMENT.md): every environment variable explained, Caddy / Nginx reverse proxying, data backup and restore, upgrades, operational checks and troubleshooting. Reverse-proxy and systemd examples live in [deploy/](deploy/) (`Caddyfile`, `nginx.conf`, `inkstone.service`).

Three paths — pick one:

| Path | Command |
|---|---|
| Build from source | `cp .env.example .env` → edit `ADMIN_PASSWORD` / `SITE_URL` → `docker compose up -d --build` |
| Use a published image | `docker run -d --name inkstone -p 127.0.0.1:8080:8000 -v blog-data:/data -e ADMIN_PASSWORD='<replace with a strong password>' -e SITE_URL=https://blog.example.com flykhan/inkstone:2.13.0` |
| Bare-metal venv | `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`, then `uvicorn app.main:app --host 127.0.0.1 --port 8000`; for supervising use [deploy/inkstone.service](deploy/inkstone.service) |

If you do not want to assemble any of this yourself, the second row's `docker run` pulls a published image, gives every environment variable on the command line, and keeps data in the named volume `blog-data`.

You can also use the release artifacts directly: the `.deb` / `.rpm` and portable `tar.gz` from Releases, or the multi-arch images on `ghcr.io/flykhan/inkstone` (`linux/amd64`, `linux/arm64`). Full install, upgrade and uninstall steps are in [docs/PACKAGING.md](docs/PACKAGING.md).

What changed in each version, and whether an upgrade needs your hands, is recorded in [CHANGELOG.md](CHANGELOG.md) (including the 2.0.0 rename's compatibility notes and upgrade steps).

> **Release convention**: every release must add a `## [<version>]` section to `CHANGELOG.md` whose number matches the git tag (tag `v1.2.2` ↔ `## [1.2.2]`). The release pipeline extracts that section and pastes it into the GitHub Release notes; when the section is missing the release still succeeds, but the Release carries only an install summary and the pipeline log gets a `::warning::`.

---

## Local Development

Local development does not need Docker; it needs Python 3.11.5+ (3.12 recommended). The easiest way:

```bash
make dev              # create .venv, install deps, generate .env, seed demo data, start with reload
PORT=8099 make dev    # different port
SEED_DEMO=0 make dev  # skip the demo data
```

`make dev` calls `scripts/dev.sh`: it creates the virtualenv if missing, copies `.env.example` when there is no `.env`, seeds demo posts when they are absent (skipped when present), and finally starts `uvicorn --reload` on `127.0.0.1:8000`.

`DATA_DIR` / `DB_PATH` in `.env.example` are container paths (`/data`). On a bare machine, using that file as-is makes startup fail because writing to `/data` is not permitted; change those two lines to `./data` and `./data/blog.db`, or override them for one run:

```bash
DB_PATH=./data/blog.db make dev
```

Doing it by hand also works (this snippet explicitly exports local paths, so the container paths in `.env` cannot leak in):

```bash
python3 -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Use a local data directory (defaults to ./data/blog.db; tables and the admin are created on first start)
export DB_PATH=./data/blog.db
export SITE_URL=http://localhost:8000
export ADMIN_USERNAME=admin
export ADMIN_PASSWORD=admin123

uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open <http://localhost:8000>. The first startup logs a warning containing the default admin password.

> The local SQLite file lives at `./data/blog.db` (git-ignored); delete it to reset all site data.
> The app also reads a `.env` in the repository root at startup (without overriding variables that already exist), so after `cp .env.example .env` you can just run `uvicorn` — no need to export anything every time.

### Demo data

`make dev` seeds demo data once automatically. To target another database or re-seed on its own, use the seed script: it loads 12 posts, 10 approved comments, 4 cover images and one set of site settings into an empty database. It deduplicates by slug, so running it again just prints "all skipped":

```bash
DB_PATH=/tmp/zb-demo/blog.db ADMIN_PASSWORD=admin12345 .venv/bin/python scripts/seed_demo.py

# Serve with the same database
DB_PATH=/tmp/zb-demo/blog.db SITE_URL=http://127.0.0.1:8099 \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8099
```

The demo content lives in `scripts/demo_posts.py` (post bodies and comment threads) and the seeding logic in `scripts/seed_demo.py`. The script deletes the `hello-world` sample post written when the database is first created, and rewrites the site title, subtitle, author info and posts-per-page to demo values.

### Demo site (de-personalized)

Want to look at a working site first, or re-shoot the screenshots? You do not have to touch real data:

```bash
make demo                 # same as ./scripts/demo.sh, serves on http://127.0.0.1:8090
PORT=8091 make demo       # different port
DEMO_RESET=1 make demo    # delete data/demo/ and rebuild it first
```

What the script does:

- The database, cover images and `.secret_key` all live under a separate `data/demo/`, so the real `data/blog.db` and `data/uploads/` are **untouched**;
- The port is separate too (8090 by default). `DB_PATH=/data/blog.db` in `.env` is a container path, and the script explicitly `export`s over it — `config.load_dotenv` does not override variables that already exist, so it cannot drag you off course;
- It seeds demo data (12 posts, 10 approved comments, 4 cover images) and replaces every site field with a placeholder: title "砚边 · 示例站", subtitle "一个用来演示的博客模板", author "示例作者", footer "© {year} 砚边 · 演示站点", with the about page and repository URL left empty;
- Admin at <http://127.0.0.1:8090/admin>, default account `admin` / password `demo12345` (override with `ADMIN_USERNAME` / `ADMIN_PASSWORD`).

Overridable environment variables: `PORT` (default 8090), `HOST` (default `127.0.0.1`), `DEMO_DIR` (default `./data/demo`), `SEED_DEMO=0` (start an empty site without demo data), `RELOAD=1` (add `--reload`), `DEMO_RESET=1` (reset the demo directory; guarded — it refuses to run when `DEMO_DIR` does not look like a path under `data/`). Dependencies are reinstalled only when `requirements.txt` changes, so starting the demo site never waits on the network.

Every screenshot in this README was captured from that demo site with headless Chrome (`cdp_shot.py`, which supports `--skin` / `--theme` / `--width` / `--height` / `--eval` / `--login`); the command for each shot is listed in [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md). When re-shooting, **always pass `--theme` explicitly**: the browser profile remembers the previous light/dark choice, and omitting it produces screenshots of the wrong theme.

---

## Design System

Frontend styles are concentrated in `app/static/style.css`, and the design rules are written up in [docs/DESIGN.md](docs/DESIGN.md). Read that document before changing any UI; it contains:

- Color token values for the four skins — paper/ink/cinnabar, NES pixel, island and terminal — plus measured contrast ratios (4 skins × light/dark = 8 combinations)
- Font stacks, type scale, spacing, radii, shadows and animation durations
- How every component changes at the three `min-width` breakpoints (700 / 960 / 1100px) plus one `max-width: 699px` mobile override
- The component inventory (class names, key elements, modifier and state classes) and the matching template files
- State-class naming (`is-stuck` / `is-active` / `is-current` / `is-cursor`, …) and the accessibility checklist
- The reuse steps and template skeleton for adding a new page

Three conventions:

1. Colors, fonts, radii and breakpoints are only taken from the token blocks; when adding a color, extend all eight blocks (4 skins × light/dark) at once (`check_tokens.py` fails outright if any block is missing).
2. The frontend is not split into several CSS/JS files and pulls no external fonts, icon libraries or CDNs; the pixel and rounded fonts are self-hosted in-repo (Latin subsets only) and load only under their matching skin, while the terminal skin uses the system monospace stack and loads no font.
3. The admin (`/admin`) loads `style.css` first and then `admin.css`, reusing the same token set; the UI was redesigned along with the frontend, and since 2.13.0 the settings page is sectioned by `?section=` — the routing and field contract is in [SPEC.md](SPEC.md) §6 and §17.

---

## Environment Variables

Every variable has a safe default, so **the app starts without a `.env` at all**. `docker compose` reads the project root `.env` automatically for variable interpolation and injects it into the container.

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | Generated and persisted to `/data/.secret_key` | Session signing key. Set an explicit random value in production; changing it invalidates every login session |
| `DB_PATH` | `./data/blog.db` (inside the container `/data/blog.db`) | SQLite database path; fixed to `/data/blog.db` in the compose file |
| `ADMIN_USERNAME` | `admin` | Admin username created on first initialization (only when the database is empty) |
| `ADMIN_PASSWORD` | Randomly generated | Admin password created on first initialization; when blank a random one is generated, written to `/data/initial_admin_password.txt` and printed to the startup log |
| `TRUST_PROXY` | `false` | Set to `true` behind a reverse proxy to take the real client IP from `X-Forwarded-For` (used for rate limiting); keep `false` on a direct connection so the header cannot be forged |
| `MAX_BODY_BYTES` | `1048576` | Maximum request body size in bytes; over the limit returns 413 |
| `MAX_IMPORT_BYTES` | `26214400` | Request body limit for the admin's multi-file Markdown import (25MiB by default) |
| `SITE_URL` | `http://localhost:8080` | Absolute-link prefix for RSS / sitemap; use the real domain in public deployments |
| `SITE_TZ` | `Asia/Shanghai` | Display timezone (the database always stores UTC) |
| `BLOG_PORT` | `8080` | Host port mapping (the container always listens on 8000) |
| `ALLOW_COMMENTS` | `true` | Initial default for the comment feature (afterwards the admin settings win) |
| `COOKIE_SECURE` | `false` | Set to `true` for HTTPS deployments so cookies carry the Secure flag |
| `SESSION_MAX_AGE` | `604800` (7 days) | Session lifetime in seconds |
| `OG_CARD` | `true` | Post share-card switch. With `false`, `/og/<slug>.png` returns 404 and the post page's `og:image` falls back to the first in-body image |
| `OG_CACHE_DIR` | Empty (an `og-cache` directory next to the database; inside the container `/var/lib/inkstone/og-cache`) | On-disk cache directory for share cards |
| `OG_FONT_PATH` | Empty (uses the in-repo `app/static/fonts/og-title.otf`) | Custom share-card font; `.ttf/.otf/.ttc` supported |
| `WITH_OG_CARD` | `1` | Build-time only: whether `docker compose build` installs Pillow (+22 MB in the image). `0` skips it and cards degrade automatically |

Generating a `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Example `.env`:

```dotenv
SECRET_KEY=<replace with the random string from the command above>
ADMIN_PASSWORD=<replace with a strong password>
SITE_URL=https://blog.example.com
BLOG_PORT=8080
COOKIE_SECURE=true
```

Re-apply after changing environment variables:

```bash
docker compose up -d
```

---

## Directory Structure

```text
myblog/
├── SPEC.md                  # API contract and implementation spec (developer docs)
├── CHANGELOG.md             # Version history (Keep a Changelog style; release notes are extracted from here)
├── DEPLOYMENT.md            # Deployment guide (three methods, env vars, reverse proxy, backups, troubleshooting)
├── deploy/                  # Caddyfile / nginx.conf / inkstone.service examples
├── docs/
│   ├── BACKLOG.md           # Backlog (pending decisions / not scheduled / deliberately not doing / ops leftovers)
│   ├── DATABASE.md          # Database notes (schema, indexes, backup and restore, common SQL)
│   ├── DESIGN.md            # Frontend design system (tokens, breakpoints, components, accessibility)
│   ├── MARKDOWN.md          # Markdown and LaTeX math syntax manual
│   ├── PACKAGING.md         # Packaging and releases (tar.gz / deb / rpm / images)
│   └── schema.sql           # DDL exported from a real database; can build an empty DB by hand
├── requirements.txt         # Python dependencies
├── app/                     # Application source
│   ├── main.py              # FastAPI entry point (app.main:app)
│   ├── config.py            # Environment variables and configuration
│   ├── db.py                # SQLite initialization and connections
│   ├── auth.py              # Login sessions / CSRF
│   ├── repo.py              # Data access layer
│   ├── utils.py             # Shared utilities
│   ├── markdown_render.py   # Markdown rendering
│   ├── templating.py        # Jinja2 environment, filters and rendering helpers
│   ├── frontmatter.py       # Markdown frontmatter parsing (used by import)
│   ├── routes_public.py     # Public routes
│   ├── routes_admin.py      # Admin routes
│   ├── og_card.py           # Post share-card rendering (Pillow optional; degrades when missing)
│   ├── templates/           # Jinja2 templates
│   └── static/              # CSS / JS / favicon / share images / card font (no external deps)
├── docker/
│   └── entrypoint.sh        # Container entry point: fixes /data ownership, then drops privileges and execs
├── packaging/               # deb/rpm packaging: nfpm.yaml, systemd unit, env example, install scripts
├── .github/workflows/       # ci.yml (tests / audits / image build), release.yml (tag-driven releases)
├── scripts/
│   ├── dev.sh               # Entry point for make dev: venv + .env + demo data + reload
│   ├── demo.sh              # De-personalized demo site (own DB under data/demo/, port 8090)
│   ├── smoke_test.sh        # End-to-end smoke test (bash + curl; writes data)
│   ├── verify_site.py       # Site-wide audit (read-only: pages, SEO, RSS, cache headers)
│   ├── check_markdown.py    # Markdown/math rendering assertions (136 checks)
│   ├── check_tokens.py      # Color contrast and hardcoded-color checks (offline, no server needed)
│   ├── check_og.py          # Share-card line-break rules / footer domain / real-image assertions (needs Pillow)
│   ├── build_og_font.py     # Subsets the share-card font (build time; needs fontTools)
│   ├── seed_demo.py         # Seeds demo data
│   ├── demo_posts.py        # Demo posts and comment content
│   └── build_dist.py        # Builds the portable tar.gz (deb/rpm reuse its directory tree)
├── Dockerfile               # Multi-stage build
├── docker-compose.yml       # One-command deployment
├── .dockerignore
├── .env.example             # Environment variable example
├── Makefile                 # Common command wrappers
├── README.md                # English README (the one GitHub renders by default)
├── README.zh-CN.md          # Simplified Chinese README
└── data/                    # Local runtime SQLite (git-ignored)
```

The data layout inside the container:

```text
/data/
├── blog.db          # SQLite database (posts, comments, settings, users)
├── .secret_key      # Generated automatically when SECRET_KEY is not set
└── initial_admin_password.txt  # Random initial password, when ADMIN_PASSWORD is not set
```

---

## Data Backup & Restore

All data lives in the Docker volume `blog-data`, and the core of it is the single-file SQLite database `/data/blog.db`.

The schema, indexes, WAL settings, common SQL and known limitations are in [docs/DATABASE.md](docs/DATABASE.md), whose section 5 is dedicated to backup and restore; the complete DDL is in [docs/schema.sql](docs/schema.sql), so you can build an empty database by hand with `sqlite3 data/blog.db < docs/schema.sql`. What stays in this README is the handful of commands you will actually reach for.

### Option 1: Back up the database online (recommended, no downtime)

Use the standard library's `sqlite3.backup()` to take a consistent snapshot, then copy it to the host:

```bash
# 1. Create a consistent snapshot inside the container
docker compose exec -T blog python -c \
  "import sqlite3; s=sqlite3.connect('/data/blog.db'); d=sqlite3.connect('/data/blog.db.bak'); s.backup(d); d.close(); s.close()"

# 2. Copy it to the host
docker compose cp blog:/data/blog.db.bak "./blog-backup-$(date +%Y%m%d-%H%M%S).db"

# 3. Remove the temporary snapshot from the container
docker compose exec -T blog rm -f /data/blog.db.bak
```

### Option 2: Back up the whole data volume (including SECRET_KEY)

Stopping the service and archiving the whole volume is more thorough, and suits migrating to another server:

```bash
docker compose stop blog
docker run --rm -v blog-data:/data -v "$PWD":/backup alpine \
  tar czf "/backup/blog-data-$(date +%Y%m%d).tar.gz" -C /data .
docker compose start blog
```

> When `SECRET_KEY` is not set, the key is stored in `/data/.secret_key`. Keeping it along with the data on migration or restore avoids forcing every user to log in again.

### Restore

**Restoring the database file** (stop the service first, so you do not overwrite a database that is in use):

```bash
docker compose stop blog

# Overwrite the database in the container volume (the --entrypoint bypasses the privilege-dropping entry point, writing to the volume as root)
docker compose run --rm --no-deps --entrypoint sh blog \
  -c 'cat > /data/blog.db' < blog-backup-20261118-093000.db
docker compose run --rm --no-deps --entrypoint sh blog \
  -c 'chown 10001:10001 /data/blog.db'

docker compose start blog
```

**Restoring the whole data volume**:

```bash
docker compose down
docker volume rm blog-data
docker volume create blog-data
docker run --rm -v blog-data:/data -v "$PWD":/backup alpine \
  sh -c 'tar xzf /backup/blog-data-20261118.tar.gz -C /data && chown -R 10001:10001 /data'
docker compose up -d
```

> Backup files contain the entire site; keep them somewhere safe and never commit them to version control (`.gitignore` already ignores `*.db` and `backups/`).

---

## Security Notes

1. **Change the initial password immediately**: after logging in, go to "Admin → Settings → Change password". When `ADMIN_PASSWORD` is not set the password is random, but set a strong one only you know anyway.
2. **Set `SECRET_KEY` explicitly**: use a random value in `.env` (`python -c "import secrets; print(secrets.token_hex(32))"`) and keep `.env` safe.
3. **HTTPS is a must in production**: terminate TLS at a reverse proxy such as Nginx / Caddy, and set `COOKIE_SECURE=true` and `SITE_URL=https://your-domain`.
4. **Never expose the admin port directly to the internet**: map 8080 to localhost only (e.g. `127.0.0.1:8080:8000`) and let the reverse proxy serve it; or use a firewall / private network.
5. **Restrict the admin entry point**: for stronger security, add an IP allowlist or extra authentication for `/admin` at the reverse-proxy layer.
6. **Back up regularly**: back up the database and `.secret_key` on a schedule per the schemes above, and verify the restore procedure.
7. **Keep things updated**: watch for security updates to the base image and the application dependencies, and rebuild the image after upgrading.
8. **Keep comment moderation on**: leaving approval enabled keeps spam out of the public pages.

### Reverse proxy examples

Caddy (certificates handled automatically):

```caddyfile
blog.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

Nginx (TLS managed by certbot and friends):

```nginx
server {
    listen 443 ssl;
    http2 on;
    server_name blog.example.com;

    ssl_certificate     /etc/letsencrypt/live/blog.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/blog.example.com/privkey.pem;

    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Then update `.env`:

```dotenv
SITE_URL=https://blog.example.com
COOKIE_SECURE=true
# Enable behind a reverse proxy so rate limiting sees the real client IP
TRUST_PROXY=true
# For a public deployment, bind to localhost only and let the reverse proxy connect
# BLOG_PORT=8080 (together with a compose port mapping of 127.0.0.1:8080:8000)
```

---

## Common Commands

The project wraps its workflow in a Makefile:

```bash
make help      # list all targets
make init      # generate .env from .env.example
make dev       # local development: venv + demo data + reload (no Docker needed)
make demo      # de-personalized demo site (own DB under data/demo/, port 8090)
make build     # build the image
make up        # start in the background (builds on first run)
make down      # stop and remove containers (keeps the data volume)
make restart   # restart the service
make logs      # follow the logs
make ps        # show status
make shell     # open a shell inside the container
make smoke     # run the smoke test
make verify    # site-wide audit (read-only)
make test      # alias of smoke
make clean     # stop and remove containers, volumes and images (dangerous: deletes all data)
```

If you would rather not use make, talk to compose directly:

```bash
docker compose up -d --build
docker compose logs -f
docker compose down
```

---

## Smoke Tests

`scripts/smoke_test.sh` uses plain bash + curl (no jq / Python needed) to run end-to-end checks against a running instance:

```bash
# The default password only applies to an instance where ADMIN_PASSWORD=admin123 was set explicitly;
# for a random initial password, take it from the log or /data/initial_admin_password.txt.
BASE_URL=http://localhost:8080 ADMIN_USER=admin ADMIN_PASS=your-password ./scripts/smoke_test.sh
./scripts/smoke_test.sh http://localhost:8080 admin your-password
```

Covered flow:

1. `GET /healthz` health check
2. Login (cookie jar, `csrf_token` parsed from the login page)
3. Create and publish a post (`status=published`)
4. The post is visible on the homepage and on its detail page
5. `/feed.xml` RSS is reachable and contains the new post
6. The admin settings page is reachable
7. An anonymous comment is submitted (should land in the pending queue and stay private)
8. The admin approves the comment
9. The approved comment appears on the post page
10. The post is deleted and its page returns 404
11. Logging out redirects admin access back to the login page

Every step prints `[PASS]` / `[FAIL]` and the run ends with a summary; the exit code is `1` when anything failed, so it plugs straight into CI:

```bash
docker compose up -d --build
make smoke
```

### Site-wide audit (read-only)

`scripts/verify_site.py` uses only the Python standard library to check a running instance without writing any data:

```bash
make verify                                   # defaults to http://localhost:8080
make verify BASE_URL=http://127.0.0.1:8099

.venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099

# Machine-readable output (JSON to stdout, human-readable to stderr)
.venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 --json > report.json

# With a login cookie it also checks the /admin pages
.venv/bin/python scripts/verify_site.py --base http://127.0.0.1:8099 --cookie "blog_session=..."
```

### Color check (offline)

`scripts/check_tokens.py` needs no running server — it parses `app/static/style.css` directly:

```bash
.venv/bin/python scripts/check_tokens.py          # assert contrast and scan for hardcoded colors
.venv/bin/python scripts/check_tokens.py --list   # also print the ratio for every pair
```

It computes all **8 combinations** (paper-and-ink / NES pixel / island / terminal × light / dark), 155 contrast pairs in total including 11 print pairs: body text, secondary text, muted text and link colors must reach ≥ 4.5:1 against their backgrounds, and text colors such as `--accent` / `--pine` must pass on all four paper backgrounds (`--bg` / `--surface` / `--surface-2` / `--bg-deep`); decorative separators only print their ratio and do not count as failures. The 16 token blocks declared in `TOKEN_BLOCKS` (8 in `style.css` + 8 in `highlight.css`) must all exist and be non-empty — a missing block for one skin fails loudly instead of silently falling back to the ink palette (which would still show all-green contrast assertions, i.e. "declared but not actually applied" with nobody noticing). A hex color or a font stack outside the token blocks, or one that does not go through a `--font-*` token, is reported with its line number and fails the run — colors and fonts must have exactly one source. The CI test job runs it.

Five categories are checked: page reachability (including 404, `/feed.xml`, `/sitemap.xml`, and that `/admin` returns 303 when not logged in), HTML structure (number of `h1`s, `title`, `html lang`, image `alt`, form naming, whether in-site assets are fetchable, the theme-skin markers and the appearance menu — all 4 skins × 3 color modes must be present), SEO (OG tags, canonical, JSON-LD on post pages), whether RSS/sitemap are valid XML, and HTTP headers (static `immutable`, HTML `Cache-Control`, CSP, `/healthz`, the pixel font files). The exit code is `1` when anything fails.

---

## FAQ

### 1. Port 8080 is taken / I want a different port

Change `BLOG_PORT` in `.env`, then run `docker compose up -d`:

```dotenv
BLOG_PORT=9090
```

The container always listens on 8000; only the host mapping changes.

### 2. I forgot the admin password

There is no email recovery at the moment. Options:

- If you have a database backup, roll back to before the password change following [Restore](#restore);
- If no usable password remains and losing the data is acceptable, delete the volume and re-initialize:
  ```bash
  docker compose down -v
  docker compose up -d --build
  ```
  The first initialization then uses `ADMIN_USERNAME` / `ADMIN_PASSWORD` from `.env` (**all posts and comments are lost** — back up first, definitely).

### 3. Changes to `.env` have no effect

Environment variables are injected when the container is created, so changing them requires recreating it:

```bash
docker compose up -d --force-recreate
```

### 4. The container stays `unhealthy` after startup

```bash
docker compose logs --tail=200 blog
docker compose exec blog python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/healthz').read())"
```

The usual causes are a failing application start (missing dependency, port already in use, database permission problem); the log carries the full traceback.

### 5. Database permission error / `unable to open database file`

The entry point fixes `/data` ownership as root and then drops to UID 10001. If a manual copy left odd ownership, run:

```bash
docker compose run --rm --no-deps --entrypoint sh blog -c 'chown -R 10001:10001 /data'
docker compose restart blog
```

### 6. Changing `SECRET_KEY` logs everybody out

Expected: `SECRET_KEY` signs the session cookie, so changing it invalidates every existing session.

### 7. A comment was submitted successfully but is not visible

Comments need approval by default. Log into the admin → "Comments" → the pending list → click "Approve", then reload the post page. If comments are switched off in the site settings, the frontend does not show the comment form at all.

### 8. Dates and times look wrong

Set `SITE_TZ` (e.g. `Asia/Shanghai`) and recreate the container. Times are always stored in UTC; only the display timezone differs.

### 9. Can it be deployed offline / on an intranet?

Yes. The pages reference no external CDN, online font or third-party script, so once the image is built it runs fully offline. The first build needs access to PyPI to fetch the Python dependencies.

### 10. Does it support ARM64 / Raspberry Pi?

The base image `python:3.12-slim` is published multi-arch, and `docker compose build` builds fine for the local architecture.

### 11. How do I upgrade and keep my data?

```bash
git pull
docker compose up -d --build
```

Data lives in the named volume `blog-data`, so rebuilding the image does not touch posts, comments or settings. Back up before upgrading anyway.

### 12. Why are there two READMEs?

GitHub does **not** switch the README by the visitor's browser language — only the single root `README.md` is rendered (same-named files under `.github/` or `docs/` would actually override it). So this project uses the common layout: `README.md` is English (default) and [README.zh-CN.md](./README.zh-CN.md) is Simplified Chinese, with a one-line language switcher at the top of each file. The current language is bold and unlinked.

The two files keep the same heading levels, section order and table shapes, and only the text is translated — so `diff README.md README.zh-CN.md` shows immediately which part has not been synced yet. The Chinese version also carries a "translation status" note naming the version it corresponds to; if it ever lags behind, the English version wins.

---

## License

- **Program code**: open source under the [MIT License](LICENSE). Use, modify, distribute and commercialize freely as long as the copyright and license notice are kept; the Docker images also declare `licenses=MIT` in their OCI metadata.
- **Site content** (posts, uploaded images and site copy in the database / `/data`): copyright belongs to the author, all rights reserved by default; do not republish without permission. If you want your posts under an open license, switch them to CC BY / CC BY-NC-SA or similar yourself.
- **Third-party dependencies** (FastAPI, Jinja2, python-markdown, PyYAML, …): each under its own open-source license.
