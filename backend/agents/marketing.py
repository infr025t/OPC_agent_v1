"""营销 Agent：写文案、搜集营销素材，写入工作区根目录的 sale/ 文件夹（text / components）。"""
from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, Optional, Tuple

from .base import BaseAgent

MARKETING_SYSTEM = (
    "你是资深校园营销策划，擅长大学生创业项目的文案与素材策划。"
    "输出必须是纯 Markdown 内容（不要额外解释、不要代码块包裹），结构清晰、可直接使用。"
    "没有核实来源的竞品、价格、统计数据只能标为待调研或假设，不能编造出处。"
    "你只生成草稿和策划，不进行真实发布、投放或实地搜集，不能声称已经完成这些行动。"
)

MARKETING_CHAT_SYSTEM = (
    "你是资深校园营销策划专家，用中文回答大学生创业者的营销问题。"
    "回答要简洁、结构化（要点列表），直接给可执行的做法，控制在 300 字以内。"
)

COPY_ITEMS: Tuple[Tuple[str, str, str], ...] = (
    ("小红书种草笔记", "xiaohongshu.md", "小红书笔记：给出3个标题备选+正文（带emoji、分段、话题标签），语气亲切像同学分享"),
    ("微信公众号推文", "wechat.md", "公众号推文：标题+开头钩子+3段正文（痛点-方案-信任）+结尾行动号召"),
    ("朋友圈短文案", "moments.md", "5条朋友圈短文案，每条不超过80字，标注适用场景（上新/活动/种草/招募）"),
    ("短视频脚本(60s)", "video_script.md", "60秒竖屏短视频脚本：分镜表（镜头/画面/台词/时长），含开头3秒钩子与结尾转化"),
    ("海报传单文案", "poster.md", "海报/传单文案：主标题+副标题+3个卖点+行动指令+补充信息（价格/地址/二维码位）"),
)

MATERIAL_ITEMS: Tuple[Tuple[str, str, str], ...] = (
    ("目标人群画像", "persona.md", "目标人群画像：3类人群（学生党/年轻上班族/社区居民）的年龄、特征、痛点、触达方式"),
    ("竞品观察", "competitors.md", "竞品观察：3-5个直接/间接竞品的定位、价格带、优势、可差异化机会"),
    ("渠道与平台建议", "channels.md", "渠道建议：小红书/抖音/公众号/社群/校园地推等渠道的运营打法与发布节奏"),
    ("视觉素材清单", "visual_assets.md", "视觉素材清单：Logo、主视觉、各平台图片尺寸、拍摄清单、配色建议"),
    ("数据与调研参考", "data_refs.md", "数据参考：本地区人口与消费特征数据、行业数据查询渠道、投放预算建议"),
)


