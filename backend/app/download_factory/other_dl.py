#!/usr/bin/env python3
"""其他站点指定时间段下载；复用 bili_dl 的 yt-dlp / FFmpeg 引擎。"""
from __future__ import annotations

import argparse
import ipaddress
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlsplit, urlunsplit

from .bili_dl import DownloadError, check_tools, download_clip, safe_name, timestamp


# 匹配完整域及其子域，避免误拒绝 bilibili.com.example 等无关域名。
PLATFORM_HOSTS = {
    "bilibili.com": "B站", "bilibili.tv": "B站", "b23.tv": "B站",
    "douyin.com": "抖音", "iesdouyin.com": "抖音",
}
DEFAULT_OUT = Path(__file__).resolve().parent / "downloads"


def normalize_url(raw: str) -> str:
    """仅接受无凭据的 HTTP(S) URL；保留提取器需要的路径、查询和片段。"""
    if not raw or any(char.isspace() or unicodedata.category(char).startswith("C")
                      for char in raw) or "\\" in raw:
        raise DownloadError("链接不得包含空白、控制字符或反斜杠")
    try:
        parsed = urlsplit(raw)
        host = parsed.hostname
        port = parsed.port  # 主动校验非数字及超范围端口。
        if (parsed.scheme not in ("http", "https") or not host
                or parsed.username is not None or parsed.password is not None
                or parsed.netloc.endswith(":")):
            raise ValueError
        host = host.rstrip(".").encode("idna").decode("ascii").lower()
        if not host or "%" in host:
            raise ValueError
        if ":" in host:
            ipaddress.IPv6Address(host)
            authority = f"[{host}]"
        else:
            if len(host) > 253 or any(not re.fullmatch(
                    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in host.split(".")):
                raise ValueError
            authority = host
    except (ValueError, UnicodeError):
        # 不回显原始输入（其中可能包含口令）。
        raise DownloadError("请提供有效的 HTTP(S) 视频链接，不支持本地文件或带用户名/密码的链接") from None
    for domain, tab in PLATFORM_HOSTS.items():
        if host == domain or host.endswith("." + domain):
            raise DownloadError(f"该链接请使用{tab}标签页，不要使用其他站点标签页")
    if port is not None:
        authority += f":{port}"
    return urlunsplit((parsed.scheme, authority, parsed.path, parsed.query, parsed.fragment))


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="其他站点指定时间段下载器（yt-dlp + FFmpeg），默认精确切割并输出 MP4；仅支持可解析时长的单个点播视频")
    result.add_argument("url", help="yt-dlp 支持的 HTTP(S) 视频链接；B站/抖音请使用对应标签页")
    result.add_argument("--start", "-s", type=timestamp, required=True,
                        help="开始时间：秒数 / MM:SS / HH:MM:SS")
    result.add_argument("--end", "-e", type=timestamp, required=True, help="结束时间（原视频时间轴）")
    result.add_argument("--out", "-o", type=Path, default=DEFAULT_OUT, help="输出目录，默认项目 downloads")
    result.add_argument("--name", "-n", help="输出文件名，不含 .mp4 后缀")
    result.add_argument("--fast", action="store_true", help="快速模式，不重编码，切割位置可能不精确")
    result.add_argument("--timeout", type=int, default=1800, help="下载/转码超时秒数，默认 1800")
    # 共享引擎的 Namespace 契约；此入口不读取浏览器或 Cookie 文件。
    result.set_defaults(cookies=None)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    try:
        if args.end <= args.start:
            ap.error("结束时间必须大于开始时间")
        if args.timeout < 1:
            ap.error("超时秒数必须大于 0")
        url = normalize_url(args.url)
        if args.name is not None:
            safe_name(args.name)
        # 在依赖检查及任何网络操作之前拒绝无效本地输出路径。
        if "\x00" in str(args.out):
            raise DownloadError("输出目录包含无效字符")
        args.out.expanduser().resolve()
        from .proxy_env import prepare_proxy_environment
        prepare_proxy_environment()
        tools = check_tools()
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
