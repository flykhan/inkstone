# 部署指南

「砚边」是 FastAPI + SQLite 的单用户博客。一个进程跑 uvicorn，一个可写的 `/data` 目录放数据库与图片，外面套一层反向代理或者先直接访问 8080。

三种部署方式各有一份可直接复制的命令：

| 方式 | 适合 | 需要 | 数据位置 |
|---|---|---|---|
| ① Docker Compose 从源码构建 | 想改代码、想跟 main 分支 | Docker 24+ / Compose v2.24+ | 命名卷 `blog-data` |
| ② `docker run` 已发布镜像 | 只想要一个能写的博客 | Docker 24+ | 命名卷或宿主目录 |
| ③ 裸机 venv + systemd | 没有 Docker、想用系统 Python 托管 | Python 3.11.5+、systemd | `/data` |

### 用安装包部署

不想自己装依赖、写 systemd 单元，就用发版打出来的安装包。三个入口，完整步骤（安装做了什么、升级、卸载、SELinux）在 [docs/PACKAGING.md](docs/PACKAGING.md)：

| 产物 | 安装 | 数据位置 |
|---|---|---|
| `.deb` / `.rpm` | `sudo apt install ./inkstone_<version>_amd64.deb`，或 `sudo dnf install ./inkstone-<version>-1.x86_64.rpm`（ARM 机器换成 `_arm64.deb` / `.aarch64.rpm`），然后 `sudo systemctl enable --now inkstone`；目标机的 `python3` 必须是 3.12 | `/var/lib/inkstone` |
| 便携 `tar.gz` | 解到 `/opt/inkstone`，建系统用户 `inkstone`，装包内 `deploy/inkstone.service` | `/var/lib/inkstone` |
| Docker 镜像 | `docker pull ghcr.io/flykhan/inkstone:<version>`（`linux/amd64` + `linux/arm64`；Docker Hub 的 `flykhan/inkstone` 仍是 `amd64` 单架构） | 卷 `/data` |

装包方式的程序在 `/opt/inkstone`、配置在 `/etc/inkstone.env`、默认监听 `127.0.0.1:8000`，下文第 5 节的反向代理示例把上游换成本机 `8000` 即可。

本文所有示例里的占位符，照下表替换：

| 占位符 | 换成 |
|---|---|
| `blog.example.com` | 你的域名 |
| `admin@example.com` | 你的邮箱（ACME 证书通知用） |
| `127.0.0.1` | 反向代理与应用的同一台机器，一般不用改 |
| `请替换为强密码` | 自己生成的密码，至少 16 位 |
| `<version>` | 安装包的版本号，例如 `1.2.0`（不带 `v`） |
| `<仓库地址>` | 你 clone 的来源，例如 GitHub 上的仓库页 |

> 数据目录、`SECRET_KEY`、备份文件里都有站点全部内容，别提交进 git。

---

## 0. 前置要求

| 项 | 要求 | 说明 |
|---|---|---|
| Docker | 24+ | 方式①② |
| Docker Compose | v2.24+ | 用了 `env_file.required: false`；更低版本要先手动建 `.env` |
| Python | 3.11.5+ | 方式③；镜像与安装包固定 3.12 |
| 反向代理 | Caddy 2.x 或 Nginx 1.25+ | 公网访问 HTTPS 时用，示例见 `deploy/` |
| 内存 | 512MB 起 | 单进程 uvicorn，空闲时占用不高 |
| 磁盘 | 镜像约 200MB + 你的内容 | 镜像含 Python 3.12 与依赖；数据库与图片另算 |
| 端口 | 一个本机端口（默认 8080） | 容器内固定 8000，宿主机映射可改 `BLOG_PORT` |

镜像只发布了 `linux/amd64`。在 ARM 机器（树莓派、Apple Silicon、ARM 云主机）上，方式②要加 `--platform linux/amd64` 走模拟，或者直接用方式①在本机构建。

---

## 1. 方式一：Docker Compose 从源码构建

```bash
git clone <仓库地址> inkstone
cd inkstone

cp .env.example .env
```

打开 `.env`，至少改这两行：

```dotenv
# 首次建库时创建的管理员密码；留空会生成随机密码并写到 /data/initial_admin_password.txt
ADMIN_PASSWORD=请替换为强密码
# RSS / sitemap / canonical 用的绝对地址前缀
SITE_URL=https://blog.example.com
```

启动：

```bash
docker compose up -d --build
docker compose ps                      # STATUS 显示 healthy 即正常
curl -s http://127.0.0.1:8080/healthz  # {"status":"ok","service":"paper-blog"}
```

后台入口 `http://127.0.0.1:8080/admin/login`，用户名取 `.env` 里的 `ADMIN_USERNAME`（默认 `admin`）。

