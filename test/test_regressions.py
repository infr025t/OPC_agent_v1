"""Offline regression suite: python -m unittest discover -s test -p 'test_*.py'."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ['OPENAI_API_KEY'] = ''
os.environ['DEEPSEEK_API_KEY'] = ''
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

import main
from core.events import SessionBus
from core.workspace import Workspace
from support_client import TestClient

PROFILE = dict(school='浙江大学', major='计算机', province='浙江省', city='杭州市',
               district='西湖区', direction='校园咖啡', background='三人创业团队')


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.root_patch = patch('core.workspace.ROOT', self.root)
        self.root_patch.start()
        main.SESSIONS.clear()
        main.BUS.sessions.clear()

    def tearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    def test_path_boundary_and_session_id(self):
        ws = Workspace('a' * 10)
        for path in ('../aaaaaaaaaab/private.txt', '../private.txt', str(self.root / 'private.txt')):
            with self.assertRaises(ValueError):
                ws.resolve(path)
        with self.assertRaises(ValueError):
            Workspace('../escape')
        ws.write_file('code/hello.txt', 'hello')
        self.assertEqual(ws.read_file('code/hello.txt'), 'hello')

    def test_unknown_session_does_not_create_workspace(self):
        with TestClient(main.app) as client:
            self.assertEqual(client.get('/api/session/fffffffffe').status_code, 404)
            self.assertEqual(client.get('/api/session/invalid').status_code, 400)
        self.assertEqual([p for p in self.root.iterdir() if p.is_dir()], [])

    def test_profile_rejects_whitespace(self):
        with TestClient(main.app) as client:
            sid = client.post('/api/session').json()['sid']
            response = client.post(f'/api/session/{sid}/profile', json={**PROFILE, 'school': '  '})
            self.assertEqual(response.status_code, 422)

    def test_logs_restore_feedback_and_ignore_partial_line(self):
        logs = self.root / 'logs'
        bus = SessionBus('test', logs)
        event = bus.emit('marketing', 'feedback', 'ready', target='assistant')
        with (logs / 'marketing.log').open('a', encoding='utf-8') as f:
            f.write('{broken\n')
        restored = SessionBus('test', logs)
        self.assertEqual(restored.history('assistant'), [event])
        self.assertEqual(restored.history('marketing'), [event])

    def test_websocket_disconnect_unsubscribes(self):
        with TestClient(main.app) as client:
            sid = client.post('/api/session').json()['sid']
            with client.websocket_connect(f'/ws/{sid}') as ws:
                ws.send_text('ping')
            self.assertEqual(len(main.SESSIONS[sid].bus.subscribers), 0)

    def test_latest_profile_wins_even_with_concurrent_saves(self):
        async def scenario():
            sess = main.get_session('a' * 10, create=True)
            entered = asyncio.Event()
            async def analyze(profile, *args, **kwargs):
                if profile['direction'] == 'old':
                    entered.set()
                    await asyncio.Event().wait()
                return {'demand': {'fit_score': 80, 'direction': profile['direction']}}
            with patch('main.analyze_profile', analyze):
                await main.save_profile(sess.sid, main.ProfileIn(**{**PROFILE, 'direction': 'old'}))
                await asyncio.wait_for(entered.wait(), 3)
                await asyncio.gather(*[
                    main.save_profile(sess.sid, main.ProfileIn(**{**PROFILE, 'direction': direction}))
                    for direction in ('middle', 'latest')
                ])
                self.assertTrue(sess.analyzing)
                self.assertIsNone(sess.analysis)
                await asyncio.wait_for(sess.analysis_task, 3)
                self.assertEqual(sess.analysis['demand']['direction'], 'latest')
                self.assertFalse(sess.analyzing)
                self.assertEqual(sess.ws.load_analysis(), sess.analysis)
        asyncio.run(scenario())

    def test_analysis_failure_is_visible(self):
        async def scenario():
            sess = main.get_session('b' * 10, create=True)
            async def fail(*args, **kwargs):
                raise RuntimeError('test failure')
            with patch('main.analyze_profile', fail):
                await main.save_profile(sess.sid, main.ProfileIn(**PROFILE))
                await sess.analysis_task
                self.assertFalse(sess.analyzing)
                self.assertTrue((await main.get_analysis(sess.sid))['analysis_error'])
        asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
