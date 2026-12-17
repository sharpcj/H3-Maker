"""在独立进程中复用 DownloadFactory；结构化结果不混入下载日志。"""
from __future__ import annotations

import argparse
import json
import sys
import shutil
import tempfile
from contextlib import ExitStack
from pathlib import Path

from . import bili_dl
from .proxy_env import prepare_proxy_environment


def download_douyin_full(url: str, output: Path, name: str):
    """复用移植的解析及流式下载逻辑；当前产品的抖音入口下载完整作品。"""
    from . import douyin_dl
    with douyin_dl.build_session() as session:
        aweme_id = douyin_dl.resolve_to_aweme_id(session, url)
        item = douyin_dl.fetch_share_page(session, aweme_id)
        images = douyin_dl.pick_image_urls(item)
        if images:
            for i, image_url in enumerate(images, 1):
                filename = f'{name}.jpg' if len(images) == 1 else f'{name}_{i:02d}.jpg'
                douyin_dl.stream_download(session, image_url, output / filename,
                                          referer=item['_share_url'], fixed_ext='.jpg')
            return
        video_url = douyin_dl.pick_video_url(item)
        if not video_url:
            raise RuntimeError('未找到作品视频或图集')
        video = douyin_dl.stream_download(session, video_url, output / f'{name}.mp4',
                                          referer=item['_share_url'], fixed_ext='.mp4')
        douyin_dl.probe_video(video, douyin_dl.clip_tools())


def cut_douyin_local(source: Path, target: Path, options: dict):
    """完整下载后本地精确切割；不对远程媒体执行 seek。"""
    from . import douyin_dl
    tools = douyin_dl.clip_tools()
    info = douyin_dl.probe_video(source, tools)
    from decimal import Decimal
    start, end = bili_dl.timestamp(options['start']), bili_dl.timestamp(options['end'])
    duration = Decimal(str(info['format']['duration']))
    if start >= duration or end > duration:
        raise bili_dl.DownloadRangeError(start, end, duration)
    bili_dl.run_command([
        tools['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
        '-ss', str(start), '-i', str(source), '-t', str(end - start),
        '-map', '0:v:0', '-map', '0:a:0?', '-sn', '-dn',
        '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-c:a', 'aac',
        '-movflags', '+faststart', str(target),
    ], 1800, capture=True)
    result = douyin_dl.probe_video(target, tools)
    if abs(float(result['format']['duration']) - float(end - start)) > 0.3:
        target.unlink(missing_ok=True)
        raise bili_dl.OutputDurationError(end - start, float(result['format']['duration']))
    source_audio = any(s.get('codec_type') == 'audio' for s in info['streams'])
    if source_audio and not any(s.get('codec_type') == 'audio' for s in result['streams']):
        target.unlink(missing_ok=True)
        raise RuntimeError('本地剪切丢失音轨')


def download(request: dict, output: Path) -> dict:
    # 在音频提取结束或任务失败时清理完整原片，避免把它登记为最终素材。
    with ExitStack() as cleanup:
        return _download(request, output, cleanup)


def _download(request: dict, output: Path, cleanup: ExitStack) -> dict:
    prepare_proxy_environment()
    output.mkdir(parents=True, exist_ok=True)
    platform = request['platform']
    options = request['options']
    from ..providers.download_factory import validate_options
    options = validate_options(options, platform)
    name = options['name']
    if request.get('existing_video'):
        shutil.copyfile(request['existing_video'], output / f'{name}.mp4')
    elif platform == 'douyin':
        if options['start'] is not None:
            original_dir = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
                prefix='.douyin-full-', dir=output)))
            download_douyin_full(request['url'], original_dir, name)
            original = original_dir / f'{name}.mp4'
            if original.is_file():
                cut_douyin_local(original, output / f'{name}.mp4', options)
            else:
                # 图集没有视频时间轴，仍按图片导入。
                for image in original_dir.iterdir():
                    shutil.move(str(image), output / image.name)
        else:
            download_douyin_full(request['url'], output, name)
    else:
        start, end = bili_dl.timestamp(options['start']), bili_dl.timestamp(options['end'])
        from .other_dl import normalize_url
        url = (bili_dl.normalize_url(request['url'], options.get('page'))
               if platform == 'bilibili' else normalize_url(request['url']))
        args = argparse.Namespace(start=start, end=end, out=output, name=name,
                                  fast=options.get('fast', False), cookies=None,
                                  timeout=request.get('timeout', 1800))
        bili_dl.download_clip(url, args, bili_dl.check_tools())
    videos = list(output.glob('*.mp4'))
    if not videos:
        images = sorted(p for p in output.iterdir() if p.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp'))
        if images:
            return {'images': [{'path': str(p)} for p in images], 'errors': []}
        raise RuntimeError('下载器未返回视频或图片')
    video = videos[0]
    result = {'video': {'path': str(video)}, 'errors': []}
    audio = output / f'{name}.wav'
    try:
        tools = bili_dl.check_tools() if platform != 'douyin' else {'ffmpeg': 'ffmpeg'}
        bili_dl.run_command([tools['ffmpeg'], '-hide_banner', '-loglevel', 'error', '-nostdin',
                            '-n', '-i', str(video), '-map', '0:a:0', '-vn', '-c:a', 'pcm_s16le',
                            str(audio)], 120, capture=True)
        result['audio'] = {'path': str(audio)}
    except Exception:
        result['errors'].append({'type': 'audio', 'error': '音频提取失败或源视频无音轨，视频已保留'})
    return result


def main():
    request_path, result_path, output = map(Path, sys.argv[1:])
    try:
        result = download(json.loads(request_path.read_text(encoding='utf-8')), output)
    except Exception as exc:
        # 保留错误类别，不把媒体地址、代理或认证材料传回界面。
        detail = str(exc)
        if isinstance(exc, (bili_dl.DownloadRangeError, bili_dl.OutputDurationError)):
            message = str(exc)
        elif '时间段超出' in detail:
            message = '所选区间超出视频时长，请调整起止时间'
        elif '缺少' in detail or isinstance(exc, (ImportError, FileNotFoundError)):
            message = '缺少下载依赖，请在设置中检查 DownloadFactory，安装 yt-dlp、FFmpeg 及 Playwright Chromium'
        elif '浏览器' in detail or 'BrowserType' in detail or 'Executable doesn' in detail:
            message = '抖音浏览器解析失败，请安装 Chromium 或检查作品是否需要登录/验证码'
        elif '区间读取' in detail:
            message = '源站不支持区间读取，未退回整片下载'
        elif '直播' in detail or '多个视频' in detail:
            message = '仅支持单个点播视频，不支持直播和批量列表'
        else:
            message = '下载失败，请检查作品访问权限、网络代理及下载器版本后重试'
        print(f'下载失败：{type(exc).__name__}；{message}', flush=True)
        images = sorted(output.glob('*.jpg'))
        if images:
            result = {'images': [{'path': str(p)} for p in images],
                      'errors': [{'type': f'image:{len(images)}', 'error': message}]}
        else:
            result = {'errors': [{'type': kind, 'error': message} for kind in ('video', 'audio')]}
    result_path.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
