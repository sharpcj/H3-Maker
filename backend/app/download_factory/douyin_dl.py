#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
douyin_dl.py —— 抖音视频/图集下载器（无水印）

requests 解析分享页；页面不提供详情时，用 Playwright 浏览器读取公开作品的详情响应。
浏览器使用独立匿名上下文，不读取个人浏览器资料，不自动处理登录或验证码。

抖音 2024+ 的反爬概况（本脚本针对哪几条做了处理）：
  1. 分享链接走 v.douyin.com 短域名 302，跳到 www.iesdouyin.com/share/video/<id>/。
     如果 UA 是桌面浏览器，跳回首页 www.douyin.com，拿不到任何数据。
     —— 解决：固定使用移动端 Safari UA。
  2. 任何抖音域名的第一次请求都会下发 ttwid Cookie，没有 ttwid 后续接口直接 412/空。
     —— 解决：用 requests.Session() 跟随 cookie，先 GET 一次分享页让服务端塞 ttwid。
  3. 标准 web 接口 /aweme/v1/web/aweme/detail/ 需要 a_bogus / X-Bogus 签名，
     这是抖音用 JavaScript VM 跑出来的，纯 Python 复现成本极高，且签名常变。
     —— 解决：绕开签名接口，直接解析分享页 HTML 里 SSR 注入的
        window._ROUTER_DATA → loaderData["video_(id)/page"].videoInfoRes.item_list[0]
        这里面同时包含视频/图集/无水印 play_addr，不依赖任何前端签名。
  4. play_addr.url_list 里通常有多条 CDN，第一条已是无水印源（host 是 v3-web/v95 等）；
     旧版抖音的 playwm 接口才有水印，分享页给的不是 playwm。
     —— 但下载 mp4 时仍然必须带上原分享页的 Referer 和 ttwid Cookie，否则 CDN 403。
  5. 图集作品没有 video.play_addr，而是 item.images[*].url_list 列表，需要分别下。

支持输入：
  - 短链            https://v.douyin.com/xxxxxx/
  - 分享文案        包含上面短链的整段文字（"7.99 复制打开抖音..."）
  - 长链            https://www.iesdouyin.com/share/video/<aweme_id>/
  - 直接 aweme_id   19 位数字

用法：
  python3 douyin_dl.py "<分享文本/链接/ID>" -s 10 -e 20 [-o 输出目录]
  python3 douyin_dl.py -f links.txt -s 10 -e 20 -o ./downloads      # 批量
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
from decimal import Decimal
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from .bili_dl import timestamp, decimal_text, run_command

# ---------- 反爬关键常量 ----------

# 优先尝试移动端分享页；是否下发视频详情由服务端决定。
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.5 "
    "Mobile/15E148 Safari/604.1"
)

SHARE_HOST = "www.iesdouyin.com"
SHORT_HOST = "v.douyin.com"

# 19 位数字的 aweme_id
RE_AWEME_ID = re.compile(r"(\d{19})")
# 短链
RE_SHORT_URL = re.compile(r"https?://v\.douyin\.com/[A-Za-z0-9_\-]+/?")
# 长链中的 aweme_id
RE_SHARE_URL_ID = re.compile(r"iesdouyin\.com/share/(?:video|note)/(\d+)")
# 提取 window._ROUTER_DATA = {...};
RE_ROUTER_DATA = re.compile(
    r"window\._ROUTER_DATA\s*=\s*(\{[\s\S]*?\});?\s*</script>"
)

# 文件名非法字符
RE_BAD_FN = re.compile(r'[\\/:*?"<>|\r\n\t]')


# ---------- HTTP 会话 ----------


def build_session() -> requests.Session:
    """构造一个带移动端 UA 的会话；ttwid 会在第一次访问分享域名时由服务端自动塞进来。"""
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": MOBILE_UA,
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "image/avif,image/webp,*/*;q=0.8"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
    )
    return s


# ---------- URL / ID 解析 ----------


def extract_short_url(text: str) -> str | None:
    m = RE_SHORT_URL.search(text)
    return m.group(0) if m else None