`.env` 里的 `/data` 是容器内路径，跟着镜像走，不用改成宿主路径。宿主机默认只映射到 `127.0.0.1`，对外访问走第 5 节的反向代理。

没设 `ADMIN_PASSWORD` 时，密码有两处可查：

```bash
docker compose logs blog | grep 初始密码
docker compose exec blog cat /data/initial_admin_password.txt
```

两种方式拿到的都是随机值，登录后到「后台 → 设置」改成自己的。首次建库的管理员带 `must_change_password=1`，后台会一直提醒到密码被改过。

停止（保留数据）：`docker compose down`。连数据一起删：`docker compose down -v`（会把文章、评论、图片全删掉）。

---

## 2. 方式二：`docker run` 用已发布镜像

镜像在 Docker Hub：`flykhan/inkstone`，当前标签 `2.13.0`（旧版本 `2.12.1` / `2.12.0` / `2.11.2` / `2.11.1` / `2.11.0` / `2.10.0` / `2.9.1` / `2.7.0` / `2.0.0` 都保留，`latest` 跟随最新构建）。

不想写 `docker run` 的话，仓库里的 `docker-compose.release.yml` 等价于下面这一串，只拉镜像不构建：

```bash
INKSTONE_VERSION=2.13.0 docker compose -f docker-compose.release.yml up -d
```

不写 `INKSTONE_VERSION` 就用文件里的默认值——那个默认值必须与 `CHANGELOG.md` 顶部版本一致，`scripts/check_version.py`（`make version`）会校验，CI 里也跑，所以不会出现「照文档装回旧版」。

```bash
docker volume create blog-data

docker run -d \
  --name inkstone \
  --restart unless-stopped \
  -p 127.0.0.1:8080:8000 \
  -v blog-data:/data \
  -e SITE_URL=https://blog.example.com \
  -e SITE_TZ=Asia/Shanghai \
  -e ADMIN_USERNAME=admin \
  -e ADMIN_PASSWORD='请替换为强密码' \
  -e COOKIE_SECURE=true \
  -e TRUST_PROXY=true \
  flykhan/inkstone:2.13.0

curl -s http://127.0.0.1:8080/healthz
docker logs inkstone | grep 初始密码   # 没给 ADMIN_PASSWORD 时看这里
```

想把数据放在宿主机的普通目录（备份、rsync 更方便），把 `-v blog-data:/data` 换成绑定挂载：

```bash
sudo mkdir -p /srv/inkstone/data
sudo chown 10001:10001 /srv/inkstone/data      # 容器内以 uid 10001 运行

docker run -d --name inkstone --restart unless-stopped \
  -p 127.0.0.1:8080:8000 \
  -v /srv/inkstone/data:/data \
  -e SITE_URL=https://blog.example.com \
  -e ADMIN_PASSWORD='请替换为强密码' \
  flykhan/inkstone:1.1.1
```

Fedora / RHEL / CentOS 上绑定挂载要带 SELinux 标签（见第 9 节 Q3），把上面那行换成：

```text
-v /srv/inkstone/data:/data:z
```

常用操作：

```bash
docker restart inkstone
docker logs -f --tail=200 inkstone
docker stop inkstone && docker rm inkstone   # 数据在卷里，不丢
```

镜像不含站点数据与密钥，首次启动自动建库。升级时把镜像标签换成新版本，重跑同一条 `docker run`（先 `docker rm -f` 旧容器，卷不动）。

---

## 3. 方式三：裸机 venv + systemd

下面假设：应用装在 `/opt/inkstone`，专用系统用户 `blog`，数据在 `/data`，只监听 `127.0.0.1:8000`。

```bash
# 1) 用户与目录
sudo useradd --system --home-dir /opt/inkstone --shell /usr/sbin/nologin blog
sudo install -d -o blog -g blog -m 750 /data
sudo install -d -o blog -g blog -m 755 /opt/inkstone

# 2) 代码与虚拟环境
sudo -u blog git clone <仓库地址> /opt/inkstone
sudo -u blog python3 -m venv /opt/inkstone/.venv
sudo -u blog /opt/inkstone/.venv/bin/pip install -r /opt/inkstone/requirements.txt
```

环境变量单独放一个文件，systemd 以 root 读入后再降权到 `blog`：

```bash
sudo tee /etc/inkstone.env >/dev/null <<'EOF'
DATA_DIR=/data
DB_PATH=/data/blog.db
SITE_URL=https://blog.example.com
SITE_TZ=Asia/Shanghai
ADMIN_USERNAME=admin
# ADMIN_PASSWORD=请替换为强密码
COOKIE_SECURE=true
TRUST_PROXY=true
EOF
sudo chown root:blog /etc/inkstone.env
sudo chmod 640 /etc/inkstone.env
```

