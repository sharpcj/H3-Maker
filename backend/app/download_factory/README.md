# DownloadFactory 核心来源

本目录移植自用户本地项目 `/home/sharpcj/workspace/Dialogue/DownloadFactory`（2026-12-18 读取），保留下载算法与原始模块说明，不修改源项目。不包含原项目的下载文件、Cookie、虚拟环境或 Gradio。

- `douyin_dl.py`：分享文本/短链/作品 ID、分享页解析、匿名 Playwright 回退、远程区间下载、图集。
- `bili_dl.py`：B站普通视频与分P、yt-dlp 元数据及区间下载、FFmpeg/ffprobe 验证；YouTube 引擎亦复用此模块。
- `other_dl.py`：通用 yt-dlp URL 校验；H3 Maker 入口仅开放 YouTube，不开放任意网站。
- `proxy_env.py`：子进程代理变量兼容。
- `bridge.py`：H3 Maker 新增的独立进程桥接，输出结构化文件清单，提取 WAV 音频，支持音频失败时复用已入库视频。

移植改动：包内相对导入；用 psutil 终止进程树以兼容三端；由当前 Python 环境提供 yt-dlp；桥接入口固定任务输出目录；匿名下载，不自动读取浏览器个人登录态。未复制原 Gradio 界面及批量 CLI 交互入口。

H3 Maker 通过 `providers/download_factory.py` 适配现有媒体导入任务。当前产品规则：抖音复用分享页解析与 stream_download 下载完整视频/图集；抖音起止时间默认留空，可选区间时由桥接层先完整下载、再本地精确剪切、分离音频并清理原片；B站/YouTube 复用区间下载，默认 00:00:00–00:00:15，可修改。名称必填，视频与 WAV 使用相同文件名主体。区间默认精确重编码，快速模式受关键帧影响。B站不支持 b23 短链、番剧和直播；YouTube 不支持列表批量或直播。

下载器不自动更新全局工具。Python 依赖由 `backend/pyproject.toml` 与 `uv.lock` 管理；需自行提供 FFmpeg/ffprobe，抖音浏览器回退需 Playwright Chromium，YouTube 推荐 Node.js。凭据不写入配置，不引入第三方抖音解析服务。
