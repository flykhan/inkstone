#!/bin/sh
# deb 的 postinst / rpm 的 %post：文件已经落盘，以 root 运行。
#
# 刻意不自动 enable、不自动 start：装上就监听端口通常不是运维想要的，
# 而且 SITE_URL 还是默认值，先让装的人改完 /etc/zhishang-blog.env 再启动。
# 这里只做 daemon-reload，并把下一步说清楚。

systemctl daemon-reload >/dev/null 2>&1 || true

cat <<'EOF'

「纸上」博客已安装。

  1. 修改配置（务必先改 SITE_URL）：
       sudo editor /etc/zhishang-blog.env
  2. 启动并设为开机自启：
       sudo systemctl enable --now zhishang-blog
  3. 首次访问 http://127.0.0.1:8000/admin 登录；
     如果没有在 /etc/zhishang-blog.env 里设置 ADMIN_PASSWORD，
     初始密码在 /var/lib/zhishang-blog/initial_admin_password.txt。
     登录后请立刻修改密码。
  4. 看日志：journalctl -u zhishang-blog -f

公网访问请在前面加 Nginx / Caddy 反向代理，并把 SITE_URL 改成真实域名。
EOF

exit 0