`DB_PATH` 必须写绝对路径。默认值 `./data/blog.db` 会落在代码目录里，而下面的单元文件把代码目录设成只读，启动会直接失败。

仓库根目录如果留着 `.env`（本地开发带过来的那种），应用启动时会读它，但不会覆盖已经存在的环境变量，所以 `/etc/inkstone.env` 里的值优先。

装单元文件并启动：

```bash
sudo cp /opt/inkstone/deploy/inkstone.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now inkstone
systemctl status inkstone --no-pager
curl -s http://127.0.0.1:8000/healthz
```

看日志用 `journalctl -u inkstone -f`，单元文件里的加固项在 `deploy/inkstone.service` 注释里逐条写了。仓库放在 `/home/...` 下时，把 `ProtectHome=yes` 改成 `no`，否则服务读不到代码。

手动跑一次（排错用，前台输出；`640 root:blog` 才能让 `blog` 读到自己那份配置）：

```bash
sudo -u blog bash -c 'set -a; . /etc/inkstone.env; set +a; \
  exec /opt/inkstone/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000'
```

裸机与 Docker 只有一处差别容易忽略：图片上传目录跟着数据库走。`/data/blog.db` 对应的上传目录是 `/data/uploads/`，反向代理要直出图片时指向这里。

---

## 4. 环境变量

代码里的真实默认值来自 `app/config.py`，`.env.example` 与两个 compose 文件给的是容器场景的取值。

| 变量 | 默认值 | 必填 | 说明 |
|---|---|---|---|
| `SECRET_KEY` | 无，自动生成到 `/data/.secret_key` | 否 | 会话与 CSRF 的签名密钥。显式设置更稳，换掉之后所有登录会话失效 |
| `ADMIN_USERNAME` | `admin` | 否 | 首次建库的管理员用户名，只在数据库里没有用户时生效 |
| `ADMIN_PASSWORD` | 空（生成随机密码） | 否 | 首次建库的管理员密码。留空时随机生成，写进 `/data/initial_admin_password.txt` 并打印到启动日志 |
| `SITE_URL` | `http://localhost:8080` | 对外部署时必填 | 绝对地址前缀，影响 canonical、Open Graph、RSS 与 sitemap。留着 localhost 会让这些链接全指向本机 |
| `SITE_TZ` | `Asia/Shanghai` | 否 | 页面展示时区。写错或写不存在的时区会静默回退成 UTC；数据库里存的一直是 UTC |
| `DB_PATH` | `./data/blog.db`（容器内 `/data/blog.db`） | 否 | SQLite 文件路径。`uploads/` 与 `.secret_key` 都落在它所在目录 |
| `DATA_DIR` | `/data` | 否 | 只给容器入口脚本用（建目录、chown 给 uid 10001）。应用代码不读这个变量 |
| `ALLOW_COMMENTS` | `true` | 否 | 评论的初始化默认开关，只在首次建库时写入，之后以后台设置为准 |
| `COOKIE_SECURE` | `false` | HTTPS 时填 `true` | 会话 Cookie 带 `Secure` 标记。开着却用 HTTP 访问会登不上 |
| `SESSION_MAX_AGE` | `604800` | 否 | 会话有效期（秒），默认 7 天 |
| `PORT` | `8000` | 否 | `app/config.py` 里有这个字段，目前代码没有使用它。实际监听端口由 `uvicorn --port` 或容器映射决定 |
| `TRUST_PROXY` | `false` | 反向代理后填 `true` | 从 `X-Forwarded-For` 取真实客户端 IP（登录与评论限流用）。直连时保持 `false`，否则请求头可以伪造 |
| `MAX_BODY_BYTES` | `1048576` | 否 | 普通请求体上限（1MiB），超了返回 413 |
| `MAX_IMPORT_BYTES` | `26214400` | 否 | `/admin/import` 与 `/admin/media` 的请求体上限（25MiB），单独放宽 |
| `OG_CARD` | `true` | 否 | 文章分享卡（`/og/<slug>.png`）开关。设 `false` 后卡片路由 404，文章页 `og:image` 退回正文首图 |
| `OG_CACHE_DIR` | 空（数据库同目录下 `og-cache`） | 否 | 卡片磁盘缓存目录。容器镜像里预设 `/var/lib/inkstone/og-cache`；装 deb/rpm 时该路径已在 systemd 的 `ReadWritePaths` 里 |
| `OG_FONT_PATH` | 空（用包内自带的 `app/static/fonts/og-title.otf`） | 否 | 自定义卡片字体（`.ttf/.otf/.ttc`）。路径不存在会降级，不影响启动 |
| `WITH_OG_CARD` | `1` | 否 | **只在 `docker compose build` 时用**：1 = 镜像里装 Pillow（镜像 231 MB → 261 MB），0 = 不装，卡片自动降级 |
| `BLOG_PORT` | `8080` | 否 | 只在两个 compose 文件里用：宿主机映射端口。容器内固定 8000 |
| `DATA_VOLUME` | `blog-data` | 否 | 只在 compose 里用：命名卷的名字，同机多实例或迁移时改 |

