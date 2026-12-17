#!/usr/bin/env python3
"""B站指定时间段下载。标准库封装，媒体处理交给 yt-dlp / FFmpeg。"""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

FORMAT = "bv[ext=mp4][vcodec^=avc]+ba[ext=m4a]/b[ext=mp4]/bv[ext=mp4]+ba[ext=m4a]/b"


class DownloadError(Exception):
    pass


class DownloadRangeError(DownloadError, ValueError):
    """只包含数值的可安全展示时间区间错误。"""

    def __init__(self, start, end, duration):
        super().__init__(
            f"时间段超出视频时长：视频 {duration} 秒，所选区间 {start}–{end} 秒。"
            "开始时间须小于视频时长，结束时间不得超过视频时长，请调整后重新导入。"
        )


class OutputDurationError(DownloadError):
    def __init__(self, expected, actual):
        super().__init__(
            f"输出时长异常：所选片段应为 {expected} 秒，实际生成 {actual:.3f} 秒。"
            "未导入异常片段，请调整时间或重试。"
        )


def timestamp(value: str) -> Decimal:
    """秒、MM:SS、HH:MM:SS；秒可带小数。"""
    if not re.fullmatch(r"[0-9]+(?::[0-9]+){0,2}(?:\.[0-9]+)?", value):
        raise argparse.ArgumentTypeError("时间应为秒数、MM:SS 或 HH:MM:SS，例如 90、01:30、00:01:30.5")
    parts = value.split(":")
    try:
        numbers = [Decimal(part) for part in parts]
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("无效时间") from exc
    if len(numbers) > 1 and any(number >= 60 for number in numbers[1:]):
        raise argparse.ArgumentTypeError("冒号后的分钟/秒必须小于 60")
    result = Decimal(0)
    for number in numbers:
        result = result * 60 + number
    if result > 7 * 24 * 3600:
        raise argparse.ArgumentTypeError("单个时间不得超过 7 天")
    return result


def decimal_text(value: Decimal) -> str:
    return format(value, "f")


def normalize_url(raw: str, page: int | None = None) -> str:
    raw = raw.strip()
    if re.fullmatch(r"BV[0-9A-Za-z]{10}|av[0-9]+", raw):
        raw = "https://www.bilibili.com/video/" + raw
    parsed = urlsplit(raw)
    path_match = re.fullmatch(r"/(?:zh-Hans/|zh-Hant/)?video/(BV[0-9A-Za-z]{10}|av[0-9]+)/?", parsed.path)
    if (parsed.scheme not in ("http", "https")
            or parsed.netloc not in ("www.bilibili.com", "bilibili.com", "m.bilibili.com")
            or path_match is None):
        raise DownloadError("请提供 B站 /video/BV…（或 av…）完整链接或作品编号；暂不支持 b23 短链、合集和直播")
    query = parse_qs(parsed.query)
    selected = str(page) if page is not None else query.get("p", ["1"])[0]
    if not re.fullmatch(r"[1-9][0-9]*", selected):
        raise DownloadError("分P编号必须是正整数")
    # 明确选中一个分P，移除分享追踪参数；用户指定 -p 时优先使用它。
    canonical_path = re.sub(r"^/(?:zh-Hans|zh-Hant)/", "/", parsed.path)
    return urlunsplit(("https", "www.bilibili.com", canonical_path, urlencode({"p": selected}), ""))


def safe_name(value: str) -> str:
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "_", value).strip().strip(".")
    if not value:
        raise DownloadError("文件名称不能为空或仅包含点号")
    # 给后缀留空间，按 UTF-8 字节截断，避免 Linux 单文件名长度超限。
    return value.encode("utf-8")[:180].decode("utf-8", errors="ignore").rstrip()


def terminate_tree(process):
    """跨平台终止下载器和它启动的转码/浏览器进程。"""
    import psutil
    try:
        parent = psutil.Process(process.pid)
        targets = parent.children(recursive=True)[::-1] + [parent]
    except psutil.NoSuchProcess:
        return
    for target in targets:
        try:
            target.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(targets, timeout=3)
    for target in alive:
        try:
            target.kill()
        except psutil.NoSuchProcess:
            pass
    process.wait(timeout=5)


