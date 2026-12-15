#!/bin/sh
# deb 的 prerm / rpm 的 %preun：卸载或升级之前运行。
#
# 升级时不要停服务（dpkg/rpm 会在装完新文件后自己 restart，我们靠 postinstall 的
# daemon-reload 让新 unit 生效）；真正卸载时才停。
#   deb 的参数：remove | upgrade <新版本> | failed-upgrade <新版本>
#   rpm 的参数：0 = 卸载，1 = 升级

case "${1:-}" in
    upgrade|failed-upgrade|1)
        exit 0
        ;;
esac

# 服务没在跑时 systemctl stop 会返回非零，别让它中断卸载
systemctl stop zhishang-blog.service >/dev/null 2>&1 || true

exit 0