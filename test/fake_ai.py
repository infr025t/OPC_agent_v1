"""Synthetic model for isolated UI tests; never calls an external provider."""
import asyncio
import json


class FakeAI:
    available = True
    model = 'synthetic-test-model'
    provider_name = model

    async def chat(self, system, user, **kwargs):
        if '项目开发助手' in system:
            return json.dumps({'summary':'合成文件方案','files':[
                {'path':'src/app.js','content':'const synthetic = true;\n'},
                {'path':'README.md','content':'# 合成测试项目\n'},
            ]},ensure_ascii=False)
        return json.dumps({'summary':'合成分析，仅用于隔离界面测试'},ensure_ascii=False)

    async def stream_chat(self, messages, **kwargs):
        for chunk in ('这是','合成测试','的实时回复。'):
            await asyncio.sleep(.4)
            yield chunk
