# mermaid（本地打包，自托管）

站点无外网依赖，图表渲染库不允许走 CDN，所以把 mermaid 的**官方预编译单文件**
放在这里，由 `app/static/mermaid.js` 在检测到 `.mermaid` 元素时才动态加载。

## 版本

| 项 | 值 |
| --- | --- |
| 包 | `mermaid` |
| 版本 | `11.17.2` |
| 许可证 | MIT（见同目录 `LICENSE`） |
| 上游 | <https://github.com/mermaid-js/mermaid> |
| 文件 | `mermaid.min.js`（3.5 MB，gzip 后约 957 KB） |
| 产物类型 | 官方 IIFE 单文件，加载后暴露 `window.mermaid` |

## 升级步骤

需要 Node 18+（只用来 `npm pack`，**不需要打包**）。在仓库根目录执行：

```bash
cd /tmp && rm -rf mermaid-build && mkdir mermaid-build && cd mermaid-build

# 1. 取指定版本的包（升级为版本号即可）
npm pack mermaid@11.17.2
tar xzf mermaid-11.17.2.tgz

# 2. 原样拷贝官方产物，不要自己打包（原因见下面「踩坑记录」）
cp package/dist/mermaid.min.js /home/lsl/Projects/zhishang-blog/app/static/vendor/mermaid/
cp package/LICENSE            /home/lsl/Projects/zhishang-blog/app/static/vendor/mermaid/

# 3. 校验：暴露 window.mermaid，且没有 sourcemap 引用
tail -c 120 /home/lsl/Projects/zhishang-blog/app/static/vendor/mermaid/mermaid.min.js
# 期望结尾：globalThis["mermaid"] = globalThis.__esbuild_esm_mermaid_nm["mermaid"].default;
```

## 踩坑记录：为什么不用 ESM + import()

mermaid 的 npm 包带三种产物，逐个试过（都用 headless Chrome 真实渲染验证）：

| 产物 | 体积 | 渲染结果 |
| --- | --- | --- |
| `dist/mermaid.esm.min.mjs` + `dist/chunks/`（207 个文件） | 17 MB | ✅ 正确 |
| 上面那份用 esbuild `--bundle --format=esm` 重打成单文件 | 3.4 MB | ❌ **串图** |
| 同上，去掉 `--minify` 再试 | 4.8 MB | ❌ **串图**（与 minify 无关） |
| `dist/mermaid.min.js`（官方 IIFE，**本仓库采用**） | 3.5 MB | ✅ 正确 |

「串图」的具体现象：一次 `mermaid.run({nodes})` 里，第一张图会拿到第二张图的
SVG。用两段源码复现——第一段是 `flowchart TD`，第二段是 `sequenceDiagram`：

```
官方 IIFE / 原始 ESM：
  [0] src="flowchart TD …"      → texts=[]  actors=0 nodes=3   ← 流程图 ✓
  [1] src="sequenceDiagram …"   → texts=[服务器,用户,…] actors=8 nodes=0  ← 时序图 ✓

esbuild 重打包（含/不含 --minify 两种）：
  [0] src="flowchart TD …"      → texts=[服务器,用户,…] actors=8 nodes=3  ← 张冠李戴 ✗
  [1] src="sequenceDiagram …"   → texts=[] actors=0 nodes=0              ← 空图 ✗
```

结论：**esbuild 无法正确重新打包 mermaid 11 的 ESM chunk 图**（206 个 chunk 之间
有共享的模块级状态，重打包后两张图会共用同一份渲染中间态）。这是打包器的问题，
不是 mermaid 的问题——官方 chunk 树原样加载时渲染完全正确。

所以这里**不自己打包**：直接采用官方预编译的单文件 IIFE。它单文件、无需构建步骤、
升级时只需 `npm pack` + 拷贝，可复现性也最好。代价是加载方式从
`import()` 变成注入 `<script>` 标签（`app/static/mermaid.js`），对页面无差别。

> 想坚持用 ESM 的话：只能原样拷贝 `dist/mermaid.esm.min.mjs` 和整个
> `dist/chunks/` 目录（17 MB / 207 个文件，chunk 名带内容哈希），
> 并把 `app/static/mermaid.js` 的 `loadMermaid()` 改回动态 `import()`。
> 不推荐。

## 体积取舍

| 方案 | 原始体积 | gzip | 备注 |
| --- | --- | --- | --- |
| `dist/mermaid.js`（未压缩 IIFE） | 8.3 MB | — | 太大 |
| `dist/mermaid.esm.min.mjs` + chunks | 17 MB / 207 文件 | — | 模块图太散 |
| **`dist/mermaid.min.js`（本文件）** | **3.5 MB** | **957 KB** | 单文件，无需构建 |

图表渲染是**按需**的：`app/static/mermaid.js` 先查页面上有没有 `.mermaid`，
一个都没有就直接返回，这 957 KB 一个字节都不会下载。有图表的文章才付这个代价。
（mermaid 全量包含所有图表类型，无法按需裁剪——diagram 注册是启动时全局完成的。）

## 缓存

`app/static/mermaid.js` 里用的是**不带 `?v=` 的稳定路径**。站点对带 `?v=` 的静态
资源回 `Cache-Control: immutable`（见 `app/main.py` 的 `CachedStaticFiles`），
但那个 `?v=` 是 `int(time.time())`、随进程启动变化——缀上去等于让 3.5 MB 在每次
重启后重新下载。不缀则走 1 天 `max-age` + ETag 再验证（浏览器发 `If-None-Match`，
服务端回 304，代价只有一个请求头），覆盖文件后最迟一天全站生效。

## 服务器压缩建议

`docker-compose.yml` 里的 nginx 若开了 `gzip`，`text/javascript` 会被压到约
957 KB。若没开，首次加载要传 3.5 MB，建议确认 nginx 配置里 `gzip_types`
含 `text/javascript application/javascript`。