布尔变量接受 `1` / `true` / `yes` / `on`（大小写不敏感），其他值一律当假。

两处补充：

- 仓库地址（页脚和关于页的「源码」链接）在「后台 → 设置」里改，存进数据库的 `site_repo_url`，不读环境变量。
- 改了 `.env` 要 `docker compose up -d --force-recreate` 才生效，环境变量是在容器创建时注入的。

生成 `SECRET_KEY`：

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

---

## 5. HTTPS 反向代理

应用本身不处理 TLS。两种做法，示例文件都在 `deploy/`：

- `deploy/Caddyfile`：Caddy 自动申请与续期证书
- `deploy/nginx.conf`：Nginx + 你自己的证书（certbot 等签发）

两套示例的共同点：

| 要点 | 值 / 做法 | 为什么 |
|---|---|---|
| 上游地址 | `127.0.0.1:8080`（对应 compose 的 `BLOG_PORT`，裸机是 `8000`） | 应用默认只绑本机 |
| `Host` | 传原始域名 | 应用生成的绝对地址来自 `SITE_URL`，但代理层别让上游看到 `127.0.0.1` |
| `X-Forwarded-For` | `$proxy_add_x_forwarded_for`（Nginx）/ Caddy 自动 | 真实客户端 IP，只有 `TRUST_PROXY=true` 时才被采用 |
| `X-Forwarded-Proto` | `$scheme`（Caddy 自动） | 供 `uvicorn --proxy-headers --forwarded-allow-ips` 还原 scheme（尾斜杠 307 的 Location 才不会掉回 http）；应用判断 HTTPS 用的是 `COOKIE_SECURE` |
| `client_max_body_size` | 至少 `30m` | 后台导入上限 25MiB，卡在代理层会直接 413，应用日志里看不到这条请求 |
| 静态资源直出 | 默认不做 | `app/static` 打在镜像里；直出会绕过应用设的 `?v=` immutable 缓存头 |
| HSTS | 代理层补，串里带 `includeSubDomains` | 应用不发 `Strict-Transport-Security`，只发 CSP、`X-Frame-Options`、`X-Content-Type-Options`、`Referrer-Policy`；`includeSubDomains` 的前提是所有子域也只走 https |

> **两个开关是分开的，别只开一半。**
> `--proxy-headers --forwarded-allow-ips`（uvicorn 层，已写进 `Dockerfile`、`docker-compose.yml` 与两个 systemd unit）决定
> `request.url.scheme` 与客户端地址能否从 `X-Forwarded-Proto` / `X-Forwarded-For` 还原；
> `TRUST_PROXY=true`（应用层）决定限流、评论与登录日志里是否用真实客户端 IP。
> 只开前者：尾斜杠 `307` 已经能跳到 https，但后台日志里的访客 IP 全是代理地址；
> 只开后者：307 仍会把 https 访客送回明文 http。生产上两个一起开。

启用反代后，`.env`（或 `/etc/inkstone.env`）跟着改三行，然后重建容器：

```dotenv
SITE_URL=https://blog.example.com
COOKIE_SECURE=true
TRUST_PROXY=true
```

Caddy 一套的完整步骤：

```bash
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile     # 先替换域名和邮箱
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
curl -s https://blog.example.com/healthz
```

Nginx 一套的完整步骤：

```bash
sudo cp deploy/nginx.conf /etc/nginx/conf.d/inkstone.conf   # 先替换域名和证书路径
sudo nginx -t
sudo systemctl reload nginx
```

验证反代真的生效，看这两个响应头（静态资源）：

```bash
curl -sI https://blog.example.com/static/style.css?v=1 | grep -i cache-control
# public, max-age=31536000, immutable
```

看到 `immutable` 说明请求打到了应用——代理层直出文件的话，这个头就没有了。

如果开了 `gzip on`，注意 `Vary: Accept-Encoding` 会发两遍：应用自己的 `GZipMiddleware` 发一次，`gzip_vary` 再发一次。让一边独占即可（nginx 侧 `proxy_hide_header Vary;` 加 `add_header Vary Accept-Encoding always;`，并 `gzip_vary off;`），否则同一个 URL 的缓存键会分裂。

反代这边**不要**再给 `/static/`、`/uploads/` 写 `expires`。`expires 1d` 会把应用发的 `max-age=31536000, immutable` 覆盖成一天，`?v=` 那套缓存失效策略跟着就废了；`/uploads/` 同理（应用对上传文件发一天，因为它们不带宽缓存指纹）。代理只管转发和压缩，缓存头交给应用统一定。

