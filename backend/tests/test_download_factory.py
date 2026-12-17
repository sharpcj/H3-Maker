"""下载接入契约与真实媒体处理测试；不依赖外网站点稳定性。"""
from pathlib import Path
import shutil
import subprocess

import pytest

from app.download_factory import bridge
from app.providers.download_factory import DownloadFactoryAdapter, normalize_input, validate_options


@pytest.mark.parametrize('raw, platform', [
    ('复制打开抖音 https://v.douyin.com/abc/ 看视频', 'douyin'),
    ('1234567890123456789', 'douyin'),
    ('BV1xx411c7mD', 'bilibili'),
    ('https://www.bilibili.com/video/BV1xx411c7mD?p=2', 'bilibili'),
    ('https://youtu.be/aqz-KE-bpKQ', 'youtube'),
])
def test_detect_platform(raw, platform):
    assert normalize_input(raw)[0] == platform


@pytest.mark.parametrize('raw', ['file:///tmp/a', 'https://youtube.com.evil.test/watch',
                                  'https://user:secret@youtube.com/watch', 'https://b23.tv/abc',
                                  'https://www.bilibili.com/bangumi/play/123'])
def test_reject_unsupported(raw):
    with pytest.raises(ValueError):
        normalize_input(raw)


def test_clip_validation():
    assert validate_options({'name': '素材', 'start': '01:20', 'end': '00:02:00'})['start'] == '80'
    for options in ({"start": ""}, {'start': '5', 'end': '2'}, {'start': '0', 'end': 'NaN'}):
        with pytest.raises(ValueError):
            validate_options({**options, "name": "素材"})
    with pytest.raises(ValueError):
        normalize_input('https://youtu.be/abc', 'douyin')


def make_video(path):
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
                    'color=c=blue:s=64x64:d=1', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
                    '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(path)], check=True)


def test_bridge_extracts_real_audio(tmp_path, monkeypatch):
    original = tmp_path / 'source.mp4'
    make_video(original)
    def download(url, args, tools):
        shutil.copyfile(original, args.out / 'clip.mp4')
        return args.out / 'clip.mp4'
    monkeypatch.setattr(bridge.bili_dl, 'download_clip', download)
    monkeypatch.setattr(bridge.bili_dl, 'check_tools', lambda: {'ffmpeg': shutil.which('ffmpeg')})
    result = bridge.download({'platform': 'youtube', 'url': 'https://youtu.be/abc',
                              'options': {'name': 'clip', 'start': '0', 'end': '1'}}, tmp_path / 'output')
    from app.media import probe_media
    assert probe_media(Path(result['audio']['path']))['has_audio']
    assert result['errors'] == []


def test_import_api_runs_real_adapter_contract(client, scheduler, tmp_path, monkeypatch):
    source = tmp_path / 'source.mp4'
    make_video(source)
    calls = []
    def parse(self, url, workdir, **kwargs):
        calls.append(kwargs)
        workdir.mkdir(parents=True, exist_ok=True)
        target = workdir / 'clip.mp4'
        shutil.copyfile(source, target)
        if len(calls) == 1:
            return {'video': {'path': str(target)}, 'errors': [{'type': 'audio', 'error': '提取失败'}]}
        audio = workdir / 'clip.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-i', str(target), '-vn', str(audio)], check=True)
        return {'video': {'path': str(target)}, 'audio': {'path': str(audio)}, 'errors': []}
    monkeypatch.setattr(DownloadFactoryAdapter, 'parse', parse)
    assert client.post('/api/v1/imports', json={'url': 'https://youtu.be/abc'}).status_code == 422
    assert client.post('/api/v1/imports', json={'name': '测试素材', 'url': 'https://youtu.be/abc', 'kind': 'douyin',
                                             'start': '0', 'end': '1'}).status_code == 422
    response = client.post('/api/v1/imports', json={'name': '测试素材', 'url': 'https://youtu.be/abc', 'start': '0', 'end': '1'})
    assert response.status_code == 202
    scheduler.run_once(); scheduler._wait_in_flight()
    record = client.get('/api/v1/imports').json()[0]
    assert record['kind'] == 'youtube'
    assert record['status'] == 'partial'
    video_id = record['results'][0]['asset_id']
    assert client.post(f"/api/v1/imports/{record['id']}/retry").status_code == 202
    assert client.post(f"/api/v1/imports/{record['id']}/retry").status_code == 409
    scheduler.run_once(); scheduler._wait_in_flight()
    record = client.get('/api/v1/imports').json()[0]
    assert record['status'] == 'succeeded'
    assert record['results'][0]['asset_id'] == video_id
    assert calls[1]['options']['end'] == '1'
    assert client.get(f'/api/v1/assets/{video_id}/content', headers={'Range': 'bytes=0-19'}).status_code == 206


