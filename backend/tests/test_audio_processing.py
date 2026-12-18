"""真实 FFmpeg 音频处理与逐镜原曲时间轴回归。"""
from array import array
import hashlib
import json
import math
from pathlib import Path
import subprocess
import wave

import pytest

from app import audio_processing as audio
from app.media import MediaError


def wav_file(path, sections, rate=16000):
    samples = array('h')
    for seconds, amplitude in sections:
        samples.extend(int(amplitude * math.sin(2 * math.pi * 440 * i / rate)) for i in range(round(seconds * rate)))
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(rate); out.writeframes(samples.tobytes())
    return path


def test_local_analysis_energy_and_decode(tmp_path):
    source = wav_file(tmp_path / 'song.wav', [(1, 1000), (1, 10000), (1, 0)])
    result = audio.analyze_audio(source, tmp_path / 'analysis')
    assert result['duration_ms'] == 3000
    assert result['decode_check']['passed']
    assert result['metadata']['channels'] == 1
    assert result['metadata']['sample_rate'] == '16000'
    points = result['volume']['points']
    assert len(points) == 12
    assert points[4]['dbfs'] - points[0]['dbfs'] > 19
    assert points[-1]['dbfs'] == -120
    assert result['volume']['quiet_candidates']
    assert all(math.isfinite(p['dbfs']) for p in points)
    fine = audio.analyze_audio(source, tmp_path / 'fine', window_seconds=.05)
    assert len(fine['volume']['points']) == 60
    (tmp_path / 'broken.wav').write_bytes(b'broken')
    with pytest.raises(MediaError):
        audio.analyze_audio(tmp_path / 'broken.wav', tmp_path / 'invalid')


def test_driver_115_seconds_keeps_276_frames_pads_to_12(tmp_path):
    source = wav_file(tmp_path / 'song.wav', [(11.5, 12000)])
    info = audio.prepare_clip(source, tmp_path / '01.wav', 0, 276, 12)
    assert info['keep_frames'] == 276
    assert info['padding_seconds'] == .5
    with wave.open(str(tmp_path / '01.wav'), 'rb') as clip:
        assert (clip.getframerate(), clip.getnchannels(), clip.getsampwidth(), clip.getnframes()) == (32000, 2, 2, 384000)
        clip.setpos(12 * 32000 - 1000)
        assert set(clip.readframes(1000)) == {0}
    assert audio.generation_seconds(276, {'duration_range_ms': [1000, 15000]}) == 12
    with pytest.raises(MediaError):
        audio.generation_seconds(276, {}, 11)
    with pytest.raises(MediaError):
        audio.prepare_clip(source, tmp_path / 'bad.wav', 276, 288, 1)


def test_driver_starts_at_original_position_and_runs_past_keep_range(tmp_path):
    source = wav_file(tmp_path / 'song.wav', [(1, 1000), (2, 10000)])
    info = audio.prepare_clip(source, tmp_path / '02.wav', 24, 36, 2)
    assert info['keep_frames'] == 12 and info['padding_seconds'] == 0
    with wave.open(str(tmp_path / '02.wav'), 'rb') as clip:
        values = array('h', clip.readframes(32000))
        assert max(values) > 6000  # 必须来自原曲第 1 秒，而不是从原曲开头切。
        clip.setpos(60000)
        assert max(array('h', clip.readframes(1000))) > 6000  # 驱动时长跨过保留区间，不提前静音。


def test_long_draft_is_split_on_frame_grid():
    from app.audio_workflow import plan_draft
    result = plan_draft([{'start_ms': 0, 'end_ms': 115500, 'scene': '舞台'}], 115500, 12, [{'frame': 280}])
    assert result[0]['end_frame'] == 280
    assert result[-1]['end_frame'] == 2772
    assert all(b['start_frame'] == a['end_frame'] for a, b in zip(result, result[1:]))
    assert all(s['end_frame'] - s['start_frame'] <= 288 for s in result)


def run(scheduler):
    scheduler.run_once(); scheduler._wait_in_flight()