---

## 6. 数据与备份

所有可变状态都在一个目录里：

```text
/data/
├── blog.db                     # SQLite：文章、评论、设置、用户
├── blog.db-wal                 # WAL 日志，未 checkpoint 的最新事务在这里
├── blog.db-shm                 # WAL 的共享内存索引
├── uploads/                    # 后台上传的图片（/uploads/xxx 对外提供）
├── .secret_key                 # 未设置 SECRET_KEY 时自动生成并持久化
└── initial_admin_password.txt  # 未设置 ADMIN_PASSWORD 时生成的随机初始密码
```

`blog.db-wal` 和 `blog.db-shm` 不是垃圾文件。只拷 `blog.db` 会丢掉最近提交的事务。方式① 只导出正文（不带评论、设置、密码哈希），方式② 走 SQLite 的备份接口拿整站状态，方式③ 停机打包整个目录。表结构与常用 SQL 见 [docs/DATABASE.md](docs/DATABASE.md)。

### 三种备份方式

**① 导出全部文章为 Markdown（内容层面）**

登录后台 → 「工具」页的「导出全部文章」卡片 → 「下载 Markdown ZIP」，得到 `inkstone-posts-YYYYMMDD.zip`：每篇文章一个 `.md`，带 title / date / tags / slug / summary / status 的 YAML frontmatter，正文是原始 Markdown，包内附一份 README.txt。这批文件可以直接在「导入」页导回来，也能拿去 Hexo / Hugo。

**② 下载数据库（整站状态，含评论、设置、密码哈希）**

同一页的「数据库备份」卡片 → 「下载数据库备份」，得到 `inkstone-backup-YYYYMMDD-HHMMSS.db`。服务端用 `sqlite3` 的 backup API 生成一致性副本，出包前跑一次 `PRAGMA integrity_check`，校验不过就不会给你一个坏文件。

同样的操作在没有后台会话时可以做（命名卷部署）：

```bash
docker compose exec -T blog python -c \
  "import sqlite3; s=sqlite3.connect('/data/blog.db'); d=sqlite3.connect('/data/bak.db'); s.backup(d); d.close(); s.close()"
docker compose cp blog:/data/bak.db "./blog-$(date +%F-%H%M).db"
docker compose exec -T blog rm -f /data/bak.db
```

镜像里没有 `sqlite3` 命令行，所以走 Python 标准库；宿主机装了 `sqlite3` 且用绑定目录挂载时可以直接：

```bash
sqlite3 /srv/inkstone/data/blog.db ".backup '/srv/inkstone-backup/blog-$(date +%F-%H%M).db'"
```

**③ 整卷 / 整个目录打包（迁移或冷备）**

```bash
docker compose stop blog
docker run --rm -v blog-data:/data alpine tar czf - -C /data . > "blog-data-$(date +%F).tar.gz"
docker compose start blog
```

写宿主机目录的方式（`-v "$PWD":/backup`）在 Fedora / RHEL 上要给挂载加 `:z`，否则容器里写不进去；上面用 stdout 重定向就没有这个问题。

绑定目录部署可以直接 `tar czf blog-data-$(date +%F).tar.gz -C /srv/inkstone data`，不停服也能打包，但拿到的 `blog.db` 需要配合 WAL 一起看，恢复前先跑一次完整性检查。

### 恢复

停服再覆盖，覆盖完把旧的 WAL 删掉，否则 SQLite 会拿过期的 WAL 去补一个刚换掉的数据库：

```bash
docker compose stop blog
docker compose run --rm --no-deps --entrypoint sh blog -c 'cat > /data/blog.db' < blog-2026-12-16-0930.db
docker compose run --rm --no-deps --entrypoint sh blog \
  -c 'rm -f /data/blog.db-wal /data/blog.db-shm && chown 10001:10001 /data/blog.db'
docker compose start blog
curl -s http://127.0.0.1:8080/healthz
```

绑定目录就是 `cp` 加 `chown 10001:10001` 加删除 `-wal` / `-shm`。恢复完先在后台翻一遍文章列表和评论数，再决定是否继续用。

### 换机器迁移

1. 旧机器上备份：`docker compose stop blog`，按方式③ 打包整个 `/data`。
2. 新机器 clone 同一份代码，`cp .env.example .env`，`SITE_URL`、`ADMIN_USERNAME` 与旧机器保持一致。
3. `docker volume create blog-data`，把 tar 解开进卷，属主统一 `chown -R 10001:10001 /data`。
4. `docker compose up -d`，用旧的 `SECRET_KEY`（或随卷一起带过来的 `/data/.secret_key`）继续，否则所有会话失效。
5. DNS 切过去，`curl -s https://blog.example.com/healthz`，再打开一篇带图片的文章确认 `/uploads/` 能取到。

