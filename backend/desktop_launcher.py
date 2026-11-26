"""Windows double-click entry point using only the Python standard library."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def launch(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description='启动 OPC 项目')
    parser.add_argument('--no-browser', action='store_true', help='不自动打开浏览器')
    parser.add_argument('--no-pause', action='store_true', help='完成后不等待回车')
    options = parser.parse_args(argv)
    project_dir = Path(__file__).resolve().parent.parent
    script = project_dir / 'start_project.ps1'
    code = 1
    try:
        if not script.is_file():
            raise FileNotFoundError('未找到 start_project.ps1，请保留完整项目目录。')
        command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)]
        if not options.no_browser:
            command.append('-OpenBrowser')
        print('正在使用项目运行环境启动 OPC…', flush=True)
        code = subprocess.run(command, cwd=project_dir).returncode
        if code:
            print('启动失败，请查看上方错误信息。', flush=True)
    except OSError as exc:
        print(f'无法启动项目：{exc}', flush=True)
    except KeyboardInterrupt:
        print('\n启动已取消。', flush=True)
        return 130
    if not options.no_pause:
        try:
            prompt = '按回车关闭窗口（后台服务继续运行）…' if code == 0 else '按回车关闭窗口…'
            input(prompt)
        except (EOFError, OSError, RuntimeError, KeyboardInterrupt):
            pass
    return code
