# H3 Maker

面向 MiniMax H3 的跨平台 AI 视频创作工坊，覆盖角色资产、媒体素材、歌曲与歌词分析、分镜、视频生成、字幕合成、检查及抖音多账号发布。

- [产品需求文档](docs/产品需求文档.md)
- [技术方案文档](docs/技术方案文档.md)

## 当前进度

**M0 基础工程（已完成）**：跨平台启动、SQLite 数据与受管文件目录、持久化任务调度（Worker + 租约 + 心跳 + 取消 + 租约恢复）、配置框架，以及垂直骨架「创建项目 → 提交模拟任务 → Worker 执行 → 保存产物 → 前端恢复状态」。

**M1 角色与素材（已完成）**：角色 CRUD 与参考图（上传/生成/主图）、媒体素材上传与探测（ffprobe）、抖音链接导入（部分成功 + 失败项重试）、Range 预览。

**M2 规划（已完成）**：项目输入快照（角色/参考图/主音频/描述，版本化修订）、歌曲分析、歌词识别与人工文本对齐（句级/逐字时间）、分镜草案生成、人工确认门禁、分镜与镜头编辑、提示词修订（人工修改优先）。

**M3 生成与合成（已完成）**：镜头视频生成（候选多版本 + 选版）、FFmpeg 时间轴合成（裁剪/拼接/字幕 SRT/音轨）、预览与完整成片、自动检查（可解码/音轨/时长偏差/时间轴空隙重叠/规格）与人工检查确认。

**M4 发布（已完成）**：平台账号管理、发布门禁（自动检查通过 + 人工确认 + 重复发布拦截）、发布任务与结果记录（本地 JSON 模拟）。

> 外部服务（MiniMax H3、抖音 CLI 等）按 PRD §10 以模拟适配器实现（ffmpeg 生成媒体、本地文件发布结果），接口遵循统一的 Provider Protocol，真实适配器可后续插入。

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
cd backend && uv run pytest        # 后端测试（含 M1–M4 全链路工作流测试）
cd frontend && pnpm build          # 前端类型检查与构建
uv run python ../scripts/smoke.py # 垂直骨架冒烟测试（在 backend/ 下运行）
uv run python ../scripts/e2e_live.py  # 对运行中服务的 M1–M4 全链路 E2E
```
