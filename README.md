# OPC 创业智伴 · 大学生创业 Agent 系统

前后端分离的大学生创业智能助手：

- **一级页面**：用户录入学校、专业、所在地（精确到区/镇）、创业方向及背景信息；
  系统自动分析**学校画像、所在地人口比例（年龄结构/大学生占比）、本地需求关系**并给出机会点、风险与落地建议。
- **二级页面**：工作区视图 + 助理、营销、开发与客服四个 Agent。

**2026-09-29 更新**：新增持久账号与项目权限、经营中心、AI 目标拆解、客户工单与订单意向、任务依赖/预约/验收、本地文件修改方案、真实收支与发布记录、模型用量预算和备份恢复。完整使用流程与边界见 [经营功能说明](BUSINESS_GUIDE.md)。

双击项目根目录的 `start_project.cmd` 启动：它会打开项目页面，并保留启动结果窗口，失败时可以直接查看错误。也可以在终端运行 `./start_project.ps1`，访问 http://127.0.0.1:8000。服务在后台运行，关闭启动窗口不会停止服务。启动脚本会在前端源码更新后自动重新构建页面；若后台仍是旧版本，会提示先关闭原启动终端。客服不会随启动自动操作微信。

Windows 也支持直接双击 `backend/main.py`：它会先调用同一个启动脚本，使用项目的 `.venv`，已运行时直接打开页面。不会用系统 Python 重复启动后端；启动结束后等待回车，错误不会一闪消失。

## 功能一览

创建项目或编辑“背景信息”时，可选填“个人特长”（最多2000字），说明技能、熟练程度与经历。保存后重新分析，并用于后续 Agent 建议、经营目标拆解及文件方案；分析报告会显示个人特长与分工建议。未填写的旧项目仍可正常使用，资料按项目保存。特长用于评估执行方式，不自动抬高本地需求评分；启用 AI 时该信息随相关任务提供给已配置的模型。

### 一级页面（信息采集与分析）
- 表单：学校 / 专业 / 省份 / 城市 / 区镇 / 创业方向 / 背景信息
- 提交后自动触发分析，完成后跳转二级页面

### 二级页面（工作区）
| 区域 | 说明 |
| --- | --- |
| 左侧纵向标签 | 经营中心 / AI 聊天 / 客服 Agent / 总览 / 计划文档 / 营销工作区 / 开发工作区 / 关键节点 |
| 底部横向标签 | 四个 Agent 窗口：助理 / 营销 / 开发 / 客服（icon 居左 + 名称文字，悬浮显示说明） |
| 右上角按钮 | ① 分析报告（基于背景信息的完整分析）② 背景信息（可编辑，保存后自动重新分析） |
| 图标提示 | 所有按钮与标签均带 icon，鼠标悬浮浮现功能名称 |

### 四个 Agent
| Agent | 职责 | 产出 |
| --- | --- | --- |
| 助理 Agent | 拆解目标、排计划、跟进进度、提醒关键节点；可调度营销与开发 Agent | plan.md / plan.json / calendar/key_nodes.ics |
| 营销 Agent | 撰写文案、搜集营销素材；运行中不断向助理反馈 | 工作区根目录 `sale/text/*.md`（5 篇文案）、`sale/components/*.md`（5 份素材） |
| 开发 Agent | 在工作区编写代码；运行中不断向助理反馈 | `code/<项目>/*`（落地页 HTML/CSS/JS + README） |
| 客服 Agent | 个人微信本机接待：读取文本、生成草稿、关键词/可选 AI 回复、启停控制 | WGC 窗口截图 + Windows 本地 OCR；本地 SQLite 配置与消息记录 |

客服接入步骤、校准方式、模拟演示及限制见 [个人微信客服说明](WECHAT_CUSTOMER_SERVICE.md)。本机微信 4.1.15.11 已通过本地截图识别完成真实「文件传输助手」文字读取与发送验收，支持深色外观和人工翻看历史时自动暂停；完整截图只在本机内存中处理。发送验收使用的是本人的文件传输助手，普通联系人首次使用时仍需人工观察识别和发送结果。

### 添加本地文件夹工作区

- 「计划文档」「营销工作区」「开发工作区」首次打开为空，点击页面右上角「添加文件夹」选择本地目录。
- 每个区域可以添加多个文件夹，通过标签切换；重复选择同一文件夹会切换到已有标签。
- 文件夹关联按会话和区域保存在当前浏览器中，重开页面后恢复；浏览器需要重新授权时，点击「重新连接」。请保持相同浏览器及访问地址（含端口），清理网站数据会清除关联记录。
- 支持空目录、目录树和 UTF-8 文本预览；点击「刷新」获取本地变更。移除标签只取消关联，不删除本地文件。
- 文件夹上方的“新建文件”支持直接输入文件路径和内容，子目录自动创建，同名文件会阻止覆盖。
- 展开“让 Agent 新建或修改文件”，可在空文件夹直接生成新文件，或选中已有文字文件进行修改。生成时向模型发送选中文字和可处理的文件路径列表；检查方案后，点击“已检查，应用到本地文件夹”写入。普通任务的产物仍通过“Agent 产出”查看。
- 文件夹选择需支持 File System Access API 的浏览器（例如 Chrome、Edge），并通过 localhost 或 HTTPS 访问；不支持时页面会提示。

### AI 实时聊天

