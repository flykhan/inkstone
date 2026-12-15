# 签名与校验

发布出来的东西，签名/证明分三类：维护者 GPG 私钥、cosign keyless、GitHub 来源证明。落到具体文件上：

| 产物 | 签什么 | 用什么 | 什么时候有 |
|---|---|---|---|
| `.rpm` | 包本身 | 维护者 GPG 私钥，`rpmsign` | 仓库配了 `GPG_KEY_ID` |
| `SHA256SUMS` | 校验和清单 | 维护者 GPG 私钥，detach-sign | 同上 |
| `.deb`（单个下载） | 不签，只进 `SHA256SUMS` | — | 无 |
| `.deb`（走自建源） | 仓库元数据 `InRelease` | `reprepro` + GPG | 自己搭源 |
| `.tar.gz` | 不签，只进 `SHA256SUMS` | — | 无 |
| 容器镜像 | 镜像 digest | cosign keyless（GitHub Actions 的 OIDC 身份） | 每次发布都签 |
| `tar.gz` / `.deb` / `.rpm` | 来源证明 | GitHub build provenance | 每次发布都生成 |

命令里的占位符沿用 [PACKAGING.md](PACKAGING.md) 那张表，另外多两个：

| 占位符 | 换成 |
|---|---|
| `<KEYID>` | GPG 的长 key id（16 位）或 40 位指纹 |
| `<digest>` | 镜像 digest，形如 `sha256:8f3c…` |

仓库路径按 `flykhan/zhishang-blog` 写。fork 或者改名之后，第 3、4 节里的路径要换成你自己的，否则正则匹配不上。

---

## 0. 默认状态：没配 secret 就没有签名

`release.yml` 的 `package`、`package-arm64`、`release` 三个 job 都把这几个 secret 落到 job env 里，签名步骤再用 `env.GPG_KEY_ID` 判断有没有配：

```yaml
env:
  GPG_PRIVATE_KEY: ${{ secrets.GPG_PRIVATE_KEY }}
  GPG_KEY_ID: ${{ secrets.GPG_KEY_ID }}
  GPG_PASSPHRASE: ${{ secrets.GPG_PASSPHRASE }}
```

这三个 secret 一个都没配时：

- rpm 出包后不签名，`rpm -Kv` 只有摘要行，没有 `signature` 行；
- Release 附件只有 `zhishang-blog-*`、`SHA256SUMS`，没有 `SHA256SUMS.asc`，也没有公钥；
- 构建照样成功，流水线不会因为缺 secret 变红。

镜像和来源证明不受这个开关影响，一直是有的。

所以「下载下来发现没有 `.asc`」不是漏发，是这次发布本来就没开 GPG。想确认某次发布到底签没签，看 Release 附件里有没有 `zhishang-signing-key.asc` 和 `SHA256SUMS.asc` 这两个文件。

---

## 1. 维护者：生成密钥、配 secret、发公钥

### 1.1 生成一把专用的签名密钥

拿一把只做签名的 key，跟个人日常那把分开，泄露时好处理：

```bash
gpg --quick-generate-key "纸上发布 <release@example.com>" rsa4096 sign 5y
```

`sign` 表示用途只有签名（不带 encrypt），`5y` 是 5 年有效期。中间会问口令，可以留空；留空的话后面不用配 `GPG_PASSPHRASE`。

发行版老一点的 rpm 能不能验 ed25519，我没实测，所以默认给的是 `rsa4096`（RHEL 8 时代的 rpm 4.14 属于这一类）。目标机都在 rpm 4.15 以上（Fedora 32+、EL9+、openSUSE 15.3+）时可以换成 ed25519：

```bash
gpg --quick-generate-key "纸上发布 <release@example.com>" ed25519 sign 5y
```

取 key id：

```bash
gpg --list-secret-keys --keyid-format long
```