def test_import_failure_settles_record(client, scheduler, monkeypatch):
    monkeypatch.setattr(DownloadFactoryAdapter, 'parse', lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError('secret')))
    client.post('/api/v1/imports', json={'name': '测试素材', 'url': 'https://youtu.be/abc', 'start': '0', 'end': '1'})
    scheduler.run_once(); scheduler._wait_in_flight()
    record = client.get('/api/v1/imports').json()[0]
    assert record['status'] == 'failed'
    assert 'secret' not in str(record)


def test_cancel_terminates_download_process(tmp_path, monkeypatch):
    import sys
    import app.providers.download_factory as module
    from app.jobs_registry import JobCancelled
    popen = subprocess.Popen
    children = []
    def start(*args, **kwargs):
        process = popen([sys.executable, '-c', 'import time; time.sleep(30)'], **kwargs)
        children.append(process)
        return process
    monkeypatch.setattr(module.subprocess, 'Popen', start)
    with pytest.raises(JobCancelled):
        DownloadFactoryAdapter({}).parse('https://youtu.be/abc', tmp_path,
                                         options={'name': 'clip', 'start': '0', 'end': '1'}, cancel_check=lambda: True)
    assert children[0].poll() is not None


def test_album_import(client, scheduler, tmp_path, monkeypatch):
    from app.png_gen import render_png
    def parse(self, url, workdir, **kwargs):
        workdir.mkdir(parents=True, exist_ok=True)
        path = workdir / 'image.png'
        render_png(path, width=64, height=64, seed=1)
        return {'images': [{'path': str(path)}], 'errors': []}
    monkeypatch.setattr(DownloadFactoryAdapter, 'parse', parse)
    response = client.post('/api/v1/imports', json={'name': '测试素材', 'url': '1234567890123456789', 'start': '0', 'end': '1'})
    assert response.status_code == 202
    scheduler.run_once(); scheduler._wait_in_flight()
    record = client.get('/api/v1/imports').json()[0]
    assert record['status'] == 'succeeded'
    asset = client.get('/api/v1/assets/' + record['results'][0]['asset_id']).json()
    assert asset['kind'] == 'image'


def test_bilibili_page_preserved():
    platform, url = normalize_input('https://www.bilibili.com/video/BV1xx411c7mD?p=2&tracking=x')
    assert platform == 'bilibili'
    assert url.endswith('?p=2')


def test_cancel_queued_import_updates_record(client):
    response = client.post('/api/v1/imports', json={'name': '测试素材', 'url': 'https://youtu.be/abc', 'start': '0', 'end': '1'})
    job_id = response.json()['import_job_id']
    assert client.post('/api/v1/jobs/' + job_id + '/cancel').status_code == 202
    assert client.get('/api/v1/imports').json()[0]['status'] == 'cancelled'


@pytest.mark.parametrize('name', ['', '   ', '../视频', '视频/素材', 'CON', 'NUL.txt', '视频:', 'x' * 181])
def test_import_name_validation(name):
    with pytest.raises(ValueError):
        validate_options({'name': name}, 'douyin')


def test_default_times_and_douyin_optional_range():
    options = validate_options({'name': '片段'})
    assert (options['start'], options['end']) == ('0', '15')
    full = validate_options({'name': '完整视频', 'start': '', 'end': '', 'fast': True}, 'douyin')
    assert full['start'] is None and full['end'] is None and not full['fast']


