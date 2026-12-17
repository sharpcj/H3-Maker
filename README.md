# H3 Maker

面向 MiniMax H3 的跨平台 AI 视频创作工坊，覆盖角色资产、媒体素材、歌曲与歌词分析、分镜、视频生成、字幕合成、检查及抖音多账号发布。

- [产品需求文档](docs/产品需求文档.md)
- [技术方案文档](docs/技术方案文档.md)
- [本地音频处理与 MV 合成](docs/本地音频处理与MV合成.md)

## 当前进度

截至 2026-12-18，项目处于 **前后端与模拟全流程已实现、部分真实能力已接入** 阶段。下表说明代码实现范围，不代表第一期全部需求已验收。

| 阶段 | 已实现 | 尚待完成或验证 |
|---|---|---|
| M0 基础工程 | 启动脚本、SQLite/迁移、受管目录、Worker、租约、心跳、取消与恢复机制 | 三端运行验收、故障场景回归 |
| M1 角色与素材 | 角色及参考图分组、上传、生成入口、媒体探测、Range 预览、三平台导入、音频提取与失败项重试 | 真实图片服务；B站真实作品及跨平台下载验收 |
| M2 创作规划 | 视频制作任务、本地音频信息/解码/音量分析、24 FPS 分镜、修订、分镜确认、提示词编辑 | 真实大模型、语义歌曲分析、识别和时间对齐服务及效果验收 |
| M3 生成与成片 | 32 kHz 双声道驱动 WAV、逐镜音频参数、按帧裁齐与原曲连续合成、字幕音轨复制、检查和参数归档 | 真实视频服务、动态高亮字幕、创作效果与完整需求验收 |
| M4 发布与交付 | 多账号配置、发布门禁、重复发布拦截、模拟结果记录、备份恢复工具 | 真实抖音 CLI、认证与发布验证、三端端到端验收 |

### 当前领域与界面

- **项目 Project**：名称、描述、封面等组织信息；一个项目包含多个视频制作任务，项目自身没有制作状态。
- **视频制作任务 Task**：一支视频的制作上下文，保存参考图、音频、视频和生成参数。阶段为音频分析、镜头拆解、生成视频、视频合成、字幕生成、发布、完成；检查仍是发布前门禁。
- **后台作业 Job**：分析、生成、渲染等具体执行单元，具有排队、运行、成功、失败、取消等执行状态，与 Task 的制作阶段区分。
- 前端采用 shadcn/ui 侧栏工作台，包含项目、任务详情、角色与参考图分组、素材、任务中心及设置；账号和发布操作集成在设置及制作流程中。

媒体导入已接入 DownloadFactory，支持抖音完整视频/图集、B站与 YouTube 指定区间视频和独立音频；名称必填，B站/YouTube 默认区间为 00:00:00–00:00:15；详见 [素材链接导入](docs/素材链接导入.md)。本地音频信息和音量分析、逐镜 WAV 准备与 24 FPS 原曲合成已实现，详见音频处理文档。其他外部能力（图片、大模型、语义分析、识别、对齐、视频生成、发布）仍使用 Mock，尚未接入真实 ToonFlow/Tela/Ref2VA。Mock 不访问真实服务，发布结果写入本地 JSON。

### 最近一次核验（2026-12-18）

- 基线提交：`cf700da`（项目与任务拆分）；当前工作区新增 DownloadFactory 接入与本地音频处理流水线。
- 前端 `pnpm build` 通过（包含 TypeScript 检查），有超过 500 kB 的产物体积提醒。
- 后端测试在受限环境中卡在 TestClient 启动；正常本地执行环境中 80 项回归测试通过。
- 真实抖音和 YouTube 片段下载与音频提取通过；其余真实 AI/发布服务及三操作系统尚未完成验收。


## 技术栈

- 前端：React + TypeScript + Vite + Tailwind CSS，TanStack Query 管理服务端状态
- 后端：Python + FastAPI + SQLAlchemy + Alembic，SQLite（WAL）
- 任务：独立 Python Worker + SQLite 任务表（第一期不引入 Celery/Redis）
- 目标平台：Windows、macOS、Linux

## 快速开始

前置要求：[uv](https://docs.astral.sh/uv/)（Python ≥ 3.12）、[pnpm](https://pnpm.io/)、Node.js ≥ 20。

```bash
# 初始化依赖
cd backend && uv sync && uv run python -m playwright install chromium && cd ..
cd frontend && pnpm install && cd ..

# 开发模式：API（热重载）+ Worker + Vite 前端
python scripts/dev.py
# 前端 http://localhost:5173，API 文档 http://localhost:8737/api/docs

# 或本地发布模式：迁移 + 构建前端 + 同源服务 + 自动打开浏览器
python scripts/start.py
```

下载还需要 PATH 中的 FFmpeg/ffprobe；YouTube 推荐 Node.js。启动器会迁移数据库并在首次升级时将默认 Mock 媒体导入切换为 DownloadFactory。已有 API/Worker 必须重启。

## 工程结构

```text
frontend/          React 工作台（src/{app,api,components,features}）
backend/           FastAPI 后端
  app/             api / db / domain / services / scheduler / jobs_registry / storage / config
  migrations/      Alembic 迁移
  tests/           pytest（API、调度器）
scripts/           dev.py（开发）/ start.py（本地发布）/ smoke.py（冒烟）/ backup.py（备份恢复）
docs/              需求与技术方案文档
data/              运行时数据（SQLite、受管文件、日志；已 gitignore）
```

## 验证

```bash
cd backend && uv run pytest        # 后端测试（含 M1–M4 全链路工作流与备份恢复测试）
cd frontend && pnpm build          # 前端类型检查与构建
uv run python ../scripts/smoke.py # 垂直骨架冒烟测试（在 backend/ 下运行）
uv run python ../scripts/e2e_live.py  # 对运行中服务的 M1–M4 全链路 E2E
```

## 备份与恢复

当前备份清单覆盖 `data/app.db`（SQLite）及 `assets/`、`projects/`、`jobs/`、`renders/`。新增 `tasks/` 目录尚未纳入清单，使用该目录存放文件后需补齐备份覆盖，不能据此认定全部任务产物已备份。
备份使用 SQLite Online Backup API 生成数据库一致性快照，并复制受管文件、生成清单。数据库与文件复制并非整体原子快照，建议暂停会修改受管文件的任务后备份，并检查恢复完整性：

```bash
cd backend
uv run python ../scripts/backup.py                    # 备份到 data/backups/<时间戳>/，保留最近 7 份
uv run python ../scripts/backup.py --dest /path/backup-20261217 --keep 5
uv run python ../scripts/backup.py --restore data/backups/<时间戳>   # 恢复并校验
uv run python ../scripts/backup.py --restore DIR --target OTHER --force  # 恢复到其他目录
```

- 每份备份含 `manifest.json`：受管文件清单（相对路径 + sha256 + 大小）、数据库指纹、Alembic 迁移版本
- 恢复后逐条用库内 checksum 校验资产文件完整性，输出 `{ok, assets_checked, mismatches}`；不通过时退出码为 1
- 目标数据目录有运行中的服务时会拒绝恢复（需 `--force` 强行覆盖）
- 版本迁移说明：备份清单记录迁移版本，恢复即回到该版本结构；跨版本迁移仍用 `uv run alembic upgrade head`