输出的 `sec   rsa4096/<KEYID>` 里斜杠后面那 16 位就是 `<KEYID>`，下一行的 40 位是完整指纹。两者都能填进 `GPG_KEY_ID`，rpm 的 `_gpg_name` 两种写法都认。

### 1.2 私钥导出成 secret

```bash
gpg --armor --export-secret-keys <KEYID> > gpg-private.asc
```

`gpg-private.asc` 就是私钥本身，出去之后谁拿到都能签（带口令的密钥导出后仍然受口令保护，CI 里通常不设口令，靠 secret 的访问权限兜住）。GitHub 上到仓库 → Settings → Secrets and variables → Actions → New repository secret，加三个：

| 名称 | 值 |
|---|---|
| `GPG_PRIVATE_KEY` | `gpg-private.asc` 全文，含 `-----BEGIN PGP PRIVATE KEY BLOCK-----` 与结束行 |
| `GPG_KEY_ID` | `<KEYID>`，长 key id 或指纹 |
| `GPG_PASSPHRASE` | 1.1 里设的口令；留空生成的就不要建这个 secret |

用命令行添加快一点：

```bash
gh secret set GPG_PRIVATE_KEY < gpg-private.asc
gh secret set GPG_KEY_ID --body "<KEYID>"
gh secret set GPG_PASSPHRASE --body "<口令>"
```

粘贴私钥时容易被终端或编辑器插进空行和缩进，导入会报 `gpg: no valid OpenPGP data found`。`gh secret set` 从文件读，省掉这一步。

配完 secret 之后，`package` 与 `package-arm64` 两个 job 会在出包后依次做：导入私钥 → `rpm --addsign` → `rpm -Kv` 自检（输出里没有 `signature` 或者出现 `NOKEY` 就 fail）→ 上传 artifact。签名在 upload 之前做，所以 Release 上挂的那份就是签过的。

### 1.3 公钥跟着 Release 走

```bash
gpg --armor --export <KEYID> > zhishang-signing-key.asc
```

配了 `GPG_KEY_ID` 时 `release.yml` 自己会导出一份同名文件挂到 Release，手工发版也照这个名字传，别改名，第 2 节的命令都按这个名字写。

想让它能被 `gpg --locate-keys` 查到，再上传 keyserver：

```bash
gpg --keyserver keys.openpgp.org --send-keys <KEYID>
```

keys.openpgp.org 会给 uid 里的邮箱发确认信，不回信的话这把 key 查不到别人也搜不到，但直接下载 `.asc` 再导入不受影响。所以主渠道是 Release 附件，keyserver 只是顺手。

### 1.4 发版前本地过一遍

流水线里跑的就是下面这些，本地先跑一遍能确认私钥、宏、公钥三件事都通，比发版后翻 Actions 日志快：

```bash
# Debian / Ubuntu 的 rpm 把 %__gpg 编成了 /usr/bin/gpg2，不覆盖会报 error: Could not exec gpg
printf '%%__gpg %s\n' "$(command -v gpg)" > "$HOME/.rpmmacros"

printf '%s' "$GPG_PRIVATE_KEY" | gpg --batch --import
rpm --define "_gpg_name $GPG_KEY_ID" \
    --define "_openpgp_sign_id $GPG_KEY_ID" \
    --addsign dist/*.rpm
```

rpm 6.x 把 `_gpg_name` 改叫 `_openpgp_sign_id`，两个都定义不冲突，`release.yml` 里也是这么写的。密钥带口令时要多传一项，rpm 调 gpg 时不走 stdin，能用的口子只有 `_gpg_sign_cmd_extra_args`：

```bash
printf '%s' "$GPG_PASSPHRASE" > /tmp/gpg-pass && chmod 600 /tmp/gpg-pass
rpm --define "_gpg_name $GPG_KEY_ID" \
    --define "_openpgp_sign_id $GPG_KEY_ID" \
    --define "_gpg_sign_cmd_extra_args --batch --pinentry-mode loopback --passphrase-file /tmp/gpg-pass" \
    --addsign dist/*.rpm
rm -f /tmp/gpg-pass
```

