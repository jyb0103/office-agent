# office-agent-mvp 常用命令（Windows 无 make 时，直接复制 README 里的原始命令）
# 依赖：Python 3.13（.venv）、Node 20+、Docker（可选）
# 镜像源：本机实测官方 PyPI / 清华源不可达，统一用阿里云镜像。

PY ?= .venv/Scripts/python.exe
BASE_URL ?= http://127.0.0.1:8000
PIP_INDEX ?= https://mirrors.aliyun.com/pypi/simple

.PHONY: help venv install dev api web test smoke sample export docker docker-config clean

help:
	@echo "make venv      创建 .venv 并安装依赖"
	@echo "make install   安装后端运行依赖与测试依赖"
	@echo "make dev       提示如何同时启动后端 8000 与前端 5173"
	@echo "make api       只启动后端 uvicorn 127.0.0.1:8000"
	@echo "make web       只启动前端 vite 5173"
	@echo "make test      跑全部 smoke（要求后端已启动）"
	@echo "make smoke     同 make test"
	@echo "make sample    生成演示用会议记录 docx -> data/samples/meeting_notes.docx"
	@echo "make export    导出四张表为 JSON -> data/export/export.json"
	@echo "make docker    docker compose up --build -d（web:8080，api:8000）"
	@echo "make clean     清理缓存与临时产物（保留 data/）"

venv:
	python -m venv .venv

install:
	$(PY) -m pip install -i $(PIP_INDEX) -r deploy/requirements.api.txt pytest httpx python-docx pypdf

api:
	$(PY) -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

web:
	cd frontend && npm install && npm run dev

dev:
	@echo "Windows 请开两个终端分别执行：make api 与 make web"

test:
	$(PY) -m pytest tests -v --base-url=$(BASE_URL)

smoke: test

sample:
	$(PY) scripts/make_sample.py --out data/samples/meeting_notes.docx

export:
	$(PY) scripts/export.py --out data/export/export.json

docker:
	docker compose up --build -d

docker-config:
	docker compose config

clean:
	rm -rf .pytest_cache backend/__pycache__ tests/__pycache__ scripts/__pycache__
	find . -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