def test_douyin_downloads_full_video_with_name(tmp_path, monkeypatch):
    from app.download_factory import douyin_dl
    from app.media import probe_media
    source = tmp_path / 'source.mp4'
    make_video(source)
    monkeypatch.setattr(douyin_dl, 'resolve_to_aweme_id', lambda *args: '1234567890123456789')
    monkeypatch.setattr(douyin_dl, 'fetch_share_page', lambda *args: {
        '_share_url': 'https://www.douyin.com/video/1234567890123456789',
        'video': {'play_addr': {'url_list': ['https://example.test/media.mp4']}}})
    def stream(session, url, target, **kwargs):
        shutil.copyfile(source, target)
        return target
    monkeypatch.setattr(douyin_dl, 'stream_download', stream)
    monkeypatch.setattr(douyin_dl, 'download_video_clip', lambda *args, **kwargs: pytest.fail('抖音不能走切片流程'))
    result = bridge.download({'platform': 'douyin', 'url': '1234567890123456789',
                              'options': {'name': '完整舞台'}}, tmp_path / 'output')
    assert Path(result['video']['path']).name == '完整舞台.mp4'
    assert Path(result['audio']['path']).name == '完整舞台.wav'
    assert probe_media(Path(result['video']['path']))['duration_ms'] == probe_media(source)['duration_ms']


def test_api_defaults_and_named_assets(client, scheduler, tmp_path, monkeypatch):
    source = tmp_path / 'source.mp4'
    make_video(source)
    calls = []
    def parse(self, url, workdir, **kwargs):
        calls.append(kwargs)
        workdir.mkdir(parents=True, exist_ok=True)
        video = workdir / 'clip.mp4'
        shutil.copyfile(source, video)
        audio = workdir / 'clip.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-i', str(video), '-vn', str(audio)], check=True)
        return {'video': {'path': str(video)}, 'audio': {'path': str(audio)}, 'errors': []}
    monkeypatch.setattr(DownloadFactoryAdapter, 'parse', parse)
    for platform, url in [('douyin', '1234567890123456789'), ('bilibili', 'BV1xx411c7mD'), ('youtube', 'https://youtu.be/abc')]:
        response = client.post('/api/v1/imports', json={'url': url, 'name': '舞台片段', 'kind': platform})
        assert response.status_code == 202
        scheduler.run_once(); scheduler._wait_in_flight()
        options = calls[-1]['options']
        assert options['start'] == (None if platform == 'douyin' else '0')
        assert options['end'] == (None if platform == 'douyin' else '15')
    for record in client.get('/api/v1/imports').json():
        assert record['status'] == 'succeeded'
        for result in record['results']:
            asset = client.get('/api/v1/assets/' + result['asset_id']).json()
            suffix = '.mp4' if result['type'] == 'video' else '.wav'
            assert asset['original_name'] == '舞台片段' + suffix
            from app.domain import Asset
            with client.app.state.db.session() as session:
                stored = session.get(Asset, asset['id'])
                assert (client.app.state.settings.data_dir / stored.managed_path).name == '舞台片段' + suffix
    assert client.post('/api/v1/imports', json={'url': 'https://youtu.be/abc', 'name': ' '}).status_code == 422


@pytest.mark.parametrize('options', [
    {'start': '0'}, {'end': '1'}, {'start': '', 'end': '1'},
    {'start': 'invalid', 'end': '1'}, {'start': '1', 'end': '0'},
])
def test_douyin_partial_or_invalid_range_rejected(options):
    with pytest.raises(ValueError):
        validate_options({'name': '素材', **options}, 'douyin')


