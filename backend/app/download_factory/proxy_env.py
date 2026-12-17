"""进程内的代理兼容处理；不读取凭据文件，不修改 shell 或系统配置。"""
from __future__ import annotations

import os
from collections.abc import MutableMapping


def prepare_proxy_environment(env: MutableMapping[str, str] | None = None) -> None:
    env = os.environ if env is None else env
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
        value = env.get(key, '')
        if value[:8].lower() == 'socks://':
            # 只替换协议，地址、端口、用户信息等其余字节保持不变，也不打印。
            env[key] = 'socks5://' + value[8:]
    # Gradio 的本机健康检查及浏览器回调不能经过外部代理。
    bypass = []
    for value in (env.get('NO_PROXY', ''), env.get('no_proxy', ''), '127.0.0.1,localhost,::1'):
        for host in value.split(','):
            host = host.strip()
            if host and host not in bypass:
                bypass.append(host)
    env['NO_PROXY'] = env['no_proxy'] = ','.join(bypass)
