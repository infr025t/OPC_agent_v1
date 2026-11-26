"""OPC 创业智伴 · 后端入口

FastAPI + WebSocket + 多 Agent 编排：
- 一级页面提交/编辑背景信息 → 自动分析（学校画像、所在地人口结构与需求关系）
- 二级页面：工作区文件、三个 Agent 实时日志、日历导出
"""
from __future__ import annotations

import sys

# Windows 文件双击先走启动器；系统 Python 无需安装后端依赖。
if __name__ == "__main__" and sys.platform == "win32":
    from desktop_launcher import launch

    raise SystemExit(launch())

import asyncio
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from agents.assistant import AssistantAgent
from agents.developer import DeveloperAgent
from agents.marketing import MarketingAgent
from core.analysis import analyze_profile
from core.events import EventBus
from core.llm import LLM
from core.workspace import Workspace
from core.customer_api import support_router
from core.auth import ACCOUNTS, COOKIE, same_origin, auth_router
from core.business import BusinessStore, TASK_CONTEXT, USAGE_CONTEXT, Task
from core.workflow import file_state, complete_run, sync_plan, profile_fingerprint
from core.business_api import business_router, restore_router
from core.chat_api import chat_router

@asynccontextmanager
async def lifespan(app):
    from core.workspace import ROOT
    if ROOT.exists():
        for directory in ROOT.iterdir():
            if directory.is_dir() and not directory.is_symlink() and re.fullmatch('[0-9a-f]{10}',directory.name):
                try:
                    get_session(directory.name)
                except (ValueError,OSError):
                    continue
    scheduler = asyncio.create_task(schedule_jobs())
    yield
    scheduler.cancel()
    await asyncio.gather(scheduler,return_exceptions=True)
    await asyncio.gather(*(sess.customer.stop() for sess in SESSIONS.values() if sess.customer), return_exceptions=True)
    for task in list(RUNNER_TASKS):
        task.cancel()
    await asyncio.gather(*RUNNER_TASKS,return_exceptions=True)