---

## 7. 升级

升级前先备份（第 6 节②），三种部署各一条命令：

```bash
# 方式一：源码构建
git pull && docker compose up -d --build

# 方式二：已发布镜像
docker pull flykhan/inkstone:1.1.1
docker rm -f inkstone && docker run …   # 用第 2 节的原命令重跑，卷保持不变

# 方式三：裸机
sudo -u blog git -C /opt/inkstone pull
sudo -u blog /opt/inkstone/.venv/bin/pip install -r /opt/inkstone/requirements.txt
sudo systemctl restart inkstone
```

数据兼容性：启动时会做三件事，都不需要人工迁移。

- `CREATE TABLE IF NOT EXISTS` 建出缺的表（例如 `post_tags`）；
- 给旧库的 `users` 补 `session_version`、`must_change_password` 两列；
- 用 `posts.tags` 回填 `post_tags`，只在数量对不上时重建。

表结构只加不删，回滚到旧版本镜像时旧代码仍然能读新库（看不到新表而已）。回滚方式：`git checkout <旧 tag>` 后重新 `docker compose up -d --build`，或者把镜像标签换回旧的。

浏览器缓存：CSS / JS 的 URL 带 `?v=<asset_version>`，这个值是进程启动时间戳。升级重启后版本号变了，`immutable` 长缓存自动失效，不需要教用户按 Ctrl+F5。页面 HTML 走 `Cache-Control: public, max-age=0, must-revalidate`，每次导航都回源校验；后台页面是 `no-store`。

---

## 8. 运维检查

### 健康检查

```bash
curl -s http://127.0.0.1:8080/healthz
# {"status":"ok","service":"paper-blog"}

docker inspect --format '{{.State.Health.Status}}' inkstone   # healthy
```

`/healthz` 会真的对数据库执行一次 `SELECT 1`，数据库打不开时返回 503 和 `{"status":"error"}`。它只注册了 GET，`curl -I`（HEAD）会拿到 405，用 `curl -s` 就行。镜像自带 `HEALTHCHECK`（30s 一次、超时 5s、连续 3 次失败标记 unhealthy、启动宽限 10s），compose 的 `docker compose ps` 直接显示结果。

### 日志

应用往 stdout 打日志，格式是 `时间 级别 logger: 内容`，访问日志在末尾带毫秒耗时：

```text
2026-12-16 00:36:11,921 INFO paper: GET / -> 200 32.3ms
2026-12-16 00:32:53,901 WARNING paper: 未设置 ADMIN_PASSWORD，已生成随机初始密码：...（请登录后立即修改）
2026-12-16 00:32:53,904 INFO paper: 博客已就绪：数据库 /data/blog.db
```

`/static/`、`/uploads/`、`/healthz` 不写访问日志，所以日志里剩下的是页面与 API 请求。挑慢请求：

```bash
docker compose logs blog | awk '$NF ~ /ms$/ {t=$NF; sub("ms","",t); if (t+0 > 300) print}'
journalctl -u inkstone -o cat | awk '$NF ~ /ms$/ {t=$NF; sub("ms","",t); if (t+0 > 300) print}'
```

`->` 后面是状态码，末列是耗时。404 集中在某个前缀上，多半是反代把它转成了 `/` 或者静态资源路径写错。

### 三个容易踩的配置项

- **`SECRET_KEY` 轮换**：会话 Cookie 用这个密钥签名，换掉之后所有人都要重新登录（包括你自己）。轮换前先确认 `.secret_key` 或 `.env` 里的旧值有备份，想在不停机的情况下让某个用户退登，改密码即可——后台改密码会把 `session_version` 加一，旧会话立刻失效。
- **`SITE_URL` 留着默认值**：canonical、Open Graph、RSS、sitemap 会全部指向 `http://localhost:8080`，搜索引擎抓到的是本机地址。启动日志里有对应警告，看到就改。
- **反代后没开 `TRUST_PROXY`**：所有访客在限流与日志里都是 `127.0.0.1`，一个人刷爆评论限流会让所有人一起被挡住。

---

## 9. 常见问题

### Q1. 端口被占用（`address already in use`）

```bash
ss -lntp | grep 8080
```

换端口：`.env` 里 `BLOG_PORT=9090`，`docker compose up -d`；裸机改单元文件的 `--port`，同时改反代上游。容器内始终是 8000，只有宿主机这侧变。

### Q2. `PermissionError: [Errno 13] Permission denied: '/data/uploads'` 或 `unable to open database file`

两种原因，先分清楚再动手。

