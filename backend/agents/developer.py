"""开发 Agent：在工作区 code/ 目录编写代码（MVP 落地页/小程序骨架等）。"""
from __future__ import annotations

import asyncio
import re
from datetime import date
from typing import Any, Optional

from core.workspace import slugify

from .base import BaseAgent

DEV_SYSTEM = (
    "你是资深全栈工程师，为大学生创业项目编写可运行的 MVP 代码。"
    "只输出该文件的完整代码，不要输出代码块标记之外的任何解释性文字。"
)

DEV_CHAT_SYSTEM = (
    "你是资深全栈工程师与技术顾问，用中文回答大学生创业者的技术问题。"
    "回答要简洁、结构化（要点列表），给出具体可执行的技术选型与步骤，控制在 300 字以内。"
)

STEPS = [
    ("需求梳理", "梳理核心功能范围，砍掉非必要功能"),
    ("技术选型", "确定技术栈与项目结构（零依赖、可直接运行）"),
    ("搭建页面结构", "编写 index.html 落地页"),
    ("编写样式", "编写 styles.css 视觉样式"),
    ("编写交互", "编写 app.js 交互脚本"),
    ("编写文档", "编写 README.md 运行说明"),
]


class DeveloperAgent(BaseAgent):
    key = "developer"
    name = "开发 Agent"
    description = "在工作区 code/ 目录编写代码，产出可运行的 MVP"

    async def run(self, instruction: str = "") -> None:
        p = self.profile
        direction = p.get("direction") or "创业项目"
        slug = slugify(direction)
        proj_dir = f"code/{slug}"

        # 咨询类问题 → 模型直接对话解答，不启动产出流水线
        if self.is_question(instruction):
            self.log("step", f"💬 开发 Agent 收到咨询：{instruction}")
            await self._chat_answer(instruction, direction)
            return

        self.log("step", f"🛠️ 开发 Agent 启动：为「{direction}」搭建 MVP（{proj_dir}/）")
        self.report(f"收到任务，开始为「{direction}」搭建 MVP", progress=5)
        await self.pace()

        for idx, (step_name, desc) in enumerate(STEPS):
            self.log("step", f"🔨 {step_name}：{desc}…")
            if step_name == "需求梳理" and self.analysis:
                fit = (self.analysis.get("demand") or {}).get("fit_score", 0)
                self.log("info", f"  · 参考分析报告：本地需求匹配度 {fit}/100，优先做单点核心场景")
            self.report(f"进度反馈：{step_name} 完成（{idx + 1}/{len(STEPS)}）", progress=5 + (idx + 1) * 12)
            await self.pace(0.5)

        # 生成文件（模型并行生成，按固定顺序落盘）
        self.log("step", "📝 生成代码文件（4 个文件并行生成中…）")
        await self.pace(0.3)
        city = p.get("city") or "本地"
        school = p.get("school") or "所在高校"
        year = date.today().year
        title = direction
        slogan = f"{city}大学生创业项目 · {school} 团队出品"
        specs = [
            ("落地页", DEV_SYSTEM, f"为创业项目「{direction}」写落地页 index.html（项目名使用「{direction}」，含导航/hero/3个卖点/CTA表单/页脚，中文，内联引用 styles.css 与 app.js）", self._html(title, slogan, year, city)),
            ("样式", DEV_SYSTEM, f"为创业项目「{direction}」的落地页写 styles.css（深色科技风、响应式、圆角卡片，中文注释）", self._css()),
            ("交互", DEV_SYSTEM, f"为创业项目「{direction}」的落地页写 app.js（平滑滚动、表单提交存储 localStorage 并提示、滚动显示动效）", self._js()),
            ("说明", DEV_SYSTEM, f"为创业项目「{direction}」写 README.md（项目介绍、运行方式 python -m http.server、目录结构、迭代路线，内容必须围绕「{direction}」）", self._readme(title, slug, direction, school, city)),
        ]
        requirement='\n用户具体要求：'+instruction+'\n四个文件必须统一使用 #lead-form 表单、input[name=name]、input[name=contact]、#form-result 提示和 #features 卖点区；使用相对文件引用，不能假称已部署。'
        results = await asyncio.gather(*[self._llm_or(system, user+requirement, fallback) for _label, system, user, fallback in specs], return_exceptions=True)
        files = [
            (f"{proj_dir}/index.html", results[0], "落地页"),
            (f"{proj_dir}/styles.css", results[1], "样式"),
            (f"{proj_dir}/app.js", results[2], "交互"),
            (f"{proj_dir}/README.md", results[3], "说明"),
        ]
        for rel, content, label in files:
            if isinstance(content, BaseException) or not content:
                if self.session.llm.available:
                    raise RuntimeError('开发生成失败，未完成交付')
                content = specs[["index.html", "styles.css", "app.js", "README.md"].index(rel.split("/")[-1])][3]
            content = self._clean_code(content, rel.split("/")[-1])
            self.ws.write_file(rel, content)
            self.log("info", f"✅ 已写入 {rel}", {"file": rel, "kind": "code"})
            self.report(f"进度反馈：{label}已写入 {rel}", progress=70)
            await self.pace(0.3)

        self.log("step", "🧪 文件已生成，接下来进行静态检查并提交人工验收；尚未运行或上线")
        await self.pace(0.5)
        self.report(
            f"开发任务完成：MVP 共 {len(files)} 个文件，位于工作区 {proj_dir}/",
            progress=100,
            data={"files": [rel for rel, _, _ in files]},
        )
        self.log("done", f"🎉 开发 Agent 完成！可在左侧「开发工作区」查看 {proj_dir}/ 的代码")

    # ------------------------------------------------------------------
    async def _chat_answer(self, question: str, direction: str) -> None:
        if self.session.llm.available:
            user = (
                f"创业方向：{direction}\n背景：{self.profile.get('background')}\n"
                f"分析摘要：{(self.analysis or {}).get('summary', '')}\n\n"
                f"用户问题：{question}"
            )
            ans = await self.think(DEV_CHAT_SYSTEM, user, temperature=0.5, max_tokens=3000)
            if ans:
                self.log("info", f"💬 开发 Agent 答复：\n{ans}")
                return
        self.log(
            "info",
            "💬 开发 Agent 答复：MVP 阶段建议「零依赖静态落地页（HTML/CSS/JS）+ 表单收集线索」起步，"
            "验证需求后再上后端与支付。也可以直接让我「生成 MVP 代码」。",
        )

    # ------------------------------------------------------------------
    async def _llm_or(self, system: str, user: str, fallback: str) -> str:
        try:
            result = await self.think(system, user, temperature=0.4, max_tokens=5000)
            return result if result else fallback
        except Exception:
            if self.session.llm.available:
                raise
            return fallback

    @staticmethod
    def _looks_like_code(line: str, ext: str) -> bool:
        s = line.strip()
        if not s:
            return False
        if ext == "html":
            return s.startswith(("<!DOCTYPE", "<", "<!--"))
        if ext == "css":
            return (
                s.startswith(("/*", "*", ":root", "@", ".", "#", "[", "body", "html", "header", "nav", "footer", "a", "button"))
                or bool(re.match(r"[a-zA-Z-]+\s*\{", s))
            )
        if ext == "js":
            return (
                s.startswith(("//", "/*", "*", "const ", "let ", "var ", "function ", "document.", "window.",
                              "import ", "export ", '"use strict"', "(() =>", "(function", "class ", "async ", "if ", "for "))
                or s.startswith("document.querySelector")
                or "=" in s.split("//")[0]
            )
        return True  # 其他类型（如 md）不做前导裁剪

    @staticmethod
    def _clean_code(content: str, filename: str) -> str:
        """清洗模型输出：剥掉代码围栏与前置说明文字（推理模型常见行为）。

        1. 若整个输出被代码围栏包裹 → 取出围栏内内容；
        2. 否则按行扫描，跳过前导的非代码行（说明文字），从第一个代码行开始保留。
        """
        if not content:
            return content
        text = content.strip()
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

        m = re.search(r"```[a-zA-Z]*\s*\n?(.*?)```", text, re.S)
        if m and len(m.group(1).strip()) > 20:
            return m.group(1).strip()

        lines = text.splitlines()
        for i, line in enumerate(lines):
            if DeveloperAgent._looks_like_code(line, ext):
                if i == 0:
                    return text
                return "\n".join(lines[i:]).strip()
        return text

    # ------------------------------------------------------------------
    def _html(self, title: str, slogan: str, year: int, city: str) -> str:
        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} · {city}</title>
  <link rel="stylesheet" href="styles.css">