app = FastAPI(title="OPC 创业智伴", version="1.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173","http://127.0.0.1:5173","http://localhost:8000","http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BUS = EventBus()

@app.middleware('http')
async def require_account(request: Request, call_next):
    if request.url.path.startswith('/api/'):
        if request.method not in ('GET','HEAD','OPTIONS'):
            if (request.headers.get('x-opc-request')!='1' or not same_origin(request.headers.get('origin'),request.url)):
                return JSONResponse({'detail':'不允许此页面提交操作'},status_code=403)
        if request.url.path not in ('/api/health','/api/auth/me','/api/auth/register','/api/auth/login') and request.method!='OPTIONS':
            user = ACCOUNTS.user(request.cookies.get(COOKIE))
            if not user:
                return JSONResponse({'detail':'请先登录'},status_code=401)
            request.state.user = user
            match = re.match(r'^/api/session/([^/]+)',request.url.path)
            if match and re.fullmatch('[0-9a-f]{10}',match[1]) and not ACCOUNTS.owns(match[1],user['id']):
                return JSONResponse({'detail':'工作区不存在或不属于当前账号'},status_code=404)
    response = await call_next(request)
    if response.headers.get('content-type','').startswith('text/html'):
        response.headers['Cache-Control'] = 'no-cache'
    return response

app.include_router(auth_router())
LLM_CLIENT = LLM()
RUNNER_TASKS: set = set()
ACTIVE_JOBS: dict = {}

AGENT_CLASSES = {
    "assistant": AssistantAgent,
    "marketing": MarketingAgent,
    "developer": DeveloperAgent,
}
AGENT_NAMES = {
    "assistant": "助理 Agent",
    "marketing": "营销 Agent",
    "developer": "开发 Agent",
}


class Session:
    def __init__(self, sid: str):
        self.sid = sid
        self.ws = Workspace(sid)
        self.bus = BUS.session(sid, self.ws.dir / "logs")
        self.profile: Optional[Dict[str, Any]] = self.ws.load_profile()
        self.analysis: Optional[Dict[str, Any]] = self.ws.load_analysis()
        self.analyzing = False
        self.backing_up = False
        self.analysis_error = None
        self.analysis_task = None
        self.profile_lock = asyncio.Lock()
        self.customer = None
        self.chat_active = None
        self.running: set = set()
        self.llm = LLM_CLIENT
        self.business = BusinessStore(self.ws)
        sync_plan(self.business)
        self.spawn = lambda agent_key, instruction="": spawn_agent(self, agent_key, instruction)

    def public(self) -> Dict[str, Any]:
        return {
            "sid": self.sid,
            "profile": self.profile,
            "analysis": self.analysis,
            "analyzing": self.analyzing,
            "analysis_error": self.analysis_error,
            "plan": self.ws.load_plan(),
            "files": self.ws.tree(),
            "stats": self.ws.stats(),
            "running": sorted(self.running | ({'customer'} if self.customer and self.customer.running else set())),
            "llm_provider": self.llm.provider_name,
            "business_metrics":self.business.metrics(),
        }


SESSIONS: Dict[str, Session] = {}


def get_session(sid: str, *, create: bool = False) -> Session:
    if not re.fullmatch(r"[0-9a-f]{10}", sid):
        raise HTTPException(status_code=400, detail="非法会话 ID")
    if sid not in SESSIONS:
        from core.workspace import ROOT
        if not create and not (ROOT / sid).is_dir():
            raise HTTPException(status_code=404, detail="会话不存在")
        SESSIONS[sid] = Session(sid)  # 重启后按 sid 恢复工作区
    return SESSIONS[sid]


def spawn_agent(sess: Session, agent_key: str, instruction: str = "", task_id: str | None = None) -> tuple:
    """启动 Agent 后台任务；重复运行时拒绝。"""
    if agent_key not in AGENT_CLASSES:
        return False, "未知 Agent"
    if sess.backing_up:
        return False,'项目正在备份，请稍后再启动任务'
    if agent_key in sess.running:
        return False, f"{AGENT_NAMES[agent_key]}正在运行中，请稍候"
    if not sess.profile:
        return False, "请先完成背景信息录入"
    if sess.analyzing:
        return False, "背景信息正在分析，请完成后再启动 Agent"
    agent = AGENT_CLASSES[agent_key](sess)
    parent_id = TASK_CONTEXT.get()
    if task_id:
        job = sess.business.get('tasks',task_id)
        if not job or job['status']!='queued' or job['agent']!=agent_key:
            return False, '任务状态不允许启动'
    else:
        parent = sess.business.get('tasks',parent_id) if parent_id else None
        job = sess.business.save_record('tasks',Task(title=(instruction or AGENT_NAMES[agent_key])[:160],
            agent=agent_key,instruction=instruction,criteria='产物通过静态检查，由负责人按需求验收',
            goal_id=parent.get('goal_id','') if parent else '').model_dump(mode='json'))
        sess.business.update('tasks',job['id'],parent_id=parent_id or '',category='consultation' if agent.is_question(instruction) else 'deliverable')
    sess.business.update('tasks',job['id'],status='running',error='',profile_fingerprint=profile_fingerprint(sess.profile),
                         category='consultation' if agent.is_question(instruction) else 'deliverable')
    sync_plan(sess.business)
    sess.running.add(agent_key)
    sess.bus.emit(agent_key, "state", "任务已启动", {"running": True})

    async def _run() -> None:
        token = TASK_CONTEXT.set(job['id'])
        usage_token = USAGE_CONTEXT.set({'store':sess.business,'task_id':job['id']})
        try:
            before = file_state(sess.ws)
            await agent.run(instruction)
            validation_task=asyncio.create_task(asyncio.to_thread(complete_run,sess,job['id'],before))
            try:
                await asyncio.shield(validation_task)
            except asyncio.CancelledError:
                # Finish the bounded file check before publishing the paused
                # state; a worker thread must not overwrite it afterward.
                await asyncio.gather(validation_task,return_exceptions=True)
                raise
            if agent_key in ("marketing", "developer"):
                AssistantAgent(sess).absorb_feedback(agent_key)
        except Exception as exc:  # noqa: BLE001
            sess.business.update('tasks',job['id'],status='error',error=str(exc)[:1500])
            sess.business.notification('任务失败：'+job['title'],job['id'],'urgent')
            agent.log("error", f"❌ 运行异常：{exc}")
        except asyncio.CancelledError:
            sess.business.update('tasks',job['id'],status='interrupted',error='任务已暂停或服务停止，请检查已有产物再恢复')
            raise
        finally:
            TASK_CONTEXT.reset(token)
            USAGE_CONTEXT.reset(usage_token)
            sess.running.discard(agent_key)
            sess.bus.emit(agent_key, "state", "任务已结束", {"running": False})

    task = asyncio.create_task(_run())
    ACTIVE_JOBS[job['id']] = task
    task.add_done_callback(lambda _: ACTIVE_JOBS.pop(job['id'],None))
    RUNNER_TASKS.add(task)
    task.add_done_callback(RUNNER_TASKS.discard)
    return True, f"{AGENT_NAMES[agent_key]}已启动"


async def schedule_once():
    from datetime import datetime
    from decimal import Decimal
    for sess in list(SESSIONS.values()):
        if sess.backing_up:
            continue
        for goal in sess.business.list('goals'):
            if goal['status']!='active':
                continue
            if goal.get('deadline') and goal['deadline'][:10]<=datetime.now().date().isoformat():
                sess.business.notification('经营目标已到期，请复盘：'+goal['title'],goal['id'],'urgent',repeat=False)
            spent=sum((Decimal(r['amount']) for r in sess.business.list('ledger',10000)
                       if r['kind']=='expense' and r.get('goal_id')==goal['id']),Decimal(0))
            if Decimal(goal['budget'])>0 and spent>Decimal(goal['budget']):
                sess.business.notification('经营目标支出超过预算：'+goal['title'],goal['id'],'urgent',repeat=False)
        for job in sorted(sess.business.list('tasks'),key=lambda row:(row.get('priority')!='high',row['created'])):
            if job['status']=='waiting':
                children = [t for t in sess.business.list('tasks') if t.get('parent_id')==job['id']]
                if children and all(t['status']=='accepted' for t in children):
                    sess.business.update('tasks',job['id'],status='review')
                    sess.business.notification('调度任务待验收：'+job['title'],job['id'])
                continue
            if job['status']!='queued' or job['agent'] in sess.running or sess.analyzing:
                continue
            if job.get('scheduled_at') and datetime.fromisoformat(job['scheduled_at']).timestamp()>__import__('time').time():
                continue
            if any((sess.business.get('tasks',dependency) or {}).get('status')!='accepted' for dependency in job.get('dependencies',[])):
                continue
            if not sess.profile:
                sess.business.update('tasks',job['id'],status='paused',error='请先完成创业背景录入')
                continue
            spawn_agent(sess,job['agent'],job['instruction'],job['id'])


async def schedule_jobs():
    while True:
        try:
            await schedule_once()
        except Exception as exc:
            # A malformed persisted record must not kill the scheduler.
            print('Task scheduler error:',type(exc).__name__)
        await asyncio.sleep(2)


async def run_analysis(sess: Session) -> None:
    """后台分析任务，进度通过事件总线实时推送。"""
    b = sess.bus
    usage_token=USAGE_CONTEXT.set({'store':sess.business,'task_id':'analysis'})
    try:
        b.emit("system", "analysis", "🔍 正在读取你的背景信息…", {"status": "analyzing", "progress": 10})
        await asyncio.sleep(0.3)
        b.emit("system", "analysis", "🏫 正在解析学校与专业画像…", {"status": "analyzing", "progress": 30})
        await asyncio.sleep(0.3)
        b.emit("system", "analysis", "📍 正在分析所在地人口结构与消费特征…", {"status": "analyzing", "progress": 55})
        await asyncio.sleep(0.3)
        b.emit("system", "analysis", "🧭 正在匹配创业方向与本地需求关系…", {"status": "analyzing", "progress": 75})
        profile=dict(sess.profile)
        profile['verified_business_context']=sess.business.knowledge_context()
        result = await analyze_profile(
            profile,
            sess.llm,
            on_progress=lambda msg: b.emit("system", "analysis", msg, {"status": "analyzing", "progress": 85}),
        )
        result['sources']=[{k:s[k] for k in ('id','title','url','date')} for s in sess.business.list('sources') if s['verified']]
        sess.analysis = result
        sess.ws.save_analysis(result)
        b.emit(
            "system",
            "analysis",
            f"✅ 分析完成！本地需求匹配度 {result['demand']['fit_score']}/100，点击右上角「分析报告」查看详情",
            {"status": "done", "progress": 100, "analysis": result},
        )
    except Exception as exc:  # noqa: BLE001
        sess.analysis_error = "分析失败，请重新保存背景信息后重试"
        b.emit("system", "analysis", f"❌ 分析失败：{exc}", {"status": "error"})
    finally:
        USAGE_CONTEXT.reset(usage_token)
        sess.analyzing = False


# ---------------------------------------------------------------------------
# REST API
# ---------------------------------------------------------------------------
class ProfileIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, str_max_length=10000)
    school: str = Field(min_length=1)
    major: str = Field(min_length=1)
    province: str = Field(min_length=1)
    city: str = Field(min_length=1)
    district: str = Field(min_length=1)
    direction: str = Field(min_length=1)
    background: str = Field(min_length=1)
    strengths: str = Field(default='', max_length=2000)


