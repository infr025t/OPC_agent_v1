"""助理 Agent：拆解目标、排计划、跟进进度、提醒关键节点，并可调度其他 Agent。"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from core.ics import build_ics

from .base import BaseAgent

POS_SYSTEM = (
    "你是创业咨询顾问。根据用户提供的创业方向、背景与本地分析数据，用一句话给出清晰的"
    "市场定位（目标人群 + 核心价值 + 差异化），不超过 50 字，直接输出定位语句。"
)

ADVISOR_SYSTEM = (
    "你是大学生创业导师助理。回答要简洁、可执行，用要点列出。结合用户背景给出针对性建议。"
)


class AssistantAgent(BaseAgent):
    key = "assistant"
    name = "助理 Agent"
    description = "拆解目标、排计划、跟进进度、提醒关键节点，并可调度其他 Agent"

    # ------------------------------------------------------------------
    async def run(self, instruction: str = "") -> None:
        """助理入口：根据用户指令分发到具体能力。"""
        text = instruction or ""
        self.log("step", f"🗣️ 助理收到指令：{text or '（无，进入待命）'}")
        await self.pace(0.3)
        if any(k in text for k in ("计划", "拆解", "节点", "日历", "安排", "规划")):
            await self.run_plan(instruction)
        elif any(k in text for k in ("营销", "文案", "素材", "宣传", "推广", "引流")):
            self.log("step", "🔀 助理判断：需要营销支持，正在调用营销 Agent…")
            ok, msg = self.session.spawn("marketing", text)
            self.log("info" if ok else "warn", msg)
        elif any(k in text for k in ("开发", "代码", "网站", "小程序", "App", "程序", "Demo", "demo", "MVP", "mvp")):
            self.log("step", "🔀 助理判断：需要开发支持，正在调用开发 Agent…")
            ok, msg = self.session.spawn("developer", text)
            self.log("info" if ok else "warn", msg)
        else:
            await self._advise(text)

    async def _advise(self, text: str) -> None:
        if not text:
            self.log(
                "info",
                "💬 我是你的创业助理。你可以：①让我制定计划 ②让我派发营销任务 ③让我派发开发任务。\n"
                "   （例如输入：帮我制定计划 / 派发营销任务 / 派发开发任务）",
            )
            return
        p = self.profile
        user = (
            f"创业方向：{p.get('direction')}\n背景：{p.get('background')}\n"
            f"学校：{p.get('school')}｜专业：{p.get('major')}\n"
            f"所在地：{p.get('province')}{p.get('city')}{p.get('district')}\n\n用户问题：{text}"
        )
        advice = await self.think(ADVISOR_SYSTEM, user, temperature=0.6, max_tokens=3000)
        if advice:
            self.log("info", f"💬 助理建议：\n{advice}")
        else:
            self.log(
                "info",
                "💬 建议先从「制定计划」开始：让我帮你拆解目标、排定阶段计划并生成日历提醒。\n"
                "   （也可以直接说：派发营销任务 / 派发开发任务）",
            )

    # ------------------------------------------------------------------
    async def run_plan(self, instruction: str = "") -> None:
        p = self.profile
        direction = p.get("direction") or "创业项目"
        school = p.get("school") or "所在高校"
        city = p.get("city") or "本地"
        self.log("step", f"📋 开始为「{direction}」制定创业执行计划")

        # 1. 拆解目标
        self.log("step", "🧩 第一步：拆解目标，把大目标分解为 5 个可执行阶段…")
        await self.pace()
        positioning: Optional[str] = None
        if self.session.llm.available:
            positioning = await self.think(
                POS_SYSTEM,
                f"创业方向：{direction}\n背景：{p.get('background')}\n"
                f"所在地：{city}，学校：{school}\n分析摘要：{(self.analysis or {}).get('summary', '')}",
                temperature=0.5,
                max_tokens=2500,
            )
        if not positioning:
            positioning = (
                f"面向 {school} 周边及 {city} 本地的目标人群提供「{direction}」相关产品/服务，"
                f"主打便捷、品质与校园价格"
            )

        today = date.today()
        phases = [
            {"name": "市场调研与定位", "start": 0, "end": 14, "owner": "助理 + 营销", "deliver": "调研报告、用户画像、定位一句话"},
            {"name": "产品/服务 MVP 搭建", "start": 7, "end": 30, "owner": "开发", "deliver": "可演示原型/代码、README"},
            {"name": "营销预热与冷启动", "start": 21, "end": 45, "owner": "营销", "deliver": "全套文案与素材、渠道计划"},
            {"name": "上线试运营", "start": 40, "end": 60, "owner": "助理", "deliver": "正式上线、首批种子用户"},
            {"name": "复盘与迭代", "start": 60, "end": 90, "owner": "助理", "deliver": "数据复盘、V2 迭代计划"},
        ]

        # 2. 排计划
        self.log("step", "📅 第二步：排定各阶段时间线与负责人…")
        await self.pace(0.4)
        for i, ph in enumerate(phases):
            start = today + timedelta(days=ph["start"])
            end = today + timedelta(days=ph["end"])
            ph["start_date"] = start.isoformat()
            ph["end_date"] = end.isoformat()
            ph["status"] = "进行中" if i == 0 else "未开始"
            self.log(
                "step",
                f"  · 阶段 {i + 1}｜{ph['name']}（{start:%m-%d} ~ {end:%m-%d}）｜负责人：{ph['owner']}｜交付：{ph['deliver']}",
            )
            await self.pace(0.3)

        # 3. 关键节点
        self.log("step", "🗓️ 第三步：提取关键节点并生成日历提醒文件…")
        await self.pace(0.4)
        nodes: List[Dict[str, Any]] = [
            {"title": f"立项：{direction}", "date": (today + timedelta(days=0)).isoformat(), "desc": "完成立项，确认团队分工与预算"},
            {"title": "完成市场调研与定位", "date": (today + timedelta(days=14)).isoformat(), "desc": "输出调研报告、用户画像与定位一句话"},
            {"title": "启动营销预热", "date": (today + timedelta(days=21)).isoformat(), "desc": "发布首批文案素材，建立社群与账号矩阵"},
            {"title": "MVP 搭建完成", "date": (today + timedelta(days=30)).isoformat(), "desc": "可演示原型/代码完成，邀请种子用户内测"},
            {"title": "正式上线试运营", "date": (today + timedelta(days=60)).isoformat(), "desc": "正式对外运营，跟踪首批转化数据"},
            {"title": "首轮复盘与迭代", "date": (today + timedelta(days=90)).isoformat(), "desc": "复盘数据，制定 V2 迭代计划"},
        ]
        for n in nodes:
            self.log("step", f"  ⏰ {n['date']}｜{n['title']}")
            await self.pace(0.2)

        # 4. 写入工作区
        plan = {
            "direction": direction,
            "positioning": positioning,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "phases": phases,
            "nodes": nodes,
            "milestones": {
                "plan": True,
                "marketing": {"runs": 0, "last": None},
                "developer": {"runs": 0, "last": None},
            },
            "progress": 0,
            "progress_basis": "任务必须经过实际检查与人工验收，才计入完成进度",
        }
        self.ws.save_plan(plan)
        self.ws.write_file("plan.md", self._plan_md(plan, p))
        self.ws.write_file("calendar/key_nodes.ics", build_ics(nodes, title=f"{direction} 关键节点"))
        self.log("info", "📁 计划已写入工作区：plan.md / plan.json / calendar/key_nodes.ics", {"files": ["plan.md", "plan.json", "calendar/key_nodes.ics"]})
        await self.pace(0.3)
        self.log("done", "🎉 计划制定完成！在「关键节点」页可下载 .ics 日历文件，导入手机/电脑日历后自动提醒")

    # ------------------------------------------------------------------
    def absorb_feedback(self, agent_key: str) -> None:
        """其他 Agent 完成后：助理更新计划进度并记录。"""
        if hasattr(self.session, 'business'):
            from core.workflow import sync_plan
            sync_plan(self.session.business)
            self.log('info', '已记录任务结果；交付任务需要检查与人工验收，咨询回答不计入计划进度')
            return
        plan = self.ws.load_plan()
        names = {"marketing": "营销 Agent", "developer": "开发 Agent"}
        if not plan:
            self.log("info", f"📥 收到{names.get(agent_key, agent_key)}完成反馈（暂无计划文件）")
            return
        ms = plan.setdefault("milestones", {})
        m = ms.setdefault(agent_key, {"runs": 0, "last": None})
        m["runs"] = m.get("runs", 0) + 1
        m["last"] = datetime.now().isoformat(timespec="seconds")

        # 阶段状态联动
        if agent_key == "developer":
            for ph in plan.get("phases", []):
                if ph["name"] == "产品/服务 MVP 搭建":
                    ph["status"] = "已完成"
        if agent_key == "marketing":
            for ph in plan.get("phases", []):
                if ph["name"] == "营销预热与冷启动":
                    ph["status"] = "已完成"
        if ms.get("developer", {}).get("runs", 0) >= 1 and ms.get("marketing", {}).get("runs", 0) >= 1:
            for ph in plan.get("phases", []):
                if ph["name"] == "上线试运营":
                    ph["status"] = "进行中"

        plan["progress"] = 0
        plan['progress_basis'] = '尚未完成人工验收'
        plan["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.ws.save_plan(plan)
        self.ws.write_file("plan.md", self._plan_md(plan, self.profile))
        self.log("step", f"📈 助理已同步计划进度：{plan['progress']}%")
        if plan["progress"] >= 100:
            self.log("done", "🎉 全部关键里程碑达成！进入复盘迭代阶段，建议下载最新日历文件")

    # ------------------------------------------------------------------
    def _plan_md(self, plan: Dict[str, Any], profile: Dict[str, Any]) -> str:
        lines = [
            f"# {plan['direction']} · 创业执行计划",
            "",
            f"> 定位：{plan['positioning']}",
            f"> 制定时间：{plan.get('updated_at', '')}",
            f"> 当前进度：{plan.get('progress', 0)}%",
            "",
            "## 阶段计划",
            "",
            "| 阶段 | 时间 | 负责人 | 交付物 | 状态 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for ph in plan.get("phases", []):
            lines.append(
                f"| {ph['name']} | {ph['start_date']} ~ {ph['end_date']} | {ph['owner']} | {ph['deliver']} | {ph.get('status', '未开始')} |"
            )
        lines += ["", "## 关键节点（已生成日历提醒）", ""]
        for n in plan.get("nodes", []):
            lines.append(f"- {n['date']} · **{n['title']}**：{n['desc']}")
        lines += [
            "",
            "## 执行要点",
            "",
            f"1. 依托 {profile.get('school')} 的校园资源完成冷启动，前两周聚焦用户访谈与需求验证",
            f"2. MVP 阶段只做核心功能，避免过度开发；营销 Agent 产出的素材从第 3 周开始投放",
            "3. 每个关键节点前一日日历会自动提醒，节点当天进行复盘并更新本计划",
            "",
            "## 提醒说明",
            "",
            "- 关键节点已生成 `calendar/key_nodes.ics`，可在「关键节点」页下载并导入手机日历（自动提前 1 天提醒）",
        ]
        if profile.get('strengths'):
            lines += ['', '## 个人特长与任务分工', '', profile['strengths'], '',
                      '仅将与当前方向相关的特长用于分工；先完成小任务验证能力和工作量，缺少的能力通过学习或合作补齐。']
            lines += ['- ' + item for item in (self.analysis or {}).get('personal', {}).get('suggestions', [])]
        return "\n".join(lines) + "\n"