```bash
gpg --armor --export "$GPG_KEY_ID" > /tmp/pub.asc
rpm --import /tmp/pub.asc     # rpm -Kv 读 rpm 自己的 keyring，不 import 全是 NOKEY
rpm -Kv dist/*.rpm

gpg --local-user "$GPG_KEY_ID" --armor --detach-sign dist/SHA256SUMS
gpg --verify dist/SHA256SUMS.asc dist/SHA256SUMS
```

`--addsign` 会改写 rpm 文件本身，`SHA256SUMS` 必须在签名之后才算；顺序反了，发布出去的校验和跟附件对不上。

### 1.5 轮换与吊销

密钥泄露（私钥进了公开仓库、CI 日志、聊天记录）时，先让这把公钥在公开渠道上失效：

```bash
gpg --output revoke.asc --gen-revoke <KEYID>
gpg --import revoke.asc
gpg --keyserver keys.openpgp.org --send-keys <KEYID>
```

吊销证书在 `~/.gnupg/openpgp-revocs.d/<指纹>.rev` 里本来就有一份，`--gen-revoke` 是重新生成一份好操作的。导入之后本地密钥环里的这把 key 标记为 revoked，再传 keyserver 让所有人同步。

同时要做的：撤掉三个 secret、在 Release 说明里写清「从哪个版本到哪个版本之间用这把 key 签的，泄露时间窗是什么」，然后把新 key 的公钥和那次发布的 `SHA256SUMS.asc` 一起发出去。

旧公钥留多久：已经在用户机器上的 `rpm --import` 不会自己消失，所以旧公钥没有「收回」这回事。保守做法是上一个主版本的所有 Release 附件保持原样不动（不然老版本就没法校验了），新版本一律用新 key 签，`zhishang-signing-key.asc` 改成新公钥。想同时保留两把，就发 `zhishang-signing-key.asc` 与 `zhishang-signing-key-old.asc` 两个文件，`rpm --import` 能一起吃，但一股脑塞进一个 `.asc` 里用户就分不清哪把是哪把了。

密钥到期（5 年）不是灾难，到期前续期即可，key id 不变：

```bash
gpg --quick-set-expire <指纹> 5y
```

这个命令只认 40 位指纹，填短 key id 会报 `不是一个指纹`（`is not a fingerprint`）。

---

## 2. 用户：校验下载的包

先把两个文件下下来：`zhishang-signing-key.asc` 和 `SHA256SUMS.asc`。少任何一个，说明这次发布没开 GPG，只能走第 4 节的来源证明加 `SHA256SUMS`。

### 2.1 rpm

```bash
sudo rpm --import zhishang-signing-key.asc
rpm -Kv zhishang-blog-<version>-1.x86_64.rpm
```

期望输出（`x86_64` 与 `aarch64` 名字不同，其他一样）：

```text
zhishang-blog-1.2.0-1.x86_64.rpm:
    Header OpenPGP V4 RSA/SHA512 signature, 密钥 ID <KEYID 小写>, key fingerprint: <指纹>: OK
    Header SHA256 摘要: OK
    Payload SHA256 摘要: OK
```

看到 `signature` 行尾是 `OK` 就过了。`sudo rpm --import` 写的是系统库 `/usr/lib/sysimage/rpm`，一次导入长期有效，后面 `dnf install ./x.rpm` 会自动校验签名，签名不对直接拒装。

不想污染系统库，用独立 db 验一次：

```bash
mkdir -p /tmp/rpm-verify
rpmkeys --dbpath /tmp/rpm-verify --import zhishang-signing-key.asc
rpm --dbpath /tmp/rpm-verify -Kv zhishang-blog-<version>-1.x86_64.rpm
```