def run_command(command: list[str], timeout: int, capture: bool = False) -> str:
    """超时/中断终止整个进程组，包括 yt-dlp 启动的 FFmpeg。"""
    with subprocess.Popen(
        command, stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None, text=True, start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            terminate_tree(process)
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise DownloadError(f"命令超时（{timeout} 秒），已终止下载和转码") from exc
        if process.returncode:
            detail = (stderr or "").strip()[-1800:]
            raise DownloadError(f"{Path(command[0]).name} 执行失败（退出码 {process.returncode}）" +
                                (f"\n{detail}" if detail else "；请查看上方日志"))
        return stdout or ""


def check_tools() -> dict[str, str]:
    tools = {name: shutil.which(name) for name in ("yt-dlp", "ffmpeg", "ffprobe")}
    # 项目工具优先，不要求用户激活环境，也不修改全局 yt-dlp。
    local_ytdlp = Path(__file__).resolve().parent / '.venv' / 'bin' / 'yt-dlp'
    if local_ytdlp.is_file() and os.access(local_ytdlp, os.X_OK):
        tools['yt-dlp'] = str(local_ytdlp)
    missing = [name for name, path in tools.items() if path is None]
    if missing:
        raise DownloadError("缺少依赖：" + ", ".join(missing))
    return tools


def youtube_runtime_options(url: str) -> list[str]:
    host = (urlsplit(url).hostname or '').lower().rstrip('.')
    youtube = any(host == domain or host.endswith('.' + domain)
                  for domain in ('youtube.com', 'youtu.be', 'youtube-nocookie.com'))
    node = shutil.which('node') if youtube else None
    return ['--js-runtimes', f'node:{node}'] if node else []


def download_clip(url: str, args: argparse.Namespace, tools: dict[str, str]) -> Path:
    start, end = args.start, args.end
    output_dir = args.out.expanduser().resolve()
    # 用户输入错误在任何网络请求之前处理。
    custom = safe_name(args.name) if args.name is not None else None
    if custom and os.path.lexists(output_dir / f"{custom}.mp4"):
        raise DownloadError(f"目标已存在，不覆盖：{output_dir / f'{custom}.mp4'}")
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".bili-dl-", dir=output_dir) as directory:
        work = Path(directory)
        common = [tools["yt-dlp"], "--ignore-config", "--no-plugin-dirs", "--no-playlist",
                  "--socket-timeout", "30", "--retries", "3", "--extractor-retries", "2",
                  "--ffmpeg-location", str(Path(tools["ffmpeg"]).parent), "-f", FORMAT]
        common += youtube_runtime_options(url)
        if args.cookies:
            # yt-dlp 可能回写 Cookie。只交给它权限受限的临时副本，保留原文件。
            original = args.cookies.expanduser()
            if not original.is_file():
                raise DownloadError("指定的 Cookie 文件不存在或不是普通文件")
            cookie_copy = work / "cookies.txt"
            cookie_copy.touch(mode=0o600)
            shutil.copyfile(original, cookie_copy)
            common += ["--cookies", str(cookie_copy)]
        print("正在获取作品信息…", flush=True)
        text = run_command(common + ["--dump-single-json", "--skip-download", "--", url],
                           min(args.timeout, 120), capture=True)
        try:
            info = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DownloadError("yt-dlp 未返回有效的作品信息") from exc
        if info.get("_type") in ("playlist", "multi_video") or info.get("entries") is not None:
            raise DownloadError("解析结果包含多个视频；请使用带 ?p=编号 的单个分P链接")
        if info.get("is_live") or info.get("live_status") == "is_live":
            raise DownloadError("当前工具仅支持点播视频，不支持直播")
        duration = info.get("duration")
        if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
            raise DownloadError("无法确认视频时长，未开始下载")
        if start >= Decimal(str(duration)) or end > Decimal(str(duration)):
            raise DownloadRangeError(start, end, duration)
        label = custom or safe_name(
            f"{info.get('title') or 'bilibili'}_{info.get('id') or 'video'}_"
            f"{decimal_text(start)}-{decimal_text(end)}"
        )
        target = output_dir / f"{label}.mp4"
        if os.path.lexists(target):
            raise DownloadError(f"目标已存在，不覆盖：{target}")
        # 包含临时媒体 URL 的信息只存储于私有临时目录，不作为交付文件保留。
        metadata = work / "info.json"
        metadata.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        mode = "快速（关键帧附近切割）" if args.fast else "精确（重编码）"
        print(f"作品：{info.get('title', '')}\n时间：{start} → {end} 秒；模式：{mode}", flush=True)
        manifest = work / "result.jsonl"
        command = common + ["--load-info-json", str(metadata), "--download-sections",
                            f"*{decimal_text(start)}-{decimal_text(end)}",
                            "--remux-video", "mp4", "--merge-output-format", "mp4",
                            "--newline", "--output", str(work / "clip.%(ext)s"),
                            "--print-to-file", "after_move:%(filepath)j", str(manifest)]
        if not args.fast:
            command.append("--force-keyframes-at-cuts")
        run_command(command, args.timeout)
        if not manifest.is_file():
            raise DownloadError("下载器未报告输出文件，未发布结果")
        lines = manifest.read_text(encoding="utf-8").splitlines()
        if len(lines) != 1:
            raise DownloadError("下载器输出数量异常，未发布结果")
        candidate = Path(json.loads(lines[0]))
        if candidate.is_symlink() or candidate.resolve().parent != work.resolve():
            raise DownloadError("下载器返回了异常输出路径")
        if not candidate.is_file() or candidate.stat().st_size == 0:
            raise DownloadError("输出为空，未发布结果")
        probe = json.loads(run_command([
            tools["ffprobe"], "-v", "error", "-show_streams", "-show_format", "-of", "json",
            str(candidate),
        ], 30, capture=True))
        streams = probe.get("streams", [])
        if not any(stream.get("codec_type") == "video" for stream in streams):
            raise DownloadError("输出没有视频流，未发布结果")
        source_audio = (info.get("acodec") not in (None, "none") or
                        any(f.get("acodec") not in (None, "none")
                            for f in info.get("requested_formats", [])))
        if source_audio and not any(stream.get("codec_type") == "audio" for stream in streams):
            raise DownloadError("源视频包含音频，但输出丢失音轨，未发布结果")
        actual = float(probe.get("format", {}).get("duration", 0))
        if not math.isfinite(actual) or actual <= 0:
            raise DownloadError("输出时长无效，未发布结果")
        if not args.fast and abs(actual - float(end - start)) > 0.3:
            raise OutputDurationError(end - start, actual)
        # 同文件系统原子创建，不覆盖并发任务已经生成的文件。
        try:
            os.link(candidate, target)
        except FileExistsError as exc:
            raise DownloadError(f"目标已存在，不覆盖：{target}") from exc
        print(f"完成：{target}\n实际时长：{actual:.3f} 秒", flush=True)
        return target


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="B站指定时间段下载器（yt-dlp + FFmpeg），默认精确切割并输出 MP4")
    result.add_argument("url", nargs="?", help="B站视频完整链接、BV号或 av号")
    result.add_argument("--start", "-s", type=timestamp, help="开始时间：秒数 / MM:SS / HH:MM:SS")
    result.add_argument("--end", "-e", type=timestamp, help="结束时间（原视频时间轴）")
    result.add_argument("--page", "-p", type=int, help="分P编号，覆盖链接中的 p；缺省取链接的 p 或 1")
    result.add_argument("--out", "-o", type=Path, default=Path("./downloads"), help="输出目录，默认当前目录下 downloads")
    result.add_argument("--name", "-n", help="输出文件名，不含 .mp4 后缀")
    result.add_argument("--fast", action="store_true", help="快速模式，不重编码，切割位置可能不精确")
    result.add_argument("--cookies", type=Path, help="可选：本人导出的 Netscape Cookie 文件；不会自动读取浏览器")
    result.add_argument("--timeout", type=int, default=1800, help="下载/转码超时秒数，默认 1800；信息解析最多 120 秒")
    result.add_argument("--selfcheck", action="store_true", help="检查 yt-dlp / FFmpeg / ffprobe 是否可执行")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    try:
        if not args.selfcheck:
            if args.url is None or args.start is None or args.end is None:
                ap.error("必须提供视频链接、--start 和 --end")
            if args.end <= args.start:
                ap.error("结束时间必须大于开始时间")
            if args.page is not None and args.page < 1:
                ap.error("分P编号必须大于 0")
            if args.timeout < 1:
                ap.error("超时秒数必须大于 0")
            url = normalize_url(args.url, args.page)
        tools = check_tools()
        if args.selfcheck:
            for name, executable in tools.items():
                flag = "--version" if name == "yt-dlp" else "-version"
                version = run_command([executable, flag], 15, capture=True).splitlines()[0]
                print(f"{name}: {executable}\n  {version}")
            return 0
        download_clip(url, args, tools)
        return 0
    except KeyboardInterrupt:
        print("\n已取消，临时文件已清理。", file=sys.stderr)
        return 130
    except (DownloadError, OSError, ValueError) as exc:
        print(f"[失败] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