def resolve_to_aweme_id(session: requests.Session, raw: str) -> str:
    """
    把任意输入（分享文案/短链/长链/纯 ID）规整成 aweme_id 字符串。
    """
    raw = raw.strip()

    # 纯 19 位数字
    if raw.isdigit() and len(raw) == 19:
        return raw

    # 长链直接拿
    m = RE_SHARE_URL_ID.search(raw)
    if m:
        return m.group(1)

    # 找短链
    short = extract_short_url(raw) or (raw if "v.douyin.com" in raw else None)
    if not short:
        # 也兜底找一个 19 位数字
        m2 = RE_AWEME_ID.search(raw)
        if m2:
            return m2.group(1)
        raise ValueError(f"无法从输入中解析出抖音视频链接或 ID：{raw!r}")

    # 跟随短链 302 跳转。**不要** allow_redirects=True，
    # 因为有时第一跳就是 iesdouyin，第二跳还会带签名参数把我们带跑偏。
    # 这里手动跟最多 5 跳，发现是 iesdouyin/share/(video|note)/ID 就停。
    url = short
    for _ in range(5):
        r = session.get(url, allow_redirects=False, timeout=15)
        if r.status_code in (301, 302, 303, 307, 308):
            loc = r.headers.get("Location", "")
            if not loc:
                break
            m = RE_SHARE_URL_ID.search(loc)
            if m:
                return m.group(1)
            url = loc
            continue
        # 没跳转直接到 200，就在响应体里找
        m = RE_SHARE_URL_ID.search(r.text)
        if m:
            return m.group(1)
        break

    raise ValueError(f"短链跳转后仍未识别到 aweme_id：原输入={raw!r}")


# ---------- 分享页解析 ----------


def fetch_browser_page(session: requests.Session, aweme_id: str) -> dict[str, Any]:
    """用独立的匿名浏览器加载公开作品，读取页面自身的详情响应。"""
    try:
        from playwright.sync_api import Error as BrowserError, sync_playwright
    except ImportError as e:
        raise RuntimeError(
            "分享页没有可用的视频详情，需要浏览器后备解析。请在当前 Python 环境"
            "安装 requirements.txt，并执行 python -m playwright install chromium。"
        ) from e

    print("  分享页未提供视频详情，切换浏览器解析公开作品…")
    url = f"https://www.douyin.com/video/{aweme_id}"
    items: list[dict[str, Any]] = []

    def on_response(response: Any) -> None:
        parsed = urlparse(response.url)
        if (parsed.hostname != "www.douyin.com"
                or parsed.path != "/aweme/v1/web/aweme/detail/"
                or response.status != 200):
            return
        try:
            data = response.json()
        except (ValueError, BrowserError):
            return
        if not isinstance(data, dict) or data.get("status_code", 0) != 0:
            return
        item = data.get("aweme_detail")
        # 页面也会请求推荐视频，必须核对目标 ID，不能误下载其他作品。
        if isinstance(item, dict) and str(item.get("aweme_id")) == aweme_id:
            items.append(item)

    try:
        with sync_playwright() as p:
            executable = os.environ.get("DOUYIN_BROWSER_PATH")
            if not executable and not Path(p.chromium.executable_path).is_file():
                # 复用本机已有的 Playwright Chromium，不绑定某个安装版本。
                cached = list((Path.home() / ".cache/ms-playwright").glob(
                    "chromium-*/chrome-linux*/chrome"
                ))
                if cached:
                    executable = str(max(cached, key=lambda path: path.stat().st_mtime))
            options: dict[str, Any] = {"headless": True}
            if executable:
                options["executable_path"] = executable
            browser = p.chromium.launch(**options)
            try:
                context = browser.new_context(locale="zh-CN")
                page = context.new_page()
                page.on("response", on_response)
                deadline = time.monotonic() + 60
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                except BrowserError:
                    # 资源加载超时不一定影响详情响应，继续等至总期限。
                    pass
                while not items and time.monotonic() < deadline:
                    page.wait_for_timeout(250)
                if not items:
                    raise RuntimeError(
                        f"浏览器未获取到目标作品详情（aweme_id={aweme_id}）。"
                        "可能需要登录/验证码，或作品不可访问；未绕过访问限制。"
                    )
                session.headers["User-Agent"] = page.evaluate("navigator.userAgent")
                for cookie in context.cookies():
                    session.cookies.set(
                        cookie["name"], cookie["value"], domain=cookie["domain"],
                        path=cookie["path"], secure=cookie["secure"],
                    )
                item = items[0]
                item["_share_url"] = url
                return item
            finally:
                browser.close()
    except BrowserError as e:
        raise RuntimeError(
            "浏览器解析启动或运行失败。请执行 python -m playwright install chromium，"
            "或用 DOUYIN_BROWSER_PATH 指定 Chrome/Chromium。"
        ) from e