签名这一关谁来做，取决于你怎么装。`dnf` / `zypper` 一定校验，签名不对或者公钥没导入直接拒装。`rpm -i` 看 `%_pkgverify_level` 这个宏：

```bash
rpm --eval '%_pkgverify_level'
```

这台 Fedora 44 上是 `digest`，意思是只核对摘要，签名对不上照样装进去。Fedora / RHEL 有一些版本把它设成 `signature`，那种机器上 `rpm -i` 会拦住没有签名或签名不匹配的包。拿不准就先跑上面这条 `rpm -Kv`。

### 2.2 deb：签名在仓库层

`dpkg -i` 完全不管签名，`dpkg --verify` 比的是文件是否被改过，也不看签名。apt 校验的对象是仓库元数据：`InRelease`（或 `Release` + `Release.gpg`）用 GPG 签，里面列出 `Packages` 的 SHA256，`Packages` 里再列出每个 `.deb` 的 SHA256。链条完整时，单个 deb 不需要自己的签名。

只下一个 `.deb` 的话，这条链断了，退回去按 2.3 节校 `SHA256SUMS`。

要享受 apt 的自动校验，就自建一个有签名的源。`reprepro` 最小配方：

```bash
sudo apt-get install -y reprepro gnupg
mkdir -p /srv/zhishang-repo/conf

sudo tee /srv/zhishang-repo/conf/distributions >/dev/null <<'EOF'
Origin: zhishang
Label: zhishang
Suite: stable
Codename: stable
Architectures: amd64 arm64
Components: main
Description: 纸上博客安装包
SignWith: <KEYID>
EOF

reprepro -b /srv/zhishang-repo includedeb stable \
  zhishang-blog_<version>_amd64.deb
reprepro -b /srv/zhishang-repo includedeb stable \
  zhishang-blog_<version>_arm64.deb
ls /srv/zhishang-repo/dists/stable
```

`dists/stable` 里应该出现 `InRelease`、`Release`、`Release.gpg`、`main/`。`includedeb` 结束时会自动导出索引；换了签名 key、或者改了 `conf/distributions` 之后，需要强制重导一次，否则 `dists/` 里还是旧签名：

```bash
reprepro -b /srv/zhishang-repo --export=force export stable
```

把这些文件挂到 HTTP 上（`/srv/zhishang-repo` 整个目录就是源根），客户端这样信任它：

```bash
curl -fsSL https://repo.example.com/zhishang-signing-key.asc \
  | sudo gpg --dearmor -o /usr/share/keyrings/zhishang-archive-keyring.gpg

echo "deb [signed-by=/usr/share/keyrings/zhishang-archive-keyring.gpg] https://repo.example.com/ stable main" \
  | sudo tee /etc/apt/sources.list.d/zhishang.list

sudo apt-get update
```

apt 验签成功时什么都不说，`apt-get update` 里没有 `Err:` 就是过了。想确认这把 key 真的在起作用，把 keyring 换成一个空文件再跑一次，会拿到：

```text
Err:1 https://repo.example.com stable InRelease
  The following signatures couldn't be verified because the public key is not available: NO_PUBKEY <KEYID 大写>
```

`signed-by=` 的好处是这把 key 只对这一个源生效，不会因为导入了别人的 key 就把信任面放大。`apt-key add` 从 apt 2.1（Debian 11、Ubuntu 21.04）起标了废弃，Debian 12 / Ubuntu 24.04 上跑会打弃用警告，别走那条路。

### 2.3 SHA256SUMS

```bash
gpg --verify SHA256SUMS.asc SHA256SUMS
sha256sum -c SHA256SUMS --ignore-missing
```

第一条的两个参数顺序不能反：第一个是签名，第二个是被签的文件。期望：

```text
gpg: 完好的签名，来自于 “纸上发布 <release@example.com>” [未知]
```

`[未知]` 是正常的：这把 key 是刚导入的，本地没有它的信任路径。签名本身校验通过，退出码 0。要是想消掉后面那句「此密钥未被受信任签名认证」的警告，把 key 设成本地绝对信任：

