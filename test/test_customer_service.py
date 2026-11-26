import asyncio
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ['OPENAI_API_KEY'] = ''
os.environ['DEEPSEEK_API_KEY'] = ''
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

import main
from support_client import TestClient
from core.customer_service import CancellationGate, CustomerServiceAgent, SupportConfig, ReplyRule, SupportStore
from core.wechat_desktop import DesktopError, NotSentError, WeChatDesktop


class FakeDriver:
    def __init__(self):
        self.rows = [{'id': 'old', 'text': '旧消息', 'incoming': True}]
        self.sent = []
        self.error = None

    def snapshot(self, target):
        if self.error:
            raise DesktopError(self.error)
        return {'window': 10, 'messages': list(self.rows)}

    def send(self, target, text, window, stop):
        if self.error:
            raise DesktopError(self.error)
        if stop.is_set():
            raise DesktopError('已暂停')
        self.sent.append((target, text))


class FakeCoordinator:
    owner = None

    async def call(self, function, *args):
        return function(*args)


class CustomerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root_patch = patch('core.workspace.ROOT', Path(self.temp.name))
        self.root_patch.start()
        self.driver = FakeDriver()
        self.coordinator = FakeCoordinator()
        self.events = []
        self.session = SimpleNamespace(sid='a' * 10, llm=SimpleNamespace(available=False),
                                       bus=SimpleNamespace(emit=lambda *args: self.events.append(args)))
        self.agent = CustomerServiceAgent(self.session, self.driver, self.coordinator)
        self.agent.config = SupportConfig(target='测试客户', rules=[ReplyRule(keyword='时间', reply='每天9点至18点')])

    async def asyncTearDown(self):
        await self.agent.stop()
        self.root_patch.stop()
        self.temp.cleanup()

    async def test_connect_reads_history_without_sending(self):
        await self.agent.connect()
        self.assertTrue(self.agent.connected)
        self.assertEqual(self.agent.store.messages()[0]['status'], 'history')
        self.assertEqual(self.driver.sent, [])

    async def test_draft_and_auto_modes_dedupe_and_ignore_self(self):
        await self.agent.connect()
        self.driver.rows.extend([{'id': 'new', 'text': '营业时间？', 'incoming': True},
                                 {'id': 'self', 'text': '我发的消息', 'incoming': False}])
        await self.agent.tick()
        self.assertEqual(len(self.agent.store.messages()), 2)
        self.assertEqual(self.agent.store.messages()[0]['reply'], '每天9点至18点')
        self.assertEqual(self.driver.sent, [])
        self.agent.mode = 'auto'
        await self.agent.tick()
        self.assertEqual(self.driver.sent, [])
        self.driver.rows.append({'id': 'new2', 'text': '时间', 'incoming': True})
        await self.agent.tick()
        await self.agent.tick()
        self.assertEqual(self.driver.sent, [('测试客户', '每天9点至18点')])
        self.assertEqual(self.agent.store.messages()[0]['status'], 'sent')

    async def test_same_scan_messages_are_merged_into_one_reply(self):
        await self.agent.connect()
        self.agent.mode = 'auto'
        self.driver.rows.extend([
            {'id': 'part-1', 'text': '你好，我想问', 'incoming': True},
            {'id': 'part-2', 'text': '营业时间', 'incoming': True},
        ])
        await self.agent.tick()
        self.assertEqual(self.driver.sent, [('测试客户', '每天9点至18点')])
        newest = self.agent.store.messages()[0]
        self.assertEqual(newest['text'], '你好，我想问 营业时间')
        self.assertEqual(newest['status'], 'sent')

    async def test_ai_reply_uses_context_and_cleans_multiline_markdown(self):
        captured = {}
        async def chat(system, user, **kwargs):
            captured.update(system=system, user=user, kwargs=kwargs)
            return '**您好**\n已收到，请问需要什么帮助？'
        self.session.llm = SimpleNamespace(available=True, chat=chat)
        self.agent.config.use_ai = True
        ident = self.agent.store.insert('prior', '测试客户', '之前的问题', 'sent')
        self.agent.store.update(ident, 'sent', reply='之前的答复')
        answer = await self.agent.reply('123')
        self.assertEqual(answer, '您好 已收到，请问需要什么帮助？')
        self.assertIn('客户：之前的问题', captured['system'])
        self.assertIn('客服：之前的答复', captured['system'])
        self.assertEqual(captured['user'], '123')

    async def test_auto_start_requires_ready_diagnosis(self):
        self.driver.diagnose = lambda target: {'ready': False, 'message': '输入框有草稿'}
        with self.assertRaisesRegex(ValueError, '发送前检查未通过'):
            await self.agent.start('auto')
        self.assertFalse(self.agent.running)
        self.assertIsNone(self.coordinator.owner)

    async def test_readiness_check_never_prepares_reads_messages_or_sends(self):
        self.driver.prepare = lambda target: self.fail('check must not focus or scroll')
        self.driver.snapshot = lambda target: self.fail('check must not change the message baseline')
        self.driver.diagnose = lambda target: {'ready': True, 'send_button':'pending_draft', 'message':'待填写草稿后核验'}
        await self.agent.check_readiness()
        self.assertEqual(self.agent.checks['send_button'], 'pending_draft')
        self.assertFalse(self.agent.connected)
        self.assertFalse(self.agent.running)
        self.assertEqual(self.driver.sent, [])
        self.assertEqual(self.agent.store.messages(), [])
        self.assertIsNone(self.coordinator.owner)

    async def test_fresh_auto_start_replaces_stale_readiness(self):
        self.agent.checks = {'ready': False, 'message':'旧按钮识别失败'}
        self.driver.diagnose = lambda target: {'ready': True, 'send_button':'pending_draft'}
        await self.agent.start('auto')
        self.assertTrue(self.agent.running)
        self.assertTrue(self.agent.checks['ready'])
        self.assertEqual(self.driver.sent, [])

    async def test_config_and_inbox_survive_restart_without_autostart(self):
        await self.agent.save_config(self.agent.config)
        await self.agent.connect()
        restored = CustomerServiceAgent(self.session, self.driver, self.coordinator)
        self.assertEqual(restored.config.target, '测试客户')
        self.assertEqual(len(restored.store.messages()), 1)
        self.assertFalse(restored.running)
        self.assertFalse(restored.connected)

    async def test_disconnect_blocks_start_and_releases_desktop(self):
        self.driver.error = '没有消息控件'
        with self.assertRaises(DesktopError):
            await self.agent.start('auto')
        self.assertFalse(self.agent.running)
        self.assertIsNone(self.coordinator.owner)

    async def test_other_session_cannot_take_desktop(self):
        self.coordinator.owner = 'b' * 10
        with self.assertRaises(ValueError):
            await self.agent.connect()
        self.assertEqual(self.coordinator.owner, 'b' * 10)

    async def test_release_clears_owner_when_driver_close_fails(self):
        self.agent.reserve()
        self.driver.close = lambda: (_ for _ in ()).throw(DesktopError('关闭失败'))
        with self.assertRaisesRegex(DesktopError, '关闭失败'):
            self.agent.release()
        self.assertIsNone(self.coordinator.owner)
        self.driver.close = lambda: None

    async def test_unknown_send_result_is_never_retried(self):
        await self.agent.connect()
        ident = self.agent.store.insert('draft', '测试客户', '问题', 'draft')
        original_send = self.driver.send
        def uncertain(*args):
            original_send(*args)
            raise DesktopError('发送结果未知')
        self.driver.send = uncertain
        with self.assertRaises(DesktopError):
            await self.agent.send_draft(ident, '回复')
        self.assertEqual(self.agent.store.message(ident)['status'], 'uncertain')
        with self.assertRaises(ValueError):
            await self.agent.send_draft(ident, '回复')
        self.assertEqual(len(self.driver.sent), 1)

    async def test_definitely_not_sent_result_remains_a_reviewable_draft(self):
        await self.agent.connect()
        ident = self.agent.store.insert('draft-not-sent', '测试客户', '问题', 'draft')
        self.driver.send = lambda *args: (_ for _ in ()).throw(NotSentError('未点击发送'))
        with self.assertRaises(NotSentError):
            await self.agent.send_draft(ident, '回复')
        row = self.agent.store.message(ident)
        self.assertEqual(row['status'], 'draft')
        self.assertEqual(row['error'], '未点击发送')

    async def test_history_cannot_be_manually_sent(self):
        await self.agent.connect()
        with self.assertRaises(ValueError):
            await self.agent.send_draft(self.agent.store.messages()[0]['id'], '回复')

    async def test_history_can_be_staged_then_sent_after_review(self):
        await self.agent.connect()
        ident = self.agent.store.messages()[0]['id']
        await self.agent.stage_draft(ident, '人工确认后的回复')
        self.assertEqual(self.agent.store.message(ident)['status'], 'draft')
        await self.agent.send_draft(ident, '人工确认后的回复')
        self.assertEqual(self.agent.store.message(ident)['status'], 'sent')
        self.assertEqual(self.driver.sent[-1][1], '人工确认后的回复')

    async def test_uncertain_result_requires_explicit_resolution(self):
        ident = self.agent.store.insert('uncertain-one', '测试客户', '问题', 'uncertain')
        self.agent.store.update(ident, 'uncertain', reply='回复', error='结果未知')
        await self.agent.resolve_uncertain(ident, 'not_sent')
        self.assertEqual(self.agent.store.message(ident)['status'], 'draft')
        ident = self.agent.store.insert('uncertain-two', '测试客户', '另一个问题', 'uncertain')
        self.agent.store.update(ident, 'uncertain', reply='另一个回复', error='结果未知')
        await self.agent.resolve_uncertain(ident, 'sent')
        self.assertEqual(self.agent.store.message(ident)['status'], 'sent')

    async def test_stop_during_generation_prevents_send(self):
        entered, finish = asyncio.Event(), asyncio.Event()
        async def chat(*args, **kwargs):
            entered.set()
            await finish.wait()
            return '模型回复'
        self.agent.config.use_ai = True
        self.session.llm = SimpleNamespace(available=True, chat=chat)
        await self.agent.start('auto')
        self.driver.rows.append({'id': 'question', 'text': '你好', 'incoming': True})
        await asyncio.wait_for(entered.wait(), 1)
        stopping = asyncio.create_task(self.agent.stop())
        await asyncio.sleep(0)
        finish.set()
        await asyncio.wait_for(stopping, 1)
        self.assertEqual(self.driver.sent, [])
        self.assertFalse(self.agent.running)
        self.assertIsNone(self.coordinator.owner)

    async def pause_during_baseline(self, action):
        entered, finish = asyncio.Event(), asyncio.Event()
        baseline = self.agent.baseline

        async def delayed_baseline():
            entered.set()
            await finish.wait()
            await baseline()

        self.agent.baseline = delayed_baseline
        pending = asyncio.create_task(action())
        await asyncio.wait_for(entered.wait(), 1)
        stopping = asyncio.create_task(self.agent.stop())
        await asyncio.sleep(0)
        self.assertTrue(self.agent.stop_event.is_set())
        finish.set()
        with self.assertRaisesRegex(ValueError, '已暂停'):
            await asyncio.wait_for(pending, 1)
        await asyncio.wait_for(stopping, 1)
        self.assertTrue(self.agent.stop_event.is_set())
        self.assertFalse(self.agent.running)
        self.assertIsNone(self.coordinator.owner)
        self.assertEqual(self.driver.sent, [])

    async def test_pause_during_start_baseline_prevents_listening(self):
        await self.pause_during_baseline(lambda: self.agent.start('auto'))
        self.assertIsNone(self.agent.task)

    async def test_pause_during_manual_send_baseline_preserves_draft(self):
        ident = self.agent.store.insert('draft', '测试客户', '问题', 'draft')
        await self.pause_during_baseline(lambda: self.agent.send_draft(ident, '回复'))
        self.assertEqual(self.agent.store.message(ident)['status'], 'draft')

    async def test_pause_during_self_test_baseline_prevents_send(self):
        self.agent.config.target = '文件传输助手'
        await self.pause_during_baseline(self.agent.self_test)
        self.assertFalse(any(row['source'].startswith('self-test:')
                             for row in self.agent.store.messages()))

    async def test_self_test_resumes_only_exact_existing_draft(self):
        self.agent.config.target = '文件传输助手'
        text = '客服接入测试：这是一条由本机客服面板发送的测试文字。'
        ident = self.agent.store.insert('self-test:previous', '文件传输助手',
                                        '手动触发本机接入测试', 'draft')
        self.agent.store.update(ident, 'uncertain', reply=text, error='发送按钮校验失败，内容保留为草稿')
        self.driver.draft_matches = lambda target, expected: expected == text
        def resume(target, expected, window, stop):
            self.assertEqual(expected, text)
            self.driver.sent.append((target, expected))
        self.driver.send_self_test = resume
        await self.agent.self_test()
        self.assertEqual(self.agent.store.message(ident)['status'], 'sent')
        self.assertEqual(len([row for row in self.agent.store.messages()
                              if row['source'].startswith('self-test:')]), 1)

    async def test_message_list_rebuild_stops_instead_of_replaying(self):
        await self.agent.connect()
        self.driver.rows = [{'id': 'recreated', 'text': '旧消息', 'incoming': True}]
        with self.assertRaises(ValueError):
            await self.agent.tick()
        self.assertEqual(self.driver.sent, [])

    async def test_interrupted_send_is_marked_uncertain_on_restart(self):
        ident = self.agent.store.insert('interrupt', '测试客户', '问题', 'sending')
        restored = SupportStore(self.session.sid)
        self.assertEqual(restored.message(ident)['status'], 'uncertain')