- 左侧“AI 聊天”打开独立对话页面，使用后端已配置的 DeepSeek 模型和密钥，支持逐段显示回复、停止生成、新对话与历史恢复。
- 对话按账号和项目保存到本机，模型用量纳入项目预算。聊天提供文字回答，不会自动调用微信或写入文件。
- 客服可从左侧“客服 Agent”或底部客服按钮进入；窄屏也保留底部名称。连接和自动回复仍需在面板中手动启动。

- 打开某 Agent 标签页时，其日志实时滚动生成；未打开的标签显示未读角标
- 其他 Agent 的反馈同时出现在助理窗口；生成产物后等待检查与人工验收，通过验收才增加交付进度。旧背景产物会提示重新检查。
- **日历提醒**：助理生成的 `.ics` 文件（含 `VALARM` 提前 1 天提醒）可在「关键节点」页下载，导入手机/电脑日历后自动提醒

## 技术架构

```
frontend (React 18 + Vite + lucide-react)
  │  REST /api/*（JSON）
  │  WebSocket /ws/{sid}（日志实时流）
  ▼
backend (Python FastAPI + uvicorn)
  ├── core/events.py      事件总线（日志分发 + 落盘）
  ├── core/analysis.py    学校画像 / 城市人口库 / 需求关系规则 / 建议生成
  ├── core/workspace.py   每个会话一个工作区目录（sale/ code/ calendar/ logs/）
  ├── core/ics.py         iCalendar 生成（VALARM 提醒）
  ├── core/llm.py         OpenAI 兼容 LLM 客户端（默认 DeepSeek，未配置时降级内置模板）
  └── agents/
      ├── assistant.py    助理（编排 + 计划 + 进度 + 日历）
      ├── marketing.py    营销（文案 + 素材 → sale/）
      └── developer.py    开发（代码 → code/）
```

## 快速开始

### 1. 后端（Python 3.10+）

```bash
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

### 2. 前端（Node 18+）

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173（已代理 /api 与 /ws 到 8000）
```

浏览器打开 **http://localhost:5173** 即可使用。

### 单服务器模式（可选）

```bash
cd frontend && npm run build     # 构建到 frontend/dist
cd ../backend && python -m uvicorn main:app --port 8000
# 直接访问 http://127.0.0.1:8000（后端自动托管 dist）
```

## 接入大模型（默认已启用）

系统默认通过 `backend/.env` 使用 **DeepSeek `deepseek-flash`（v4.1 flash）** 智能驱动：

```ini
# backend/.env（已 gitignore）
OPENAI_BASE_URL=https://api.deepseek.com/v1
OPENAI_API_KEY=sk-xxxx
OPENAI_MODEL=deepseek-flash
```

- 环境变量优先于 `.env`，可随时替换为任意 OpenAI 兼容端点/模型
- **未配置密钥时自动降级**为内置模板引擎（离线可用）

模型在各环节的职责：

| 环节 | 智能行为 |
| --- | --- |
| 背景分析 | 由 `deepseek-flash` 综合判断；内置数据未实时核实，匹配分数为建议。已配置模型时调用或解析失败会显示失败，未配置时使用明确标注的离线规则 |
| 助理 Agent | 模型生成项目定位一句话；对话指令由模型理解与答疑 |
| 营销 Agent | 5 篇文案 + 5 份素材全部由模型生成（并行），支持对话式营销咨询 |
| 开发 Agent | 落地页 HTML/CSS/JS/README 全部由模型生成（并行），支持对话式技术咨询 |

> 提示：`deepseek-flash` 为推理模型，生成耗时略长（分析约 20-60 秒），前端会实时展示进度与日志。

## 测试

新增无需模型密钥的回归测试（项目根目录运行）：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s test -p 'test_*.py' -v
node test/api_regressions.mjs
node test/local_folders.mjs
.\.venv\Scripts\python.exe test/run_offline_e2e.py
```

首次使用可执行 `python -m venv .venv`，然后执行 `.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt`。
离线端到端测试自动启动临时服务、关闭模型调用，并将数据写入临时目录。检查结果与后续事项见 [ITERATION_NOTES.md](ITERATION_NOTES.md)。

```powershell
.\.venv\Scripts\python.exe test/run_offline_e2e.py test/business_ui.mjs # 独立无界面浏览器，需 Edge 和 Playwright
.\.venv\Scripts\python.exe test/run_business_live.py # 可选：使用已保存key，发送合成数据，产生实际模型用量
```

离线完整流程有32项断言；无界面页面测试验证注册、持久化和任务验收等20项检查，不操作系统鼠标。旧的 proxy_dispatch/ui_cdp/check_llm 脚本保留为历史调试参考，尚未适配新登录机制。

## 目录结构

```
OPC_agent_v1/
├── backend/
│   ├── main.py            FastAPI 入口（REST + WebSocket + 静态托管）
│   ├── requirements.txt
│   ├── core/              事件总线 / 分析引擎 / 工作区 / ICS / LLM 客户端
│   ├── agents/            助理 / 营销 / 开发
│   └── workspaces/        运行时按会话生成的工作区（已 gitignore）
├── frontend/
│   ├── index.html  vite.config.js  package.json
│   └── src/               Onboarding（一级）/ Workspace（二级）/ AgentPanel / FilePane / Modals
└── test/                  e2e.mjs / proxy_dispatch.mjs
```

> 说明：内置城市/高校/人口数据为公开统计的近似参考值，用于创业方向的初步判断；
> 重大决策请以官方统计与实地调研为准。