```bash
gpg --edit-key <KEYID> trust
# 选 5 = 我绝对信任，然后 y 确认、quit
```

第二条必须在 `SHA256SUMS` 所在的目录里跑，文件里写的是相对文件名。`--ignore-missing` 是给「只下了一个包」的情况用的，不带的话 `sha256sum` 会对没下载的文件报 `没有那个文件或目录` 然后整体失败：

```text
zhishang-blog-1.2.0-1.x86_64.rpm: 成功
```

### 2.4 便携包

`tar.gz` 没有单文件签名，`SHA256SUMS` 覆盖到就够了，流程同 2.3。解包之前跑：

```bash
gpg --verify SHA256SUMS.asc SHA256SUMS
sha256sum -c SHA256SUMS --ignore-missing
tar xzf zhishang-blog-<version>.tar.gz
```

ARM 那份文件名是 `zhishang-blog-<version>-arm64.tar.gz`，在 `SHA256SUMS` 里能直接 `grep arm64` 找到。解包之后 `BUILD_INFO` 里写着这份包的目标解释器与架构，跟 `uname -m` 对一下能提前发现下错架构。

---

## 3. 镜像：cosign keyless

装 cosign（各发行版都有包，或用官方二进制）：

```bash
# Fedora / RHEL
sudo dnf install -y cosign
# 或者
curl -sSfL -o cosign https://github.com/sigstore/cosign/releases/latest/download/cosign-linux-amd64
sudo install -m 0755 cosign /usr/local/bin/cosign
```

校验：

```bash
cosign verify ghcr.io/flykhan/zhishang-blog:v<version> \
  --certificate-identity-regexp 'https://github.com/flykhan/zhishang-blog/.github/workflows/release.yml@.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

两个参数都在限定「只认这一次 Actions 运行的身份」：

- `--certificate-identity-regexp` 匹配证书里的 SAN，也就是签名时的 workflow 路径加 git ref。`@.*` 放开 ref，所以 tag 和 `workflow_dispatch` 触发都能过；要更严就写死 tag，例如 `…/release.yml@refs/tags/v1.2.0`。
- `--certificate-oidc-issuer` 要求签发方是 GitHub 的 OIDC 端点，排除掉别处伪造成同一路径的证书。

通过时输出一段 JSON，里面有 `critical.image.docker-manifest-digest` 和证书的 SAN、issuer；不通过直接非零退出，报 `none of the expected identities matched`。

按 digest 验比按 tag 验严格，tag 可以被重新指向，digest 不会：

```bash
docker buildx imagetools inspect ghcr.io/flykhan/zhishang-blog:v<version> \
  --format '{{.Manifest.Digest}}'
cosign verify ghcr.io/flykhan/zhishang-blog@<digest> \
  --certificate-identity-regexp 'https://github.com/flykhan/zhishang-blog/.github/workflows/release.yml@.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

### keyless 是什么意思

签名时 cosign 不碰任何长期私钥，而是拿这次 Actions 运行的 OIDC token 去 Fulcio 换一张几分钟有效的证书，证书里写清「SAN = 这个 workflow 在这个 ref 上运行」，签名事件同时记进 Rekor 透明日志。验签时你验的是两件事：这张证书确实是 GitHub 的 OIDC 端点签发的，证书里的身份确实是这个 workflow。

所以镜像这条不需要维护 GPG 公钥，也不需要维护者保管签名私钥，你手上什么都不用预先导入。代价是验证依赖 sigstore 的公共实例（Fulcio、Rekor）能访问；完全离线的机器得先把镜像和签名一起搬过去（`cosign save` / `cosign load`），具体做法见第 6 节 Q5，那条我没有在离线机器上实测。