def test_audio_prepare_generate_and_original_song_render(client, scheduler, tmp_path, cover_asset_id):
    source = wav_file(tmp_path / 'original.wav', [(2.125, 10000)])
    original_bytes = source.read_bytes()
    project = client.post('/api/v1/projects', json={'name': '音乐 MV', 'cover_asset_id': cover_asset_id}).json()
    source_asset = client.post('/api/v1/assets', files={'file': ('原曲.wav', original_bytes, 'audio/wav')}).json()
    task = client.post(f"/api/v1/projects/{project['id']}/tasks", json={
        'name': '帧时间轴', 'reference_audio_asset_id': source_asset['id'], 'prompt': '演唱'}).json()
    tid = task['id']
    client.post(f'/api/v1/tasks/{tid}/analysis?window_seconds=0.05'); run(scheduler)
    result = client.get(f'/api/v1/tasks/{tid}/analysis-revisions').json()[0]['result']
    assert result['total_frames'] == 51
    assert result['source_checksum'] == source_asset['checksum']
    client.post(f'/api/v1/tasks/{tid}/storyboard'); run(scheduler)
    storyboard = client.get(f'/api/v1/tasks/{tid}/storyboard-revisions').json()[0]
    assert storyboard['shots'][-1]['end_frame'] == 51
    client.patch(f"/api/v1/storyboard-revisions/{storyboard['id']}", json={'revision': storyboard['revision'], 'status': 'confirmed'})
    job = client.post(f'/api/v1/tasks/{tid}/audio-preparations').json()
    run(scheduler)
    manifest = client.get(f"/api/v1/jobs/{job['job_id']}/audio-manifest")
    assert manifest.status_code == 200
    assert len(manifest.json()['clips']) == len(storyboard['shots'])
    shots = client.get(f'/api/v1/tasks/{tid}/storyboard-revisions').json()[0]['shots']
    prepared_ids = [s['drive_audio_asset_id'] for s in shots]
    assert all(prepared_ids)
    for shot in shots:
        assert client.delete('/api/v1/assets/' + shot['drive_audio_asset_id']).status_code == 409
        client.post(f"/api/v1/shots/{shot['id']}/generation-runs"); run(scheduler)
    shots = client.get(f'/api/v1/tasks/{tid}/storyboard-revisions').json()[0]['shots']
    assert [s['drive_audio_asset_id'] for s in shots] == prepared_ids
    timeline = []
    for shot in shots:
        output = shot['outputs'][0]
        assert output['actual_info']['generation_request']['audio'] == 'forced'
        assert output['actual_info']['audio_preparation']['source_asset_id'] == source_asset['id']
        timeline.append({'shot_output_id': output['id'], 'start_ms': shot['start_ms'], 'end_ms': shot['end_ms'],
                         'start_frame': shot['start_frame'], 'end_frame': shot['end_frame']})
    client.post(f'/api/v1/tasks/{tid}/lyrics', json={'text': '连续原声'}); run(scheduler)
    composition = client.post(f'/api/v1/tasks/{tid}/composition-revisions', json={
        'timeline': timeline, 'subtitle_style': {'enabled': True}, 'output_spec': {'width': 160, 'height': 90, 'fps': 24}}).json()
    client.post(f'/api/v1/tasks/{tid}/renders', json={'composition_revision_id': composition['id']}); run(scheduler)
    render = client.get(f'/api/v1/tasks/{tid}/renders').json()[0]
    assert render['status'] == 'succeeded', render['error']
    assert render['specs']['frame_count'] == 51
    report = client.get(f"/api/v1/renders/{render['id']}/manifest").json()
    assert report['decode_check'] and report['segment_audio_discarded']
    assert report['source_checksum'] == hashlib.sha256(original_bytes).hexdigest()
    render_dir = client.app.state.settings.data_dir / 'renders' / render['id']
    def audio_hash(path):
        return subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-map','0:a:0','-c','copy','-f','hash','-hash','sha256','-'])
    assert audio_hash(render_dir / 'base.mp4') == audio_hash(render_dir / 'final.mp4')  # 字幕不重编码 AAC。
    expected = tmp_path / 'expected.m4a'
    subprocess.run(['ffmpeg','-v','error','-i',str(source),'-map','0:a:0','-c:a','aac','-t','2.125',str(expected)], check=True)
    assert audio_hash(expected) == audio_hash(render_dir / 'final.mp4')  # 成片整轨来自原曲，而非片段音频拼接。
    # 缺失画面区间不允许悄悄把后续画面提前。
    bad = client.post(f'/api/v1/tasks/{tid}/composition-revisions', json={
        'timeline': timeline[1:], 'output_spec': {'width': 160, 'height': 90}}).json()
    client.post(f'/api/v1/tasks/{tid}/renders', json={'composition_revision_id': bad['id']}); run(scheduler)
    failed = client.get(f'/api/v1/tasks/{tid}/renders').json()[0]
    assert failed['status'] == 'failed' and '空隙或重叠' in failed['error']
    # 修改帧边界后，已准备驱动音频失效。
    first = shots[0]
    changed = client.patch(f"/api/v1/shots/{first['id']}", json={
        'revision': first['revision'], 'start_frame': 0, 'end_frame': first['end_frame'] - 1}).json()
    assert changed['drive_audio_asset_id'] is None


