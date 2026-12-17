"""本地 FFmpeg/Python 歌曲信息及音量分析，不推断歌词或节拍。"""
from pathlib import Path
import shutil

from ..audio_processing import analyze_audio
from .base import Capability, ProviderError
from .registry import register_adapter


@register_adapter(Capability.audio_analysis, 'local_audio')
class LocalAudioProvider:
    adapter_type = 'local_audio'

    def __init__(self, config):
        self.config = config

    def validate_config(self, config):
        window = config.get('window_seconds', .25)
        if not isinstance(window, (int, float)) or not .02 <= window <= 2:
            raise ProviderError('音量窗口必须在 0.02–2 秒之间')

    def capabilities(self):
        return {'local': True, 'volume_only': True, 'timeline_fps': 24}

    def health_check(self):
        missing = [tool for tool in ('ffmpeg', 'ffprobe') if not shutil.which(tool)]
        return {'ok': not missing, 'message': '缺少：' + ', '.join(missing) if missing else '本地音频处理可用'}

    def analyze(self, audio_path, request):
        return analyze_audio(Path(audio_path), Path(request['workdir']),
                             window_seconds=request.get('window_seconds', self.config.get('window_seconds', .25)),
                             cancel_check=request.get('cancel_check', lambda: False))