Docker Hub 上的 `flykhan/zhishang-blog` 只在维护者配了 `DOCKERHUB_USERNAME`、`DOCKERHUB_TOKEN` 两个 secret 时才有新版本推上去，推的时候同样签，验法一样，把镜像名换掉即可。历史上手工发布的 `1.1.1` 没走这套流程，对它 `cosign verify` 大概率报找不到签名（`no signatures found`）。

---

## 4. GitHub 来源证明

attestation 由 `actions/attest-build-provenance` 在 release job 里生成，覆盖 `dist/*.tar.gz`、`*.deb`、`*.rpm`：

```bash
gh attestation verify zhishang-blog_<version>_amd64.deb -R flykhan/zhishang-blog
```

要卡住「必须由发布 workflow、由这个 tag 构建」，把条件也写进去：

```bash
gh attestation verify zhishang-blog-<version>.tar.gz -R flykhan/zhishang-blog \
  --signer-workflow flykhan/zhishang-blog/.github/workflows/release.yml \
  --source-ref refs/tags/v<version>
```

输出里会列出本地算出的 digest、从 GitHub API 拿到的 attestation 条数，最后一行是成功标记。`gh attestation` 子命令在比较新的 `gh` 里才有（本机 2.97 有），老版本会报 `unknown command`，先 `gh version` 看一眼；另外要 `gh auth login` 过。

镜像也能这样验，把文件换成 OCI 引用：

```bash
gh attestation verify oci://ghcr.io/flykhan/zhishang-blog:v<version> -R flykhan/zhishang-blog
```

这条要求仓库是 public（或 GitHub Enterprise Cloud）。私有仓库上 `attest-build-provenance` 那三步会报错，`release.yml` 的注释里写明了要删掉它们；GPG 与 cosign 不受影响。

---

## 5. 三种证明各自管什么

| 手段 | 回答的问题 | 覆盖 | 验证需要 |
|---|---|---|---|
| GPG（rpm、`SHA256SUMS.asc`） | 这份文件是谁签的 | rpm 本身；deb 与 tar.gz 经由 `SHA256SUMS` | 预先导入公钥，可离线 |
| cosign keyless | 这个镜像由哪次 Actions 运行推的 | 镜像 digest | 能访问 Fulcio / Rekor |
| GitHub attestation | 这个文件由哪个仓库的哪次 workflow 构建 | tar.gz / deb / rpm 全部 | `gh` 登录，需要 GitHub API |

三者填的是不同的洞：

GPG 签名只管到「持有私钥的人签的」。维护者在自己笔记本上编一份改过的包，签名照样有效，因为签名跟构建过程没有绑定。它的长处是离线可验、不依赖任何在线服务，弱处是只证明有人签过。

attestation 反过来：它绑定构建过程——哪个仓库、哪个 workflow、哪个 commit、哪个 ref，全在 SLSA 声明里，但签名身份是 GitHub 的短期证书，离线验不了，也不可能像 GPG 那样在用户机器上留一把长期公钥。

cosign 只管镜像，管不到 tar.gz；attestation 覆盖安装包，镜像那条是另一份 attestation，两条别混。

叠起来用的顺序：先 `gh attestation verify` 确认这份产物确实出自官方仓库的发布 workflow，再 `rpm -Kv` / `gpg --verify` 确认签名对得上你导入的公钥，最后 `sha256sum -c` 确认手上这份字节和签名时的一致。

---

## 6. 常见问题

### Q1. `gpg: 无法检查签名：缺少公钥`，退出码 2

公钥没导入，或者导入的不是同一把。英文环境是 `Can't check signature: No public key`。

```bash
gpg --import zhishang-signing-key.asc
gpg --list-keys --keyid-format long      # 确认里面有你导入的 KEYID
gpg --verify SHA256SUMS.asc SHA256SUMS
```

退出码对照：`0` 签名有效，`1` 签名不匹配（BAD），`2` 无法判定（缺公钥、文件读不到）。

### Q2. `BAD signature` 或 `Payload ... BAD`

