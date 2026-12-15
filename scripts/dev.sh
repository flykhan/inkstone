#!/usr/bin/env sh
#
# 本地开发一键启动：
#   1. 没有 .venv 就创建并安装依赖
#   2. 没有 .env 就从 .env.example 复制一份
#   3. 数据库为空时灌入演示数据（SEED_DEMO=0 可关闭）
#   4. 起 uvicorn --reload
#
# 用法：
#   ./scripts/dev.sh              # 端口 8000
#   PORT=8099 ./scripts/dev.sh    # 自定义端口
#   SEED_DEMO=0 ./scripts/dev.sh  # 不灌演示数据
#
# 说明：端口/数据库等配置也可以写进 .env，脚本只补充缺省值。

set -eu

cd "$(dirname "$0")/.."

PYTHON_BIN="${PYTHON:-python3}"
PORT="${PORT:-8000}"

if [ ! -d .venv ]; then
  echo "· 创建虚拟环境 .venv"
  "$PYTHON_BIN" -m venv .venv
fi

echo "· 安装/更新依赖"
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt

if [ ! -f .env ]; then
  echo "· 从 .env.example 生成 .env（记得改 ADMIN_PASSWORD / SITE_URL）"
  cp .env.example .env
fi

# .env.example 里的 DB_PATH=/data/blog.db 是容器内路径，裸机跑会 PermissionError。
# 这里用显式环境变量兜底：config.load_dotenv 不会覆盖已存在的变量。
if [ -z "${DB_PATH:-}" ]; then
  mkdir -p data
  export DB_PATH="./data/blog.db"
  echo "· 数据库：${DB_PATH}（开发默认；容器内是 /data/blog.db）"
fi

if [ "${SEED_DEMO:-1}" = "1" ]; then
  echo "· 检查演示数据（已存在则跳过）"
  .venv/bin/python scripts/seed_demo.py || {
    echo "! 演示数据写入失败，继续启动空站"
  }
fi

echo "· 启动 http://127.0.0.1:${PORT}  （Ctrl+C 停止）"
exec .venv/bin/python -m uvicorn app.main:app \
  --host "${HOST:-127.0.0.1}" --port "$PORT" --reload
