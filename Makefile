# 「砚边」博客系统 — Makefile
#
# 常用命令：
#   make dev      本地开发（venv + 演示数据 + 热重载）
#   make build    构建镜像
#   make up       后台启动（首次会自动构建）
#   make smoke    对运行中的服务执行冒烟测试
#   make logs     跟踪日志
#   make clean    停止并删除容器、网络、数据卷和镜像（会删除所有数据！）
#   make dist     打便携包 tar.gz（含 vendor 依赖）
#   make dist-deb 打 .deb（先跑 dist，再调 nfpm）
#   make dist-rpm 打 .rpm（同上）

.DEFAULT_GOAL := help
SHELL := /bin/sh

COMPOSE ?= docker compose
SERVICE ?= blog
IMAGE   ?= inkstone:latest
BASE_URL ?= http://localhost:8080

# 打包相关：版本号默认取 git describe（去掉 v 前缀），架构默认取本机
VERSION ?= $(shell git describe --tags --always 2>/dev/null | sed 's/^v//')
DIST    ?= dist
ARCH    ?= $(shell uname -m | sed -e 's/x86_64/amd64/' -e 's/aarch64/arm64/')
# vendor 只承诺「CPython 3.12 + 对应架构」：里面的 pydantic_core 等是带编译扩展的
# wheel，换小版本或换架构都 import 不了。改 PY_TARGET 要同步改 packaging/nfpm.yaml 的 depends。
PY_TARGET ?= 3.12
# 按 ARCH 选 wheel 平台标签（打 arm64 包不需要 arm64 机器，pip 只下 wheel 不编译）
CROSS_PLATFORM ?= $(if $(filter arm64,$(ARCH)),manylinux_2_17_aarch64,manylinux_2_17_x86_64)
BUILD_DIST_ARGS ?= --target-python $(PY_TARGET) --target-platform $(CROSS_PLATFORM)
# 跳过「产物 .so 与 ARCH/PY_TARGET 是否一致」的检查（默认检查，防止包名骗人）
ALLOW_CROSS ?= 0
NFPM    ?= nfpm

.PHONY: help init dev demo build up down logs ps restart smoke verify md tokens time og version test clean shell dist dist-deb dist-rpm

# 出包前核对产物本身：vendor 里的 .so 必须是 ARCH 对应架构、PY_TARGET 对应小版本。
# 查的是实际文件而不是「构建机是什么」，所以交叉打包（x86 机器上打 arm64 包）也能过。
CHECK_ARCH = so=$$(ls $(DIST)/current/vendor/pydantic_core/_pydantic_core*.so 2>/dev/null | head -1); \
	if [ -z "$$so" ]; then echo "错误：$(DIST)/current/vendor 里找不到 pydantic_core，先跑 make dist。" >&2; exit 1; fi; \
	case "$(ARCH)" in amd64) want=x86_64 ;; arm64) want=aarch64 ;; *) want="$(ARCH)" ;; esac; \
	case "$$so" in *cpython-*$$want*) arch_ok=1 ;; *) arch_ok=0 ;; esac; \
	case "$$so" in *cpython-$$(echo $(PY_TARGET) | tr -d .)*) py_ok=1 ;; *) py_ok=0 ;; esac; \
	if [ $$arch_ok -ne 1 ] || [ $$py_ok -ne 1 ]; then \
	  if [ "$(ALLOW_CROSS)" = "1" ]; then \
	    echo "警告：产物 .so（$$so）与 ARCH=$(ARCH) / PY_TARGET=$(PY_TARGET) 不一致，已按 ALLOW_CROSS=1 继续。" >&2; \
	  else \
	    echo "错误：产物里的编译扩展是 $$so，" >&2; \
	    echo "      但包声明为 ARCH=$(ARCH) + python $(PY_TARGET)，装到目标机上会 import 失败。" >&2; \
	    echo "      正确做法：make dist-deb ARCH=$(ARCH)（会按 ARCH 自动挑 wheel）" >&2; \
	    echo "      或者确认自己知道在做什么：ALLOW_CROSS=1" >&2; \
	    exit 1; \
	  fi; \
	fi