一种是宿主目录属主不对。容器内以 uid/gid 10001 运行，绑定挂载的目录如果是 root 或你自己的账号建的，写不进去。入口脚本以 root 起，第一件事就是 `chown -R 10001:10001 /data`，所以大多数情况它自己修好了；修不好的是 `--user` 启动、只读挂载、rootless Docker。

```bash
sudo chown -R 10001:10001 /srv/inkstone/data
docker compose restart blog
```

命名卷一般不会有这个问题，卷属主由 Docker 在首次挂载时设置。

另一种是 SELinux，属主全对也照样被拒，见下一条。

### Q3. Fedora / RHEL / CentOS 上绑定挂载起来就退出

本机实测（SELinux `Enforcing`，挂一个全新的 `/tmp/zzbind`）：容器 6 秒后退出，`docker ps` 显示 `Exited (3)`，日志末尾是

```text
File "/usr/local/lib/python3.12/pathlib.py", line 1311, in mkdir
    os.mkdir(self, mode)
PermissionError: [Errno 13] Permission denied: '/data/uploads'
ERROR:    Application startup failed. Exiting.
```

`ls -l` 看不出问题，因为挡路的是 SELinux 标签。同一目录加上 `:z` 重新跑，容器起来就是 `healthy`，`/data` 里的文件属主变成 10001。

```text
# docker run：把 -v /srv/inkstone/data:/data 换成
-v /srv/inkstone/data:/data:z

# compose：
volumes:
  - /srv/inkstone/data:/data:z
```

`:z` 给目录打共享标签，`:Z` 是独占标签（同一个目录只给一个容器用时更严）。`sudo journalctl -t audit | grep denied` 里有 `avc: denied` 就能确认是这个原因。

### Q4. 上传文件得到 413

两个上限，两个位置：

| 层 | 默认 | 改哪里 |
|---|---|---|
| 应用，普通请求 | 1MiB（`MAX_BODY_BYTES`） | `.env` / 单元环境文件 |
| 应用，导入与媒体上传 | 25MiB（`MAX_IMPORT_BYTES`） | 同上 |
| 反向代理 | Nginx 默认 1MB | `client_max_body_size 30m;` |

后台「媒体」单文件限 10MB、导入页单文件限 5MB、单次最多 50 个文件，这些是应用内的业务限制，和上面三档上限是两回事。改完应用侧要重建容器（`docker compose up -d --force-recreate`），改代理侧 `nginx -s reload` 就够。

### Q5. canonical / RSS / sitemap 里全是 localhost

`SITE_URL` 没改。改成 `https://blog.example.com` 后重建容器，再抓一次：

```bash
curl -s https://blog.example.com/feed.xml | head -20
```

### Q6. 时间显示差 8 小时（或差了别的时区）

数据库里存的是 UTC，展示靠 `SITE_TZ`。设成 `Asia/Shanghai`、`Europe/Berlin` 这类 IANA 名称，别写 `CST` 这种有歧义的缩写；写了不存在的值会静默回退 UTC，日志里不会报警。

### Q7. `database is locked`

SQLite 是单写者模型，应用为此做了三件事：WAL 模式、每个连接 `busy_timeout=15000`、每个请求一条短连接。仍然锁住时按顺序排查：

1. 是不是开了多个 uvicorn worker（`--workers 4`）？别开，SQLite 的写入瓶颈不在 CPU。
2. 数据库是不是放在 NFS / SMB / 网络盘上？WAL 需要可靠的共享内存，网络盘会锁死或损坏，只能改回本地磁盘。
3. 有没有别的进程持有写事务：手工 `sqlite3` 会话没退出、备份脚本卡住、后台正在导出。`lsof /data/blog.db` 看一眼。

### Q8. 改了 `.env` 没反应

环境变量在容器创建时注入，改文件不会热更新：

```bash
docker compose up -d --force-recreate
```

裸机改完 `/etc/inkstone.env` 要 `sudo systemctl restart inkstone`。

### Q9. 忘记管理员密码

没有邮件找回。有数据库备份就按第 6 节回滚；没有的话，密码哈希在 `users.password_hash`，可以用 `python3 -c "..."` 走一遍同样的 PBKDF2 流程覆盖（格式 `pbkdf2_sha256$260000$salt$hash`，见 [docs/DATABASE.md](docs/DATABASE.md) 的常用 SQL）。删除数据卷重来会丢掉全部内容，别作为第一选择。

---

## 10. 安全清单

上线前逐条过一遍：

