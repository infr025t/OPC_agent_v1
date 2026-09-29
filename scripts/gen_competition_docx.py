# -*- coding: utf-8 -*-
"""生成参赛作品内容介绍 Word 文档（根目录：参赛作品内容介绍.docx）。

个人信息部分留空占位，由参赛者自行填写后提交。
"""
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "参赛作品内容介绍.docx"

FONT_BODY = "宋体"
FONT_HEAD = "黑体"
ACCENT = RGBColor(0x1F, 0x3B, 0x73)


def set_font(run, name=FONT_BODY, size=10.5, bold=False, color=None):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    # 中文字体需显式设置 eastAsia
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), name)
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)


def para(doc, text="", size=10.5, bold=False, align=None, space_after=6, indent=True,
         name=FONT_BODY, color=None, line_spacing=1.4):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.line_spacing = line_spacing
    if indent:
        pf.first_line_indent = Pt(size * 2)
    run = p.add_run(text)
    set_font(run, name=name, size=size, bold=bold, color=color)
    return p


def heading(doc, text, level=1):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(10 if level == 1 else 6)
    pf.space_after = Pt(6)
    pf.line_spacing = 1.3
    if level == 0:  # 文档大标题
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(text)
        set_font(run, name=FONT_HEAD, size=18, bold=True, color=ACCENT)
    else:
        run = p.add_run(text)
        set_font(run, name=FONT_HEAD, size=13 if level == 1 else 11.5, bold=True, color=ACCENT)
    return p