class CancellationGateTests(unittest.TestCase):
    def test_pause_and_send_commit_have_a_single_order(self):
        gate = CancellationGate()
        entered = threading.Event()
        release = threading.Event()

        def sending():
            with gate.commit():
                entered.set()
                release.wait(1)
                self.assertFalse(gate.is_set())

        thread = threading.Thread(target=sending)
        thread.start()
        self.assertTrue(entered.wait(1))
        paused = threading.Event()
        pause_thread = threading.Thread(target=lambda: (gate.set(), paused.set()))
        pause_thread.start()
        self.assertFalse(paused.wait(.05))
        release.set()
        thread.join(1)
        pause_thread.join(1)
        self.assertTrue(gate.is_set())


class CustomerAPITests(unittest.TestCase):
    def test_config_connect_and_restore_through_api(self):
        with tempfile.TemporaryDirectory() as temp, patch('core.workspace.ROOT', Path(temp)):
            with TestClient(main.app, base_url='http://localhost:8000', client=('127.0.0.1', 1234)) as client:
                sid = client.post('/api/session').json()['sid']
                session = main.SESSIONS[sid]
                session.customer = CustomerServiceAgent(session, FakeDriver(), FakeCoordinator())
                url = f'/api/session/{sid}/customer'
                headers = {'X-OPC-Desktop': '1', 'Origin': 'http://localhost:5173'}
                config = SupportConfig(target='测试客户').model_dump()
                saved = client.put(url + '/config', json=config, headers=headers)
                self.assertEqual(saved.status_code, 200)
                self.assertEqual(saved.json()['config']['target'], '测试客户')
                self.assertEqual(client.post(url + '/connect', json={}, headers=headers).status_code, 200)
                connected = client.get(url, headers=headers).json()
                self.assertTrue(connected['connected'])
                session.customer.driver.diagnose = lambda target: {'ready':True,'send_button':'pending_draft'}
                checked = client.post(url+'/check',json={},headers=headers)
                self.assertEqual(checked.status_code,200)
                self.assertEqual(checked.json()['checks']['send_button'],'pending_draft')
                ident = connected['messages'][0]['id']
                staged = client.post(url + f'/messages/{ident}/draft', json={'text': '人工回复'}, headers=headers)
                self.assertEqual(staged.status_code, 200)
                self.assertEqual(staged.json()['messages'][0]['status'], 'draft')
                sent = client.post(url + f'/messages/{ident}/send', json={'text': '人工回复'}, headers=headers)
                self.assertEqual(sent.status_code, 200)
                self.assertEqual(sent.json()['messages'][0]['status'], 'sent')
                session.customer = CustomerServiceAgent(session, FakeDriver(), FakeCoordinator())
                restored = client.get(url, headers=headers).json()
                self.assertFalse(restored['connected'])
                self.assertFalse(restored['running'])
                self.assertEqual(len(restored['messages']), 1)
                self.assertEqual(restored['config']['target'], '测试客户')
            main.SESSIONS.pop(sid, None)
            main.BUS.sessions.pop(sid, None)

    def test_desktop_endpoints_reject_remote_and_cross_origin_requests(self):
        with tempfile.TemporaryDirectory() as temp, patch('core.workspace.ROOT',Path(temp)):
            main.SESSIONS.clear();main.BUS.sessions.clear()
            with TestClient(main.app, base_url='http://localhost:8000', client=('127.0.0.1', 1234)) as client:
                sid=client.post('/api/session').json()['sid']
                url = f'/api/session/{sid}/customer'
                self.assertEqual(client.get(url).status_code, 403)
                self.assertEqual(client.get(url, headers={'X-OPC-Desktop': '1', 'Origin': 'https://evil.example'}).status_code, 403)
                self.assertEqual(client.get(url, headers={'X-OPC-Desktop': '1', 'Host': 'evil.example'}).status_code, 403)
            with TestClient(main.app, base_url='http://localhost:8000', client=('192.0.2.1', 1234)) as client:
                self.assertEqual(client.get(url, headers={'X-OPC-Desktop': '1'}).status_code, 403)
            main.SESSIONS.clear();main.BUS.sessions.clear()