1. **改掉初始管理员密码**：后台 → 设置 → 修改密码。没设 `ADMIN_PASSWORD` 时生成的随机密码会带 `must_change_password` 标记，后台一直提醒到改过；显式设了 `ADMIN_PASSWORD` 的那份不带标记，也照样装完就改。
2. **全站 HTTPS**：TLS 在反向代理终止，`COOKIE_SECURE=true` 与 `SITE_URL=https://…` 一起打开。三个配置错一个，要么登不上，要么链接指向 http。
3. **`.env` 不进 git**：仓库的 `.gitignore` 已经忽略 `.env` 与 `*.db`，服务端把 `.env` 权限设成 `600`。
4. **应用端口只绑本机**：`-p 127.0.0.1:8080:8000`，不要写成 `-p 8080:8000` 就对外开了后台。
5. **后台入口加一层限制**：在反向代理给 `/admin` 加 IP 白名单或 basic auth（`deploy/nginx.conf` 里有注释掉的例子）。应用自身的登录是唯一一道门。
6. **`uploads/` 不执行任何东西**：上传只允许 png/jpg/gif/webp/svg，文件名会被 slug 化。反向代理别给这个目录配 CGI/FastCGI，也别把上传目录指到解释器能执行的路径下。
7. **定期备份并演练恢复**：三种备份方式至少配一种定时任务，恢复流程至少跑通一次。备份文件同样包含 `SECRET_KEY` 与密码哈希。
8. **升级前先备份**：Schema 变更不删数据，但回滚需要一份可用备份。
9. **别在公网暴露 `/data`**：反向代理只转发 `/`，不要把文件服务器指到数据目录。
10. **评论保持审核**：默认待审后公开，垃圾评论不会直接出现在前台。
11. **装包前验签名**：rpm 先 `sudo rpm --import inkstone-signing-key.asc` 再 `rpm -Kv`，deb 与 tar.gz 用 `gpg --verify SHA256SUMS.asc SHA256SUMS` 加 `sha256sum -c`，镜像用 `cosign verify`。默认发布不带 GPG 签名（没配 `GPG_KEY_ID` 就不签），命令和常见报错见 [docs/SIGNING.md](docs/SIGNING.md)。

---

## 11. 这些示例的验证情况

写这份文档时在本机（Fedora，SELinux `Enforcing`）跑过的检查：

| 检查 | 命令 | 结果 |
|---|---|---|
| Caddy 配置 | `caddy validate --config deploy/Caddyfile` | `Valid configuration` |
| Nginx 配置 | `docker run --rm nginx:alpine nginx -t`（临时替换证书路径） | `syntax is ok` |
| Compose 文件 | `docker compose config -q`（无 `.env` 与 `--env-file .env.example` 各一次） | 通过 |
| Compose release 文件 | `docker compose -f docker-compose.release.yml --env-file .env.example config -q` | 通过 |
| systemd 单元 | `systemd-analyze verify deploy/inkstone.service` | 只报 `/opt/inkstone/.venv/bin/uvicorn` 不存在（本机没装到该路径），语法无错 |
| 已发布镜像 | `docker pull flykhan/inkstone:1.1.1` | digest `sha256:c57c695e…fc77`，与 README 记录一致；`linux/amd64`，约 209MB |
| `docker run` 起容器 | 带命名卷 + `-e ADMIN_PASSWORD` + `-p 127.0.0.1:18080:8000` | `/healthz` 返回 `{"status":"ok","service":"paper-blog"}`，healthcheck `healthy`，主进程 uid 10001 |
| 绑定挂载与 SELinux | 同一目录分别用 `-v dir:/data` 与 `-v dir:/data:z` | 前者 `Exited (3)` + `PermissionError: '/data/uploads'`，后者 `healthy` |
| 随机初始密码 | 不带 `ADMIN_PASSWORD` 启动 | 日志出现「已生成随机初始密码」，`/data/initial_admin_password.txt` 权限 `600` |
| 容器内备份命令 | 第 6 节的 `sqlite3.connect(...).backup(...)` 一行 | 生成 `/data/bak.db`（镜像里确实没有 `sqlite3` 命令行） |
| 本地 uvicorn | 仓库 `.venv` + 临时 `DB_PATH` | `/healthz` JSON 与第 8 节一致，访问日志格式 `GET / -> 200 32.3ms`；`curl -I /healthz` 得到 405 |
| 请求体上限 | `MAX_BODY_BYTES=100` 后 POST 200 字节 | `413`，响应体「请求体过大」 |
| 缓存头 | `curl -sI '/static/style.css?v=1'` / GET `/` / GET `/admin/login` | 依次是 `immutable`、`max-age=0, must-revalidate`、`no-store` |
| 未登录访问后台 | `curl -o /dev/null -w '%{http_code}' /admin/tools` | `303` 跳到 `/admin/login` |

需要在目标机器上验证的部分：真实域名下的证书签发与续期、`docker build` 在最常见的 amd64 主机上构建、`systemctl start` 后的实际运行状态、`--platform linux/amd64` 在 ARM 上的性能、反向代理下的 `TRUST_PROXY` 是否真的拿到外部 IP。