def fetch_share_page(session: requests.Session, aweme_id: str) -> dict[str, Any]:
    """
    访问 H5 分享页，解析 window._ROUTER_DATA 拿到 item 数据。
    成功返回 item dict（包含 desc/video/images/author 等），失败抛异常。
    """
    share_url = f"https://{SHARE_HOST}/share/video/{aweme_id}/"
    r = session.get(share_url, timeout=20)
    r.raise_for_status()

    m = RE_ROUTER_DATA.search(r.text)
    if not m:
        # 兜底：试一下 share/note/<id>（图文/笔记类作品）
        note_url = f"https://{SHARE_HOST}/share/note/{aweme_id}/"
        r2 = session.get(note_url, timeout=20)
        r2.raise_for_status()
        m = RE_ROUTER_DATA.search(r2.text)
        if not m:
            return fetch_browser_page(session, aweme_id)
        share_url = note_url
        r = r2

    try:
        router = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        raise RuntimeError(f"_ROUTER_DATA 不是合法 JSON：{e}") from e

    loader = router.get("loaderData", {})
    page = (
        loader.get("video_(id)/page")
        or loader.get("note_(id)/page")
        or {}
    )
    vi = page.get("videoInfoRes") or {}
    items = vi.get("item_list") or []

    if not items:
        # 抖音把失效原因放在 filter_list
        flt = vi.get("filter_list") or []
        if flt:
            notice = flt[0].get("notice") or flt[0].get("detail_msg") or ""
            reason = flt[0].get("filter_reason") or ""
            raise RuntimeError(
                f"抖音返回空 item_list：{notice}（reason={reason}，aweme_id={aweme_id}）"
            )
        return fetch_browser_page(session, aweme_id)

    item = items[0]
    item["_share_url"] = share_url
    return item


# ---------- URL / 文件名工具 ----------


def normalize_play_url(url: str) -> str:
    """
    play_addr.url_list 中常见两类 URL：
      - http://...   -> 改成 https，避免 CDN 重定向到 https 时 Referer 丢失
      - playwm 接口  -> 改成 play，去水印（保险起见做一次替换，虽然分享页里基本不会出现）
    """
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("http://"):
        url = "https://" + url[len("http://") :]
    # 旧域名 aweme.snssdk.com/aweme/v1/playwm/ -> /play/
    url = url.replace("/aweme/v1/playwm/", "/aweme/v1/play/")
    return url


def safe_filename(s: str, max_len: int = 80) -> str:
    s = RE_BAD_FN.sub("_", s).strip().strip(".")
    if not s:
        s = "douyin"
    if len(s) > max_len:
        s = s[:max_len].rstrip()
    return s


def guess_ext_from_headers(content_type: str, fallback: str) -> str:
    ct = (content_type or "").lower()
    if "mp4" in ct:
        return ".mp4"
    if "jpeg" in ct or "jpg" in ct:
        return ".jpg"
    if "png" in ct:
        return ".png"
    if "webp" in ct:
        return ".webp"
    return fallback


# ---------- 下载 ----------


def stream_download(
    session: requests.Session,
    url: str,
    out_path: Path,
    referer: str,
    chunk: int = 1 << 15,
    fixed_ext: str | None = None,
) -> Path:
    """
    分块下载到 out_path（如已经存在且非空则跳过）。
    必须传 Referer，否则 CDN 大概率 403。
    """
    if out_path.exists() and out_path.stat().st_size > 0:
        print(f"  [skip] 已存在: {out_path}")
        return out_path

    headers = {
        "User-Agent": session.headers.get("User-Agent", MOBILE_UA),
        "Referer": referer,
        "Accept": "*/*",
        "Range": "bytes=0-",  # 抖音 CDN 对 Range 请求更宽松
    }
    with session.get(url, headers=headers, stream=True, timeout=30) as r:
        if r.status_code not in (200, 206):
            raise RuntimeError(f"下载失败 status={r.status_code} url={url[:120]}")
        # 确定扩展名
        ct = r.headers.get("Content-Type", "")
        ext = fixed_ext or guess_ext_from_headers(ct, out_path.suffix or ".bin")
        final_path = out_path.with_suffix(ext)

        tmp = final_path.with_suffix(final_path.suffix + ".part")
        total = int(r.headers.get("Content-Length") or 0)
        written = 0
        last = 0.0
        with tmp.open("wb") as f:
            for buf in r.iter_content(chunk_size=chunk):
                if not buf:
                    continue
                f.write(buf)
                written += len(buf)
                now = time.time()
                if total and now - last > 0.5:
                    pct = written * 100.0 / total
                    print(
                        f"  ...{written/1024/1024:.2f}/"
                        f"{total/1024/1024:.2f} MB ({pct:.1f}%)",
                        end="\r",
                        flush=True,
                    )
                    last = now
        print(" " * 60, end="\r")
        if fixed_ext == ".jpg":
            # 真正转为 JPEG，避免 PNG/WebP 内容仅被改成 .jpg 后缀。
            from PIL import Image

            with Image.open(tmp) as image:
                image.convert("RGB").save(tmp, format="JPEG", quality=95)
        tmp.rename(final_path)
        size_mb = final_path.stat().st_size / 1024 / 1024
        print(f"  [ok] {final_path}  ({size_mb:.2f} MB)")
        return final_path


