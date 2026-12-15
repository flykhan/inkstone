#!/usr/bin/env python3
"""构建「纸上」博客的可分发便携包（tar.gz）。

产出（都在 --out 目录下）：
    zhishang-blog-<version>/                    解包后的目录树（deb/rpm 打包直接引用这一份）
    zhishang-blog-<version>.tar.gz              便携包，顶层目录就是 zhishang-blog-<version>/
    zhishang-blog-<version>.tar.gz.sha256       校验和（sha256sum 格式）
    current -> zhishang-blog-<version>          软链，packaging/nfpm.yaml 按它取文件

目录树布局（deb/rpm 里 /opt/zhishang-blog 用的也是这一份）：
    app/                   应用代码（不含 __pycache__、*.pyc）
    vendor/                pip install --target 装出来的依赖
    bin/zhishang           启动脚本（#!/bin/sh，按自身位置推导目录）
    VERSION
    BUILD_INFO             构建时的 python / 架构 / 时间，排障用
    README.md  LICENSE
    deploy/zhishang.service  样例 systemd unit

只依赖标准库，下载依赖交给 pip（用当前解释器 sys.executable -m pip），
但 wheel 是按固定目标环境挑的：CPython 3.12 + manylinux_2_17_<arch>。
原因见下面 TARGET_PYTHON 处的注释——vendor 里有编译扩展，换环境就装不上。

示例：
    .venv/bin/python scripts/build_dist.py                      # 版本号取 git describe
    .venv/bin/python scripts/build_dist.py --version 9.9.9 --out /tmp/dist-test
    .venv/bin/python scripts/build_dist.py --no-vendor           # 快速调试：跳过依赖下载
    # 交叉构 arm64 包（在任何 x86 机器上都能跑，只下 wheel 不编译）
    .venv/bin/python scripts/build_dist.py --target-platform manylinux_2_17_aarch64
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = "dist"
DEFAULT_VERSION = "0.0.0-dev"

# 打包时钉死的运行环境。
#
# 为什么不能「随便什么 python3 都行」：vendor/ 里的 pydantic_core、markupsafe、
# yaml 三个包带编译扩展（wheel 文件名里带 cpython-3XX-<arch>），它们是按
# 「CPython 小版本 + CPU 架构」编译的字节码，换小版本或换架构就 import 不了。
# 所以打包时直接按目标环境挑 wheel（pip --python-version/--abi/--platform），
# 而不是用构建机的解释器；包里也只承诺这一个组合。
TARGET_PYTHON = "3.12"

# 本机架构 -> 目标 wheel 平台标签（manylinux_2_17 = manylinux2014）
PLATFORM_BY_MACHINE = {
    "x86_64": "manylinux_2_17_x86_64",
    "amd64": "manylinux_2_17_x86_64",
    "aarch64": "manylinux_2_17_aarch64",
    "arm64": "manylinux_2_17_aarch64",
}

# 复制 app/ 时跳过的东西：字节码缓存、运行时数据、虚拟环境
COPY_IGNORE = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "*.pyd",
    ".DS_Store",
    ".venv",
    "data",
)

# bin/zhishang —— 便携包与 /opt/zhishang-blog 共用的入口。
# 关键点：
#   1. ${0} 可能是 /usr/bin/zhishang 这样的软链（deb/rpm 就是这么放的），所以先解软链；
#   2. 只按自身位置推导 ROOT，不依赖当前工作目录，也不依赖是否被 cd 过；
#   3. PYTHONPATH 同时包含 vendor/ 与 ROOT，这样 `app` 包与第三方依赖都能 import；
#   4. 默认参数在前、用户参数在后：后面重复的 --host/--port 会覆盖默认值；
#   5. 启动前先查解释器小版本：vendor 是按固定小版本编译的，不匹配时给一句人话，
#      而不是把 pydantic_core 的 ImportError 堆栈甩给用户。
# @@REQUIRED_PY@@ 与 @@REQUIRED_PY_TUPLE@@ 由 build_dist.py 按 TARGET_PYTHON 替换。
LAUNCHER_TEMPLATE = """#!/bin/sh
#
# 「纸上」博客启动脚本（由 scripts/build_dist.py 生成，请勿手改）
#
# 用法：
#   ./bin/zhishang                       # 默认 127.0.0.1:8000
#   ./bin/zhishang --port 8121           # 覆盖端口
#   HOST=0.0.0.0 PORT=8080 ./bin/zhishang
#   PYTHON=/usr/bin/python3.12 ./bin/zhishang   # 指定解释器
#
# 说明：依赖已经在同级 vendor/ 里，不需要 pip install、不需要 venv。
# 本包内的编译扩展按 CPython @@REQUIRED_PY@@ 构建，换小版本会 import 失败；
# 确实知道自己在做什么时可以 ZHISHANG_SKIP_PYTHON_CHECK=1 跳过检查。

