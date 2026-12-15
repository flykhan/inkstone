#!/usr/bin/env python3
"""发版版本号一致性检查。

`docker-compose.release.yml` 里的镜像标签是给「不想自己构建、直接拉已发布镜像」
的用户用的，它必须指向一个真实存在的版本。这个文件已经落后过两次（2.0.0、
2.5.1 都曾被遗留在旧版本号上），所以把「默认值 == CHANGELOG 顶部版本」变成断言：

  * `CHANGELOG.md` 第一个 `## [x.y.z] - YYYY-MM-DD` 是当前版本（`[Unreleased]` 不算）；
  * `docker-compose.release.yml` 的 `image: flykhan/inkstone:${INKSTONE_VERSION:-x.y.z}`
    里的默认值必须与它相同。

发版时的正确顺序：先写 CHANGELOG 那一节（含日期），再改这里的默认值，最后打 tag。
任何一步漏了，CI 会在 PR 上直接报出来——比用户在部署文件里看到 `2.5.1` 而实际
已经 2.7.0 要好。

用法：
  python scripts/check_version.py            # 断言，失败退出码 1
  python scripts/check_version.py --print    # 只打印当前版本
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
RELEASE_COMPOSE = ROOT / "docker-compose.release.yml"

_HEADING_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})$", re.MULTILINE)
_IMAGE_RE = re.compile(
    r"^\s*image:\s*flykhan/inkstone:\$\{INKSTONE_VERSION:-(\d+\.\d+\.\d+)\}", re.MULTILINE
)


def changelog_version(text: str) -> tuple[str, str]:
    """取 CHANGELOG 最上面的已发布版本与日期。"""
    match = _HEADING_RE.search(text)
    if not match:
        raise SystemExit("✗ CHANGELOG.md 里找不到 `## [x.y.z] - YYYY-MM-DD` 形式的版本小节")
    return match.group(1), match.group(2)


def compose_default(text: str) -> str:
    match = _IMAGE_RE.search(text)
    if not match:
        raise SystemExit(
            "✗ docker-compose.release.yml 里找不到 "
            "`image: flykhan/inkstone:${INKSTONE_VERSION:-x.y.z}`"
        )
    return match.group(1)


def main(argv: list[str]) -> int:
    version, date = changelog_version(CHANGELOG.read_text(encoding="utf-8"))
    if "--print" in argv:
        print(version)
        return 0

    pinned = compose_default(RELEASE_COMPOSE.read_text(encoding="utf-8"))
    if pinned != version:
        print(
            f"✗ 版本号不一致：CHANGELOG 顶部是 {version}（{date}），"
            f"docker-compose.release.yml 的默认镜像是 {pinned}"
        )
        print(
            "  修法：把 docker-compose.release.yml 里 "
            f"${{INKSTONE_VERSION:-{pinned}}} 改成 ${{INKSTONE_VERSION:-{version}}}"
        )
        return 1

    print(f"版本号一致：{version}（{date}）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))