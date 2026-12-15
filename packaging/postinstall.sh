#!/bin/sh
# deb 的 postinst / rpm 的 %post：文件已经落盘，以 root 运行。
#
# 刻意不自动 enable、不自动 start：装上就监听端口通常不是运维想要的，
# 而且 SITE_URL 还是默认值，先让装的人改完 /etc/zhishang-blog.env 再启动。
# 这里做两件事：daemon-reload；检查本机 python3 是否真是 3.12。

systemctl daemon-reload >/dev/null 2>&1 || true

# 依赖声明只能写 python3 >= 3.12（deb/rpm 表达不了「正好 3.12」），而 vendor/ 里的
# 扩展是按 3.12 编的：默认 python3 是 3.13/3.14 的系统上，包装得上、服务起不来。
# 与其让用户在 journalctl 里自己发现，不如安装时就喊一声。
# 逃生口是真的能用：启动脚本读 $PYTHON，而 systemd 的 EnvironmentFile 会把它传进去。
if command -v python3 >/dev/null 2>&1; then
    pyver=$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null || echo "")
    case "$pyver" in
        3.12.*)
            ;;
        *)
            cat >&2 <<EOF

!!! 警告：本机 python3 是 ${pyver:-无法识别}，而本包的依赖按 CPython 3.12 编译。
    直接启动会失败（/usr/bin/zhishang 会打印需要的版本后退出）。
    两个办法：
      a) 装一个 python3.12，并在 /etc/zhishang-blog.env 里加一行
             PYTHON=/usr/bin/python3.12
      b) 改用 Docker 镜像 ghcr.io/flykhan/zhishang-blog:latest
    （debian/rpm 的 Depends 只能写 >= 3.12，拦不住 3.13/3.14 的系统，所以这里提醒。）

EOF
            ;;
    esac
fi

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