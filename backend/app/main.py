"""백엔드 실행 진입점 (PRD §5.2).

1. 부모(Electron main)가 표준입력 첫 줄로 256비트 프로세스 토큰을 넘긴다(명령줄·환경변수에 두지 않음).
2. 127.0.0.1의 OS 할당 포트에 바인딩한다. 0.0.0.0을 쓰지 않는다.
3. 준비되면 표준출력으로 `DA_READY <port>` 한 줄만 출력한다.
"""
from __future__ import annotations

import asyncio
import socket
import sys

import uvicorn

from . import logs
from .api.app import create_app
from .config import load_settings


def main() -> None:
    token = sys.stdin.readline().strip()
    if len(token) < 43:
        print("DA_FATAL token", flush=True)
        sys.exit(2)
    settings = load_settings()
    logs.setup(settings.data_dir)
    logs.watch_crash(settings.data_dir)
    # 모델 확인·로딩은 준비 신호 뒤 뒤 스레드에서(처음 실행 때 4.4GB 확인값 계산이 데스크톱의 시작 대기 시간을 넘지 않게)
    app = create_app(settings, token, background_model=True)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    config = uvicorn.Config(app, log_level="warning", access_log=False, lifespan="off")
    server = uvicorn.Server(config)

    async def run():
        serve = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started:
            await asyncio.sleep(0.02)
        print(f"DA_READY {port}", flush=True)
        await serve

    asyncio.run(run())


if __name__ == "__main__":
    main()
