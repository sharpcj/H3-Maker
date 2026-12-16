# H3 Maker

面向 MiniMax H3 的跨平台 AI 视频创作工坊，覆盖角色资产、媒体素材、歌曲与歌词分析、分镜、视频生成、字幕合成、检查及抖音多账号发布。

- [产品需求文档](docs/产品需求文档.md)
- [技术方案文档](docs/技术方案文档.md)

## 当前进度

**M0 基础工程（骨架已打通）**：跨平台启动、SQLite 数据与受管文件目录、持久化任务调度（Worker + 租约 + 心跳 + 取消 + 租约恢复）、配置框架，以及垂直骨架「创建项目 → 提交模拟任务 → Worker 执行 → 保存产物 → 前端恢复状态」。

## 技术栈

- 前端：React + TypeScript + Vite + Tailwind CSS，TanStack Query 管理服务端状态
- 后端：Python + FastAPI + SQLAlchemy + Alembic，SQLite（WAL）
- 任务：独立 Python Worker + SQLite 任务表（第一期不引入 Celery/Redis）
- 目标平台：Windows、macOS、Linux

## 快速开始

前置要求：[uv](https://docs.astral.sh/uv/)（Python ≥ 3.12）、[pnpm](https://pnpm.io/)、Node.js ≥ 20。

```bash
# 初始化依赖
cd backend && uv sync && cd ..
cd frontend && pnpm install && cd ..

# 开发模式：API（热重载）+ Worker + Vite 前端
python scripts/dev.py
# 前端 http://localhost:5173，API 文档 http://localhost:8737/api/docs

# 或本地发布模式：迁移 + 构建前端 + 同源服务 + 自动打开浏览器
python scripts/start.py
```

## 工程结构

```text
frontend/          React 工作台（src/{app,api,components,features}）
backend/           FastAPI 后端
  app/             api / db / domain / services / scheduler / jobs_registry / storage / config
  migrations/      Alembic 迁移
  tests/           pytest（API、调度器）
scripts/           dev.py（开发）/ start.py（本地发布）/ smoke.py（冒烟）
docs/              需求与技术方案文档
data/              运行时数据（SQLite、受管文件、日志；已 gitignore）
```

## 验证

```bash
cd backend && uv run pytest        # 后端测试
cd frontend && pnpm build          # 前端类型检查与构建
python scripts/smoke.py            # 垂直骨架冒烟测试
```