set -eu

# 解析自身路径（跟随软链，兼容 /usr/bin/zhishang -> /opt/zhishang-blog/bin/zhishang）
self=$0
while [ -L "$self" ]; do
    dir=$(cd -P "$(dirname "$self")" && pwd)
    link=$(readlink "$self")
    case $link in
        /*) self=$link ;;
        *)  self=$dir/$link ;;
    esac
done
ROOT=$(cd -P "$(dirname "$self")/.." && pwd)

PYTHON=${PYTHON:-python3}

if [ "${ZHISHANG_SKIP_PYTHON_CHECK:-0}" != "1" ] && \\
   ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == @@REQUIRED_PY_TUPLE@@ else 1)' 2>/dev/null; then
    current=$("$PYTHON" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null || echo "无法执行")
    cat >&2 <<EOF
zhishang: 需要 Python @@REQUIRED_PY@@，当前解释器 $PYTHON 是 $current。
本包 vendor/ 里的依赖（pydantic_core / markupsafe / yaml）是按 CPython @@REQUIRED_PY@@ 编译的，
换小版本解释器会在 import 时失败，所以先在这里停下。

可选方案：
  1. 装一个 python@@REQUIRED_PY@@ 再启动：PYTHON=/usr/bin/python@@REQUIRED_PY@@ ./bin/zhishang
  2. 用 Docker 镜像：docker run -d -p 8080:8000 -v zhishang-data:/data ghcr.io/flykhan/zhishang-blog:latest
  3. 从源码用 venv 部署（任意 Python 3.11.5+ 都可以）
EOF
    exit 1
fi

PYTHONPATH="$ROOT/vendor:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH

exec "$PYTHON" -m uvicorn app.main:app \\
    --host "${HOST:-127.0.0.1}" \\
    --port "${PORT:-8000}" \\
    "$@"
"""


def launcher_text(required_python: str) -> str:
    """把目标小版本填进启动脚本模板。"""
    parts = required_python.split(".")
    tuple_literal = "(" + ", ".join(parts[:2]) + ")"
    return (
        LAUNCHER_TEMPLATE.replace("@@REQUIRED_PY_TUPLE@@", tuple_literal)
        .replace("@@REQUIRED_PY@@", required_python)
    )


def log(message: str) -> None:
    """统一的进度输出，带时间戳，方便在 CI 里定位慢在哪一步。"""
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def human_size(size: int) -> str:
    """字节数转成人类可读的 MB/KB。"""
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MiB"
    if size >= 1024:
        return f"{size / 1024:.1f} KiB"
    return f"{size} B"


def clean_version(raw: str) -> str:
    """把任意字符串清洗成能当文件名/包版本用的形式。

    git describe 可能给出 v1.2.3、1.2.3-4-gdeadbee、甚至 837c3e8（没有 tag 时）。
    deb/rpm 对版本号有各自的规矩，这里只做最保守的清洗：
    去掉 v 前缀、非法字符换成点、去掉多余的点和连字符。
    """
    text = raw.strip()
    if text.startswith("v") and re.match(r"^v\d", text):
        text = text[1:]
    text = re.sub(r"[^0-9A-Za-z.+~_-]", ".", text)
    text = re.sub(r"\.{2,}", ".", text)
    text = text.strip(".-_")
    # deb 版本必须以数字开头才稳定（rpm 也是），否则加个前缀兜底
    if not text or not text[0].isdigit():
        text = f"0.0.0+{text}" if text else DEFAULT_VERSION
    return text


def git_version() -> str:
    """优先用 git describe，仓库不在 git 里（tar 包解压后）就退回默认值。"""
    try:
        result = subprocess.run(
            ["git", "describe", "--tags", "--always"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return DEFAULT_VERSION
    if result.returncode != 0:
        return DEFAULT_VERSION
    return result.stdout.strip() or DEFAULT_VERSION


def run_pip_install(
    vendor_dir: Path,
    strict_binary: bool,
    target_python: str | None = None,
    target_platforms: list[str] | None = None,
) -> None:
    """把 requirements.txt 装进 vendor/。

    strict_binary=True 时加 --only-binary :all:，强制只用 wheel（不本地编译）。
    好处是产物可预期；代价是当前解释器没有对应的 wheel 时会直接失败——
    例如 python 3.14 上没有 pyyaml==6.0.2 的 wheel，pip 会报
    "Could not find a version that satisfies the requirement"。
    这种情况由调用方决定是否退让（见 main 里的自动重试）。

    target_python / target_platforms 用来「交叉 vendoring」：
    pip 直接按目标解释器与目标平台挑 wheel，不编译、也不需要目标机器在场。
    这是给 CI 造 arm64 包、或给 Debian 12（python3.11）造包用的。
    注意 vendored 的编译扩展（pydantic_core 等）会绑定这组目标参数。
    """
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-compile",  # 不生成 .pyc，省体积，也避免把构建机的绝对路径写进缓存
        "--no-warn-script-location",
        "--target",
        str(vendor_dir),
        "-r",
        str(REPO_ROOT / "requirements.txt"),
    ]
    if strict_binary:
        cmd += ["--only-binary", ":all:"]

    if target_python:
        # 3.12 -> cp312；pip 需要 implementation 和 abi 才能跨版本挑 wheel
        parts = [p for p in target_python.split(".") if p.isdigit()]
        short = "".join(parts[:2]) or "3"
        cmd += [
            "--python-version",
            ".".join(parts[:2]),
            "--implementation",
            "cp",
            "--abi",
            f"cp{short}",
        ]
    for platform_tag in target_platforms or []:
        cmd += ["--platform", platform_tag]

    result = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
    if result.returncode == 0:
        return

    # 失败时把 pip 的原话完整打出来，别只留一句 "pip 失败了"。
    print("--- pip 命令 ---", flush=True)
    print(" ".join(cmd), flush=True)
    print("--- pip 标准输出 ---", flush=True)
    print(result.stdout.strip() or "(空)", flush=True)
    print("--- pip 标准错误 ---", flush=True)
    print(result.stderr.strip() or "(空)", flush=True)
    raise RuntimeError(f"pip install 失败（退出码 {result.returncode}）")


def write_build_info(
    staging: Path,
    version: str,
    target_python: str,
    target_platforms: list[str],
    vendor_dir: Path,
) -> None:
    """在包根写 BUILD_INFO（挨着 VERSION），记录这份产物是给什么环境打的。

    排障时最常问的两件事是「这是哪个 python 编的」「这是哪个架构」，
    与其让人猜 wheel 文件名，不如写清楚。
    """
    interpreter = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    dist_infos = sorted(p.name for p in vendor_dir.glob("*.dist-info"))
    binaries = sorted(p.relative_to(vendor_dir).as_posix() for p in vendor_dir.rglob("*.so"))
    lines = [
        "# 「纸上」博客安装包构建信息（由 scripts/build_dist.py 生成）",
        "",
        f"版本: {version}",
        f"构建时间: {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
        f"构建机解释器: CPython {interpreter}（{sys.executable}）",
        f"构建机平台: {sys.platform}/{platform.machine()}",
        f"目标运行环境: CPython {target_python}，"
        f"{', '.join(target_platforms) if target_platforms else '构建机默认平台'}",
        f"vendor 包数: {len(dist_infos)}",
    ]
    if binaries:
        lines.append("vendor 编译扩展（绑定上面的目标环境，不可跨版本/跨架构复用）:")
        lines.extend(f"  - vendor/{name}" for name in binaries)
    lines += [
        "",
        "支持矩阵: amd64 / arm64 + CPython "
        f"{target_python}（deb、rpm、便携 tar.gz 相同）。",
        "其它解释器版本或架构请用 Docker 镜像，或从源码用 venv 部署。",
    ]
    (staging / "BUILD_INFO").write_text("\n".join(lines) + "\n", encoding="utf-8")


def copy_app_tree(target: Path) -> int:
    """复制 app/，返回复制的文件数。"""
    src = REPO_ROOT / "app"
    if not src.is_dir():
        raise SystemExit(f"找不到应用目录：{src}")
    shutil.copytree(src, target, ignore=COPY_IGNORE, dirs_exist_ok=True)
    return sum(1 for path in target.rglob("*") if path.is_file())


def write_launcher(staging: Path, required_python: str) -> None:
    """生成 bin/zhishang 并给可执行位。"""
    bin_dir = staging / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    launcher = bin_dir / "zhishang"
    launcher.write_text(launcher_text(required_python), encoding="utf-8")
    launcher.chmod(0o755)


def write_sample_unit(staging: Path) -> str:
    """放一份样例 systemd unit 到 deploy/。

    优先用 packaging/zhishang-blog.service（deb/rpm 装的就是它，路径是 /opt/zhishang-blog），
    仓库里没有就用 deploy/ 下原有的裸机示例。返回实际用的来源文件名，便于汇报。
    """
    deploy_dir = staging / "deploy"
    deploy_dir.mkdir(parents=True, exist_ok=True)
    packaged = REPO_ROOT / "packaging" / "zhishang-blog.service"
    legacy = REPO_ROOT / "deploy" / "zhishang.service"
    source = packaged if packaged.is_file() else legacy
    if not source.is_file():
        return "（缺失）"
    shutil.copy2(source, deploy_dir / "zhishang.service")
    return source.relative_to(REPO_ROOT).as_posix()


def make_tarball(staging: Path, out_dir: Path, version: str) -> Path:
    """把 staging 打成 tar.gz，顶层目录为 zhishang-blog-<version>。

    统一把 uid/gid 归零、顺序排序，让同一份源码在两次构建里产出尽量一致的内容
    （mtime 保留源文件时间；想完全可复现可设 SOURCE_DATE_EPOCH）。
    """
    archive = out_dir / f"{staging.name}.tar.gz"
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    fixed_mtime = int(epoch) if epoch and epoch.isdigit() else None

    entries = sorted(staging.rglob("*"), key=lambda p: p.relative_to(staging).as_posix())
    with tarfile.open(archive, "w:gz", compresslevel=9) as tar:
        for path in entries:
            arcname = f"{staging.name}/{path.relative_to(staging).as_posix()}"
            info = tar.gettarinfo(str(path), arcname=arcname)
            info.uid = 0
            info.gid = 0
            info.uname = "root"
            info.gname = "root"
            if path.is_dir():
                info.mode = 0o755
                if fixed_mtime is not None:
                    info.mtime = fixed_mtime
                tar.addfile(info)
            elif path.is_file():
                # 只保留「可执行 / 不可执行」两档，避免把构建机的奇怪权限带出去
                info.mode = 0o755 if os.access(path, os.X_OK) else 0o644
                if fixed_mtime is not None:
                    info.mtime = fixed_mtime
                with path.open("rb") as handle:
                    tar.addfile(info, handle)
    return archive


def sha256_of(path: Path) -> str:
    """算文件 sha256（分块读，vendor 目录加起来几十 MB 也很快）。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dir_size(path: Path) -> int:
    """目录总字节数（不跟随软链）。"""
    total = 0
    for item in path.rglob("*"):
        if item.is_file() and not item.is_symlink():
            total += item.stat().st_size
    return total


def update_current_link(out_dir: Path, staging: Path) -> Path:
    """维护 <out>/current -> zhishang-blog-<version> 的相对软链。

    为什么需要它：nfpm 只对顶层字段（arch/version）做环境变量展开，
    contents[*].src 里的 ${PKG_VERSION} 是死字符串；改用通配
    dist/zhishang-blog-* 的话，dist/ 里留下多个版本树就会把旧文件一起打进包，
    单文件条目还得改写 dst。固定名字的软链两个问题都解决：路径稳定，且永远
    只指向刚打出来的这份树。
    """
    link = out_dir / "current"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(staging.name)  # 相对软链，dist/ 整个目录可以搬走
    return link


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="构建「纸上」博客便携包（tar.gz + 解包目录树，供 deb/rpm 复用）",
        epilog="示例：.venv/bin/python scripts/build_dist.py --version 9.9.9 --out /tmp/dist-test",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="版本号（默认取 git describe --tags --always 清洗后的结果，兜底 0.0.0-dev）",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help=f"输出目录（默认 {DEFAULT_OUT}；相对路径按仓库根解析）",
    )
    parser.add_argument(
        "--no-vendor",
        action="store_true",
        help="跳过依赖下载（vendor/ 留空，只用来快速验证目录结构）",
    )
    parser.add_argument(
        "--no-sdist-fallback",
        action="store_true",
        help="pip 严格模式失败时不退让：默认会再试一次「允许源码包」，会打印警告",
    )
    parser.add_argument(
        "--target-python",
        default=TARGET_PYTHON,
        metavar="3.12",
        help=f"vendor 对应的 CPython 小版本（默认 {TARGET_PYTHON}，与 deb/rpm 的依赖声明一致）。"
        "换值等于换支持矩阵，记得同步改 packaging/nfpm.yaml 的 depends",
    )
    parser.add_argument(
        "--target-platform",
        action="append",
        default=None,
        metavar="TAG",
        help="vendor 对应的 wheel 平台标签，可重复（如 manylinux_2_17_aarch64）。"
        "默认按构建机架构推断：x86_64 → manylinux_2_17_x86_64，aarch64 → manylinux_2_17_aarch64",
    )
    args = parser.parse_args(argv)

    # --target-platform 默认值按构建机架构推断，arm64 构建机不用额外传参
    if not args.target_platform:
        machine = platform.machine().lower()
        guessed = PLATFORM_BY_MACHINE.get(machine)
        if guessed is None:
            raise SystemExit(
                f"认不出构建机架构 {machine}，请显式传 --target-platform（可用："
                + "、".join(sorted(set(PLATFORM_BY_MACHINE.values())))
                + "）"
            )
        args.target_platform = [guessed]

    started = time.monotonic()

    raw_version = args.version if args.version is not None else git_version()
    version = clean_version(raw_version)
    staging_name = f"zhishang-blog-{version}"

    out_dir = Path(args.out).expanduser()
    if not out_dir.is_absolute():
        out_dir = REPO_ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir = out_dir.resolve()

    staging = out_dir / staging_name
    # 只在输出目录内部删除，路径拼错也不会误删别处
    if staging.exists():
        if staging.parent != out_dir:
            raise SystemExit(f"拒绝删除输出目录之外的路径：{staging}")
        shutil.rmtree(staging)

    log(f"版本号 {version}（原始值：{raw_version}）")
    log(f"输出目录 {out_dir}")

    # dist/ 里留了别的版本树时提醒一句：dist/current 只指向最新这份，
    # 但旧树混在里面容易让人误以为包里是旧的
    stale = sorted(
        p.name
        for p in out_dir.glob("zhishang-blog-*")
        if p.is_dir() and p.name != staging_name
    )
    if stale:
        log(f"注意：输出目录里还有其它版本的目录树 {', '.join(stale)}")
        log("      deb/rpm 走 dist/current 软链，只会用最新这份；旧目录可以手动删掉")

    # 1. 目录骨架
    staging.mkdir(parents=True)

    # 2. 依赖
    vendor_dir = staging / "vendor"
    if args.no_vendor:
        vendor_dir.mkdir(parents=True, exist_ok=True)
        log("跳过依赖下载（--no-vendor），vendor/ 为空，产物只能用来检查结构")
    else:
        vendor_dir.mkdir(parents=True)
        log(
            "下载依赖到 vendor/：目标 CPython "
            f"{args.target_python}，平台 {', '.join(args.target_platform)}"
        )
        try:
            run_pip_install(
                vendor_dir,
                strict_binary=True,
                target_python=args.target_python,
                target_platforms=args.target_platform,
            )
        except RuntimeError:
            if args.no_sdist_fallback:
                raise SystemExit(
                    "pip 严格模式（--only-binary :all:）失败，且指定了 --no-sdist-fallback。"
                    "常见原因：目标 python/平台没有对应的 wheel（例如某个 pin 的版本"
                    "没有 cp312 的 manylinux 轮子）。请换 --target-python / "
                    "--target-platform，或放宽 requirements.txt 的 pin。"
                )
            # 按固定目标环境挑 wheel 是硬要求：退让到本地编译会产出跟目标环境
            # 不一致的 .so，比构建失败更糟，所以这里不再自动降级。
            raise SystemExit(
                "依赖没法按目标环境（CPython "
                f"{args.target_python} / {', '.join(args.target_platform)}）装成 wheel。"
                "交叉安装只能装 wheel，不能编译。"
            )
        write_build_info(
            staging, version, args.target_python, args.target_platform, vendor_dir
        )

    # 3. 代码与文案
    app_files = copy_app_tree(staging / "app")
    log(f"复制 app/：{app_files} 个文件")

    for name in ("README.md", "LICENSE"):
        source = REPO_ROOT / name
        if not source.is_file():
            raise SystemExit(f"缺少必需文件：{source}")
        shutil.copy2(source, staging / name)

    (staging / "VERSION").write_text(version + "\n", encoding="utf-8")

    # 4. 启动脚本与样例 unit
    write_launcher(staging, args.target_python)
    unit_source = write_sample_unit(staging)
    log(f"生成 bin/zhishang，样例 unit 取自 {unit_source}")

    # 5. 打包
    log("生成 tar.gz（gzip -9）")
    archive = make_tarball(staging, out_dir, version)
    digest = sha256_of(archive)
    checksum_file = archive.with_name(archive.name + ".sha256")
    checksum_file.write_text(f"{digest}  {archive.name}\n", encoding="utf-8")

    # dist/current 软链：nfpm 打包时按固定路径取这份树（见 update_current_link）
    current_link = update_current_link(out_dir, staging)

    # 6. 汇报
    elapsed = time.monotonic() - started
    dist_infos = sorted(p.name for p in vendor_dir.glob("*.dist-info"))
    binaries = sorted(
        p.relative_to(staging).as_posix() for p in vendor_dir.rglob("*.so")
    )
    target_desc = f"CPython {args.target_python} / {', '.join(args.target_platform)}"

    print("", flush=True)
    print("=" * 68, flush=True)
    print("构建完成", flush=True)
    print("-" * 68, flush=True)
    print(f"版本号        {version}", flush=True)
    print(f"运行环境      {target_desc}（deb/rpm/tar.gz 一致）", flush=True)
    print(f"解包目录      {staging}  ({human_size(dir_size(staging))})", flush=True)
    print(f"便携包        {archive}  ({human_size(archive.stat().st_size)})", flush=True)
    print(f"校验和        {checksum_file}", flush=True)
    print(f"              {digest}", flush=True)
    print(f"打包用软链    {current_link} -> {staging.name}", flush=True)
    print(f"vendor 包数   {len(dist_infos)}", flush=True)
    if binaries:
        print("编译扩展      " + "、".join(binaries), flush=True)
        print("              ↑ 绑定上面的目标环境，跨小版本/跨架构不可复用；", flush=True)
        print("                其它环境请用 Docker 镜像或源码 + venv", flush=True)
    print(f"耗时          {elapsed:.1f}s", flush=True)
    print("-" * 68, flush=True)
    print("解包后启动：", flush=True)
    print(f"  tar -xzf {archive.name} && cd {staging_name} && ./bin/zhishang --port 8000", flush=True)
    print(f"校验完整性：sha256sum -c {checksum_file.name}", flush=True)
    print(f"构建信息：{staging_name}/BUILD_INFO", flush=True)
    print("=" * 68, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
