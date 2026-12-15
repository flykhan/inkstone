# 安装包与发布

不想装 Docker、也不想自己配 venv 的话，用这里的东西：便携 tar.gz、`.deb`、`.rpm`（各有 x86_64 与 aarch64 两份），再加一份多架构镜像。这些产物跑的是同一套代码，区别只在谁负责装依赖和托管服务。

所有命令里的占位符：

| 占位符 | 换成 |
|---|---|
| `<version>` | 具体版本号，例如 `1.2.0`（不带 `v`） |
| `blog.example.com` | 你的域名 |
| `请替换为强密码` | 自己生成的密码，至少 16 位 |
| `<arch>` | `amd64` / `arm64`（deb），`x86_64` / `aarch64`（rpm） |

固定的路径与服务名，后文反复出现：

| 项 | 值 |
|---|---|
| 程序目录 | `/opt/zhishang-blog` |
| 启动器 | `/usr/bin/zhishang` → `/opt/zhishang-blog/bin/zhishang` |
| 配置文件 | `/etc/zhishang-blog.env` |
| 数据目录 | `/var/lib/zhishang-blog`（数据库、`uploads/`、`.secret_key`） |
| systemd 单元 | `zhishang-blog.service` |
| 系统用户 / 组 | `zhishang` |
| 监听地址 | `127.0.0.1:8000` |

---

## 0. 该选哪个

| 你的情况 | 用 |
|---|---|
| Debian / Ubuntu 服务器 | `.deb` |
| Fedora / RHEL / Rocky / openSUSE | `.rpm` |
| 其他发行版，或者想完全控制文件放哪 | tar.gz |
| 已经有 Docker | 镜像（`ghcr.io/flykhan/zhishang-blog`） |
| 想改代码 | 不要用安装包，走 [DEPLOYMENT.md](../DEPLOYMENT.md) 的方式一或方式三 |

装包与 Docker 装出来的东西一样：一个 uvicorn 进程 + 一个数据目录 + 一份环境变量文件。装包方式由 systemd 托管，Docker 方式由容器重启策略托管。

装包前先确认 `python3 -V` 恰好是 3.12（3.13 / 3.14 也不行）：包的 `vendor/` 里带编译扩展，绑定了 CPython 小版本与架构。`bin/zhishang` 启动时会检查这一条，不匹配就打印提示并退出。原因和例外见第 1 节，绕开的办法是 Docker 镜像。

---

## 1. 产物清单

| 产物 | 文件名 | 架构 | 需要 | 获取 |
|---|---|---|---|---|
| 便携包 | `zhishang-blog-<version>.tar.gz` | `x86_64` | Linux + CPython 3.12 | GitHub Releases 页面 |
| 便携包（ARM） | `zhishang-blog-<version>-arm64.tar.gz` | `aarch64` | Linux + CPython 3.12 | 同上 |
| Debian 包 | `zhishang-blog_<version>_<arch>.deb` | `amd64`、`arm64` | 任意 Debian 系，需 `python3` 3.12 | 同上 |
| RPM 包 | `zhishang-blog-<version>-1.<arch>.rpm` | `x86_64`、`aarch64` | 任意 RPM 系，需 `python3` 3.12 | 同上 |
| 汇总校验和 | `SHA256SUMS` | — | — | 同上 |
| 容器镜像 | `ghcr.io/flykhan/zhishang-blog:<tag>` | `linux/amd64`、`linux/arm64` | Docker 24+ | `docker pull` |

几件事先说清楚：

- tar.gz 里带了 `vendor/`，Python 依赖（FastAPI、uvicorn、Jinja2、python-markdown、PyYAML 等）全部随包，**不需要 `pip install`，也不需要联网**。
- `vendor/` 里有三个编译扩展：`markupsafe/_speedups`、`pydantic_core/_pydantic_core`、`yaml/_yaml`。它们绑定 **CPython 小版本 + CPU 架构**，换解释器小版本或换架构都 import 不了。官方包统一用 CPython 3.12，架构分两份（`x86_64` / `aarch64`），所以目标机要 `python3.12`，架构选对那一份。
- 别的 Python 版本都不行，包括更高的 3.13 / 3.14：`Depends` 只要求 ≥ 3.12，装得上，但 import 时会因为 ABI 不匹配失败。要跑就换 Docker 镜像（自带解释器），或按第 8.1 节按目标版本重新打包。
- 打包时 `pip` 按**目标环境**挑 wheel，不是拿构建机解释器的：默认目标是 CPython 3.12 + 构建机架构，所以本机是 3.13 / 3.14 也能打出 3.12 的包。换目标用 `--target-python` / `--target-platform`（第 8.1 节）。
- deb / rpm 只是把同一棵目录树按发行版规范摆到 `/opt`，并加一个 systemd 单元。依赖声明是 `python3 (>= 3.12)`（deb）/ `python3 >= 3.12`（rpm），不拉 PyPI；`dpkg -i` 在 python3 低于 3.12 时会直接拦住。
- `ARCH` 只改包的元数据，不会替换 vendor 里的二进制。官方两个架构各自 vendoring 一份，互不共用；自己打 ARM 包时让 `ARCH=arm64` 带上对应的 wheel（第 8.3 节，`make` 会自动挑）。
- 目标机的 `python3 -V` 必须正好是 3.12。自带 3.12 的：Ubuntu 24.04、Fedora 39 / 40。需要另装的：Debian 12（3.11，可从 bookworm-backports 取 `python3.12`）、Ubuntu 22.04（3.10）、Ubuntu 24.10 及更新（3.13）、Fedora 41 及更新（3.13）。装好之后用 `PYTHON=/usr/bin/python3.12` 指给启动器，或者直接上 Docker 镜像绕开这件事。
- 镜像的 tag 有三类：`v<version>`（如 `v1.2.0`）、`<version>`（如 `1.2.0`）、`latest`。生产环境写死版本号，别用 `latest`。
- Docker Hub 上的 `flykhan/zhishang-blog` 是早期手工发布的 `linux/amd64` 单架构镜像（最新 `1.1.1`）；`ghcr.io` 上的是发布流程自动构建，`linux/amd64` 与 `linux/arm64` 都有。

### 1.1 签名与校验

四类产物的签名方式不一样，先看这张表再决定下载后验什么：