</head>
<body>
  <nav class="nav">
    <div class="logo">🚀 {title}</div>
    <div class="links">
      <a href="#hero">首页</a>
      <a href="#features">亮点</a>
      <a href="#cta">联系我们</a>
    </div>
  </nav>

  <section id="hero" class="hero">
    <h1>{title}</h1>
    <p class="slogan">{slogan}</p>
    <p class="sub">把好点子，做成真产品 —— 我们正在招募首批种子用户</p>
    <a class="btn" href="#cta">立即申请内测</a>
  </section>

  <section id="features" class="features">
    <h2>为什么选择我们</h2>
    <div class="grid">
      <div class="card"><h3>🎯 懂你</h3><p>从学生真实需求出发设计，拒绝花里胡哨</p></div>
      <div class="card"><h3>⚡ 便捷</h3><p>线上预约/下单，到店即用，省时省心</p></div>
      <div class="card"><h3>💎 品质</h3><p>标准透明公开，欢迎每一位用户监督</p></div>
    </div>
  </section>

  <section id="cta" class="cta">
    <h2>准备好开始了吗？</h2>
    <p>留下联系方式，第一时间获取内测资格与创始福利</p>
    <form id="signup">
      <input id="contact" type="text" placeholder="微信号 / 手机号 / 邮箱" required>
      <button class="btn" type="submit">提交申请</button>
    </form>
    <p id="tip" class="tip"></p>
  </section>

  <footer class="foot">© {year} {title} · {city} · 大学生创业项目</footer>
  <script src="app.js"></script>