class RunIn(BaseModel):
    instruction: str = ""


@app.post("/api/session")
async def create_session(request: Request) -> Dict[str, Any]:
    sid = uuid.uuid4().hex[:10]
    sess = get_session(sid, create=True)
    ACCOUNTS.assign(sid,request.state.user['id'])
    return {"sid": sid, "session": sess.public()}


@app.get("/api/session/{sid}")
async def get_session_info(sid: str) -> Dict[str, Any]:
    return get_session(sid).public()


@app.post("/api/session/{sid}/profile")
async def save_profile(sid: str, profile: ProfileIn) -> Dict[str, Any]:
    """一级页面提交（或二级页面编辑）背景信息 → 触发重新分析。"""
    sess = get_session(sid)
    async with sess.profile_lock:
        if sess.running:
            raise HTTPException(status_code=409, detail="请等待 Agent 任务结束后再修改背景信息")
        if sess.backing_up:
            raise HTTPException(status_code=409,detail='项目正在备份，请稍后再修改背景')
        if sess.analysis_task and not sess.analysis_task.done():
            sess.analysis_task.cancel()
            try:
                await sess.analysis_task
            except asyncio.CancelledError:
                pass
        sess.profile = profile.model_dump()
        sess.ws.save_profile(sess.profile)
        sync_plan(sess.business)
        sess.analysis = None
        sess.ws.save_analysis(None)
        sess.analysis_error = None
        sess.analyzing = True
        sess.analysis_task = asyncio.create_task(run_analysis(sess))
        RUNNER_TASKS.add(sess.analysis_task)
        sess.analysis_task.add_done_callback(RUNNER_TASKS.discard)
        return {"sid": sid, "analyzing": True, "profile": sess.profile}