| 产物 | 签名方式 | 什么时候有 |
|---|---|---|
| `.rpm` | 维护者 GPG 私钥（`rpmsign`），验法 `rpm -Kv` | 仓库配了 `GPG_KEY_ID` 才签 |
| `SHA256SUMS` | 维护者 GPG 私钥，附 `SHA256SUMS.asc` | 同上 |
| `.deb` / `.tar.gz` | 不单独签，靠 `SHA256SUMS` 兜住 | 无 |
| 容器镜像 | cosign keyless，绑 GitHub Actions 的 OIDC 身份 | 每次发布都签 |
| `tar.gz` / `.deb` / `.rpm` | GitHub 来源证明（`gh attestation verify`） | 每次发布都生成 |

仓库没有配 GPG secret 时，发布页上就只有 `SHA256SUMS`、没有 `.asc`，rpm 也是未签名的，这是默认状态而不是漏发。

最常用的一条（rpm + 校验和都覆盖，只下载了部分包时加 `--ignore-missing`）：

```bash
sudo rpm --import zhishang-signing-key.asc
rpm -Kv zhishang-blog-<version>-1.x86_64.rpm
gpg --verify SHA256SUMS.asc SHA256SUMS
sha256sum -c SHA256SUMS --ignore-missing
```

维护者怎么生成密钥、怎么配 secret、deb 为什么只能在仓库层签名（reprepro 配方）、镜像的 `cosign verify` 怎么写、离线环境怎么预置公钥，都在 [SIGNING.md](SIGNING.md)。

---

## 2. tar.gz 手工安装

### 2.1 包里有什么

```text
zhishang-blog-<version>/
├── app/                    # 应用代码（模板、静态资源都在里面）
├── vendor/                 # 随包的 Python 依赖，按 CPython 3.12 + 目标架构编译
├── bin/zhishang            # 启动脚本：检查解释器版本后设 PYTHONPATH 并 exec uvicorn
├── deploy/zhishang.service # 样例 systemd 单元
├── BUILD_INFO              # 构建信息：版本、构建时间、目标解释器、编译扩展清单
├── VERSION                 # 版本号，一行
├── README.md
└── LICENSE
```

一共约 1900 个文件条目（`app/` 55 个、`vendor/` 1800 多个），不含 `docs/`。排错时先看 `BUILD_INFO`，里面写着这份包是给哪个 CPython 小版本和哪个 manylinux 平台编的。

两个架构的包内容一样，只有名字和 `vendor/` 里的二进制不同：x86_64 是 `zhishang-blog-<version>.tar.gz`，ARM 是 `zhishang-blog-<version>-arm64.tar.gz`。`uname -m` 是 `x86_64` 取前者，`aarch64`（树莓派、ARM NAS、ARM 云主机）取后者。

`bin/zhishang` 默认监听 `127.0.0.1:8000`，`--host` / `--port` 追加在后面即可覆盖（也可以设 `HOST` / `PORT` 环境变量）：

```bash
/opt/zhishang-blog/bin/zhishang --host 127.0.0.1 --port 8000
PORT=8080 /opt/zhishang-blog/bin/zhishang
```

解释器默认是 `python3`。系统里有多个 Python 时用 `PYTHON` 指定，不用改脚本：

```bash
PYTHON=/usr/bin/python3.12 /opt/zhishang-blog/bin/zhishang
```

启动脚本第一步就核对解释器是不是 3.12，不是就打印当前版本和三条可选方案后退出，不会甩一段 `pydantic_core` 的 ImportError 堆栈。`ZHISHANG_SKIP_PYTHON_CHECK=1` 可以跳过这个检查（比如你确认 vendor 是自己按别的版本编的）。

### 2.2 安装

下面假设用 root 或有 sudo 的账号，程序放 `/opt/zhishang-blog`，数据放 `/var/lib/zhishang-blog`，服务用户 `zhishang`。

```bash
# 0) 校验下载的文件（可选但建议；--ignore-missing 跳过没下载的包）
sha256sum -c SHA256SUMS --ignore-missing

# 1) 系统用户（无登录 shell，不可登录）；已经装过包时不重复建
id zhishang >/dev/null 2>&1 || sudo useradd --system --no-create-home \
  --home-dir /var/lib/zhishang-blog --shell /usr/sbin/nologin --user-group zhishang

# 2) 解包到 /opt，再把解出来的目录改名成 zhishang-blog
sudo tar xzf zhishang-blog-<version>.tar.gz -C /opt
sudo mv /opt/zhishang-blog-<version> /opt/zhishang-blog
sudo chown -R root:root /opt/zhishang-blog
sudo chmod 755 /opt/zhishang-blog/bin/zhishang
sudo ln -sf /opt/zhishang-blog/bin/zhishang /usr/bin/zhishang

# 3) 数据目录：只有这个目录可写
sudo install -d -o zhishang -g zhishang -m 750 /var/lib/zhishang-blog
```

### 2.3 配置文件

```bash
sudo tee /etc/zhishang-blog.env >/dev/null <<'EOF'
# 对外地址，必须改。canonical / RSS / sitemap 都用它
SITE_URL=https://blog.example.com
# 展示时区，不写就是 UTC，页面时间会差 8 小时
SITE_TZ=Asia/Shanghai

ADMIN_USERNAME=admin
# 首次启动前填好；留空则生成随机密码写到 /var/lib/zhishang-blog/initial_admin_password.txt
# ADMIN_PASSWORD=请替换为强密码

DB_PATH=/var/lib/zhishang-blog/blog.db
# 走 HTTPS 反代之后把下面两个改成 true
COOKIE_SECURE=false
TRUST_PROXY=false
EOF
sudo chown root:root /etc/zhishang-blog.env
sudo chmod 600 /etc/zhishang-blog.env
```

这个文件是 systemd 的 `EnvironmentFile`，只认整行 `#` 注释，**行尾不能写注释**：`COOKIE_SECURE=false  # 临时` 会被当成值 `false  # 临时`，布尔解析失败直接当假。

权限 `600 root:root`：systemd 以 root 读入环境变量文件、再把进程降权到 `zhishang`，服务用户不需要读它。

`SITE_TZ` 不写默认是 `UTC`，页面时间比北京时间少 8 小时。deb / rpm 装出来的 `/etc/zhishang-blog.env` 里默认就是 `SITE_TZ=UTC`，按需改成 `Asia/Shanghai` 这类 IANA 名称，别写 `CST`。

`DB_PATH` 必须是绝对路径。写相对路径（默认值 `./data/blog.db`）会落到 `/opt/zhishang-blog` 里，而单元文件把程序目录设成只读，启动直接失败。