def add_table(doc, rows_data, widths=None):
    table = doc.add_table(rows=len(rows_data), cols=len(rows_data[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows_data):
        for j, cell_text in enumerate(row):
            cell = table.cell(i, j)
            cell.text = ""
            p = cell.paragraphs[0]
            run = p.add_run(cell_text)
            set_font(run, name=FONT_BODY, size=10.5, bold=(i == 0))
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.25
    if widths:
        for j, w in enumerate(widths):
            for i in range(len(rows_data)):
                table.cell(i, j).width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def build():
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.5)
    sec.bottom_margin = Cm(2.5)
    sec.left_margin = Cm(2.8)
    sec.right_margin = Cm(2.8)

    heading(doc, "参赛作品内容介绍", level=0)
    para(doc, "OPC 创业智伴 —— 大模型多智能体协同的大学生创业辅助系统",
         size=12, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, space_after=14, name=FONT_HEAD)

    # ---------- 一、基本信息 ----------
    heading(doc, "一、基本信息", 1)
    add_table(
        doc,
        [
            ["项目", "内容"],
            ["作品名称", "OPC 创业智伴——大模型多智能体协同的大学生创业辅助系统"],
            ["所属组别", "（请填写，如：本科组 / 研究生组 / 创意组）"],
            ["赛道", "（请填写，如：人工智能+ / 高教主赛道 / 产业命题赛道等）"],
            ["学校", "（请填写）"],
            ["团队负责人", "姓名：____　专业：____　年级：____　电话：____　邮箱：____"],
            ["团队成员", "（请填写每位成员的姓名、专业、年级、分工、联系方式，可续行）"],
            ["指导教师", "（请填写，如无可不填）"],
        ],
        widths=[3.2, 12.0],
    )

    # ---------- 二、作品背景 ----------
    heading(doc, "二、作品背景", 1)
    para(doc, "大学生是创新创业最活跃的群体，但在从想法走向落地的过程中普遍面临四大痛点："
              "其一，缺乏市场判断能力，不知道所学专业、所在城市的人口结构与消费需求是否支撑自己的创业方向；"
              "其二，缺乏系统规划能力，目标拆解、计划排期、节点跟进全靠经验摸索，容易半途而废；"
              "其三，营销与开发等专业环节门槛高，文案、素材、原型代码都需要外包或自学，成本高、周期长；"
              "其四，传统 AI 工具多为单轮对话，无法围绕一个目标持续协同工作，产出难以沉淀为可交付的资产。")
    para(doc, "本作品面向上述痛点，构建了一个由大模型驱动的多智能体创业辅助平台："
              "以“助理、营销、开发”三个智能体协同工作为核心，把创业过程变成一套可执行、可跟踪、可沉淀的流水线，"
              "让 AI 从“聊天工具”升级为“创业合伙人”。")

    # ---------- 三、作品概述 ----------
    heading(doc, "三、作品概述", 1)
    para(doc, "系统采用前后端分离架构，包含两个层级的页面：一级页面采集用户学校、专业、"
              "所在地（精确到区/镇）、创业方向及背景信息，随后由大模型智能分析用户基本数据，"
              "生成学校画像、所在地人口比例与消费特征、创业方向与本地需求的关系判断（含匹配度评分、机会点、风险提示与落地建议）。"
              "二级页面为多智能体协同工作区：左侧纵向标签页用于选择总览、计划文档、营销工作区、开发工作区与关键节点等视图；"
              "底部横向标签页承载三个 Agent 窗口，日志随运行实时滚动生成；右上角按钮可随时查看分析报告或编辑背景信息并触发重新分析。")
    para(doc, "三个智能体的分工如下：助理 Agent 负责拆解创业目标、排定阶段计划、跟进进度，"
              "将关键节点导出为可导入手机日历的 .ics 文件实现到期自动提醒，并可调度其余所有 Agent；"
              "营销 Agent 负责撰写全套营销文案并搜集营销素材，自动写入工作区根目录的 sale 文件夹"
              "（text 存放文案、components 存放素材）；开发 Agent 负责在工作区编写可运行的 MVP 代码。"
              "其他 Agent 运行过程中不断向助理反馈，助理据此实时更新计划进度，形成完整的执行闭环。")

    # ---------- 四、技术创新点 ----------
    heading(doc, "四、技术创新点", 1)
    for title, body in [
        ("1. 多智能体协同的创业执行闭环",
         "采用“助理调度 + 专业分工 + 持续反馈”的编排机制：助理智能体理解用户意图并调度营销、开发智能体；"
         "被调度的智能体在每个工作节点向助理反馈进度，助理自动吸收反馈并更新整体计划进度与阶段状态，"
         "实现从分析、规划、执行到复盘的全流程自动化协同，区别于单轮问答式 AI 工具。"),
        ("2. 大模型驱动的智能市场分析（本地数据仅作参考事实）",
         "平台内置的高校库、城市人口库与方向规则不再机械输出结论，而是作为参考事实提供给 DeepSeek 推理模型，"
         "由模型完成判断与推理：输出学校资源判断、消费特征洞察、需求匹配度评分、机会与风险、可执行的落地建议及深度洞察。"
         "同时设计了稳健的 JSON 解析、逐字段校验与规则引擎回退机制，保证服务稳定可用。"),
        ("3. 可实时观测的智能体工作流",
         "基于事件总线与 WebSocket 构建实时日志流：每个智能体的每一步动作以时间线形式实时推送，"
         "打开对应标签页即可看到日志滚动生成，未打开时以角标提示未读数量；日志同时落盘，支持历史回放与复盘，"
         "使智能体的决策过程透明可审计。"),
        ("4. 关键节点的日历化提醒",
         "助理智能体将阶段计划自动转化为带 VALARM 提醒的关键节点日历文件（.ics），"
         "用户导入手机或电脑日历后，每个节点前一日与当日自动弹出提醒，"
         "把 AI 计划与个人日程管理打通，显著提升计划的实际执行率。"),
        ("5. 面向推理模型的内容工程",
         "针对推理型大模型的输出特征，实现了代码围栏剥离与前导说明裁剪的清洗管线、多文件并行生成调度、"
         "按场景自适应 token 预算等工程优化，在保证生成质量的同时将营销与开发环节的产出时间压缩数倍，"
         "并确保生成的文案与代码可直接使用、自动归档到结构化工作区目录。"),
    ]:
        p = para(doc, title, size=11, bold=True, space_after=3, indent=False, color=ACCENT)
        para(doc, body, space_after=8)

    # ---------- 五、应用场景及预期成效 ----------
    heading(doc, "五、应用场景及预期成效", 1)
    para(doc, "应用场景：", size=11, bold=True, space_after=3, indent=False)
    para(doc, "（1）高校创新创业教育与训练营：作为双创课程、创业训练营的实战工具，学生输入自身条件与想法，"
              "系统即可给出市场判断与完整执行方案，并可演示多智能体协同过程；"
              "（2）大学生创业团队从 0 到 1：为初创团队提供需求分析、计划排期、营销物料与 MVP 代码的一站式产出，"
              "把数周的前期准备工作缩短到数天；"
              "（3）创新创业大赛备赛：辅助团队快速生成项目定位、市场分析、商业计划框架与演示原型；"
              "（4）创业孵化器与高校创客空间：作为入孵项目的初筛评估与辅导工具，批量生成项目画像与匹配度报告。", space_after=8)
    para(doc, "预期成效：", size=11, bold=True, space_after=3, indent=False)
    para(doc, "一是效率提升：将“调研—规划—营销—开发”的创业准备周期由数周压缩至数天，显著降低大学生创业的时间与经济成本；"
              "二是成功率提升：基于本地人口与需求数据的智能判断，帮助创业者规避盲目立项，计划与日历提醒机制保障执行落地；"
              "三是成果可沉淀：所有分析、文案、素材与代码自动归档至结构化工作区，可直接用于路演与后续运营；"
              "四是模式可复制：多智能体协同架构与实时观测机制可扩展至中小企业轻咨询、职业规划辅导等更多场景，"
              "具备良好的产业化前景与推广价值。")

    # ---------- 六、技术架构 ----------
    heading(doc, "六、技术架构（附）", 1)
    para(doc, "前端采用 React 18 + Vite 构建（图标化交互、悬浮提示、实时日志渲染），"
              "后端基于 Python FastAPI 提供 REST 与 WebSocket 服务；"
              "智能体层由事件总线、会话工作区、日历生成器与 LLM 客户端组成，"
              "默认接入 DeepSeek 推理模型（deepseek-flash），支持任意 OpenAI 兼容端点，未配置密钥时自动降级为内置模板引擎，保证离线可用。",
         space_after=10)

    doc.save(OUT)
    print("已生成：", OUT)


if __name__ == "__main__":
    build()