class DesktopSendTests(unittest.TestCase):
    def setUp(self):
        self.text = ''
        self.invoked = False
        self.window_id = 10
        self.stop = threading.Event()
        self.edit = SimpleNamespace(get_value=lambda: self.text, set_edit_text=self.set_text)
        self.button = SimpleNamespace(window_text=lambda: '发送(S)', invoke=self.invoke)
        self.window = SimpleNamespace(handle=10, descendants=lambda **kwargs: [self.button])
        self.driver = WeChatDesktop()
        self.driver._chat = lambda target: (self.window, None, self.edit)
        self.driver.snapshot = lambda target: {'window': 10, 'messages': ([{'id': 'out', 'incoming': False, 'outgoing': True, 'text': self.text}] if self.invoked else [])}

    def set_text(self, text):
        self.text = text

    def invoke(self):
        self.invoked = True

    def test_existing_draft_is_preserved(self):
        self.text = '人工未发出的草稿'
        with self.assertRaises(DesktopError):
            self.driver.send('测试客户', '自动回复', 10, self.stop)
        self.assertFalse(self.invoked)
        self.assertEqual(self.text, '人工未发出的草稿')

    def test_changed_window_is_not_sent_to(self):
        with self.assertRaises(DesktopError):
            self.driver.send('测试客户', '自动回复', 99, self.stop)
        self.assertFalse(self.invoked)

    def test_pause_before_button_invocation_prevents_send(self):
        def set_and_stop(text):
            self.text = text
            self.stop.set()
        self.edit.set_edit_text = set_and_stop
        with self.assertRaises(DesktopError):
            self.driver.send('测试客户', '自动回复', 10, self.stop)
        self.assertFalse(self.invoked)

    def test_success_requires_new_outgoing_bubble(self):
        self.driver.send('测试客户', '自动回复', 10, self.stop)
        self.assertTrue(self.invoked)

    def test_unknown_direction_does_not_confirm_delivery(self):
        self.driver.snapshot = lambda target: {'window': 10, 'messages': ([{'id': 'unknown', 'incoming': False, 'text': self.text}] if self.invoked else [])}
        with patch('core.wechat_desktop.time.sleep'), self.assertRaises(DesktopError):
            self.driver.send('测试客户', '自动回复', 10, self.stop)