`uploads/` 和 `.secret_key` 都跟着 `DB_PATH` 走，落在 `/var/lib/zhishang-blog` 里，不用单独配。

手工装没有安装脚本帮你检查解释器，自己确认一次 `python3 -V`；不是 3.12 就往这个文件里加一行 `PYTHON=/usr/bin/python3.12`。

### 2.4 systemd 单元

包里的 `deploy/zhishang.service` 就是下面这份，装到系统里：

```bash
sudo cp /opt/zhishang-blog/deploy/zhishang.service /etc/systemd/system/zhishang-blog.service
sudo systemctl daemon-reload
```

单元的关键几行（完整内容见文件本身）：

```ini
[Service]
User=zhishang
Group=zhishang
WorkingDirectory=/opt/zhishang-blog
EnvironmentFile=-/etc/zhishang-blog.env
Environment=DB_PATH=/var/lib/zhishang-blog/blog.db
ExecStart=/usr/bin/zhishang --host 127.0.0.1 --port 8000
Restart=on-failure
ProtectSystem=strict
ReadWritePaths=/var/lib/zhishang-blog
NoNewPrivileges=yes
```

`EnvironmentFile` 前面的 `-` 表示文件不存在也不报错，但那样就没有 `SITE_URL` 和 `ADMIN_PASSWORD` 了，还是老实建好。

### 2.5 启动与验证

```bash
sudo systemctl enable --now zhishang-blog
systemctl status zhishang-blog --no-pager
curl -s http://127.0.0.1:8000/healthz
# {"status":"ok","service":"paper-blog"}

journalctl -u zhishang-blog -f
```

第一次启动会建库、写示例文章、按配置创建管理员，日志里能看到 `博客已就绪：数据库 /var/lib/zhishang-blog/blog.db`。

### 2.6 升级

```bash
# 1) 先备份数据库（不必停机）
sudo install -d -m 750 /var/backups/zhishang
sudo -u zhishang python3 -c "import sqlite3;s=sqlite3.connect('/var/lib/zhishang-blog/blog.db');d=sqlite3.connect('/var/backups/zhishang/blog-$(date +%F-%H%M).db');s.backup(d);d.close();s.close()"

# 2) 停服务
sudo systemctl stop zhishang-blog

# 3) 解包到临时位置，再用新的 app/ 与 vendor/ 覆盖旧的
sudo tar xzf zhishang-blog-<version>.tar.gz -C /tmp
sudo rm -rf /opt/zhishang-blog/app /opt/zhishang-blog/vendor
sudo cp -a /tmp/zhishang-blog-<version>/app /tmp/zhishang-blog-<version>/vendor /opt/zhishang-blog/
sudo cp -a /tmp/zhishang-blog-<version>/VERSION /tmp/zhishang-blog-<version>/BUILD_INFO /opt/zhishang-blog/

# 4) 起来
sudo systemctl start zhishang-blog
curl -s http://127.0.0.1:8000/healthz
```

只覆盖 `app/` 和 `vendor/` 是有意的：`/etc/zhishang-blog.env` 和 `/var/lib/zhishang-blog` 都不在覆盖范围里，配置和数据自然留着。先删再拷而不是直接覆盖，是为了避免旧版本留下的模块文件混进新目录。

数据库结构变更在启动时自动完成，不需要跑迁移脚本，细节见第 7 节。

### 2.7 卸载

```bash
sudo systemctl disable --now zhishang-blog
sudo rm /etc/systemd/system/zhishang-blog.service
sudo systemctl daemon-reload
sudo rm -rf /opt/zhishang-blog /usr/bin/zhishang
sudo userdel zhishang && sudo groupdel zhishang
```

数据还在 `/var/lib/zhishang-blog`，确认不要了再删：

```bash
sudo rm -rf /var/lib/zhishang-blog /etc/zhishang-blog.env
```

---

## 3. deb / rpm 安装

### 3.1 安装

Debian / Ubuntu：

```bash
sudo apt install ./zhishang-blog_<version>_amd64.deb
# 或者不用 apt 解依赖：
sudo dpkg -i zhishang-blog_<version>_amd64.deb
```

`apt install ./x.deb` 会把本地文件当包源处理，缺 `python3` 时顺手装上；`dpkg -i` 缺依赖只会报错停下，需要再 `sudo apt install -f`。

Fedora / RHEL / Rocky：

```bash
sudo dnf install ./zhishang-blog-<version>-1.x86_64.rpm
# 或者：
sudo rpm -Uvh zhishang-blog-<version>-1.x86_64.rpm
```

openSUSE 用 `sudo zypper install --allow-unsigned-rpm ./zhishang-blog-<version>-1.x86_64.rpm`。Release 里的包没有签名，首次安装时 apt / dnf 可能提示未签名，本地安装接受即可；正式分发建议自己做签名。

### 3.2 安装做了什么

| 动作 | 结果 |
|---|---|
| 建系统用户与组 | `zhishang` / `zhishang`，home 指向 `/var/lib/zhishang-blog`（不创建），shell 是 `nologin`；已存在则跳过 |
| 展开程序 | `/opt/zhishang-blog/`：`app/`、`vendor/`、`bin/`、`VERSION`、`README.md`、`LICENSE` |
| 启动器 | `/usr/bin/zhishang` → `/opt/zhishang-blog/bin/zhishang`（软链，升级只换 `/opt` 下的文件） |
| systemd 单元 | `/lib/systemd/system/zhishang-blog.service`，`0644 root:root`，并已 `daemon-reload` |
| 环境变量文件 | `/etc/zhishang-blog.env`，`0600 root:root`，按配置文件语义安装（升级不覆盖本地改动） |
| 数据目录 | `/var/lib/zhishang-blog`，属主 `zhishang:zhishang`，权限 `0750` |
| 依赖声明 | deb：`python3 (>= 3.12)`；rpm：`python3 >= 3.12`；两者都 `Recommends: ca-certificates` |
| 安装期检查 | 跑一次 `python3 -V`：不是 3.12 就在 stderr 打一段警告 + 两个绕过办法，**但不阻止安装**（依赖关系只写得出「≥ 3.12」） |

装完**不会自动启动**，也不会自动 enable。

### 3.3 启用与启动

先改配置，再启动：

```bash
sudoedit /etc/zhishang-blog.env      # 至少改 SITE_URL，想固定密码就填 ADMIN_PASSWORD

sudo systemctl enable --now zhishang-blog
systemctl status zhishang-blog --no-pager
curl -s http://127.0.0.1:8000/healthz
```

