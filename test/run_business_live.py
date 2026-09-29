"""Opt-in real model integration using synthetic data and a temporary workspace."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from fastapi.testclient import TestClient
import main
from core.customer_service import SupportStore,SupportConfig,CustomerServiceAgent

def run():
 with tempfile.TemporaryDirectory() as temp,patch('core.workspace.ROOT',Path(temp)):
  main.SESSIONS.clear();main.BUS.sessions.clear()
  with TestClient(main.app,headers={'X-OPC-Request':'1'}) as client:
   def request(method,path,data=None):
    r=client.request(method,path,json=data)
    if r.status_code!=200:raise RuntimeError(f'{path}: {r.status_code} {r.text[:400]}')
    return r.json()
   request('POST','/api/auth/register',{'username':'synthetic-live','password':'synthetic-test-password'})
   sid=request('POST','/api/session')['sid'];base=f'/api/session/{sid}/business';session=main.SESSIONS[sid]
   if not session.llm.available:raise RuntimeError('Stored model key unavailable')
   request('POST',base+'/records/products',{'data':{'name':'美式咖啡','variant':'中杯','price':'12.50','approved':True,'description':'现磨咖啡，无糖；这是合成测试资料'}})
   goal=request('POST',base+'/records/goals',{'data':{'title':'合成测试：两周验证校园咖啡需求','target_revenue':100,'budget':50,'deadline':'2026-10-15','criteria':'访谈五位合成客户、交付页面、保存实际发布和验收凭据'}})
   print('Checking AI goal decomposition...',flush=True)
   planned=request('POST',base+f"/goals/{goal['id']}/plan",{})
   assert len(planned['tasks'])>=3 and not planned['automatic_start']
   assert all(t['status']=='planned' for t in planned['tasks'])
   source=request('POST',base+'/imports',{'name':'synthetic-calculator','files':{'src/total.js':'function total(price,quantity) { return price + quantity; }\n'}})
   print('Checking AI workspace edit proposal...',flush=True)
   edit=request('POST',base+f"/imports/{source['id']}/propose",{'instruction':'修复 total 的金额计算：单价乘以数量，保留函数名和参数。不要增加其他功能。'})
   assert edit['status']=='draft' and len(edit['files'])==1 and edit['files'][0]['path']=='src/total.js'
   if not all(c['ok'] for c in edit['checks']):raise RuntimeError('Proposal checks: '+json.dumps(edit['checks'],ensure_ascii=False))
   assert '*' in edit['files'][0]['after']
   agent=object.__new__(CustomerServiceAgent);agent.session=session;agent.config=SupportConfig(target='合成客户',use_ai=True)
   agent.store=SupportStore(sid)
   print('Checking AI customer reply using approved business knowledge...',flush=True)
   reply=asyncio.run(agent.reply('中杯美式咖啡有什么特点？'))
   assert reply and ('无糖' in reply or '现磨' in reply)
   usage=session.business.list('usage');assert len(usage)==3 and all(u['status']=='ok' and u['usage_reported'] for u in usage)
   print(json.dumps({'model':session.llm.model,'tasks':len(planned['tasks']),'proposed_files':[f['path'] for f in edit['files']],
     'static_checks_passed':True,'customer_reply':reply,'reported_tokens':session.business.metrics()['ai_tokens'],'desktop_actions':0},ensure_ascii=False))
  main.SESSIONS.clear();main.BUS.sessions.clear()
if __name__=='__main__':run()