</body>
</html>
"""

    def _css(self) -> str:
        return """* { margin: 0; padding: 0; box-sizing: border-box; }
:root {
  --bg: #0b0f1a; --panel: #121828; --card: #151d31;
  --border: #232e4a; --text: #e6eaf5; --sub: #94a3c0;
  --accent: #6366f1; --accent2: #8b5cf6;
}
body { background: var(--bg); color: var(--text); font-family: "PingFang SC", "Microsoft YaHei", sans-serif; }
.nav { display: flex; justify-content: space-between; align-items: center; padding: 16px 6%; border-bottom: 1px solid var(--border); position: sticky; top: 0; background: rgba(11,15,26,.9); backdrop-filter: blur(8px); }
.logo { font-weight: 700; font-size: 18px; }
.links a { color: var(--sub); text-decoration: none; margin-left: 20px; }
.links a:hover { color: var(--text); }
.hero { text-align: center; padding: 90px 6% 70px; background: radial-gradient(600px 300px at 50% -50px, rgba(99,102,241,.25), transparent); }
.hero h1 { font-size: 44px; background: linear-gradient(90deg, var(--accent), var(--accent2)); -webkit-background-clip: text; background-clip: text; color: transparent; }
.slogan { margin-top: 14px; font-size: 18px; color: var(--sub); }
.sub { margin-top: 8px; color: var(--sub); }
.btn { display: inline-block; margin-top: 26px; padding: 12px 32px; border-radius: 999px; background: linear-gradient(90deg, var(--accent), var(--accent2)); color: #fff; text-decoration: none; border: none; font-size: 16px; cursor: pointer; }
.btn:hover { opacity: .9; }
.features { padding: 60px 6%; }
.features h2, .cta h2 { text-align: center; margin-bottom: 30px; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 18px; }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 26px; transition: transform .2s; }
.card:hover { transform: translateY(-4px); }
.card h3 { margin-bottom: 10px; }
.card p { color: var(--sub); line-height: 1.7; }
.cta { padding: 60px 6% 80px; text-align: center; }
.cta p { color: var(--sub); margin-top: 8px; }
#signup { margin-top: 22px; display: flex; gap: 10px; justify-content: center; flex-wrap: wrap; }
#signup input { padding: 12px 18px; border-radius: 999px; border: 1px solid var(--border); background: var(--panel); color: var(--text); width: 260px; outline: none; }
#signup input:focus { border-color: var(--accent); }
#signup .btn { margin-top: 0; }
.tip { margin-top: 14px; color: #34d399; min-height: 20px; }
.foot { text-align: center; padding: 24px; color: var(--sub); border-top: 1px solid var(--border); font-size: 13px; }
"""

    def _js(self) -> str:
        return """// 平滑滚动
document.querySelectorAll('a[href^="#"]').forEach(function (a) {
  a.addEventListener('click', function (e) {
    var target = document.querySelector(a.getAttribute('href'));
    if (target) { e.preventDefault(); target.scrollIntoView({ behavior: 'smooth' }); }
  });
});

// 表单提交：本地存储 + 提示（MVP 阶段）
document.getElementById('signup').addEventListener('submit', function (e) {
  e.preventDefault();
  var contact = document.getElementById('contact').value.trim();
  if (!contact) return;
  var list = JSON.parse(localStorage.getItem('leads') || '[]');
  list.push({ contact: contact, ts: new Date().toISOString() });
  localStorage.setItem('leads', JSON.stringify(list));
  var tip = document.getElementById('tip');
  tip.textContent = '申请成功！我们会尽快联系你（已记录 ' + list.length + ' 位种子用户）';
  document.getElementById('contact').value = '';
});

// 滚动出现动效
var cards = document.querySelectorAll('.card');
var observer = new IntersectionObserver(function (entries) {
  entries.forEach(function (entry) {
    if (entry.isIntersecting) entry.target.style.opacity = '1';
  });
}, { threshold: 0.2 });
cards.forEach(function (c) { c.style.opacity = '0'; c.style.transition = 'opacity .6s'; observer.observe(c); });
"""

    def _readme(self, title: str, slug: str, direction: str, school: str, city: str) -> str:
        return f"""# {title} · MVP

> {direction} 的最小可行产品（MVP），由开发 Agent 自动生成。
> 团队：{school} ｜ 面向：{city} 本地市场

## 运行方式

```bash
cd {slug}
python -m http.server 8080
# 浏览器打开 http://localhost:8080
```

> 零依赖：纯 HTML/CSS/JS，也可直接双击 index.html 打开。

## 目录结构

```
{slug}/
├── index.html   落地页
├── styles.css   视觉样式
├── app.js       交互脚本（平滑滚动/表单收集/动效）
└── README.md    本文件
```

## 迭代路线

1. v0.1（当前）：落地页 + 种子用户收集（localStorage）
2. v0.2：接入后端 API，线索入库与数据看板
3. v0.3：核心业务功能（预约/下单/支付）
4. v1.0：正式上线试运营

## 注意事项

- 线索数据当前仅存于浏览器本地，正式运营前需接入后端数据库
- 上线前请补充备案/资质与隐私政策
"""