def pick_video_url(item: dict[str, Any]) -> str | None:
    """从 item.video.play_addr.url_list 里挑一个可下载的 URL。"""
    video = item.get("video") or {}
    play_addr = video.get("play_addr") or {}
    urls = play_addr.get("url_list") or []
    if not urls:
        # 兜底：bit_rate 数组里 play_addr
        for br in video.get("bit_rate") or []:
            pa = (br or {}).get("play_addr") or {}
            if pa.get("url_list"):
                urls = pa["url_list"]
                break
    if not urls:
        return None
    # 优先 https 的
    urls_sorted = sorted(urls, key=lambda u: 0 if u.startswith("https") else 1)
    return normalize_play_url(urls_sorted[0])


def pick_image_urls(item: dict[str, Any]) -> list[str]:
    """图集作品 item.images[*].url_list。返回每张图最优的一个 URL。"""
    out: list[str] = []
    for img in item.get("images") or []:
        urls = img.get("url_list") or []
        if not urls:
            continue
        # 抖音通常给 3 个 CDN 镜像，取最后一个一般是 douyinpic.com 大图
        out.append(normalize_play_url(urls[-1]))
    return out


def extract_mp3(video_path: Path) -> Path:
    """提取第一条音轨为同名 MP3；保留视频，不覆盖已有输出。"""
    video_path = video_path.absolute()
    output = video_path.with_suffix(".mp3")
    if output.is_symlink():
        raise RuntimeError(f"不会覆盖已有 MP3 符号链接：{output}")
    if output.exists():
        if output.is_file() and output.stat().st_size > 0:
            print(f"  [skip] 已存在: {output}")
            return output
        raise RuntimeError(f"不会覆盖已有的空文件或目录：{output}")

    # 临时文件和目标位于同一文件系统，成功后才发布，失败不留下残缺 MP3。
    with tempfile.TemporaryDirectory(prefix=".douyin-audio-", dir=output.parent) as directory:
        temporary = Path(directory) / "audio.mp3"
        try:
            subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
                    "-i", str(video_path), "-map", "0:a:0", "-vn",
                    "-c:a", "libmp3lame", "-q:a", "2", str(temporary),
                ],
                check=True, capture_output=True, text=True,
            )
        except FileNotFoundError as e:
            raise RuntimeError(f"未找到 ffmpeg，请先安装；MP4 已保留：{video_path}") from e
        except subprocess.CalledProcessError as e:
            raise RuntimeError(
                f"音轨提取失败（可能没有音轨）；MP4 已保留：{video_path}\n{e.stderr.strip()}"
            ) from e
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError(f"音轨提取结果为空；MP4 已保留：{video_path}")
        # 原子创建且不覆盖：即使另一进程同时生成同名文件，也不会覆盖它。
        os.link(temporary, output)

    print(f"  [ok] {output}  （第一条音轨）")
    return output


def validate_range(start, end):
    if start is None or end is None:
        raise ValueError("必须填写开始时间和结束时间（--start / --end）")
    first, last = timestamp(str(start)), timestamp(str(end))
    if last <= first:
        raise ValueError("结束时间必须大于开始时间")
    return first, last


def clip_tools() -> dict[str, str]:
    tools = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
    missing = [name for name, path in tools.items() if path is None]
    if missing:
        raise RuntimeError("缺少片段下载依赖：" + ", ".join(missing))
    return tools