@pytest.mark.parametrize('mode', ['success', 'out_of_range', 'audio_failure'])
def test_douyin_local_cut_and_original_cleanup(tmp_path, monkeypatch, mode):
    from app.media import probe_media
    source = tmp_path / 'source.mp4'
    make_video(source)
    originals = []
    commands = []
    def full_download(url, output, name):
        original = output / f'{name}.mp4'
        shutil.copyfile(source, original)
        originals.append(original)
    monkeypatch.setattr(bridge, 'download_douyin_full', full_download)
    real_run = bridge.bili_dl.run_command
    def run(command, *args, **kwargs):
        commands.append(command)
        if str(command[-1]).endswith('.wav'):
            assert Path(command[command.index('-i') + 1]).parent == tmp_path / 'output'
            assert originals[0].is_file()  # 先剪切、分离音频，结束时再删除完整原片。
            if mode == 'audio_failure':
                raise RuntimeError('audio failed')
        return real_run(command, *args, **kwargs)
    monkeypatch.setattr(bridge.bili_dl, 'run_command', run)
    request = {'platform': 'douyin', 'url': '1234567890123456789',
               'options': {'name': '剪切样片', 'start': '0.2', 'end': '2' if mode == 'out_of_range' else '0.8'}}
    if mode == 'out_of_range':
        with pytest.raises(ValueError, match='超出视频时长'):
            bridge.download(request, tmp_path / 'output')
    else:
        result = bridge.download(request, tmp_path / 'output')
        assert Path(result['video']['path']).name == '剪切样片.mp4'
        assert abs(probe_media(Path(result['video']['path']))['duration_ms'] - 600) < 100
        assert commands[0][commands[0].index('-i') + 1] == str(originals[0])
        if mode == 'audio_failure':
            assert result['errors'][0]['type'] == 'audio'
        else:
            assert Path(result['audio']['path']).name == '剪切样片.wav'
            assert abs(probe_media(Path(result['audio']['path']))['duration_ms'] - 600) < 100
    assert originals and not originals[0].exists()
    assert not list((tmp_path / 'output').glob('.douyin-full-*'))


def test_douyin_range_saved_in_import(client):
    response = client.post('/api/v1/imports', json={'url': '1234567890123456789', 'name': '剪切', 'start': '00:00:01', 'end': '00:00:03'})
    assert response.status_code == 202
    options = client.get('/api/v1/imports').json()[0]['options']
    assert (options['start'], options['end']) == ('1', '3')
    assert client.post('/api/v1/imports', json={'url': '1234567890123456789', 'name': '剪切', 'start': '1'}).status_code == 422


@pytest.mark.parametrize('url', ['https://www.bilibili.com/video/BV1xx411c7mD', 'https://youtu.be/abc'])
def test_range_error_reports_source_duration_before_download(tmp_path, monkeypatch, url):
    import argparse
    from decimal import Decimal
    import json
    from app.download_factory import bili_dl
    commands = []
    def metadata(command, *args, **kwargs):
        commands.append(command)
        assert '--dump-single-json' in command  # 越界后不能继续下载媒体。
        return json.dumps({'duration': 10, 'title': 'sample', 'id': 'sample'})
    monkeypatch.setattr(bili_dl, 'run_command', metadata)
    args = argparse.Namespace(start=Decimal('2'), end=Decimal('15'), out=tmp_path,
                              name='素材', cookies=None, timeout=30, fast=False)
    tools = {name: name for name in ('yt-dlp', 'ffmpeg', 'ffprobe')}
    with pytest.raises(bili_dl.DownloadRangeError) as error:
        bili_dl.download_clip(url, args, tools)
    assert '视频 10 秒' in str(error.value)
    assert '2–15 秒' in str(error.value)
    assert len(commands) == 1


@pytest.mark.parametrize('error', [
    bridge.bili_dl.DownloadRangeError(2, 15, 10),
    bridge.bili_dl.OutputDurationError(5, 1.0),
])
def test_bridge_preserves_safe_time_error(tmp_path, monkeypatch, error):
    import json
    import sys
    request = tmp_path / 'request.json'
    response = tmp_path / 'result.json'
    request.write_text('{}')
    monkeypatch.setattr(sys, 'argv', ['bridge', str(request), str(response), str(tmp_path / 'output')])
    def fail(*args):
        raise error
    monkeypatch.setattr(bridge, 'download', fail)
    bridge.main()
    result = json.loads(response.read_text())
    assert all(item['error'] == str(error) for item in result['errors'])


@pytest.mark.parametrize('platform,url', [('douyin', '1234567890123456789'),
                                          ('bilibili', 'BV1xx411c7mD'), ('youtube', 'https://youtu.be/abc')])
@pytest.mark.parametrize('start,end', [('5', '5'), ('6', '5')])
def test_api_rejects_equal_or_reversed_times(client, platform, url, start, end):
    response = client.post('/api/v1/imports', json={'name': '素材', 'url': url, 'kind': platform,
                                                  'start': start, 'end': end})
    assert response.status_code == 422
    assert '结束时间必须大于开始时间' in response.json()['detail']['message']
    assert client.get('/api/v1/imports').json() == []