def test_audio_schema_migration_preserves_legacy_shots(tmp_path):
    import os
    import sys
    import sqlite3
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, 'H3MAKER_DATA_DIR': str(tmp_path / 'legacy')}
    def migrate(*args):
        subprocess.run([sys.executable, '-m', 'alembic', *args], cwd=backend, env=env,
                       capture_output=True, text=True, check=True)
    migrate('upgrade', 'd8f1a2b3c4d5')
    database = tmp_path / 'legacy' / 'app.db'
    with sqlite3.connect(database) as db:
        for table, overrides in [
            ('projects', {'id': 'p', 'name': 'old'}),
            ('tasks', {'id': 't', 'project_id': 'p', 'name': 'old'}),
            ('storyboard_revisions', {'id': 'sb', 'task_id': 't'}),
            ('shots', {'id': 's', 'storyboard_revision_id': 'sb', 'seq': 1, 'start_ms': 0, 'end_ms': 11500, 'target_duration_ms': 11500}),
        ]:
            values = dict(overrides)
            for _, name, kind, required, default, _ in db.execute(f'PRAGMA table_info({table})'):
                if required and default is None and name not in values:
                    values[name] = 1 if 'INT' in kind else ('{}' if 'JSON' in kind else '2026-12-18' if 'DATE' in kind else '')
            db.execute(f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join('?' for _ in values)})", list(values.values()))
    migrate('upgrade', 'head')
    with sqlite3.connect(database) as db:
        row = db.execute('SELECT end_ms, start_frame, drive_audio_asset_id, audio_preparation FROM shots WHERE id="s"').fetchone()
        assert row == (11500, None, None, '{}')
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    migrate('downgrade', 'd8f1a2b3c4d5')
    migrate('upgrade', 'head')


def test_analysis_stays_local_when_mock_is_default(client, scheduler, tmp_path, cover_asset_id):
    client.post('/api/v1/providers', json={'capability': 'audio_analysis', 'adapter_type': 'mock_audio_analysis',
                                          'name': '模拟语义分析', 'config': {}, 'is_default': True})
    source = wav_file(tmp_path / 'song.wav', [(1, 12000)])
    asset = client.post('/api/v1/assets', files={'file': ('song.wav', source.read_bytes(), 'audio/wav')}).json()
    project = client.post('/api/v1/projects', json={'name': 'local', 'cover_asset_id': cover_asset_id}).json()
    task = client.post(f"/api/v1/projects/{project['id']}/tasks", json={'name': 'local', 'reference_audio_asset_id': asset['id']}).json()
    client.post(f"/api/v1/tasks/{task['id']}/analysis"); run(scheduler)
    analysis = client.get(f"/api/v1/tasks/{task['id']}/analysis-revisions").json()[0]
    assert analysis['provider_config_snapshot']['adapter_type'] == 'local_audio'
    assert analysis['result']['decode_check']['passed']
    assert analysis['result']['volume']['points']
