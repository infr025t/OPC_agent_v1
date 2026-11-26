"""Run the existing E2E flow on an isolated local server without model calls."""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ['OPENAI_API_KEY'] = ''
os.environ['DEEPSEEK_API_KEY'] = ''
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import uvicorn
import main
import core.workspace

if os.environ.get('OPC_TEST_FAKE_AI') == '1':
    sys.path.insert(0, str(ROOT / 'test'))
    from fake_ai import FakeAI
    main.LLM_CLIENT = FakeAI()


with tempfile.TemporaryDirectory() as temp:
    core.workspace.ROOT = Path(temp)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(main.app, log_level='error'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError('Test server failed to start')
                time.sleep(0.05)
            script=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'test/e2e.mjs'
            result = subprocess.run([os.environ.get('OPC_TEST_NODE','node'), str(script)], cwd=ROOT,
                                    env={**os.environ, 'OPC_TEST_BASE': f'http://127.0.0.1:{port}'}, timeout=120)
        finally:
            server.should_exit = True
            thread.join(timeout=10)
    sys.exit(result.returncode)
