#!/bin/sh
# deb 的 postrm / rpm 的 %postun：卸载完成之后运行。
#
# 数据目录 /var/lib/zhishang-blog 故意保留：卸载重装、降级回滚都不该丢文章。
# 真要清干净得手动删（提示里写了）。
#   deb 的参数：remove | purge | upgrade <新版本> | ...
#   rpm 的参数：0 = 卸载，1 = 升级

case "${1:-}" in
    upgrade|1)
        exit 0
        ;;
esac

systemctl daemon-reload >/dev/null 2>&1 || true

# rpm 的文件清单里没有目录条目，卸载后 /opt/zhishang-blog 会剩下一堆空目录。
# 只有在确实没剩任何文件时才删，避免误删用户塞进去的东西。
if [ -d /opt/zhishang-blog ] && [ -z "$(find /opt/zhishang-blog -type f 2>/dev/null | head -1)" ]; then
    rm -rf /opt/zhishang-blog
fi

cat <<'EOF'

「纸上」博客已卸载。

保留下来（方便重装或回滚）：
  文章与上传文件   /var/lib/zhishang-blog/（blog.db、uploads/、.secret_key）
  系统用户         zhishang
  环境变量         deb：/etc/zhishang-blog.env 会保留（purge 才删）
                   rpm：卸载时会删掉；如果你改过，rpm 留了一份
                        /etc/zhishang-blog.env.rpmsave

彻底清理（会删除所有文章，确认后再执行）：
  sudo rm -rf /var/lib/zhishang-blog /etc/zhishang-blog.env /etc/zhishang-blog.env.rpmsave
  sudo userdel zhishang && sudo groupdel zhishang

EOF

exit 0