help: ## 显示帮助
	@printf '%s\n' \
	  '「砚边」博客系统' \
	  '' \
	  '用法: make <目标>' \
	  '' \
	  '  init     从 .env.example 生成 .env（已存在则跳过）' \
	  '  dev      本地开发：venv + 演示数据 + 热重载（scripts/dev.sh）' \
	  '  demo     起一个去个人化的模板演示站：独立库 data/demo/blog.db + 端口 8090' \
	  '  build    构建 Docker 镜像' \
	  '  up       后台启动服务（docker compose up -d --build）' \
	  '  down     停止并移除容器（保留数据卷）' \
	  '  restart  重启服务' \
	  '  logs     跟踪查看服务日志' \
	  '  ps       查看服务状态' \
	  '  smoke    执行冒烟测试（也可以直接跑 scripts/smoke_test.sh）' \
	  '  verify   全站巡检（scripts/verify_site.py，检查可达性/结构/SEO/缓存头）' \
	  '  md       Markdown/数学渲染断言（scripts/check_markdown.py）' \
	  '  tokens   配色对比度与硬编码颜色检查（scripts/check_tokens.py）' \
	  '  time     时区偏移记录/回显与老库迁移断言（scripts/check_time.py）' \
	  '  og       分享卡折行禁则/页脚域名/真图断言（scripts/check_og.py）' \
	  '  version  校验 docker-compose.release.yml 的默认镜像标签与 CHANGELOG 顶部一致' \
	  '  test     smoke 的别名' \
	  '  shell    进入运行中的容器 shell' \
	  '  dist     打便携包 dist/inkstone-<version>.tar.gz（含 vendor，CPython 3.12）' \
	  '  dist-deb 打 .deb（依赖本机 nfpm：PKG_VERSION/ARCH 已自动注入）' \
	  '  dist-rpm 打 .rpm（同上）' \
	  '  clean    停止并删除容器、网络、数据卷与镜像（危险：会删除所有数据）' \
	  '' \
	  '可覆盖的变量: COMPOSE、SERVICE、IMAGE、BASE_URL、VERSION、DIST、ARCH、PY_TARGET、BUILD_DIST_ARGS、ALLOW_CROSS、NFPM'

init: ## 从 .env.example 生成 .env
	@if [ -f .env ]; then \
	  echo '.env 已存在，跳过（如需重新生成请先手动删除）'; \
	else \
	  cp .env.example .env && echo '已生成 .env，请按需编辑（尤其是 SECRET_KEY / ADMIN_PASSWORD）'; \
	fi

dev: ## 本地开发：venv + 演示数据 + 热重载
	./scripts/dev.sh

demo: ## 去个人化的模板演示站（独立库 data/demo/blog.db，端口 8090）
	./scripts/demo.sh

build: ## 构建镜像
	$(COMPOSE) build

up: init ## 后台启动
	$(COMPOSE) up -d --build

down: ## 停止并移除容器（保留数据卷）
	$(COMPOSE) down --remove-orphans

restart: ## 重启服务
	$(COMPOSE) restart $(SERVICE)

logs: ## 跟踪日志
	$(COMPOSE) logs -f --tail=200 $(SERVICE)

ps: ## 查看状态
	$(COMPOSE) ps

smoke: ## 冒烟测试
	BASE_URL="$(BASE_URL)" ./scripts/smoke_test.sh

verify: ## 全站巡检
	.venv/bin/python scripts/verify_site.py --base "$(BASE_URL)"

md: ## Markdown / 数学渲染断言
	.venv/bin/python scripts/check_markdown.py

tokens: ## 配色对比度与硬编码颜色检查
	.venv/bin/python scripts/check_tokens.py

time: ## 时区偏移记录/回显与老库迁移断言
	.venv/bin/python scripts/check_time.py

og: ## 分享卡折行禁则/页脚域名/真图断言（需要 Pillow）
	.venv/bin/python scripts/check_og.py

version: ## 发版版本号一致性（CHANGELOG 顶部 vs release compose 默认镜像）
	.venv/bin/python scripts/check_version.py

test: smoke ## smoke 的别名

shell: ## 进入容器 shell
	$(COMPOSE) exec $(SERVICE) sh

dist: ## 便携包（tar.gz + 解包目录树，deb/rpm 复用）
	.venv/bin/python scripts/build_dist.py --version "$(VERSION)" --out "$(DIST)" $(BUILD_DIST_ARGS)

dist-deb: dist ## 打 .deb（需要 nfpm；ARCH 需与构建机架构一致）
	@$(CHECK_ARCH)
	PKG_VERSION="$(VERSION)" ARCH="$(ARCH)" $(NFPM) package --config packaging/nfpm.yaml --packager deb --target "$(DIST)/"

dist-rpm: dist ## 打 .rpm（需要 nfpm；ARCH 需与构建机架构一致）
	@$(CHECK_ARCH)
	PKG_VERSION="$(VERSION)" ARCH="$(ARCH)" $(NFPM) package --config packaging/nfpm.yaml --packager rpm --target "$(DIST)/"

clean: ## 清除容器、数据卷与镜像（会删除所有数据！）
	@echo '!! 即将删除容器、数据卷与镜像，所有博客数据都会丢失。'
	$(COMPOSE) down --volumes --remove-orphans
	-@docker image rm $(IMAGE) 2>/dev/null || true
	@echo '清理完成。'