看日志：`journalctl -u zhishang-blog -f`。

安装时如果打出「本机 python3 是 3.x，而本包的依赖按 CPython 3.12 编译」那段警告，先按它说的处理，再 `enable --now`：在 `/etc/zhishang-blog.env` 里加一行 `PYTHON=/usr/bin/python3.12`（不改单元文件，`EnvironmentFile` 会把它传给启动脚本）。

`SITE_URL` 必须是外部可访问的绝对地址（`https://blog.example.com`）。包里的默认值是 `http://127.0.0.1:8000`，不改会让 canonical、Open Graph、RSS、sitemap 全部指向本机。

### 3.4 配置文件与数据

| 路径 | 内容 | 升级时 |
|---|---|---|
| `/etc/zhishang-blog.env` | 环境变量，`0600 root:root` | 保留你的改动；上游有新默认值时旁边会多一个 `.rpmnew` / `.dpkg-dist` |
| `/var/lib/zhishang-blog/blog.db` | SQLite 数据库 | 不动 |
| `/var/lib/zhishang-blog/uploads/` | 上传的图片 | 不动 |
| `/var/lib/zhishang-blog/.secret_key` | 未设置 `SECRET_KEY` 时自动生成 | 不动，保留它才能让已登录会话不失效 |
| `/var/lib/zhishang-blog/initial_admin_password.txt` | 随机初始密码 | 建库后不再变 |

改完 `/etc/zhishang-blog.env` 要 `sudo systemctl restart zhishang-blog` 才生效。

这个文件同时也是给启动脚本传参数的地方：`PYTHON=/usr/bin/python3.12` 写在这里，systemd 通过 `EnvironmentFile` 注入给 `/usr/bin/zhishang`，不需要改单元文件；`HOST` / `PORT` 同理（默认 `127.0.0.1` / `8000`）。

### 3.5 升级

```bash
# 备份数据库
sudo install -d -m 750 /var/backups/zhishang
sudo -u zhishang python3 -c "import sqlite3;s=sqlite3.connect('/var/lib/zhishang-blog/blog.db');d=sqlite3.connect('/var/backups/zhishang/blog-$(date +%F-%H%M).db');s.backup(d);d.close();s.close()"

# deb
sudo apt install ./zhishang-blog_<version>_amd64.deb
# rpm
sudo dnf upgrade ./zhishang-blog-<version>-1.x86_64.rpm

sudo systemctl restart zhishang-blog
curl -s http://127.0.0.1:8000/healthz
```

包升级只替换 `/opt/zhishang-blog` 下的程序文件：`/etc/zhishang-blog.env` 走配置文件语义，数据目录完全不碰。安装脚本在升级时不停服务，装完自己 `restart`，否则跑着的进程还是旧代码。

### 3.6 卸载

```bash
# deb
sudo apt remove zhishang-blog          # 保留 /etc/zhishang-blog.env 与数据目录
sudo apt purge zhishang-blog           # 连配置文件一起删（数据目录仍保留）

# rpm
sudo dnf remove zhishang-blog
```

卸载时会先停服务，程序文件（`/opt/zhishang-blog`、`/usr/bin/zhishang`、systemd 单元）清干净，rpm 卸载后连空目录都不剩。两处保留策略不一样：

| 内容 | deb | rpm |
|---|---|---|
| `/var/lib/zhishang-blog`（文章、图片、密钥、初始密码） | 保留 | 保留 |
| `/etc/zhishang-blog.env` | 保留，`apt purge` 才删 | **卸载就删**；你改过的话会留下 `/etc/zhishang-blog.env.rpmsave` |

`/var/lib/zhishang-blog` 里是博客的全部内容，删不删由你决定。确认不要了：

```bash
sudo rm -rf /var/lib/zhishang-blog
sudo userdel zhishang && sudo groupdel zhishang
```

想留着以后再装回来，把 `/var/lib/zhishang-blog` 整个打包带走就行，换台机器解开、`chown -R zhishang:zhishang`、再装同版本或新版本的包，数据就回来了。

### 3.7 SELinux 与权限

**装完就能跑的情况**：数据目录用的就是默认的 `/var/lib/zhishang-blog`。`/opt` 下的文件默认标签是 `usr_t`，systemd 以 `zhishang` 身份读没问题。

**改到别的盘才要处理标签**：数据目录挪到 `/srv`、`/home` 或额外挂载的磁盘上时，先打标签再启动。

```bash
sudo semanage fcontext -a -t var_lib_t '/srv/zhishang(/.*)?'
sudo restorecon -Rv /srv/zhishang
```

`semanage` 在 Fedora / RHEL 来自 `policycoreutils-python-utils`，没装先装上。

**标签不对的症状**：`ls -l` 看着属主权限都对，服务起来几秒就退出，`journalctl -u zhishang-blog` 里是 `PermissionError: [Errno 13] ... /uploads`。用 `sudo ausearch -m avc -ts recent` 或 `sudo journalctl -t audit | grep denied` 能确认是 SELinux 而不是普通权限。

**权限只有一处要求**：`/var/lib/zhishang-blog` 属于 `zhishang`。手工 `mkdir` 过这个目录、或者从别处 `cp -a` 过来，属主会变：

```bash
sudo chown -R zhishang:zhishang /var/lib/zhishang-blog
```

**想改监听端口**：编辑单元里的 `ExecStart=... --port`，`daemon-reload` 后 `restart`，同时改反向代理上游。数据目录与端口无关。

---

## 4. 首次访问与初始化

1. **改 `SITE_URL`**：`/etc/zhishang-blog.env` 里换成真实地址（`https://blog.example.com`），`systemctl restart zhishang-blog`。
2. **拿初始密码**：
   - 设了 `ADMIN_PASSWORD`：用它登录。
   - 没设：随机密码在 `/var/lib/zhishang-blog/initial_admin_password.txt`（权限 `600`，属主 `zhishang`），启动日志里也打印了一份。

   ```bash
   sudo cat /var/lib/zhishang-blog/initial_admin_password.txt
   ```
3. **登录后台**：`https://blog.example.com/admin/login`，用户名默认 `admin`（`ADMIN_USERNAME`）。
4. **立刻改密码**：后台 → 设置 → 修改密码。随机生成的初始密码带 `must_change_password` 标记，后台会一直提醒到改过为止；改密码会让所有旧会话失效。
5. **确认状态**：

   ```bash
   curl -s https://blog.example.com/healthz
   curl -sI https://blog.example.com/static/style.css?v=1 | grep -i cache-control
   # public, max-age=31536000, immutable
   ```