文件被改过，或者下载不完整（断点续传没接完、代理插了缓存）。先重下一次，还是 BAD 就比对 `SHA256SUMS` 里的哈希和你算出来的，两个都对不上说明这份文件不是那次发布的内容。

rpm 上有个容易误判的形态：

```text
Header OpenPGP V4 RSA/SHA512 signature, 密钥 ID …: OK
Payload SHA256 摘要: BAD (...)
```

`signature` 行是 OK 但 payload 摘要 BAD。rpm 的头签名覆盖的是头部元数据（名字、版本、脚本、文件清单），payload 的完整性靠单独存的摘要。所以头签名 OK 不能推出包没被改过，`Payload ... BAD` 一样要当成坏包扔掉。这个形态我在本机改坏一个字节复现过，见第 7 节。

### Q3. 装 rpm 时提示 `NOKEY`，或者 dnf 报 `Public key for ... is not installed`

`rpm -Kv` 里的 `NOKEY` 和 dnf 的这条都是同一个原因：包上有签名，本地没有对应的公钥。

```bash
rpm -qa gpg-pubkey*                       # 已经导入过哪些 key
sudo rpm --import zhishang-signing-key.asc
rpm -qa gpg-pubkey*                      # 包名后缀是 KEYID 最后 8 位的小写
```

已经导入过旧 key 又遇到 `NOKEY`，是发布方换了 key 而你没换公钥。把新的 `zhishang-signing-key.asc` 再导入一次即可，导入不会覆盖旧的。

### Q4. `cosign` 报 `certificate identity mismatch` / `none of the expected identities matched`

三种可能：镜像不是这个 workflow 签的（fork、改名、或者 Docker Hub 上那份旧的 `1.1.1`）；`--certificate-identity-regexp` 里的仓库路径和实际不符；tag 被重新指向了新的 digest 而验签命令还停在旧 digest 上（tag 能移动，签名绑的是 digest）。

先看签名里到底写了什么：

```bash
cosign verify ghcr.io/flykhan/zhishang-blog:v<version> \
  --certificate-identity-regexp '.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  | jq -r '.[0].optional.SubjectAlternativeName'
```

把真实 SAN 抄出来对照，正则按它改，别把正则放宽到 `.*` 了就一直这么用——那等于不校验身份。

### Q5. 离线环境怎么预置信任

包和校验和的验签全都能离线跑，前提是把公钥提前搬进去：

```bash
# rpm：把公钥文件带进去，本地导入
sudo rpm --import zhishang-signing-key.asc

# apt：把公钥做成 keyring 文件，signed-by 指到本地绝对路径
gpg --dearmor < zhishang-signing-key.asc | sudo tee /usr/share/keyrings/zhishang-archive-keyring.gpg >/dev/null
# /etc/apt/sources.list.d/zhishang.list 里写 file:/或内网 http 地址，signed-by 指上面这个文件

# gpg：不碰默认钥匙环，单独一个文件
gpg --no-default-keyring --keyring ./zhishang.gpg --import zhishang-signing-key.asc
gpg --no-default-keyring --keyring ./zhishang.gpg --verify SHA256SUMS.asc SHA256SUMS
```

镜像和 attestation 这两条在纯离线环境里需要提前搬数据：`cosign save` / `cosign load` 搬镜像和签名，`gh attestation download` 搬 bundle，再用 `gh attestation verify <file> --bundle <bundle.jsonl>` 验。这两条没在本机离线环境跑过，第 7 节列在未验证里。

---

## 7. 这些命令的验证情况

写这份文档时在 Fedora 44（GPG 2.4.9、rpm 6.0.2）与 `debian:bookworm-slim` 容器里跑过的：

