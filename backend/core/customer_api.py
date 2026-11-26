from urllib.parse import urlparse
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from core.customer_service import CustomerServiceAgent, SupportConfig
from core.wechat_desktop import DesktopError


def require_local_desktop(request: Request):
    local = {'localhost', '127.0.0.1', '::1'}
    if request.client is None or request.client.host not in local or request.url.hostname not in local:
        raise HTTPException(403, '微信桌面控制仅允许从本机访问')
    if request.headers.get('x-opc-desktop') != '1':
        raise HTTPException(403, '缺少桌面控制请求标记')
    origin = request.headers.get('origin')
    if origin:
        parsed = urlparse(origin)
        allowed = {f'http://{host}:5173' for host in ('localhost', '127.0.0.1')}
        allowed.add(f'{request.url.scheme}://{request.url.netloc}')
        if origin not in allowed or parsed.hostname not in local:
            raise HTTPException(403, '不允许此页面控制微信')


class StartIn(BaseModel):
    mode: str = 'draft'


class SendIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)


class ResolveIn(BaseModel):
    outcome: Literal['sent', 'not_sent']


def support_router(get_session):
    router = APIRouter(prefix='/api/session/{sid}/customer', dependencies=[Depends(require_local_desktop)])

    def agent(sid):
        session = get_session(sid)
        if session.customer is None:
            session.customer = CustomerServiceAgent(session)
        return session.customer

    async def perform(service, action):
        try:
            await action
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        except DesktopError as exc:
            raise HTTPException(503, str(exc)) from None
        except Exception:
            raise HTTPException(503, '微信客户端操作失败，请检查窗口状态并重新连接') from None
        return service.state()

    @router.get('')
    async def status(sid: str):
        return agent(sid).state()

    @router.put('/config')
    async def save(sid: str, body: SupportConfig):
        service = agent(sid)
        return await perform(service, service.save_config(body))

    @router.post('/connect')
    async def connect(sid: str):
        service = agent(sid)
        return await perform(service, service.connect())

    @router.post('/check')
    async def check(sid: str):
        service = agent(sid)
        return await perform(service, service.check_readiness())

    @router.post('/preview')
    async def preview(sid: str):
        try:
            return await agent(sid).preview()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        except DesktopError as exc:
            raise HTTPException(503, str(exc)) from None
        except Exception as exc:
            raise HTTPException(503, f'窗口截图失败：{type(exc).__name__}；请检查桌面依赖和微信窗口') from None

    @router.post('/start')
    async def start(sid: str, body: StartIn):
        service = agent(sid)
        return await perform(service, service.start(body.mode))

    @router.post('/stop')
    async def stop(sid: str):
        service = agent(sid)
        return await perform(service, service.stop())

    @router.post('/self-test')
    async def self_test(sid: str):
        service = agent(sid)
        return await perform(service, service.self_test())

    @router.post('/messages/{ident}/send')
    async def send(sid: str, ident: str, body: SendIn):
        service = agent(sid)
        return await perform(service, service.send_draft(ident, body.text))

    @router.post('/messages/{ident}/draft')
    async def draft(sid: str, ident: str, body: SendIn):
        service = agent(sid)
        return await perform(service, service.stage_draft(ident, body.text))

    @router.post('/messages/{ident}/resolve')
    async def resolve(sid: str, ident: str, body: ResolveIn):
        service = agent(sid)
        return await perform(service, service.resolve_uncertain(ident, body.outcome))

    return router