第 5 步第二个命令能确认请求真的打到了应用，而不是代理层的静态文件直出。

---

## 5. 反向代理

应用只监听 `127.0.0.1`，HTTPS 在代理层终止：

| 部署方式 | 上游地址 |
|---|---|
| deb / rpm / tar.gz | `127.0.0.1:8000` |
| Docker（compose 或 `docker run`） | `127.0.0.1:8080` |

Caddy 与 Nginx 的完整示例在仓库 `deploy/` 下（`Caddyfile`、`nginx.conf`），做法与注意事项写在 [DEPLOYMENT.md 第 5 节](../DEPLOYMENT.md#5-https-反向代理)：传 `Host`、`X-Forwarded-For`、`X-Forwarded-Proto`，`client_max_body_size` 至少 `30m`，代理层补 HSTS。

包部署时把示例里的上游从 `127.0.0.1:8080` 改成 `127.0.0.1:8000` 即可。启用反代后确认这三行：

```dotenv
SITE_URL=https://blog.example.com
COOKIE_SECURE=true
TRUST_PROXY=true
```

`COOKIE_SECURE=true` 却还用 `http://` 访问会登不上；`TRUST_PROXY` 不开的话，限流和日志里的访客 IP 全是 `127.0.0.1`。

---

## 6. Docker 镜像

### 6.1 `docker run`

```bash
docker volume create blog-data

docker run -d \
  --name zhishang-blog \
  --restart unless-stopped \
  -p 127.0.0.1:8080:8000 \
  -v blog-data:/data \
  -e SITE_URL=https://blog.example.com \
  -e SITE_TZ=Asia/Shanghai \
  -e ADMIN_USERNAME=admin \
  -e ADMIN_PASSWORD='请替换为强密码' \
  -e COOKIE_SECURE=true \
  -e TRUST_PROXY=true \
  ghcr.io/flykhan/zhishang-blog:<version>

curl -s http://127.0.0.1:8080/healthz
```

容器内固定监听 `8000`，宿主侧端口随你改。数据在命名卷 `/data` 里；想用宿主目录就换成 `-v /srv/zhishang/data:/data`（Fedora / RHEL 上加 `:z`，见 DEPLOYMENT.md 的 Q3），目录属主要给 `10001:10001`。

### 6.2 compose 引镜像（不构建）

```yaml
# docker-compose.ghcr.yml
services:
  blog:
    image: ghcr.io/flykhan/zhishang-blog:<version>
    container_name: zhishang-blog
    restart: unless-stopped
    ports:
      - "127.0.0.1:8080:8000"
    volumes:
      - blog-data:/data
    environment:
      SITE_URL: https://blog.example.com
      SITE_TZ: Asia/Shanghai
      ADMIN_USERNAME: admin
      # ADMIN_PASSWORD: 请填强密码
      COOKIE_SECURE: "true"
      TRUST_PROXY: "true"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 10s

volumes:
  blog-data:
    name: blog-data
```

```bash
docker compose -f docker-compose.ghcr.yml up -d
```

存成 `docker-compose.ghcr.yml`（文件名随意，下面命令里跟着改）。这份文件里没有 `build:`，`up` 只会拉镜像。仓库自带的 `docker-compose.release.yml` 走的是 Docker Hub 的 `flykhan/zhishang-blog`，同样只拉不构建；两者别在同一台机器同时启动，`container_name` 和端口会冲突。

### 6.3 多架构

`ghcr.io` 的镜像是 manifest list，`linux/amd64` 与 `linux/arm64` 各一份。`docker pull` 会自动选本机架构，x86 服务器与树莓派 / ARM 云主机都不用加参数。

只有在跨架构拉取（例如在 amd64 机器上准备 ARM 镜像）时才需要显式指定，而且没有 QEMU 时只能拉不能跑：

```bash
docker pull --platform linux/arm64 ghcr.io/flykhan/zhishang-blog:<version>
docker image inspect ghcr.io/flykhan/zhishang-blog:<version> --format '{{.Os}}/{{.Architecture}}'
```

Docker Hub 上的 `flykhan/zhishang-blog:1.1.1` 只有 `linux/amd64`，在 ARM 上要加 `--platform linux/amd64` 走模拟，或者改用 `ghcr.io`。

### 6.4 数据卷

```text
/data/
├── blog.db                     # SQLite：文章、评论、设置、用户
├── blog.db-wal / blog.db-shm   # WAL 模式的两个附带文件，别单独删
├── uploads/                    # 后台上传的图片，对外是 /uploads/xxx
├── .secret_key                 # 未设 SECRET_KEY 时自动生成
└── initial_admin_password.txt  # 未设 ADMIN_PASSWORD 时生成的随机初始密码
```

镜像里不含任何站点数据与密钥，删掉容器重建不会丢内容（卷还在）。`docker compose down -v` 或 `docker volume rm` 才会真删。

### 6.5 升级与回滚

```bash
docker pull ghcr.io/flykhan/zhishang-blog:<新版本>
docker rm -f zhishang-blog
# 用 6.1 的原命令重跑，把镜像 tag 换成新版本；卷不动
```

compose 的话：

```bash
docker compose -f docker-compose.ghcr.yml pull
docker compose -f docker-compose.ghcr.yml up -d
```

回滚就是把 tag 换回上一个版本再 `up -d`：

```bash
docker pull ghcr.io/flykhan/zhishang-blog:<旧版本>   # 先把旧镜像拉回本地
# 把 compose 文件里的 image 改成 <旧版本>
docker compose -f docker-compose.ghcr.yml up -d
```

数据库结构只加不删，旧版本镜像读新库不会崩，只是看不到新增的表。回滚前照样先备份一次数据库。

---

## 7. 升级与回滚

### 7.1 备份

升级前后各备份一次数据库。三种安装方式：

```bash
# 安装包（deb / rpm / tar.gz）：在线备份，不用停机
sudo install -d -m 750 /var/backups/zhishang
sudo -u zhishang python3 -c "import sqlite3;s=sqlite3.connect('/var/lib/zhishang-blog/blog.db');d=sqlite3.connect('/var/backups/zhishang/blog-$(date +%F-%H%M).db');s.backup(d);d.close();s.close()"

# Docker 命名卷
docker compose exec -T blog python -c "import sqlite3;s=sqlite3.connect('/data/blog.db');d=sqlite3.connect('/data/bak.db');s.backup(d);d.close();s.close()"
docker compose cp blog:/data/bak.db "./blog-$(date +%F-%H%M).db"
docker compose exec -T blog rm -f /data/bak.db

# 后台手动：后台 → 工具 → 下载数据库备份
```

`sqlite3` 的 backup API 出的是一致性快照；直接 `cp` 正在写的 `blog.db` 会漏掉 WAL 里的事务。整目录冷备可以停机后 `tar czf`，那是最省事的回退底牌。

### 7.2 数据库自动迁移

启动时会做三件事，都不需要人工执行命令：

- `CREATE TABLE IF NOT EXISTS` 建出缺的表（例如 `post_tags`）；
- 给旧库的 `users` 补 `session_version`、`must_change_password` 两列；
- 用 `posts.tags` 回填 `post_tags`，数量对不上时重建。

所以升级顺序是：备份 → 换程序 → 启动。启动日志里没有异常就是迁移完成。表结构定义与常用 SQL 见 [DATABASE.md](DATABASE.md)。

### 7.3 回滚

| 方式 | 怎么退 |
|---|---|
| Docker | 镜像 tag 换回旧版本，`up -d` 重建容器 |
| deb | `sudo apt install ./zhishang-blog_<旧版本>_amd64.deb`；`apt` 拒绝降级时用 `sudo dpkg -i --force-downgrade ./zhishang-blog_<旧版本>_amd64.deb` |
| rpm | `sudo rpm -Uvh --oldpackage zhishang-blog-<旧版本>-1.x86_64.rpm` |
| tar.gz | 解包旧版本的 `app/` 与 `vendor/` 覆盖回去（第 2.6 节反过来做） |

ARM 机器把上面的 `_amd64.deb` 换成 `_arm64.deb`、`x86_64.rpm` 换成 `aarch64.rpm`，其余一样。

包回滚的两个前提：

1. 留着旧版本的包文件。发布页只保留最近几个版本，下载完顺手放到 `/var/cache/zhishang/` 之类的目录。
2. 数据备份在手。回滚程序不会自动回滚数据，新版本写过的内容旧版本可能读不全。

rpm 的 `--oldpackage` 不能省，不加会被版本比较挡住。deb 同理：`dpkg -i` 和 `apt install ./x.deb` 默认只接受同版本或更高版本，降到低版本要 `--force-downgrade`。别用「先卸载再装旧版」代替降级，卸载那一步会把配置文件一起处理掉，数据目录倒是留着。

---

## 8. 从源码打包（贡献者）

### 8.1 便携包

```bash
.venv/bin/python scripts/build_dist.py --version <version> --out dist
```

脚本会做这些事：把 `pip install --target` 装出的依赖放进 `vendor/`、复制 `app/`（排除 `__pycache__`）、生成 `bin/zhishang`、写 `VERSION`，最后打出 `dist/zhishang-blog-<version>.tar.gz` 与 `.sha256`，并在终端打印体积与目录摘要。

`dist/zhishang-blog-<version>/` 这个解包目录会一起留着，deb / rpm 的 `contents` 直接引用它，不用再复制一遍。

不带 `--version` 时取 `git describe --tags`，拿不到就是 `0.0.0-dev`。

只想验证目录结构、不想下载那几十 MB 依赖时加 `--no-vendor`，产物里的 `vendor/` 是空的，只能看布局。

依赖是按**目标环境**挑的，不是拿构建机解释器的 wheel：默认目标是 CPython 3.12 + 构建机架构（`manylinux_2_17_x86_64` 或 `manylinux_2_17_aarch64`），所以在本机 Python 3.14 的 venv 里跑，产物里仍然是 `cpython-312-*` 的 `.so`。两个参数可以换目标：

```bash
.venv/bin/python scripts/build_dist.py --version <version> --out dist \
  --target-python 3.12 \
  --target-platform manylinux_2_17_aarch64     # 可重复
```

`pip` 只下对应目标的 wheel，不在本机编译。构建信息写在包的 `BUILD_INFO` 里（构建解释器、目标解释器、编译扩展清单、支持矩阵），排错先看它。

`dist/current` 是个软链，指向最近一次构建的目录树，`packaging/nfpm.yaml` 按 `dist/current/...` 取文件。换架构重新构建时先清空 `dist/`，否则 `current` 还指着上一份。

### 8.2 deb / rpm

用 [nfpm](https://nfpm.goreleaser.com/)，配置在 `packaging/nfpm.yaml`：

```bash
mkdir -p dist                 # --target 指向的目录必须已存在
export PKG_VERSION=<version>  # 版本号，不带 v；没有默认值，不设就报错
export ARCH=amd64             # 或 arm64（rpm 侧 nfpm 自动写成 x86_64 / aarch64）

nfpm package --config packaging/nfpm.yaml --packager deb --target dist/
nfpm package --config packaging/nfpm.yaml --packager rpm --target dist/
```

产物：

```text
dist/zhishang-blog_<version>_amd64.deb          # deb
dist/zhishang-blog-<version>-1.x86_64.rpm       # rpm，nfpm 会加 Release: 1
```

`packaging/nfpm.yaml` 的 `contents` 引用 `dist/current/...`，也就是 `build_dist.py` 刚生成的那棵树。所以顺序固定：先 `build_dist.py`，再 nfpm。

`ARCH` 只改包元数据里的架构名，**不会替换 vendor 里的二进制**。给 ARM 出包要先把 `dist/` 换成按 aarch64 vendoring 的那棵树（8.1），再 `ARCH=arm64` 打包；拿 x86_64 的树打 `_arm64.deb`，装上去 import 就失败。`make dist-deb ARCH=arm64` 会自动做这两件事并核对 `.so`（8.3）。

nfpm 自己装：从 [releases](https://github.com/goreleaser/nfpm/releases) 下载对应平台的二进制，`sudo install -m 755 nfpm /usr/local/bin/`；或者 `go install github.com/goreleaser/nfpm/v2/cmd/nfpm@latest`。发布流程里用的是 `2.49.2`。

### 8.3 Make 目标

```bash
make dist        # 便携包：tar.gz + 解包目录 + 校验和（不需要 nfpm）
make dist-deb    # 先跑 dist，再打 .deb（需要 nfpm）
make dist-rpm    # 先跑 dist，再打 .rpm（需要 nfpm）
```

可覆盖的变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `VERSION` | `git describe --tags --always` 去掉 `v` | 包版本号 |
| `DIST` | `dist` | 输出目录 |
| `ARCH` | 本机架构映射（`x86_64`→`amd64`、`aarch64`→`arm64`） | 写进包元数据的架构 |
| `PY_TARGET` | `3.12` | vendor 用的 CPython 小版本，改它要同步改 `packaging/nfpm.yaml` 的 depends |
| `BUILD_DIST_ARGS` | `--target-python $(PY_TARGET) --target-platform $(CROSS_PLATFORM)` | 默认就带着目标参数，一般不用手写 |
| `ALLOW_CROSS` | `0` | 设成 `1` 才允许产物 `.so` 与 `ARCH` / `PY_TARGET` 不一致 |
| `NFPM` | `nfpm` | nfpm 可执行文件；没装时可以给一条 docker 命令（见下） |

`dist` / `dist-deb` / `dist-rpm` 里，后两个依赖 `dist`，并根据 `ARCH` 自动挑对应的 wheel 平台；打完再核对 `dist/current/vendor` 里的 `.so` 是不是 `cpython-312-<ARCH 对应架构>`，不一致就报错退出。给 ARM 出包不需要 ARM 机器：

```bash
make dist-deb ARCH=arm64
make dist-rpm ARCH=arm64
```

每个目标都会先重建 `dist/`（`dist` 是它的前置），所以单独跑一条就能得到对应架构的包；两个架构都要，就分别跑一次，`dist/` 里最终留下的是最后一次构建的目录树，但包文件名不同，互不覆盖。

本机没有 nfpm 时用容器，`NFPM` 变量直接吃一条命令：

```bash
make dist-deb NFPM='docker run --rm -v $PWD:/work -w /work -e PKG_VERSION -e ARCH goreleaser/nfpm'
```

### 8.4 GitHub Actions 发布

发布由 `.github/workflows/release.yml` 负责，触发条件是推一个 `v*` 形式的 tag：

```bash
git tag v<version>
git push origin v<version>
```

五个 job：

1. **meta**：从 tag 或手动输入里取出 `X.Y.Z`（也接受 `1.2.0-rc.1`），输出给后面几个 job。
2. **package**（`amd64`）：`build_dist.py` 用 runner 自带的 CPython 3.12 生成 `x86_64` 的目录树与便携包，nfpm 出 `_amd64.deb` 与 `-1.x86_64.rpm`，传成 artifact `packages-amd64`。
3. **package-arm64**：`build_dist.py --target-platform manylinux_2_17_aarch64 --target-python 3.12` 只下 aarch64 wheel（不编译），再确认 `vendor/` 里的 `.so` 确实是 `aarch64`，然后出 `_arm64.deb`、`-1.aarch64.rpm`，并把便携包改名成 `zhishang-blog-<version>-arm64.tar.gz`，传成 `packages-arm64`。
4. **docker**：buildx + QEMU 构建 `linux/amd64` 与 `linux/arm64`，推到 `ghcr.io/<仓库>/zhishang-blog`，tag 为 `v<version>`、`<version>`、`latest`。仓库里配了 `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN` 两个 secret 时额外推一份 Docker Hub，没配就跳过。
5. **release**：下载两个 artifact 合并，生成 `SHA256SUMS`，把 6 个安装包加校验和挂到 GitHub Release，正文里附三种安装方式。它等 `meta`、`package`、`package-arm64`，镜像构建慢不会拖着 Release 不发。

两个打包 job 各自 fresh checkout、各自一棵 `dist/`，所以互不覆盖。注意目录树名字不带架构（`zhishang-blog-<version>/`），在同一个 job 里连续给两个架构跑 `build_dist.py` 会互相盖掉——`ARCH` 只改元数据，`dist/current` 指向谁就打包谁。

两个 job 在打 nfpm 之前都会自检：`dist/current/vendor` 里的 `.so` 名字必须同时含 `cpython-312` 和本 job 的目标架构，并 `cat BUILD_INFO` 留档。所以发布页上不会出现「名字是 arm64、内容是 x86_64」的包。

也可以在 Actions 页面手动 `workflow_dispatch`，填一个版本号（如 `1.2.0`）触发同一套流程。

下载后校验（只下了一部分包时加 `--ignore-missing`）：

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

发布前先在本地核对一遍：

```bash
python3 -m compileall app scripts
.venv/bin/python scripts/check_markdown.py
```

CI（`.github/workflows/ci.yml`）在每次 push / PR 到 `main` 时跑同样的检查，外加起服务跑 `scripts/verify_site.py` 与 `scripts/smoke_test.sh`。

---

## 9. 常见问题

### Q1. `python3` 版本对不上

包里优先用 `python3`，官方包统一是 CPython 3.12，架构分 `x86_64`（`.deb` 叫 `amd64`）与 `aarch64`（`arm64`）两份，版本和架构都得对上。

版本不对时启动脚本会自己拦下来，打印类似这样的一段（不是 ImportError 堆栈）：

```text
zhishang: 需要 Python 3.12，当前解释器 python3 是 3.11.8。
本包 vendor/ 里的依赖（pydantic_core / markupsafe / yaml）是按 CPython 3.12 编译的，
换小版本解释器会在 import 时失败，所以先在这里停下。
```

架构不对（比如在 ARM 上跑 x86_64 的包）通常表现为 `ImportError: ... wrong ELF class` 或 `cannot open shared object file`。先确认两件事：

```bash
python3 -V
uname -m
```

三条出路：

1. 装一个 3.12 并指给启动器。Debian / Ubuntu `sudo apt install python3.12`，RHEL 系 `sudo dnf install python3.12`。手动试：

   ```bash
   PYTHON=/usr/bin/python3.12 ./bin/zhishang --port 8000
   ```

   装包部署的话，把同一行写进 `/etc/zhishang-blog.env`（systemd 的 `EnvironmentFile` 会传给它，不用碰单元文件），然后 `sudo systemctl restart zhishang-blog`：

   ```dotenv
   PYTHON=/usr/bin/python3.12
   ```

   为什么不在单元里写：`Environment=` 会被 `EnvironmentFile` 里的同名变量覆盖，写在 env 文件里只有一处要维护。确认没问题之后再用 `update-alternatives` 换默认解释器。
2. 用 Docker 镜像：多架构，vendor 在镜像里按镜像自己的 Python 编好，跟宿主机解释器无关。
3. 自己按目标环境打包：`make dist PY_TARGET=3.11` 之类（第 8 节），vendor 会按你给的目标挑 wheel。改 `PY_TARGET` 时要同步改 `packaging/nfpm.yaml` 的 depends。

### Q2. 端口被占用

```bash
ss -lntp | grep 8000
```

改单元文件里的 `--port` 并 `daemon-reload` + `restart`；Docker 改宿主机映射的 `-p 127.0.0.1:8080:8000` 前半段。同时记得改反向代理上游。

### Q3. `/var/lib/zhishang-blog` 权限不对

症状：服务起来就退出，日志里 `unable to open database file` 或 `PermissionError: '/var/lib/zhishang-blog/uploads'`。

```bash
ls -ld /var/lib/zhishang-blog
sudo chown -R zhishang:zhishang /var/lib/zhishang-blog
sudo chmod 750 /var/lib/zhishang-blog
sudo systemctl restart zhishang-blog
```

包装出来的目录属主是对的，出问题多半是这个目录被手工建过、从备份里 `cp -a` 拷进来带了别的属主，或者被别的工具改过。

### Q4. SELinux 下起不来

Fedora / RHEL 的 `Enforcing` 模式会挡住标签不对的路径。确认：

```bash
getenforce
sudo ausearch -m avc -ts recent
```

数据目录保持在 `/var/lib/zhishang-blog` 时基本不会遇到；挪到别处就按第 3.7 节打标签。

### Q5. 卸载后数据还在哪

- 安装包：`/var/lib/zhishang-blog`（数据库、图片、密钥），以及 `/etc/zhishang-blog.env`。
- Docker：命名卷 `blog-data` 或你指定的宿主目录，`docker volume ls` 能看到。

卸载程序不会碰这两处，删之前先确认备份。

### Q6. deb 与 rpm 混装

不要。两种包管理器各有自己的数据库，同一个 `/opt/zhishang-blog` 与 `/lib/systemd/system/zhishang-blog.service` 会被两套记录同时认领，卸载时互相删文件，升级时版本判断也对不上。换包格式前先按 3.6 节卸干净。

### Q7. 装完访问 8000 打不开

三种可能：服务没起（`systemctl status zhishang-blog`）、`DB_PATH` 写成了相对路径（启动失败，日志里有 `/opt/zhishang-blog/data/blog.db`）、`/etc/zhishang-blog.env` 缺 `SITE_URL`（能起但页面里的链接指错）。`curl -s http://127.0.0.1:8000/healthz` 先确认应用本身活着，再查代理。

### Q8. 升级后 CSS 还是旧的

静态资源的 URL 带 `?v=<asset_version>`，这个值取进程启动时间。`systemctl restart` 之后版本号会变，浏览器下次请求就是新文件。看到旧样式说明服务没真重启，或者中间有代理在缓存 HTML——`curl -sI https://blog.example.com/ | grep -i cache-control` 应该是 `max-age=0, must-revalidate`。

---

## 10. 这些命令的验证情况

写文档时在本机（Fedora，SELinux `Enforcing`）真的跑过：

| 检查 | 命令 | 结果 |
|---|---|---|
| 便携包构建 | `scripts/build_dist.py --version 9.9.9 --out dist` | `zhishang-blog-9.9.9.tar.gz` 6.36 MB，共 1884 个条目（`app/` 55、`vendor/` 1821）；`sha256sum -c *.sha256` 通过 |
| 包内清单 | `tar tzf dist/zhishang-blog-9.9.9.tar.gz` | `app/`、`vendor/`、`bin/zhishang`、`deploy/zhishang.service`、`BUILD_INFO`、`VERSION`、`README.md`、`LICENSE`；不含 `docs/` |
| 解释器检查 | 直接 `./bin/zhishang`（本机 python3 是 3.14） | 打印「需要 Python 3.12，当前解释器 python3 是 3.14.10」加三条可选方案，退出码 1，没有 Python 堆栈 |
| 安装期预警 | `sh packaging/postinstall.sh`（本机 python3 是 3.14） | stderr 打出「本机 python3 是 3.14.10，而本包的依赖按 CPython 3.12 编译」+ 两个办法，随后照常打印四步安装说明，退出码 0；`.deb` 的 `postinst` 里能 `grep` 到这段检查 |
| 解包即跑 | `PYTHON=/usr/bin/python3.12 DB_PATH=/tmp/pt-run2-data/blog.db PORT=8142 ./bin/zhishang` | `/healthz` 返回 `{"status":"ok","service":"paper-blog"}`，`/` 200，数据库与 `uploads/` 自动建好 |
| deb 文件清单 | `docker run --rm -v /d:/d:ro,z debian:bookworm-slim dpkg -c /d/*.deb` | `/opt/zhishang-blog/bin/zhishang` 0755；`/usr/bin/zhishang` 软链；`/etc/zhishang-blog.env` 0600 root:root；单元 0644；`/var/lib/zhishang-blog` 属主 `zhishang` 0750 |
| deb 依赖 | `dpkg -f … Depends Recommends` | `Depends: python3 (>= 3.12)`、`Recommends: ca-certificates` |
| rpm 文件清单与依赖 | `rpm -qlp` / `rpm -qp --requires` | 与 deb 同一套路径；`Release: 1`，`Architecture: x86_64`；`Requires: python3 >= 3.12`；无签名 |
| arm64 包 | `make dist-deb ARCH=arm64` / `make dist-rpm ARCH=arm64` | `zhishang-blog_9.9.9_arm64.deb`（`Architecture: arm64`）、`zhishang-blog-9.9.9-1.aarch64.rpm`（`aarch64`），包内 `.so` 均是 `cpython-312-aarch64` |
| systemd 单元语法 | `systemd-analyze verify packaging/zhishang-blog.service` | 只报 `/usr/bin/zhishang` 不存在（本机没装到该路径），无语法错误 |

体积（9.9.9，本机实测）：tar.gz 6.36 MB、deb amd64 6.42 MB、deb arm64 6.27 MB、rpm x86_64 6.78 MB、rpm aarch64 6.60 MB。

没验证、需要在目标机器上确认的：

- 真的 `dpkg -i` / `dnf install ./x.rpm` 全流程，以及 `systemctl enable --now zhishang-blog` 之后的服务状态；
- SELinux 打在自定义数据目录（`/srv` 之类）上的实际读写；
- `ghcr.io` 上的多架构镜像（tag 是推 `v*` 才生成的）；
- arm64 包在真 ARM 机器上的 import 与启动（交叉 vendoring 只保证包内是 aarch64 的二进制）。