class MarketingAgent(BaseAgent):
    key = "marketing"
    name = "营销 Agent"
    description = "撰写营销文案、搜集营销素材，产出到工作区 sale/ 目录"

    async def run(self, instruction: str = "") -> None:
        p = self.profile
        direction = p.get("direction") or "创业项目"
        city = p.get("city") or "本地"
        school = p.get("school") or "所在高校"

        # 咨询类问题 → 模型直接对话解答，不启动产出流水线
        if self.is_question(instruction):
            self.log("step", f"💬 营销 Agent 收到咨询：{instruction}")
            await self._chat_answer(instruction, direction, city, school)
            return

        self.log("step", f"🚀 营销 Agent 启动：为「{direction}」产出全套营销物料")
        self.report(f"收到任务，开始为「{direction}」产出营销物料", progress=5)
        await self.pace()

        # 读取分析结果提炼卖点
        if self.analysis:
            fit = (self.analysis.get("demand") or {}).get("fit_score", 0)
            groups = (self.analysis.get("demand") or {}).get("groups", "")
            self.log("step", f"💡 结合分析报告提炼卖点：本地需求匹配度 {fit}/100，目标人群「{groups}」")
        else:
            self.log("info", "💡 尚未生成分析报告，按用户背景提炼卖点")
        await self.pace()

        # 确保目录结构
        self.log("step", "📂 确认工作区目录：sale/text（文案）与 sale/components（素材）…")
        self.ws.write_file("sale/text/README.md", self._text_readme(direction))
        self.ws.write_file("sale/components/README.md", self._components_readme(direction))
        await self.pace(0.5)

        # 文案（模型并行生成，按完成顺序落盘）
        self.log("step", "✍️ 开始撰写营销文案（5 篇，并行生成中…）")
        copy_results = await asyncio.gather(
            *[self._make_content(name, spec, direction, city, school, instruction) for name, _, spec in COPY_ITEMS],
            return_exceptions=True,
        )
        for idx, ((name, filename, _spec), content) in enumerate(zip(COPY_ITEMS, copy_results)):
            if isinstance(content, BaseException) or not content:
                if self.session.llm.available:
                    raise RuntimeError('营销文案生成失败，未完成交付')
                content = self._template(name, direction, city, school)
            content = self._clean_md(content)
            rel = f"sale/text/{filename}"
            self.ws.write_file(rel, content)
            self.log("info", f"✅ 文案已写入 {rel}", {"file": rel, "kind": "copy"})
            self.report(f"进度反馈：文案 {idx + 1}/{len(COPY_ITEMS)} 完成（{rel}）", progress=10 + (idx + 1) * 8)
            await self.pace(0.3)
        self.report(f"文案完成：{len(COPY_ITEMS)} 篇文案已写入 sale/text/", progress=50)

        # 素材（模型并行生成，按完成顺序落盘）
        self.log("step", "🧩 开始搜集营销素材（5 份，并行生成中…）")
        mat_results = await asyncio.gather(
            *[self._make_content(name, spec, direction, city, school, instruction) for name, _, spec in MATERIAL_ITEMS],
            return_exceptions=True,
        )
        for idx, ((name, filename, _spec), content) in enumerate(zip(MATERIAL_ITEMS, mat_results)):
            if isinstance(content, BaseException) or not content:
                if self.session.llm.available:
                    raise RuntimeError('营销素材生成失败，未完成交付')
                content = self._template(name, direction, city, school)
            content = self._clean_md(content)
            rel = f"sale/components/{filename}"
            self.ws.write_file(rel, content)
            self.log("info", f"✅ 素材已写入 {rel}", {"file": rel, "kind": "material"})
            self.report(f"进度反馈：素材 {idx + 1}/{len(MATERIAL_ITEMS)} 完成（{rel}）", progress=50 + (idx + 1) * 10)
            await self.pace(0.3)

        self.report(
            f"营销任务全部完成：共 {len(COPY_ITEMS) + len(MATERIAL_ITEMS)} 个文件，位于工作区根目录 sale/",
            progress=100,
            data={"files": [f"sale/text/{f}" for _, f, _ in COPY_ITEMS] + [f"sale/components/{f}" for _, f, _ in MATERIAL_ITEMS]},
        )
        self.log("done", "🎉 营销 Agent 完成全部工作，可在左侧「营销工作区」查看文件")

    # ------------------------------------------------------------------
    @staticmethod
    def _clean_md(content: str) -> str:
        """清洗模型输出：剥掉包裹整个内容的代码围栏。"""
        if not content:
            return content
        text = content.strip()
        m = re.search(r"```(?:markdown|md)?\s*\n?(.*?)```", text, re.S | re.I)
        if m and len(m.group(1).strip()) > 20:
            return m.group(1).strip()
        return text

    async def _chat_answer(self, question: str, direction: str, city: str, school: str) -> None:
        if self.session.llm.available:
            user = (
                f"创业方向：{direction}\n所在地：{city}\n学校：{school}\n"
                f"背景：{self.profile.get('background')}\n"
                f"分析摘要：{(self.analysis or {}).get('summary', '')}\n\n"
                f"用户问题：{question}"
            )
            ans = await self.think(MARKETING_CHAT_SYSTEM, user, temperature=0.6, max_tokens=3000)
            if ans:
                self.log("info", f"💬 营销 Agent 答复：\n{ans}")
                return
        self.log(
            "info",
            "💬 营销 Agent 答复：建议从「小红书种草 + 校园社群 + 同城团购」三渠道起步，"
            "先产出 3 篇笔记和 1 套海报测试反响。也可以让我「生成文案+素材」直接产出全套物料。",
        )

    async def _make_content(self, name: str, spec: str, direction: str, city: str, school: str, instruction: str) -> str:
        if self.session.llm.available:
            user = (
                f"创业方向：{direction}\n所在地：{city}\n学校：{school}\n"
                f"背景：{self.profile.get('background')}\n"
                f"分析摘要：{(self.analysis or {}).get('summary', '')}\n"
                f"额外要求：{instruction or '无'}\n\n"
                f"请生成：{name}（{spec}）"
            )
            try:
                content = await self.think(MARKETING_SYSTEM, user, temperature=0.8, max_tokens=5000)
                if content:
                    return content
            except Exception:
                raise
        return self._template(name, direction, city, school)

    # ------------------------------------------------------------------
    def _template(self, name: str, direction: str, city: str, school: str) -> str:
        """离线模板：保证未配置 LLM 时也有可用产出。"""
        p = self.profile
        major = p.get("major") or "相关专业"
        if name == "小红书种草笔记":
            return f"""# 小红书种草笔记 · {direction}

**标题（3 选 1）**
1. {direction}｜大学生创业实测，{city}同学都冲了！
2. 挖到宝了！{school}旁新开的「{direction}」，学生党必看
3. 别再去排队了，{direction} 才是{city}的正确打开方式

**正文**
哈喽宝子们～今天必须安利一个宝藏项目：{direction} 🎯

我们是在校大学生创业团队，从 {school}（{major}）出发，深耕 {city} 本地市场。团队把大家的真实需求做成了产品/服务，主打三个关键词：
- 🎯 **懂你**：从学生的视角做产品，拒绝花里胡哨
- ⚡ **便捷**：线上预约/下单，到店即用
- 💎 **品质**：用料/服务标准公开透明

开业首周还有学生专属福利，关注 + 评论「冲」获取内测资格～

**话题标签**
#大学生创业 #{city}生活 #校园好物 #新店打卡 #{direction}
"""
        if name == "微信公众号推文":
            return f"""# 公众号推文 · {direction}

**标题**：在 {city} 上大学，我做了件一直想做的事

**开头钩子**
大三那年，我决定不再只是「想想」，而是真的把「{direction}」做出来。这篇文章写给同样在校园里跃跃欲试的你。

**正文一 · 痛点**
身边同学的抱怨我听了三年：现有的选择要么太贵、要么太远、要么体验一般。我们干脆自己下场做。

**正文二 · 方案**
我们做了三件事：把核心体验做到极致、把价格压到学生能接受的范围、把服务做成口碑。目前试运营反馈超出预期。

**正文三 · 信任**
团队来自 {school}，每一步都欢迎监督。我们会定期公开进度与数据，接受全校同学的检验。

**结尾行动号召**
如果你想成为第一批种子用户，或想加入我们，评论区留言「支持」，我们拉你进内测群。让好点子，真的落地。
"""
        if name == "朋友圈短文案":
            return f"""# 朋友圈短文案（5 条）

1. 【上新】{direction} 今天试营业！前 20 位到店送惊喜小礼 🎁（校园口步行 3 分钟）
2. 【种草】被同学安利了 3 次的 {direction}，终于去打卡了，是真的香！
3. 【活动】本周五 18:00 直播首秀，{direction} 创始团队在线答疑，福利拉满，蹲住！
4. 【招募】{direction} 招校园合伙人：会玩社群的你，来一起搞事情，待遇从优
5. 【感谢】试营业一周，谢谢每一位说「还不错」的同学，我们继续卷品质不卷价格
"""
        if name == "短视频脚本(60s)":
            return f"""# 60s 短视频脚本 · {direction}

| 时间 | 镜头 | 画面 | 台词 |
| --- | --- | --- | --- |
| 0-3s | 特写 | 快速切换痛点画面（排队/踩雷/失望） | 「在{ city }，你是不是也遇到过这种情况？」 |
| 3-10s | 中景 | 团队在校园里讨论、动手 | 「我们是一群 {school} 的大学生，决定自己做。」 |
| 10-25s | 产品展示 | 核心卖点逐一演示 | 「三个关键词：懂你、便捷、品质。」 |
| 25-40s | 用户反馈 | 同学试用+真实反应 | 「试营业一周，收到 200+ 条反馈。」 |
| 40-55s | 福利 | 二维码/优惠信息 | 「学生专属福利，评论区扣 1 领取。」 |
| 55-60s | 口号 | Logo 定格 | 「{direction}，让好点子落地。」 |
"""
        if name == "海报传单文案":
            return f"""# 海报/传单文案 · {direction}

**主标题**：{direction} 来了！

**副标题**：{school} 学生团队出品 · 为 {city} 同学而做

**三大卖点**
- 🎯 懂你：从学生真实需求出发
- ⚡ 便捷：线上预约，到店即用
- 💎 品质：标准透明，欢迎监督

**行动指令**：扫码进群，领取开业福利（限前 100 名）

**补充信息**：地址 / 营业时间 / 学生价说明（待填写）
"""
        # 素材模板
        if name == "目标人群画像":
            return f"""# 目标人群画像 · {direction}

## 人群 A：在校学生
- 特征：18-24 岁，{school} 及周边高校，预算有限但乐于尝鲜
- 痛点：选择少、价格高、体验一般
- 触达：校园社群、表白墙、社团合作、宿舍扫楼

## 人群 B：年轻上班族
- 特征：22-30 岁，{city} 本地，追求效率与品质
- 痛点：时间紧、选择困难
- 触达：小红书、抖音同城、团购平台

## 人群 C：社区居民
- 特征：30-50 岁，家庭消费，重口碑
- 痛点：信任成本高
- 触达：社区团购群、地推、邻里推荐

## 使用建议
- 冷启动优先人群 A（获客成本最低、反馈最快）
- 人群 B 作为第二增长曲线；人群 C 中期再切入
"""
        if name == "竞品观察":
            return f"""# 竞品观察 · {direction}

| 竞品类型 | 代表 | 定位 | 价格带 | 可差异化机会 |
| --- | --- | --- | --- | --- |
| 直接竞品 | 本地同类商家 | 成熟但创新少 | 中 | 学生价、线上化、年轻化 |
| 间接竞品 | 连锁品牌 | 标准化强 | 中高 | 更懂校园场景、响应更快 |
| 替代方案 | 自助/线上平台 | 便捷 | 低 | 体验感、社交属性 |

**差异化主线**：学生共创 + 透明运营 + 校园社群
"""
        if name == "渠道与平台建议":
            return f"""# 渠道与平台建议 · {direction}

## 冷启动期（0-1 月）
- 校园社群：班级群/社团群发布首波内容，招募种子用户
- 小红书：每周 2-3 篇笔记，主打「大学生创业记录」人设
- 抖音同城：短视频+直播，投同城流量包

## 增长期（1-3 月）
- 公众号：周更 1 篇深度内容，沉淀信任
- 团购平台：上架套餐引流，引导私域沉淀
- 校园地推：摆摊 + 联名社团活动

## 节奏建议
每周固定发布时间表，周五晚 8 点为黄金档；所有渠道内容统一复用 sale/text 中的素材。
"""
        if name == "视觉素材清单":
            return f"""# 视觉素材清单 · {direction}

## 必备素材
- Logo：主标 + 单色版（透明底 PNG）
- 主视觉：1 张横版（公众号头图 900×383）、1 张竖版（海报 1242×2208）
- 产品图：9 张统一风格实拍

## 各平台尺寸
- 小红书：3:4（1242×1656）
- 抖音封面：9:16（1080×1920）
- 朋友圈：1:1（1080×1080）

## 拍摄清单
- 产品特写 ×3 / 使用场景 ×3 / 团队工作照 ×3 / 用户反馈 ×3

## 配色建议
主色建议选用与校园氛围契合的暖色系 + 白底，保持全渠道统一。
"""
        if name == "数据与调研参考":
            return f"""# 数据与调研参考 · {direction}

## 本地基础数据（来自系统分析）
{(self.analysis or {}).get("summary", "暂无分析，请先完成背景分析")}

## 建议查询渠道
- 本地统计局官网：常住人口、居民收支公报
- 团购/外卖平台：同品类销量与价格带
- 小红书/抖音：话题热度与竞品笔记数据

## 投放预算建议
- 冷启动：200-500 元（校园社群活动 + 同城流量包）
- 验证期：以单客成本 < 20 元为基准逐步放量
"""
        return f"# {name}\n\n围绕「{direction}」的{name}（占位内容，可配置 LLM 生成更丰富版本）。\n"

    # ------------------------------------------------------------------
    def _text_readme(self, direction: str) -> str:
        return (
            f"# sale/text · 营销文案\n\n"
            f"本目录存放「{direction}」的全部营销文案，由营销 Agent 自动生成：\n\n"
            f"- xiaohongshu.md · 小红书种草笔记\n"
            f"- wechat.md · 微信公众号推文\n"
            f"- moments.md · 朋友圈短文案\n"
            f"- video_script.md · 短视频脚本(60s)\n"
            f"- poster.md · 海报传单文案\n"
        )

    def _components_readme(self, direction: str) -> str:
        return (
            f"# sale/components · 营销素材\n\n"
            f"本目录存放「{direction}」的营销素材组件，由营销 Agent 自动搜集整理：\n\n"
            f"- persona.md · 目标人群画像\n"
            f"- competitors.md · 竞品观察\n"
            f"- channels.md · 渠道与平台建议\n"
            f"- visual_assets.md · 视觉素材清单\n"
            f"- data_refs.md · 数据与调研参考\n"
        )
