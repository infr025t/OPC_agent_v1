"""Opt-in model connectivity check; never prints credentials or customer data."""
import asyncio
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from core.llm import LLM

async def run():
    llm = LLM()
    result = await llm.chat('这是连接测试。仅回复：模型连接正常。', '请确认连接。', max_tokens=100)
    print(json.dumps({'configured':llm.available,'model':llm.model,'reply':result},ensure_ascii=False))
    if not result:
        raise SystemExit(1)

if __name__ == '__main__':
    asyncio.run(run())
