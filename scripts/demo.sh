#!/usr/bin/env sh
#
# 一键起一个「去个人化的模板演示站」：
#   1. 用独立的数据库 data/demo/blog.db（不碰真实的 data/blog.db）
#   2. 用独立的端口 8090（PORT 可覆盖）
#   3. 灌入演示数据，站点信息全部是占位值（示例作者 / 演示站点 / 空仓库地址）
#   4. 起 uvicorn（默认不热重载，演示够用；RELOAD=1 打开）
#
# 用法：
#   ./scripts/demo.sh                     # http://127.0.0.1:8090
#   PORT=8091 ./scripts/demo.sh           # 换端口
#   DEMO_RESET=1 ./scripts/demo.sh        # 先删掉 data/demo/ 再重建
#   SEED_DEMO=0 ./scripts/demo.sh         # 不灌演示数据（起空站）
#   RELOAD=1 ./scripts/demo.sh            # 带 --reload
#
# 后台地址 http://127.0.0.1:8090/admin
# 默认账号 admin / 密码 demo12345（ADMIN_USERNAME / ADMIN_PASSWORD 可覆盖）
#
# 说明：
#   - 数据库放在 data/demo/ 子目录，封面图与 .secret_key 也落在那里，
#     真实数据目录 data/ 下的 blog.db 与 uploads/ 完全不受影响。
#   - .env 里的 DB_PATH=/data/blog.db 是容器内路径；这里显式 export，
#     config.load_dotenv 不会覆盖已存在的环境变量，所以不会被带偏。

set -eu

cd "$(dirname "$0")/.."

PYTHON_BIN="${PYTHON:-python3}"
PORT="${PORT:-8090}"
HOST="${HOST:-127.0.0.1}"
DEMO_DIR="${DEMO_DIR:-./data/demo}"

# 演示站配置：独立库 + 独立密钥文件 + 固定的演示口令。
export DB_PATH="${DEMO_DIR}/blog.db"
export SITE_URL="${SITE_URL:-http://127.0.0.1:${PORT}}"
export ADMIN_USERNAME="${ADMIN_USERNAME:-admin}"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-demo12345}"

if [ "${DEMO_RESET:-0}" = "1" ]; then
  # 护栏：DEMO_DIR 必须是本仓库内的具体路径，防止变量被置空时误删。
  case "$DEMO_DIR" in
    */data/*|./data/*|data/*) : ;;
    *) echo "! DEMO_DIR='$DEMO_DIR' 不像 data/ 下的路径，拒绝重置" >&2; exit 1 ;;
  esac
  echo "· 重置演示数据目录 ${DEMO_DIR}"
  rm -rf "${DEMO_DIR:?}/"
fi
mkdir -p "$DEMO_DIR"

if [ ! -d .venv ]; then
  echo "· 创建虚拟环境 .venv"
  "$PYTHON_BIN" -m venv .venv
fi

# 依赖只装一次（requirements.txt 变了才重装），避免每次起演示站都等网络。
STAMP=".venv/.demo-deps-stamp"
if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
  echo "· 安装/更新依赖"
  .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
  touch "$STAMP"
fi

if [ "${SEED_DEMO:-1}" = "1" ]; then
  echo "· 灌入演示数据（幂等，已存在则跳过）"
  .venv/bin/python scripts/seed_demo.py || {
    echo "! 演示数据写入失败，继续启动空站"
  }
fi

echo "· 演示站：http://${HOST}:${PORT}"
echo "· 后台：  http://${HOST}:${PORT}/admin  （${ADMIN_USERNAME} / ${ADMIN_PASSWORD}）"
echo "· 数据库：${DB_PATH}（真实数据 data/blog.db 不受影响）"
echo "· Ctrl+C 停止"

RELOAD_FLAG=""
if [ "${RELOAD:-0}" = "1" ]; then
  RELOAD_FLAG="--reload"
fi

exec .venv/bin/python -m uvicorn app.main:app \
  --host "$HOST" --port "$PORT" $RELOAD_FLAG