"""Personal strengths persist and affect analysis/planning without live AI or desktop actions."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ['OPENAI_API_KEY'] = ''
os.environ['DEEPSEEK_API_KEY'] = ''
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import main
from core.analysis import analyze_profile, _analysis_prompt, _collect_facts
from core.business_api import model
from agents.base import BaseAgent
from agents.assistant import AssistantAgent

PROFILE = dict(school='浙江大学', major='计算机', province='浙江省', city='杭州',
               district='西湖', direction='校园咖啡', background='个人创业项目')


class ProfileStrengthsTests(unittest.TestCase):
    def test_old_profiles_and_length_validation(self):
        self.assertEqual(main.ProfileIn(**PROFILE).strengths, '')
        self.assertEqual(main.ProfileIn(**PROFILE, strengths=' 摄影 ').strengths, '摄影')
        with self.assertRaises(ValueError):
            main.ProfileIn(**PROFILE, strengths='x'*2001)

    def test_save_reanalyze_and_reload(self):
        async def scenario():
            sid = 'f' * 10
            async def offline_analysis(profile, *args, **kwargs):
                return await analyze_profile(profile)
            with tempfile.TemporaryDirectory() as temp, patch('core.workspace.ROOT', Path(temp)):
                session = main.get_session(sid, create=True)
                try:
                    for strengths in ('摄影、剪辑', 'Python 开发', ''):
                        with patch('main.analyze_profile', new=offline_analysis):
                            await main.save_profile(sid, main.ProfileIn(**PROFILE, strengths=strengths))
                            await session.analysis_task
                        self.assertEqual(session.ws.load_profile()['strengths'], strengths)
                        self.assertEqual(session.analysis['personal']['strengths'], strengths)
                        main.SESSIONS.pop(sid)
                        session = main.get_session(sid)
                        self.assertEqual(session.profile['strengths'], strengths)
                finally:
                    main.SESSIONS.pop(sid, None)
                    main.BUS.sessions.pop(sid, None)
        asyncio.run(scenario())

    def test_offline_recommendations_change_without_market_score_bonus(self):
        async def scenario():
            old = await analyze_profile(PROFILE)
            creative = await analyze_profile(PROFILE | {'strengths': '摄影与剪辑'})
            technical = await analyze_profile(PROFILE | {'strengths': 'Python 编程'})
            self.assertEqual(old['personal']['suggestions'], [])
            self.assertIn('内容任务', creative['suggestions'][0])
            self.assertIn('技术任务', technical['suggestions'][0])
            self.assertEqual(old['demand']['fit_score'], creative['demand']['fit_score'])
            self.assertEqual(old['demand']['fit_score'], technical['demand']['fit_score'])
        asyncio.run(scenario())

    def test_ai_inputs_include_strengths_for_analysis_agents_and_business(self):
        async def scenario():
            profile = PROFILE | {'strengths': '擅长摄影，有社团运营经验'}
            prompt = _analysis_prompt(profile, _collect_facts(profile))
            self.assertIn(profile['strengths'], prompt)
            llm = SimpleNamespace(available=True, chat=AsyncMock(return_value='合成回复'))
            session = SimpleNamespace(profile=profile, llm=llm, bus=None, ws=None, analysis=None)
            agent = BaseAgent(session)
            await agent.think('合成任务', '合成要求')
            self.assertIn(profile['strengths'], llm.chat.call_args.args[1])
            session.business = object()
            await model(session, '经营规划', '合成目标')
            self.assertIn(profile['strengths'], llm.chat.call_args.args[1])
            plan = AssistantAgent(session)._plan_md({'direction':'咖啡', 'positioning':'试点'}, profile)
            self.assertIn(profile['strengths'], plan)
        asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
