#!/bin/sh
# deb 的 preinst / rpm 的 %pre：以 root 运行，安装文件落盘之前执行。
#
# 只做一件事：建一个不能登录的系统用户 inkstone，所有服务进程都以它身份跑。
# 幂等——重复安装、升级、同机同时装 deb 和 rpm 都不会报错。

set -e

# 先建同名系统组，再建用户；都先查存在性，避免 "already exists" 中断安装
getent group inkstone >/dev/null 2>&1 || groupadd --system inkstone

if ! id -u inkstone >/dev/null 2>&1; then
    useradd --system \
        --gid inkstone \
        --home-dir /var/lib/inkstone \
        --no-create-home \
        --shell /usr/sbin/nologin \
        --comment "inkstone blog" \
        inkstone
fi

exit 0