@app.get("/api/session/{sid}/analysis")
async def get_analysis(sid: str) -> Dict[str, Any]:
    sess = get_session(sid)
    return {"analyzing": sess.analyzing, "analysis": sess.analysis, "analysis_error": sess.analysis_error}


@app.get("/api/session/{sid}/logs")
async def get_logs(sid: str, agent: str = "", limit: int = 300) -> Dict[str, Any]:
    sess = get_session(sid)
    history = sess.bus.history(agent or None, limit=max(1, min(limit, 1000)))
    return {"agent": agent, "logs": history}


@app.get("/api/session/{sid}/file")
async def get_file(sid: str, path: str) -> Dict[str, Any]:
    sess = get_session(sid)
    try:
        content = sess.ws.read_file(path)
    except ValueError:
        raise HTTPException(status_code=400, detail="非法路径")
    if content is None:
        raise HTTPException(status_code=404, detail="文件不存在")
    return {"path": path, "content": content}


@app.post("/api/session/{sid}/agent/{agent_key}/run")
async def run_agent(sid: str, agent_key: str, body: RunIn) -> Dict[str, Any]:
    sess = get_session(sid)
    ok, msg = spawn_agent(sess, agent_key, body.instruction)
    return {"started": ok, "message": msg, "running": sorted(sess.running)}


@app.get("/api/session/{sid}/calendar.ics")
async def download_calendar(sid: str) -> Response:
    sess = get_session(sid)
    plan = sess.ws.load_plan()
    nodes = (plan or {}).get("nodes") or []
    if not nodes:
        raise HTTPException(status_code=404, detail="请先让助理 Agent 制定计划")
    from core.ics import build_ics
    from urllib.parse import quote

    ics = build_ics(nodes, title=f"{(plan or {}).get('direction', '创业')} 关键节点")
    filename = "opc_key_nodes.ics"
    return Response(
        content=ics,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{filename}"; '
                f"filename*=UTF-8''{quote('创业关键节点提醒.ics')}"
            )
        },
    )


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    from core.wechat_desktop import desktop_status
    return {"ok": True, "llm": LLM_CLIENT.provider_name,
            "desktop": desktop_status(),
            "features": ["ai_chat", "local_file_creation", "customer_service", "customer_preflight", "desktop_status"]}


# ---------------------------------------------------------------------------
# WebSocket：实时日志流
# ---------------------------------------------------------------------------
@app.websocket("/ws/{sid}")
async def ws_endpoint(websocket: WebSocket, sid: str):
    user = ACCOUNTS.user(websocket.cookies.get(COOKIE))
    if not user or not ACCOUNTS.owns(sid,user['id']) or not same_origin(websocket.headers.get('origin'),websocket.url):
        await websocket.close(code=1008)
        return
    try:
        sess = get_session(sid)
    except (HTTPException, ValueError):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    queue = sess.bus.subscribe()

    import anyio

    try:
        async with anyio.create_task_group() as tasks:
            async def receiver():
                try:
                    while True:
                        await websocket.receive_text()
                except (WebSocketDisconnect, RuntimeError):
                    pass
                finally:
                    tasks.cancel_scope.cancel()

            async def sender():
                try:
                    while True:
                        await websocket.send_json(await queue.get())
                except (WebSocketDisconnect, RuntimeError, OSError):
                    pass
                finally:
                    tasks.cancel_scope.cancel()

            tasks.start_soon(receiver)
            tasks.start_soon(sender)
    finally:
        sess.bus.unsubscribe(queue)


app.include_router(support_router(get_session))
app.include_router(business_router(get_session,spawn_agent,ACTIVE_JOBS))
app.include_router(restore_router(get_session))
app.include_router(chat_router(get_session))

# 生产模式：若前端已构建（frontend/dist），由后端直接托管静态页面
_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _DIST_DIR.exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=str(_DIST_DIR), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=False)
