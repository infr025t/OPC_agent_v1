"""Isolated business/auth/workflow tests; never constructs a desktop driver."""
import asyncio
import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
os.environ['OPENAI_API_KEY']=''
os.environ['DEEPSEEK_API_KEY']=''
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import main
from core.auth import ACCOUNTS,COOKIE,same_origin
from core.business import BusinessStore
from core.workflow import validate,accept_task,complete_run,file_state,queue_task,profile_fingerprint,sync_plan
from core.customer_service import SupportStore,SupportConfig,CustomerServiceAgent

class BusinessTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
  self.root_patch=patch('core.workspace.ROOT',self.root);self.root_patch.start()
  main.SESSIONS.clear();main.BUS.sessions.clear()
  self.client=TestClient(main.app,headers={'X-OPC-Request':'1'},base_url='http://localhost:8000')
  response=self.client.post('/api/auth/register',json={'username':'alice','password':'password-alice-123'})
  self.assertEqual(response.status_code,200)
  self.user=response.json()['user']
  self.sid=self.client.post('/api/session').json()['sid'];self.session=main.SESSIONS[self.sid]
  self.store=self.session.business;self.base=f'/api/session/{self.sid}/business'
 def tearDown(self):
  self.client.close();main.SESSIONS.clear();main.BUS.sessions.clear();self.root_patch.stop();self.temp.cleanup()
 def create(self,kind,data):
  r=self.client.post(self.base+'/records/'+kind,json={'data':data});self.assertEqual(r.status_code,200,r.text);return r.json()
 def task(self,**extra):
  return self.create('tasks',{'title':'交付测试','agent':'manual','criteria':'实际凭据通过审核',**extra})
 def update(self,kind,row,data):
  return self.client.put(f"{self.base}/records/{kind}/{row['id']}",json={'version':row['version'],'data':data})
 def action(self,task,action,evidence=''):
  return self.client.post(f"{self.base}/tasks/{task['id']}/action",json={'action':action,'evidence':evidence})
 def fixture_product(self):
  customer=self.create('customers',{'name':'合成客户'})
  product=self.create('products',{'name':'美式咖啡','variant':'中杯','aliases':['美式'],'price':'12.50','approved':True})
  return customer,product
 def test_accounts_restart_cookie_and_password_storage(self):
  token=self.client.cookies.get(COOKIE)
  main.SESSIONS.clear();main.BUS.sessions.clear()
  with TestClient(main.app) as restarted:
   restarted.cookies.set(COOKIE,token)
   self.assertEqual(restarted.get('/api/auth/me').json()['user']['id'],self.user['id'])
   self.assertEqual(restarted.get(f'/api/session/{self.sid}').status_code,200)
  with ACCOUNTS.db() as db:
   row=dict(db.execute('SELECT * FROM users').fetchone())
   self.assertNotIn('password-alice-123',str(row));self.assertEqual(len(row['digest']),64)
  self.client.post('/api/auth/logout')
  self.client.cookies.set(COOKIE,token)
  self.assertEqual(self.client.get(f'/api/session/{self.sid}').status_code,401)
 def test_account_isolation_csrf_and_websocket(self):
  guest=TestClient(main.app,base_url='http://localhost:8000')
  self.assertEqual(guest.get(f'/api/session/{self.sid}').status_code,401)
  self.assertEqual(self.client.post('/api/session',headers={'X-OPC-Request':''}).status_code,403)
  self.assertEqual(self.client.post('/api/session',headers={'Origin':'https://evil.example'}).status_code,403)
  guest.headers['X-OPC-Request']='1'
  guest.post('/api/auth/register',json={'username':'bob','password':'password-bob-123'})
  for path in ('', '/files?path=profile.json','/logs','/business','/business/backup'):
   self.assertEqual(guest.get(f'/api/session/{self.sid}'+path).status_code,404)
  with self.assertRaises(WebSocketDisconnect):
   with guest.websocket_connect(f'ws://localhost:8000/ws/{self.sid}'):pass
  with self.assertRaises(WebSocketDisconnect):
   with self.client.websocket_connect(f'ws://localhost:8000/ws/{self.sid}',headers={'Origin':'https://evil.example'}):pass
  with self.client.websocket_connect(f'ws://localhost:8000/ws/{self.sid}',headers={'Origin':'http://localhost:8000'}) as ws:ws.send_text('ping')
  self.assertEqual(len(self.session.bus.subscribers),0)
  self.assertTrue(same_origin('https://example.com',SimpleNamespace(scheme='wss',netloc='example.com',hostname='example.com')))
  guest.close()
 def test_first_account_legacy_migration_only_once(self):
  legacy=main.get_session('f'*10,create=True)
  # First account already exists, so later registration cannot adopt this orphan.
  self.client.post('/api/auth/register',json={'username':'charlie','password':'password-charlie-123'})
  self.assertEqual(self.client.get('/api/session/'+legacy.sid).status_code,404)
  with tempfile.TemporaryDirectory() as other,patch('core.workspace.ROOT',Path(other)):
   (Path(other)/('a'*10)).mkdir()
   first=ACCOUNTS.register('first','long-password');second=ACCOUNTS.register('second','long-password')
   self.assertTrue(ACCOUNTS.owns('a'*10,first['id']));self.assertFalse(ACCOUNTS.owns('a'*10,second['id']))
 def test_login_lockout(self):
  for _ in range(5):
   self.assertEqual(self.client.post('/api/auth/login',json={'username':'alice','password':'wrong-password'}).status_code,401)
  self.assertEqual(self.client.post('/api/auth/login',json={'username':'alice','password':'password-alice-123'}).status_code,429)
 def test_orders_prices_versions_and_evidence(self):
  customer,p=self.fixture_product()
  data={'customer_id':customer['id'],'product_id':p['id'],'quantity':3}
  order=self.create('orders',data);self.assertEqual(order['total'],'37.50')
  forged=self.client.post(self.base+'/records/orders',json={'data':{**data,'unit_price':'0'}})
  self.assertEqual(forged.status_code,422)
  product={k:p[k] for k in ('name','variant','aliases','price','approved','available','description')};product['price']='99.00'
  self.assertEqual(self.update('products',p,product).status_code,200)
  self.assertEqual(self.update('products',p,product).status_code,422)
  r=self.update('orders',order,{**data,'quantity':2,'status':'confirmed'});self.assertEqual(r.json()['total'],'25.00')
  order=r.json()
  self.assertEqual(self.update('orders',order,{**data,'status':'delivered'}).status_code,422)
  r=self.update('orders',order,{**data,'status':'delivered','evidence':'客户签收凭据'});self.assertEqual(r.status_code,200)
  self.assertEqual(self.update('orders',r.json(),data).status_code,422)
  self.assertEqual(self.store.metrics()['income'],'0.00')
 def test_inquiry_concurrent_idempotence_and_order_draft(self):
  self.fixture_product()
  with ThreadPoolExecutor(max_workers=4) as pool:
   results=list(pool.map(lambda _:self.store.inquiry('synthetic-msg','合成微信客户','我要中杯美式咖啡'),range(8)))
  self.assertEqual(len({r['id'] for r in results}),1)
  self.assertEqual(len(self.store.list('orders')),1)
  self.assertEqual(self.store.list('orders')[0]['status'],'draft')
  self.assertEqual(len(self.store.list('tickets')),1)
  self.assertEqual(len(self.store.list('notifications')),1)
  ticket=self.store.inquiry('synthetic-refund','合成微信客户','退款，验证码1234')
  self.assertEqual(ticket['priority'],'urgent');self.assertEqual(len(self.store.list('orders')),1)
 def test_confirmed_knowledge_and_source(self):
  self.create('products',{'name':'尚未确认产品','price':999})
  self.create('knowledge',{'title':'未确认','content':'未经确认资料'})
  self.create('knowledge',{'title':'已确认','content':'人工核实营业时间','approved':True})
  self.assertNotIn('未经确认资料',self.store.knowledge_context());self.assertNotIn('999',self.store.knowledge_context())
  self.assertIn('人工核实营业时间',self.store.knowledge_context())
  r=self.client.post(self.base+'/records/sources',json={'data':{'title':'来源','excerpt':'数据','verified':True}})
  self.assertEqual(r.status_code,422)
  self.create('sources',{'title':'经营调研','excerpt':'测试来源','date':'2026-09-29','url':'https://example.org','verified':True})
  self.assertIn('https://example.org',self.store.knowledge_context())
 def test_money_metrics_and_real_campaign_proof(self):
  self.create('ledger',{'kind':'income','amount':'0.10','note':'实际记录一','evidence':'凭据一'})
  self.create('ledger',{'kind':'income','amount':'0.20','note':'实际记录二','evidence':'凭据二'})
  self.create('ledger',{'kind':'expense','amount':'0.05','note':'成本','evidence':'凭据三'})
  self.assertEqual(self.store.metrics()['profit'],'0.25')
  campaign={'title':'合成文案','channel':'测试平台','content':'测试','status':'published'}
  self.assertEqual(self.client.post(self.base+'/records/campaigns',json={'data':campaign}).status_code,422)
  self.assertEqual(self.create('campaigns',{**campaign,'evidence':'人工确认已发布'})['status'],'published')
 def test_artifact_checks_acceptance_and_progress(self):
  self.session.ws.save_plan({'progress':0,'phases':[]})
  t=self.task(agent='developer')
  before=file_state(self.session.ws);self.session.ws.write_file('code/app.js','const x = 1;')
  result=complete_run(self.session,t['id'],before)
  self.assertEqual(result['status'],'review');self.assertEqual(self.session.ws.load_plan()['progress'],0)
  self.assertEqual(self.action(t,'accept').status_code,422)
  self.session.ws.write_file('code/app.js','const x = ;')
  self.assertEqual(self.action(t,'accept','浏览器验收通过').status_code,422)
  self.session.ws.write_file('code/app.js','const x = 1;')
  self.assertEqual(self.action(t,'accept','已检查需求和交互').status_code,200)
  self.assertEqual(self.session.ws.load_plan()['progress'],100)
  export=self.client.get(f"{self.base}/tasks/{t['id']}/export")
  self.assertEqual(export.status_code,200)
  with zipfile.ZipFile(io.BytesIO(export.content)) as archive:
   self.assertFalse(json.loads(archive.read('ACCEPTANCE.json'))['published'])
 def test_consultation_no_artifacts_and_changed_output(self):
  self.session.ws.save_plan({'progress':0,'phases':[]})
  t=self.task(agent='developer');self.store.update('tasks',t['id'],category='consultation')
  result=complete_run(self.session,t['id'],file_state(self.session.ws))
  self.assertEqual(result['status'],'answered');self.assertEqual(self.session.ws.load_plan()['progress'],0)
  t=self.task(agent='developer');self.assertEqual(complete_run(self.session,t['id'],file_state(self.session.ws))['status'],'error')
 def test_html_and_python_checks_do_not_execute(self):
  paths={'code/index.html':'<html><head><script src="missing.js"></script></head><body></body></html>',
         'code/bad.py':'if : pass','code/bad.json':'{broken',
         'code/safe.py':'raise RuntimeError("Must never execute this")'}
  artifacts=[]
  for name,content in paths.items():
   self.session.ws.write_file(name,content);artifacts.append({'path':name,'sha256':hashlib.sha256(content.encode()).hexdigest()})
  self.assertEqual([c['ok'] for c in validate(self.session.ws,artifacts)],[False,False,False,True])
 def test_manual_evidence_dependency_cycles_and_goal(self):
  goal=self.create('goals',{'title':'合成目标','target_revenue':10,'criteria':'任务验收且收入达标'})
  a=self.task(goal_id=goal['id']);b=self.task(dependencies=[a['id']])
  self.assertEqual(self.update('tasks',a,{'title':'循环','agent':'manual','criteria':'验证','dependencies':[b['id']]}).status_code,422)
  self.assertEqual(self.action(a,'queue').status_code,422)
  self.assertEqual(self.action(a,'submit').status_code,422)
  self.assertEqual(self.action(a,'submit','真实访谈记录').status_code,200)
  self.assertEqual(self.action(a,'accept','检查访谈结果').status_code,200)
  fields={k:goal[k] for k in ('title','target_revenue','budget','deadline','criteria','status')};fields['status']='achieved'
  self.assertEqual(self.update('goals',goal,fields).status_code,422)
  self.create('ledger',{'kind':'income','amount':10,'note':'实际收入记录','evidence':'转账凭据','goal_id':goal['id']})
  self.assertEqual(self.update('goals',goal,fields).status_code,200)
 def test_scheduler_dependencies_due_time_and_pause(self):
  async def scenario():
   self.session.profile={'direction':'合成项目'}
   dep=self.task();job=self.task(agent='developer',dependencies=[dep['id']],instruction='写页面')
   queue_task(self.store,job['id'])
   with patch('main.spawn_agent') as spawn:
    await main.schedule_once();spawn.assert_not_called()
    self.store.update('tasks',dep['id'],status='accepted')
    await main.schedule_once();spawn.assert_called_once()
   self.store.update('tasks',job['id'],scheduled_at='2099-01-01T00:00:00+08:00')
   with patch('main.spawn_agent') as spawn:
    await main.schedule_once();spawn.assert_not_called()
  asyncio.run(scenario())
  job=self.task(agent='developer');self.action(job,'queue');self.assertEqual(self.action(job,'pause').json()['status'],'paused')
 def test_task_restart_is_interrupted(self):
  task=self.task(agent='developer');self.store.update('tasks',task['id'],status='running')
  restored=BusinessStore(self.session.ws);self.assertEqual(restored.get('tasks',task['id'])['status'],'interrupted')
 def test_backup_restore_nested_files_and_customer_state(self):
  self.session.ws.save_profile({'direction':'合成项目'})
  self.session.ws.write_file('code/project/nested/readme.md','合成文件')
  product=self.create('products',{'name':'合成产品','price':'1.20','approved':True})
  task=self.task(agent='developer');self.action(task,'queue')
  support=SupportStore(self.sid);support.save(SupportConfig(target='合成客户',use_ai=True))
  mid=support.insert('msg-1','合成客户','合成消息','sent');support.update(mid,'sent','已发送测试回复')
  response=self.client.get(self.base+'/backup');self.assertEqual(response.status_code,200)
  with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
   self.assertIn('.customer.sqlite3',archive.namelist());self.assertNotIn('.accounts.sqlite3',archive.namelist())
  restored=self.client.post('/api/restore',json={'archive':base64.b64encode(response.content).decode()})
  self.assertEqual(restored.status_code,200,restored.text)
  sid=restored.json()['sid'];session=main.SESSIONS[sid]
  self.assertEqual(session.ws.read_file('code/project/nested/readme.md'),'合成文件')
  self.assertEqual(session.business.get('products',product['id'])['price'],'1.20')
  self.assertEqual(session.business.get('tasks',task['id'])['status'],'paused')
  self.assertEqual(SupportStore(sid).config().target,'合成客户')
  self.assertEqual(SupportStore(sid).message(mid)['status'],'sent');self.assertIsNone(session.customer)
  self.assertTrue((self.root/self.sid).exists())
 def test_bad_archives_do_not_create_workspaces(self):
  before={p.name for p in self.root.iterdir()}
  for files in ({'../escape.txt':'bad'},{'.accounts.sqlite3':'bad'},{'code/.env':'bad'}, {'code/CON.txt':'bad'}, {'profile.json':'[]'}, {'.business.sqlite3':'bad'}, {'code/a.txt':'a','code/A.txt':'b'}):
   out=io.BytesIO()
   with zipfile.ZipFile(out,'w') as archive:
    for path,text in files.items():archive.writestr(path,text)
   r=self.client.post('/api/restore',json={'archive':base64.b64encode(out.getvalue()).decode()})
   self.assertEqual(r.status_code,422,r.text)
   self.assertEqual({p.name for p in self.root.iterdir()},before)
 def test_import_and_proposal_scope_validation(self):
  for name in ('.env','src/../a.js','node_modules/a.js','credentials.json','C:/a.js'):
   self.assertEqual(self.client.post(self.base+'/imports',json={'name':'合成','files':{name:'data'}}).status_code,422)
  source=self.client.post(self.base+'/imports',json={'name':'合成','files':{'src/app.js':'const x=1;'}}).json()
  class FakeLLM:
   available=True
   async def chat(self,*args,**kwargs):return json.dumps({'summary':'调整','files':[{'path':'src/app.js','content':'const x = ;'}]})
  self.session.llm=FakeLLM()
  r=self.client.post(f"{self.base}/imports/{source['id']}/propose",json={'instruction':'修复'})
  self.assertEqual(r.status_code,200,r.text);edit=r.json();self.assertFalse(edit['checks'][0]['ok'])
  self.assertEqual(self.client.post(f"{self.base}/edits/{edit['id']}/resolve",json={'data':{'status':'applied','hashes':{}}}).status_code,422)
  self.assertEqual(self.client.post(f"{self.base}/edits/{edit['id']}/resolve",json={'data':{'status':'rejected'}}).status_code,200)
 def test_ai_budget_checks(self):
  self.client.put(self.base+'/limits',json={'daily_calls':1,'daily_tokens':1000})
  self.store.allow_ai();self.store.put('usage',{'total_tokens':20,'status':'ok'})
  with self.assertRaises(ValueError):self.store.allow_ai()
  self.assertEqual(self.store.metrics()['ai_tokens'],20)
 def test_costs_uses_project_local_day_and_reported_usage(self):
  self.client.put(self.base+'/limits',json={'daily_calls':10,'daily_tokens':1000})
  self.store.put('usage',{'status':'ok','usage_reported':True,'prompt_tokens':840,'completion_tokens':140,'total_tokens':980})
  self.store.put('usage',{'status':'ok','total_tokens':20})
  self.store.put('usage',{'status':'failed','usage_reported':False})
  self.store.put('usage',{'status':'pending'})
  past=self.store.put('usage',{'status':'ok','usage_reported':True,'total_tokens':5000})
  midnight=datetime.now().replace(hour=0,minute=0,second=0,microsecond=0)
  with self.store.db() as db:
   db.execute("UPDATE records SET created=? WHERE kind='usage' AND id=?",(midnight.timestamp()-1,past['id']))
  response=self.client.get(self.base+'/costs')
  self.assertEqual(response.status_code,200)
  result=response.json()
  self.assertEqual(result['limits']['daily_tokens'],1000)
  self.assertEqual(result['usage'],{'date':midnight.date().isoformat(),'calls':4,'reported_calls':2,
   'pending_calls':1,'unreported_calls':1,'input_tokens':840,'output_tokens':140,'total_tokens':1000})
  with self.assertRaises(ValueError):
   self.store.allow_ai()
  self.assertEqual(TestClient(main.app).get(self.base+'/costs').status_code,401)
 def test_customer_confirmed_price_and_sensitive_handoff(self):
  self.fixture_product()
  agent=object.__new__(CustomerServiceAgent);agent.session=self.session;agent.config=SupportConfig(rules=[{'keyword':'退款','reply':'已经退款'}])
  async def scenario():
   reply=await agent.reply('中杯美式咖啡多少钱');self.assertIn('12.50元',reply)
   sensitive=await agent.reply('我要退款');self.assertIn('人工核实',sensitive);self.assertNotIn('已经退款',sensitive)
  asyncio.run(scenario())

 def test_completed_notifications_and_background_revision(self):
  t=self.task();self.action(t,'submit','真实结果');self.action(t,'accept','结果已核对')
  self.assertTrue(all(n['read'] for n in self.store.list('notifications') if n['ref']==t['id']))
  self.session.ws.save_profile({'direction':'旧项目'});self.session.ws.save_plan({'progress':0,'phases':[]})
  t=self.task(agent='developer');self.store.update('tasks',t['id'],status='review',profile_fingerprint=profile_fingerprint(self.session.ws.load_profile()))
  self.assertEqual(self.action(t,'accept','实际检查通过').status_code,200)
  self.assertEqual(self.session.ws.load_plan()['progress'],100)
  self.session.ws.save_profile({'direction':'新项目'});sync_plan(self.store)
  self.assertEqual(self.session.ws.load_plan()['progress'],0)
  self.assertTrue(next(row for row in self.client.get(self.base).json()['tasks'] if row['id']==t['id']).get('stale',False))
  t2=self.task(agent='developer');self.store.update('tasks',t2['id'],status='review',profile_fingerprint=profile_fingerprint({'direction':'旧项目'}))
  self.assertEqual(self.action(t2,'accept','忽略旧背景').status_code,422)
 def test_goal_budget_deadline_reminders_do_not_reopen(self):
  g=self.create('goals',{'title':'合成到期目标','criteria':'检查','budget':1,'deadline':'2020-01-01'})
  self.create('ledger',{'kind':'expense','amount':2,'note':'超预算测试','evidence':'合成凭据','goal_id':g['id']})
  asyncio.run(main.schedule_once());notices=self.store.list('notifications')
  self.assertEqual(len(notices),2)
  for n in notices:self.store.update('notifications',n['id'],read=True)
  asyncio.run(main.schedule_once());self.assertTrue(all(n['read'] for n in self.store.list('notifications')))
 def test_valid_multiline_proposal_hashes_on_windows(self):
  source=self.client.post(self.base+'/imports',json={'name':'合成','files':{'src/app.js':'const x=1;\n'}}).json()
  class FakeLLM:
   available=True
   async def chat(self,*args,**kwargs):return json.dumps({'summary':'调整','files':[{'path':'src/app.js','content':'const x=2;\n'}]})
  self.session.llm=FakeLLM()
  edit=self.client.post(f"{self.base}/imports/{source['id']}/propose",json={'instruction':'改为2'}).json()
  self.assertTrue(edit['checks'][0]['ok'],edit)
  hashes={f['path']:f['after_sha'] for f in edit['files']}
  r=self.client.post(f"{self.base}/edits/{edit['id']}/resolve",json={'data':{'status':'applied','hashes':hashes}})
  self.assertEqual(r.status_code,200,r.text)
 def test_empty_folder_creation_and_unselected_file_protection(self):
  source=self.client.post(self.base+'/imports',json={'name':'空文件夹','files':{},'inventory':['existing.md']}).json()
  class FakeLLM:
   available=True
   answer={'summary':'新建','files':[{'path':'src/new.js','content':'const created = true;\n'}]}
   async def chat(self,*args,**kwargs):return json.dumps(self.answer)
  llm=FakeLLM();self.session.llm=llm
  url=f"{self.base}/imports/{source['id']}/propose"
  self.assertEqual(self.client.post(url,json={'instruction':'生成文件'}).status_code,422)
  response=self.client.post(url,json={'instruction':'生成文件','allow_create':True})
  self.assertEqual(response.status_code,200,response.text)
  row=response.json();self.assertEqual(row['files'][0]['operation'],'create');self.assertIsNone(row['files'][0]['before_sha'])
  self.assertTrue(row['checks'][0]['ok']);self.assertFalse((self.session.ws.dir/'src/new.js').exists())
  llm.answer['files']=[{'path':'existing.md','content':'不能覆盖'}]
  self.assertEqual(self.client.post(url,json={'instruction':'生成','allow_create':True}).status_code,422)
  for name in ('../escape.js','CON.txt','src/NUL.js','src/bad?.js'):
   llm.answer['files']=[{'path':name,'content':'bad'}]
   self.assertEqual(self.client.post(url,json={'instruction':'生成','allow_create':True}).status_code,422)
 def test_mixed_create_modify_proposal_and_html_dependencies(self):
  source=self.client.post(self.base+'/imports',json={'name':'混合文件夹','files':{'README.md':'old'}}).json()
  class FakeLLM:
   available=True
   async def chat(self,*args,**kwargs):return json.dumps({'summary':'混合方案','files':[
    {'path':'README.md','content':'new'},
    {'path':'site/index.html','content':'<html><head><link rel="stylesheet" href="style.css"></head><body>Hello</body></html>'},
    {'path':'site/style.css','content':'body {color: black;}'},
   ]})
  self.session.llm=FakeLLM()
  response=self.client.post(f"{self.base}/imports/{source['id']}/propose",json={'instruction':'生成网站','allow_create':True})
  self.assertEqual(response.status_code,200,response.text)
  self.assertEqual([f['operation'] for f in response.json()['files']],['modify','create','create'])
  self.assertTrue(all(c['ok'] for c in response.json()['checks']))
 def test_stream_chat_history_and_conversation_isolation(self):
  class FakeStream:
   available=True;model='synthetic';provider_name='synthetic'
   calls=[]
   async def stream_chat(self,messages):
    self.calls.append(messages)
    yield '这是';yield '合成回复。'
  self.session.llm=FakeStream()
  base=f'/api/session/{self.sid}/chat'
  chat=self.client.post(base+'/conversations').json()
  for text in ('第一轮问题','第二轮问题'):
   response=self.client.post(f"{base}/conversations/{chat['id']}/messages",json={'text':text})
   self.assertEqual(response.status_code,200,response.text)
   events=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
   self.assertEqual([e['type'] for e in events],['start','delta','delta','done'])
   self.assertEqual(events[-1]['message']['content'],'这是合成回复。')
  saved=self.client.get(f"{base}/conversations/{chat['id']}").json()
  self.assertEqual(len(saved['messages']),4);self.assertEqual(saved['title'],'第一轮问题')
  self.assertTrue(all(m['status']=='done' for m in saved['messages']))
  self.assertIn('第一轮问题',str(self.session.llm.calls[-1]));self.assertIsNone(self.session.chat_active)
  other=self.client.post('/api/session').json()['sid']
  self.assertEqual(self.client.get(f"/api/session/{other}/chat/conversations/{chat['id']}").status_code,404)
 def test_stream_chat_failure_and_missing_key(self):
  base=f'/api/session/{self.sid}/chat';chat=self.client.post(base+'/conversations').json()
  url=f"{base}/conversations/{chat['id']}/messages"
  self.assertEqual(self.client.post(url,json={'text':'test'}).status_code,503)
  self.assertEqual(self.store.get('chats',chat['id'])['messages'],[])
  class FailedStream:
   available=True;model='synthetic';provider_name='synthetic'
   async def stream_chat(self,messages):
    yield '部分回复'
    raise ValueError('合成服务故障')
  self.session.llm=FailedStream()
  response=self.client.post(url,json={'text':'test'})
  self.assertIn('"type": "error"',response.text)
  saved=self.store.get('chats',chat['id'])['messages'][-1]
  self.assertEqual(saved['content'],'部分回复');self.assertEqual(saved['status'],'error')
  self.assertIsNone(self.session.chat_active)
 def test_frontend_index_revalidates_and_health_lists_current_features(self):
  self.assertIn('ai_chat',self.client.get('/api/health').json()['features'])
  self.assertEqual(self.client.get('/').headers.get('cache-control'),'no-cache')
 def test_stop_stream_preserves_partial_reply_and_releases_provider(self):
  class StoppableStream:
   available=True;model='synthetic';provider_name='synthetic';closed=False
   async def stream_chat(self,messages):
    try:
     yield '部分回复'
     await asyncio.sleep(10)
    finally:self.closed=True
  self.session.llm=StoppableStream()
  chat=self.store.put('chats',{'title':'新对话','messages':[]})
  from core.chat_api import MessageIn,chat_router
  endpoint=next(r.endpoint for r in chat_router(lambda sid:self.session).routes if r.path.endswith('/messages'))
  async def scenario():
   response=await endpoint(self.sid,chat['id'],MessageIn(text='测试停止'))
   await anext(response.body_iterator);await anext(response.body_iterator)
   await response.body_iterator.aclose()
  asyncio.run(scenario())
  saved=self.store.get('chats',chat['id'])['messages'][-1]
  self.assertEqual(saved['content'],'部分回复');self.assertEqual(saved['status'],'interrupted')
  self.assertTrue(self.session.llm.closed);self.assertIsNone(self.session.chat_active)
 def test_pause_during_file_check_cannot_be_overwritten(self):
  async def scenario():
   self.session.profile={'direction':'synthetic'}
   entered=threading.Event();release=threading.Event()
   class FakeAgent:
    def __init__(self,s):self.session=s
    is_question=staticmethod(lambda text:False)
    async def run(self,instruction):pass
    def log(self,*args):pass
   def check(session,ident,before):
    entered.set();release.wait(3);session.business.update('tasks',ident,status='review')
   with patch.dict(main.AGENT_CLASSES,developer=FakeAgent),patch('main.complete_run',check):
    started,_=main.spawn_agent(self.session,'developer','合成测试')
    self.assertTrue(started)
    await asyncio.wait_for(asyncio.to_thread(entered.wait),2)
    job=next(iter(main.ACTIVE_JOBS.values()));job.cancel()
    await asyncio.sleep(.01);self.assertFalse(job.done())
    release.set();await asyncio.gather(job,return_exceptions=True)
    self.assertEqual(self.store.list('tasks')[0]['status'],'interrupted')
  asyncio.run(scenario())

if __name__=='__main__':unittest.main()
