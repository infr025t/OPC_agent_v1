"""Isolated UI preview: never connects to or sends messages through WeChat."""
import os
import sys
import tempfile
from pathlib import Path

os.environ['OPENAI_API_KEY'] = ''
os.environ['DEEPSEEK_API_KEY'] = ''
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import uvicorn
import main
import core.workspace
from core.customer_service import CustomerServiceAgent, SupportConfig, ReplyRule


class PreviewDesktop:
    def __init__(self):
        self.reads = 0

    def snapshot(self, target):
        self.reads += 1
        rows = [{'id': 'history', 'text': '这是一条演示历史消息', 'incoming': True}]
        if self.reads >= 3:
            rows.append({'id': 'new', 'text': '请问营业时间是什么？', 'incoming': True})
        return {'window': 1, 'messages': rows}

    def send(self, *args):
        pass  # Simulation only.


class PreviewCoordinator:
    owner = None

    async def call(self, fn, *args):
        return fn(*args)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        core.workspace.ROOT = Path(temp)
        sess = main.get_session('eeeeeeeeee', create=True)
        sess.profile = dict(school='演示学校', major='设计', province='浙江', city='杭州', district='西湖',
                            direction='客服演示（模拟消息，不连接微信）', background='本地交互测试')
        sess.ws.save_profile(sess.profile)
        sess.customer = CustomerServiceAgent(sess, PreviewDesktop(), PreviewCoordinator())
        sess.customer.config = SupportConfig(target='演示客户', rules=[ReplyRule(keyword='营业时间', reply='您好，营业时间为每天9:00至18:00。')])
        sess.customer.store.save(sess.customer.config)
        print('Preview: http://127.0.0.1:8011/?sid=eeeeeeeeee', flush=True)
        uvicorn.run(main.app, host='127.0.0.1', port=8011, log_level='error')