def probe_video(path: Path, tools: dict[str, str]) -> dict:
    probe = json.loads(run_command([
        tools["ffprobe"], "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ], 30, capture=True))
    duration = float(probe.get("format", {}).get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError("无法确认视频时长，未发布结果")
    if not any(s.get("codec_type") == "video" for s in probe.get("streams", [])):
        raise RuntimeError("文件没有视频流，未发布结果")
    return probe


def remote_input(session, url, referer):
    """确认 CDN 支持字节定位；只读响应头，不预下载完整视频。"""
    if urlparse(url).scheme not in ("http", "https"):
        raise RuntimeError("媒体地址必须是 HTTP(S) 链接")
    headers = {"User-Agent": session.headers.get("User-Agent", MOBILE_UA),
               "Referer": referer, "Accept-Encoding": "identity", "Range": "bytes=0-0"}
    with session.get(url, headers=headers, stream=True, timeout=30) as response:
        if response.status_code != 206:
            raise RuntimeError(f"媒体服务器不支持区间读取（HTTP {response.status_code}），未退回整片下载")
        if not re.fullmatch(r"bytes 0-0/[1-9][0-9]*", response.headers.get("Content-Range", "")):
            raise RuntimeError("媒体服务器未返回有效的字节范围，未退回整片下载")
        final_url = response.url
    # 只传递当前匿名会话对最终媒体域名有效的 Cookie，不读取个人浏览器资料。
    request = session.prepare_request(requests.Request("GET", final_url, headers={
        "User-Agent": headers["User-Agent"], "Referer": referer, "Accept-Encoding": "identity",
    }))
    selected = {key: value for key, value in request.headers.items()
                if key.lower() in ("user-agent", "referer", "cookie", "accept-encoding")}
    if any("\r" in value or "\n" in value for value in selected.values()):
        raise RuntimeError("媒体请求头包含非法换行")
    header_text = "".join(f"{key}: {value}\r\n" for key, value in selected.items())
    return ["-rw_timeout", "30000000", "-headers", header_text, "-seekable", "1"], final_url


def probe_remote(url, options, tools):
    try:
        result = json.loads(run_command([
            tools["ffprobe"], "-v", "error", *options, "-show_streams", "-show_format",
            "-of", "json", url,
        ], 120, capture=True))
    except Exception as exc:
        # 子进程错误可能包含带签名的 CDN URL / 请求头，不直接放入用户日志。
        raise RuntimeError("远程视频信息读取失败，未退回整片下载；请检查媒体访问权限和 FFmpeg HTTP 支持") from exc
    duration = float(result.get("format", {}).get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError("无法确认远程视频时长，未开始片段下载")
    if not any(s.get("codec_type") == "video" for s in result.get("streams", [])):
        raise RuntimeError("远程媒体没有视频流，未开始片段下载")
    return result


def download_video_clip(session, url, target, referer, start, end, fast=False):
    """FFmpeg 直接定位远程媒体，仅读取切片和索引所需数据，不落盘完整原片。"""
    start, end = validate_range(start, end)
    # 不能沿用整片下载的 skip：同名旧文件可能是整片或另一个区间。
    if os.path.lexists(target):
        raise RuntimeError(f"目标已存在，不覆盖：{target}；请更换名称")
    tools = clip_tools()
    print("  正在读取远程视频索引和时长…", flush=True)
    options, media_url = remote_input(session, url, referer)
    original = probe_remote(media_url, options, tools)
    duration = Decimal(str(original["format"]["duration"]))
    if start >= duration or end > duration:
        raise RuntimeError(f"时间段超出视频时长：视频 {duration} 秒，请调整起止时间")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".douyin-clip-", dir=target.parent) as directory:
        work = Path(directory)
        temporary = work / "clip.mp4"
        mode = "快速（关键帧附近切割）" if fast else "精确（重编码）"
        print(f"  时间：{start} → {end} 秒；模式：{mode}", flush=True)
        command = [tools["ffmpeg"], "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
                   *options, "-ss", decimal_text(start), "-i", media_url, "-t", decimal_text(end - start),
                   "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn"]
        if fast:
            command += ["-c", "copy"]
        else:
            command += ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-c:a", "aac"]
        command += ["-movflags", "+faststart", str(temporary)]
        try:
            run_command(command, 1800, capture=True)
        except Exception as exc:
            raise RuntimeError("远程片段下载或转码失败，未退回整片下载；请重试或使用其它公开视频") from exc
        result = probe_video(temporary, tools)
        has_audio = lambda info: any(s.get("codec_type") == "audio" for s in info.get("streams", []))
        if has_audio(original) and not has_audio(result):
            raise RuntimeError("输出丢失音轨，未发布结果")
        actual = float(result["format"]["duration"])
        if not fast and abs(actual - float(end - start)) > 0.3:
            raise RuntimeError(f"输出时长异常：期望 {end-start} 秒，实际 {actual:.3f} 秒，未发布结果")
        # 原子发布且不覆盖；异常/中断退出临时目录时清理残片。
        os.link(temporary, target)
    print(f"  [ok] {target}  实际时长：{actual:.3f} 秒", flush=True)
    return target


# ---------- 顶层流程 ----------


def download_one(
    raw: str, out_dir: Path, session: requests.Session, name: str | None = None,
    start=None, end=None, fast: bool = False,
) -> None:
    start, end = validate_range(start, end)
    print(f"\n=== 输入: {raw[:120]}")
    aweme_id = resolve_to_aweme_id(session, raw)
    print(f"  aweme_id = {aweme_id}")

    item = fetch_share_page(session, aweme_id)
    desc = (item.get("desc") or "").strip() or aweme_id
    author = ((item.get("author") or {}).get("nickname") or "").strip()

    base_name = safe_filename(f"{author}_{desc}" if author else desc)
    if name is not None:
        base_name = safe_filename(name)
    print(f"  标题: {desc[:60]}")
    if author:
        print(f"  作者: {author}")

    out_dir.mkdir(parents=True, exist_ok=True)

    images = pick_image_urls(item)
    if images:
        # 图集
        print(f"  类型: 图集 ({len(images)} 张)")
        album_dir = out_dir if name is not None else out_dir / f"{base_name}_{aweme_id}"
        album_dir.mkdir(parents=True, exist_ok=True)
        for i, url in enumerate(images, 1):
            filename = (
                f"{base_name}.jpg" if len(images) == 1 else f"{base_name}_{i:02d}.jpg"
            ) if name is not None else f"{i:02d}.jpg"
            target = album_dir / filename
            stream_download(
                session, url, target, referer=item["_share_url"],
                fixed_ext=".jpg" if name is not None else None,
            )
        return

    video_url = pick_video_url(item)
    if not video_url:
        raise RuntimeError(
            f"既没有 images 也没有 video.play_addr.url_list，无法下载。aweme_id={aweme_id}"
        )

    print("  类型: 视频")
    filename = (f"{base_name}.mp4" if name is not None else
                f"{base_name}_{aweme_id}_{decimal_text(start)}-{decimal_text(end)}.mp4")
    target = out_dir / filename
    download_video_clip(
        session, video_url, target, item["_share_url"], start, end, fast=fast,
    )


def main() -> int:
    ap = argparse.ArgumentParser(
        description="抖音视频/图集下载器（无水印），视频必须指定起止时间，仅保存片段并保留声音，不额外生成 MP3；图集忽略时间。支持短链、长链、分享文本、aweme_id。"
    )
    ap.add_argument("inputs", nargs="*", help="一个或多个抖音链接 / 分享文案 / aweme_id")
    ap.add_argument(
        "-f", "--file", help="从文件读取（每行一个输入），可与 inputs 共存"
    )
    ap.add_argument(
        "-o",
        "--out",
        default="./downloads",
        help="下载目录（默认 ./downloads）",
    )
    ap.add_argument("-n", "--name", help="自定义名称（不含后缀，仅限单个作品；图集自动编号）")
    ap.add_argument("-s", "--start", type=timestamp, required=True,
                    help="开始时间（必填）：秒数 / MM:SS / HH:MM:SS，可带小数")
    ap.add_argument("-e", "--end", type=timestamp, required=True,
                    help="结束时间（必填）：原视频时间轴位置，不是持续时长")
    ap.add_argument("--fast", action="store_true", help="快速切割，不重编码，切点可能不精确")
    args = ap.parse_args()
    if args.end <= args.start:
        ap.error("结束时间必须大于开始时间")

    targets: list[str] = list(args.inputs or [])
    if args.file:
        for line in Path(args.file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                targets.append(line)

    if not targets:
        ap.print_help()
        return 1

    if args.name is not None:
        if len(targets) != 1:
            ap.error("-n/--name 仅支持单个作品，不能用于多个链接或批量下载")
        if not args.name.strip().strip("."):
            ap.error("-n/--name 不能为空或仅包含点号")

    out_dir = Path(args.out).expanduser().resolve()
    session = build_session()

    ok, fail = 0, 0
    for raw in targets:
        try:
            download_one(raw, out_dir, session, name=args.name,
                         start=args.start, end=args.end, fast=args.fast)
            ok += 1
        except Exception as e:
            fail += 1
            print(f"  [FAIL] {e}", file=sys.stderr)

    print(f"\n完成：成功 {ok}，失败 {fail}。文件在: {out_dir}")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
