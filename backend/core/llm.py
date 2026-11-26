"""OpenAI 兼容 LLM 客户端（默认 DeepSeek deepseek-flash）。

配置优先级：环境变量 > backend/.env 文件 > 内置默认值。
未配置密钥时自动降级为内置模板生成，保证离线可用。

环境变量 / .env：
  OPENAI_BASE_URL  默认 https://api.deepseek.com/v1
  OPENAI_API_KEY   或 DEEPSEEK_API_KEY
  OPENAI_MODEL     默认 deepseek-flash
"""
from __future__ import annotations

import os
import asyncio
from pathlib import Path
from typing import Optional

import httpx

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _load_dotenv() -> None:
    """极简 .env 加载：已存在的环境变量优先。"""
    if not _ENV_FILE.exists():
        return
    try:
        for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except Exception:  # noqa: BLE001
        pass


_load_dotenv()


class LLM:
    def __init__(self) -> None:
        self.base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
        self.api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
        self.model = os.environ.get("OPENAI_MODEL", "deepseek-flash")

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    @property
    def provider_name(self) -> str:
        return self.model if self.available else "内置模板引擎（未配置 LLM 密钥）"

    async def stream_chat(self, messages, temperature=0.6, max_tokens=6000):
        """Stream answer text with the existing provider and account usage limits."""
        if not self.available:
            raise ValueError('尚未配置模型 API key，请检查本机模型配置')
        from core.business import USAGE_CONTEXT
        context = USAGE_CONTEXT.get()
        usage_id = None
        if context:
            context['store'].allow_ai()
            usage_id = context['store'].put('usage', {'model':self.model,'task_id':context.get('task_id','chat'),
                'status':'pending','total_tokens':0,'prompt_tokens':0,'completion_tokens':0})['id']
        status, usage, received, finished = 'interrupted', {}, False, False
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180.0,connect=10.0)) as client:
                async with client.stream('POST',f'{self.base_url}/chat/completions',
                    headers={'Authorization':f'Bearer {self.api_key}','Content-Type':'application/json'},
                    json={'model':self.model,'messages':messages,'temperature':temperature,'max_tokens':max_tokens,
                          'stream':True,'stream_options':{'include_usage':True}}) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line.startswith('data:'):
                            continue
                        payload = line[5:].strip()
                        if payload == '[DONE]':
                            finished = True
                            break
                        if not payload:
                            continue
                        import json
                        data = json.loads(payload)
                        if data.get('error'):
                            raise ValueError('模型服务未能生成回复，请检查模型配置或稍后重试')
                        if data.get('usage'):
                            usage = data['usage']
                        for choice in data.get('choices',[]):
                            chunk = (choice.get('delta') or {}).get('content')
                            if isinstance(chunk,str) and chunk:
                                received = True
                                yield chunk
                            if choice.get('finish_reason') == 'length':
                                raise ValueError('回复达到长度上限，可以要求继续回答')
            if not received or not finished:
                raise ValueError('模型回复为空或连接中断，请重试')
            status = 'ok'
        except httpx.HTTPStatusError as exc:
            status = 'failed'
            raise ValueError(f'模型服务返回 HTTP {exc.response.status_code}，请检查密钥、模型名称和服务额度') from None
        except (httpx.HTTPError, ValueError) as exc:
            status = 'failed'
            if isinstance(exc,ValueError):
                raise
            raise ValueError('无法连接模型服务，请检查网络后重试') from None
        finally:
            if context and usage_id:
                context['store'].update('usage',usage_id,status=status,
                    prompt_tokens=int(usage.get('prompt_tokens') or 0),completion_tokens=int(usage.get('completion_tokens') or 0),
                    total_tokens=int(usage.get('total_tokens') or 0),usage_reported=bool(usage))

    async def chat(
        self,
        system: str,
        user: str,
        temperature: float = 0.7,
        max_tokens: int = 4000,
    ) -> Optional[str]:
        """返回文本；失败或未配置时返回 None（调用方降级到模板）。

        注意：deepseek-flash 为推理模型，reasoning tokens 计入 max_tokens，
        调用方需给足预算（分析/创作建议 4000-6000）。
        """
        if not self.available:
            return None
        from core.business import USAGE_CONTEXT
        context = USAGE_CONTEXT.get()
        usage_id = None
        if context:
            context['store'].allow_ai()
            usage_id = context['store'].put('usage',{'model':self.model,'task_id':context.get('task_id',''),
                 'status':'pending','total_tokens':0,'prompt_tokens':0,'completion_tokens':0})['id']
        try:
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": False,
            }
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=10.0)) as client:
                resp = await client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                content = (data["choices"][0]["message"]["content"] or "").strip()
                if context:
                    usage = data.get('usage') or {}
                    context['store'].update('usage',usage_id,status='ok' if content else 'empty',
                        prompt_tokens=int(usage.get('prompt_tokens') or 0),completion_tokens=int(usage.get('completion_tokens') or 0),
                        total_tokens=int(usage.get('total_tokens') or 0),usage_reported=bool(usage))
                return content or None
        except asyncio.CancelledError:
            if context and usage_id:
                context['store'].update('usage',usage_id,status='interrupted',usage_reported=False)
            raise
        except Exception as exc:  # noqa: BLE001
            if context and usage_id:
                context['store'].update('usage',usage_id,status='failed')
            print(f"[LLM] 调用失败：{type(exc).__name__}，请检查模型配置或网络")
            return None