| 检查 | 命令 | 结果 |
|---|---|---|
| 生成密钥 | `gpg --quick-generate-key "…" rsa4096 sign 5y` | 生成成功，`--list-secret-keys --keyid-format long` 输出 `sec rsa4096/<KEYID>` 与 40 位指纹 |
| 私钥/公钥导出 | `gpg --armor --export-secret-keys` / `--export` | 分别 56 行、29 行 armored 文本 |
| 签 rpm | `rpm --define "_gpg_name <KEYID>" --define "_gpg_path $GNUPGHOME" --addsign …` | 文件被改，`rpm -Kv` 前是两条摘要、后是多出一条 `Header OpenPGP V4 RSA/SHA512 signature` |
| 未导入公钥 | 同一个 `rpm -Kv` | `… key fingerprint: …: NOKEY`，退出码 1 |
| 导入后 | `rpmkeys --dbpath /tmp/rpm-verify --import …` 再 `rpm -Kv` | `signature …: OK` + `Header SHA256 摘要: OK` + `Payload SHA256 摘要: OK`，退出码 0 |
| 未签名 rpm（对照） | 对原始产物跑 `rpm -Kv` | 只有 `Header SHA256 摘要: OK` 与 `Payload SHA256 摘要: OK` 两行，没有 `signature` 行 |
| 带口令签名 | `--define "_gpg_sign_cmd_extra_args --batch --pinentry-mode loopback --passphrase-file …"` | 签名成功，`rpm -Kv` 显示 `: OK` |
| rpm 默认校验级别 | `rpm --eval '%_pkgverify_level'` | 本机 Fedora 44 是 `digest`（只查摘要，不查签名） |
| 改坏一个字节 | 翻转 payload 区一个 bit 后再 `rpm -Kv` | `signature …: OK` 但 `Payload SHA256 摘要: BAD (Expected 8826… != 1c5d…)`，退出码 1 |
| 签校验和 | `gpg --armor --detach-sign dist/SHA256SUMS` | 生成 `SHA256SUMS.asc` |
| 验校验和 | `gpg --verify SHA256SUMS.asc SHA256SUMS` | `完好的签名，来自于 “纸上发布 <release@example.com>” [绝对]` |
| 缺公钥时验 | 空钥匙环下同一条命令 | `无法检查签名：缺少公钥`，退出码 2 |
| 只下了一个包 | `sha256sum -c SHA256SUMS --ignore-missing` | `zhishang-blog-9.9.9-1.x86_64.rpm: 成功`，退出码 0 |
| reprepro 建源 | 容器内 `reprepro includedeb stable …` + `--export=force export stable` | `dists/stable` 里出现 `InRelease`、`Release`、`Release.gpg`、`main/binary-amd64/{Packages,Packages.gz}` |
| InRelease 验签 | `gpg --no-default-keyring --keyring … --verify dists/stable/InRelease` | `Good signature from "… <release@example.com>" [ultimate]` |
| apt 信任 | `deb [signed-by=…] file:/repo stable main` 后 `apt-get update` | `Get:1 file:/repo stable InRelease [2499 B]`，无 `Err:` |
| apt 不信任 | 把 keyring 换成空文件 | `NO_PUBKEY <KEYID>`，索引不更新 |
| apt 抓改过的 deb | 改 pool 里 deb 一个字节后 `apt-get download` | `Err:1 … Hash Sum mismatch`，列出 expected/received 两组 SHA256，退出码 100 |

没跑过、需要在真实环境确认的：

- `cosign verify`：本机没装 cosign，也没有带签名的已发布镜像；
- `gh attestation verify`：本机 `gh` 2.97 有这个子命令，但没有带 attestation 的产物可验；
- `docker buildx imagetools inspect --format '{{.Manifest.Digest}}'`：没有对着真实镜像跑过；
- keyserver 上传（`gpg --send-keys`）与 uid 邮件确认；
- ed25519 签名在 rpm 4.14 上的兼容性；
- Docker Hub 那条 cosign 签名（要配 `DOCKERHUB_*` secret 才会走）；
- 离线搬 bundle / `cosign save|load` 的整套流程。
