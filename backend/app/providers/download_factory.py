"""DownloadFactory 三平台素材导入适配器。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from ..download_factory.bili_dl import DownloadError, timestamp, terminate_tree
from ..jobs_registry import JobCancelled
from .base import Capability, ProviderError
from .registry import register_adapter


def normalize_input(raw: str, platform: str = 'auto') -> tuple[str, str]:
    raw = raw.strip()
    if re.fullmatch(r'BV[0-9A-Za-z]{10}|av[0-9]+', raw):
        detected = 'bilibili'
    elif re.fullmatch(r'\d{19}', raw):
        detected = 'douyin'
    else:
        match = re.search(r'https?://[^\s<>"「」]+', raw)
        if not match:
            raise ValueError('请输入抖音、B站或 YouTube 链接、抖音作品 ID 或 BV/av 号')
        raw = match.group(0).rstrip('，。；！）)')
        parsed = urlsplit(raw)
        if parsed.username or parsed.password or parsed.port not in (None, 80, 443):
            raise ValueError('不支持带认证信息或非标准端口的链接')
        host = (parsed.hostname or '').lower().rstrip('.')
        detected = ''
        for name, domains in {'douyin': ('douyin.com', 'iesdouyin.com'),
                              'bilibili': ('bilibili.com',),
                              'youtube': ('youtube.com', 'youtu.be', 'youtube-nocookie.com')}.items():
            if any(host == domain or host.endswith('.' + domain) for domain in domains):
                detected = name
        if not detected:
            raise ValueError('目前支持抖音、B站普通视频和 YouTube；B站短链请先展开为完整链接')
    if platform != 'auto' and detected != platform:
        raise ValueError('链接与选择的平台不一致')
    if detected == 'bilibili':
        from ..download_factory.bili_dl import normalize_url
        try:
            raw = normalize_url(raw)
        except DownloadError as exc:
            raise ValueError(str(exc)) from exc
    return detected, raw


def validate_name(raw: str) -> str:
    name = raw.strip()
    if (not name or len(name.encode('utf-8')) > 180
            or re.search(r'[\\/:*?"<>|\x00-\x1f\x7f]', name)
            or name.endswith('.') or name in ('.', '..')
            or name.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL',
                                              *[f'COM{i}' for i in range(1, 10)],
                                              *[f'LPT{i}' for i in range(1, 10)]}):
        raise ValueError('名称必填，不能包含路径、文件名非法字符或系统保留名称，长度不超过 180 字节')
    return name


def validate_options(options: dict, platform: str = 'youtube') -> dict:
    name = validate_name(str(options.get('name') or ''))
    if platform == 'douyin':
        raw_start = str(options.get('start') or '').strip()
        raw_end = str(options.get('end') or '').strip()
        if not raw_start and not raw_end:
            return {'name': name, 'start': None, 'end': None, 'page': None, 'fast': False}
        if not raw_start or not raw_end:
            raise ValueError('抖音起止时间须同时填写，或同时留空以下载完整视频')
        options = {**options, 'start': raw_start, 'end': raw_end, 'fast': False, 'page': None}
    try:
        start = timestamp(str(options.get('start', '00:00:00')))
        end = timestamp(str(options.get('end', '00:00:15')))
        page = options.get('page')
        if page is not None and (not isinstance(page, int) or isinstance(page, bool) or page < 1):
            raise ValueError('分P编号必须是正整数')
    except Exception as exc:
        raise ValueError('请填写有效起止时间（秒、MM:SS 或 HH:MM:SS），结束必须晚于开始；分P须为正整数') from exc
    if end <= start:
        raise ValueError('结束时间必须大于开始时间，请重新选择时间区间')
    return {'name': name, 'start': str(start), 'end': str(end), 'page': page,
            'fast': bool(options.get('fast', False))}


@register_adapter(Capability.media_import, 'download_factory')
class DownloadFactoryAdapter:
    adapter_type = 'download_factory'

    def __init__(self, config: dict):
        self.config = config

    def validate_config(self, config: dict):
        timeout = config.get('timeout', 2100)
        if not isinstance(timeout, int) or not 30 <= timeout <= 7200:
            raise ProviderError('下载超时必须为 30–7200 秒的整数')

    def capabilities(self):
        return {'platforms': ['douyin', 'bilibili', 'youtube'], 'clip_platforms': ['douyin', 'bilibili', 'youtube'], 'default_full_platforms': ['douyin'], 'name_required': True,
                'audio_extraction': True, 'douyin_album': True}

    def health_check(self):
        import importlib.util
        missing = [name for name in ('ffmpeg', 'ffprobe', 'yt-dlp') if not shutil.which(name)]
        missing += [name for name in ('requests', 'playwright', 'psutil') if not importlib.util.find_spec(name)]
        browser = False
        if not missing:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = (Path(p.chromium.executable_path).is_file()
                           or bool(list((Path.home() / '.cache/ms-playwright').glob('chromium-*/chrome-linux*/chrome')))
                           or bool(os.environ.get('DOUYIN_BROWSER_PATH')
                                   and Path(os.environ['DOUYIN_BROWSER_PATH']).is_file()))
        return {'ok': not missing and browser,
                'message': ('缺少依赖：' + ', '.join(missing)) if missing else (
                    '下载依赖可用（不代表各站点网络和作品可访问）' if browser else '请运行 python -m playwright install chromium'),
                'youtube_node_available': bool(shutil.which('node'))}

    def parse(self, url, workdir, *, options=None, platform='auto', cancel_check=lambda: False, existing_video=None):
        platform, url = normalize_input(url, platform)
        options = validate_options(options or {}, platform)
        work = Path(workdir).resolve() / ('download-' + uuid.uuid4().hex)
        work.mkdir(parents=True, mode=0o700)
        request_path, result_path = work / 'request.json', work / 'result.json'
        request_path.write_text(json.dumps({'platform': platform, 'url': url, 'options': options,
                                           'timeout': self.config.get('timeout', 2100), 'existing_video': existing_video}), encoding='utf-8')
        env = os.environ.copy()
        env.pop('PYTHONPATH', None)
        # 同一 Python 环境的 yt-dlp 优先，兼容 Windows Scripts 和 POSIX bin。
        env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
        command = [sys.executable, '-u', '-m', 'app.download_factory.bridge',
                   str(request_path), str(result_path), str(work / 'output')]
        with (work / 'download.log').open('w', encoding='utf-8') as log:
            process = subprocess.Popen(command, cwd=Path(__file__).resolve().parents[2],
                                       stdout=log, stderr=log, env=env)
            try:
                deadline = time.monotonic() + self.config.get('timeout', 2100)
                while process.poll() is None:
                    if cancel_check():
                        raise JobCancelled('已取消素材下载')
                    if time.monotonic() >= deadline:
                        raise ProviderError('素材下载超时，已终止下载和转码')
                    time.sleep(0.2)
                if process.returncode or not result_path.is_file():
                    raise ProviderError('下载子进程失败，请检查 DownloadFactory 依赖')
            finally:
                if process.poll() is None:
                    terminate_tree(process)
                # 进程被取消/超时强制终止时，子进程的上下文清理可能未执行。
                for original_dir in (work / 'output').glob('.douyin-full-*'):
                    if original_dir.is_dir() and not original_dir.is_symlink():
                        shutil.rmtree(original_dir)
        return json.loads(result_path.read_text(encoding='utf-8'))
