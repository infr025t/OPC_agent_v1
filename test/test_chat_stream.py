"""Provider protocol checks using a fake HTTP transport; no network or desktop."""
import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from core.llm import LLM
from core.business import USAGE_CONTEXT


class Chunks(httpx.AsyncByteStream):
    def __init__(self,text):
        self.data=text.encode()
    async def __aiter__(self):
        for offset in range(0,len(self.data),7):
            yield self.data[offset:offset+7]


class Usage:
    def __init__(self):self.record=None
    def allow_ai(self):pass
    def put(self,kind,data):self.record=data;return {'id':'synthetic'}
    def update(self,kind,ident,**changes):self.record.update(changes)


def sse(*values):
    return ''.join('data: '+(v if isinstance(v,str) else json.dumps(v,ensure_ascii=False))+'\n\n' for v in values)


class StreamTests(unittest.TestCase):
    def scenario(self,response,stop=False):
        captured=[];usage=Usage();original=httpx.AsyncClient
        def handle(request):
            captured.append(json.loads(request.content))
            return response
        async def run():
            model=LLM();model.api_key='synthetic-key';model.base_url='https://synthetic.invalid/v1'
            token=USAGE_CONTEXT.set({'store':usage,'task_id':'synthetic-chat'})
            try:
                with patch('core.llm.httpx.AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs)):
                    stream=model.stream_chat([{'role':'user','content':'合成问题'}])
                    if stop:
                        result=await anext(stream);await stream.aclose();return result
                    return ''.join([chunk async for chunk in stream])
            finally:USAGE_CONTEXT.reset(token)
        return run,captured,usage

    def test_split_utf8_stream_and_usage(self):
        response=httpx.Response(200,stream=Chunks(sse(
            {'choices':[{'delta':{'reasoning_content':'不应显示'}}]},
            {'choices':[{'delta':{'content':'你好'}}]},
            {'choices':[{'delta':{'content':'，合成用户。'}}]},
            {'choices':[],'usage':{'prompt_tokens':10,'completion_tokens':20,'total_tokens':30}},'[DONE]')))
        run,captured,usage=self.scenario(response)
        self.assertEqual(asyncio.run(run()),'你好，合成用户。')
        self.assertTrue(captured[0]['stream']);self.assertEqual(captured[0]['messages'][0]['content'],'合成问题')
        self.assertEqual(usage.record['status'],'ok');self.assertEqual(usage.record['total_tokens'],30)
        self.assertTrue(usage.record['usage_reported'])

    def test_cancel_closes_upstream_and_records_interruption(self):
        response=httpx.Response(200,stream=Chunks(sse({'choices':[{'delta':{'content':'部分'}}]},'[DONE]')))
        run,_,usage=self.scenario(response,stop=True)
        self.assertEqual(asyncio.run(run()),'部分');self.assertEqual(usage.record['status'],'interrupted')

    def test_failed_key_does_not_expose_provider_body(self):
        run,_,usage=self.scenario(httpx.Response(401,json={'error':'synthetic-key'}))
        with self.assertRaisesRegex(ValueError,'HTTP 401') as result:asyncio.run(run())
        self.assertNotIn('synthetic-key',str(result.exception));self.assertEqual(usage.record['status'],'failed')

    def test_missing_end_marker_is_not_reported_as_success(self):
        response=httpx.Response(200,stream=Chunks(sse({'choices':[{'delta':{'content':'不完整'}}]})))
        run,_,usage=self.scenario(response)
        with self.assertRaisesRegex(ValueError,'连接中断'):asyncio.run(run())
        self.assertEqual(usage.record['status'],'failed')


if __name__=='__main__':unittest.main()
