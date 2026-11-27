"""Shared company records, inquiries, evidence, metrics and durable tasks."""
from __future__ import annotations
import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

TASK_CONTEXT = ContextVar('opc_task', default=None)
USAGE_CONTEXT = ContextVar('opc_usage', default=None)

def money(value):
    return str(Decimal(str(value)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))

class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True,validate_default=True)

class Product(Record):
    name: str = Field(min_length=1,max_length=100)
    variant: str = Field(default='',max_length=100)
    aliases: list[str] = Field(default_factory=list,max_length=20)
    price: Decimal = Field(ge=0,le=1000000,max_digits=10,decimal_places=2)
    description: str = Field(default='',max_length=3000)
    available: bool = True
    approved: bool = False

class Customer(Record):
    name: str = Field(min_length=1,max_length=100)
    channel: str = Field(default='微信',max_length=60)
    contact: str = Field(default='',max_length=200)
    notes: str = Field(default='',max_length=3000)

class Ticket(Record):
    customer_id: str = Field(min_length=1,max_length=64)
    subject: str = Field(min_length=1,max_length=200)
    content: str = Field(default='',max_length=6000)
    status: Literal['open','handling','resolved'] = 'open'
    priority: Literal['normal','urgent'] = 'normal'
    resolution: str = Field(default='',max_length=4000)
    @model_validator(mode='after')
    def resolved(self):
        if self.status == 'resolved' and not self.resolution:
            raise ValueError('关闭工单前请填写实际处理结果')
        return self

class Order(Record):
    customer_id: str = Field(min_length=1,max_length=64)
    product_id: str = Field(min_length=1,max_length=64)
    quantity: int = Field(default=1,ge=1,le=10000)
    status: Literal['draft','confirmed','delivered','cancelled'] = 'draft'
    notes: str = Field(default='',max_length=2000)
    evidence: str = Field(default='',max_length=2000)
    @model_validator(mode='after')
    def delivered(self):
        if self.status == 'delivered' and not self.evidence:
            raise ValueError('交付完成需要填写交付凭据或说明')
        return self

class Knowledge(Record):
    title: str = Field(min_length=1,max_length=160)
    content: str = Field(min_length=1,max_length=12000)
    approved: bool = False
    source_id: str = Field(default='',max_length=64)

class Source(Record):
    title: str = Field(min_length=1,max_length=160)
    url: str = Field(default='',max_length=2000)
    date: str = Field(default='',max_length=30)
    excerpt: str = Field(min_length=1,max_length=12000)
    verified: bool = False
    @model_validator(mode='after')
    def source(self):
        if self.url and not self.url.startswith(('https://','http://')):
            raise ValueError('来源链接必须使用 http 或 https')
        if self.verified and not self.date:
            raise ValueError('核实来源需要标明日期')
        return self

class Goal(Record):
    title: str = Field(min_length=1,max_length=160)
    target_revenue: Decimal = Field(default=0,ge=0,le=100000000,decimal_places=2)
    budget: Decimal = Field(default=0,ge=0,le=100000000,decimal_places=2)
    deadline: str = Field(default='',max_length=30)
    criteria: str = Field(min_length=1,max_length=2000)
    status: Literal['active','achieved','paused'] = 'active'

class Task(Record):
    title: str = Field(min_length=1,max_length=160)
    agent: Literal['assistant','marketing','developer','manual'] = 'manual'
    instruction: str = Field(default='',max_length=10000)
    criteria: str = Field(min_length=1,max_length=2000)
    goal_id: str = Field(default='',max_length=64)
    dependencies: list[str] = Field(default_factory=list,max_length=30)
    scheduled_at: str = Field(default='',max_length=40)
    priority: Literal['normal','high'] = 'normal'
    @model_validator(mode='after')
    def schedule(self):
        if self.scheduled_at:
            date = datetime.fromisoformat(self.scheduled_at)
            if date.tzinfo is None:
                raise ValueError('预约时间需要包含时区')
        return self

class Ledger(Record):
    kind: Literal['income','expense']
    amount: Decimal = Field(gt=0,le=100000000,decimal_places=2)
    category: str = Field(default='经营',max_length=100)
    note: str = Field(min_length=1,max_length=2000)
    order_id: str = Field(default='',max_length=64)
    goal_id: str = Field(default='',max_length=64)
    evidence: str = Field(min_length=1,max_length=2000)

class Campaign(Record):
    title: str = Field(min_length=1,max_length=160)
    channel: str = Field(min_length=1,max_length=100)
    content: str = Field(min_length=1,max_length=30000)
    status: Literal['draft','approved','published'] = 'draft'
    published_url: str = Field(default='',max_length=2000)
    impressions: int = Field(default=0,ge=0)
    leads: int = Field(default=0,ge=0)
    spend: Decimal = Field(default=0,ge=0,le=100000000,decimal_places=2)
    evidence: str = Field(default='',max_length=2000)
    @model_validator(mode='after')
    def publication(self):
        if self.status == 'published' and not (self.published_url or self.evidence):
            raise ValueError('记录已发布时需要提供发布链接或凭据')
        if self.published_url and not self.published_url.startswith(('http://','https://')):
            raise ValueError('发布链接必须使用 http 或 https')
        return self

MODELS = {'products':Product,'customers':Customer,'tickets':Ticket,'orders':Order,
          'knowledge':Knowledge,'sources':Source,'goals':Goal,'tasks':Task,'ledger':Ledger,'campaigns':Campaign}

class BusinessStore:
    def __init__(self, workspace):
        self.ws = workspace
        self.path = workspace.dir / '.business.sqlite3'
        with self.db() as db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS records(kind TEXT, id TEXT, data TEXT NOT NULL,
                created REAL, updated REAL, version INTEGER DEFAULT 1, UNIQUE(kind,id));
              CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts REAL, action TEXT, kind TEXT, ref TEXT, detail TEXT);
              CREATE TABLE IF NOT EXISTS inbox(source TEXT PRIMARY KEY, ticket_id TEXT);
            ''')
            for row in db.execute("SELECT id,data FROM records WHERE kind='tasks'").fetchall():
                data = json.loads(row['data'])
                if data.get('status') == 'running':
                    data.update(status='interrupted',error='上次运行被中断，请检查产物后再手动恢复')
                    db.execute("UPDATE records SET data=?,version=version+1 WHERE kind='tasks' AND id=?",(json.dumps(data,ensure_ascii=False),row['id']))

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def unpack(row):
        return json.loads(row['data']) | {'id':row['id'],'created':row['created'],'updated':row['updated'],'version':row['version']}

    def get(self, kind, ident):
        with self.db() as db:
            row = db.execute('SELECT * FROM records WHERE kind=? AND id=?',(kind,ident)).fetchone()
        return self.unpack(row) if row else None

    def list(self, kind, limit=500):
        with self.db() as db:
            return [self.unpack(row) for row in db.execute('SELECT * FROM records WHERE kind=? ORDER BY updated DESC LIMIT ?', (kind,limit))]

    def put(self, kind, data, ident=None, version=None, action='save'):
        ident = ident or uuid.uuid4().hex
        data = {k:v for k,v in data.items() if k not in ('id','created','updated','version')}
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM records WHERE kind=? AND id=?',(kind,ident)).fetchone()
            if version is not None and (not old or old['version'] != version):
                raise ValueError('记录已被其他操作更新，请刷新后重试')
            now = time.time()
            db.execute('INSERT INTO records VALUES(?,?,?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data,updated=excluded.updated,version=records.version+1',
                       (kind,ident,json.dumps(data,ensure_ascii=False),old['created'] if old else now,now,1))
            db.execute('INSERT INTO audit(ts,action,kind,ref,detail) VALUES(?,?,?,?,?)',(now,action,kind,ident,json.dumps({'status':data.get('status')})))
        return self.get(kind,ident)

    def update(self, kind, ident, **changes):
        row = self.get(kind,ident)
        if not row:
            raise ValueError('记录不存在')
        return self.put(kind,row | changes,ident,row['version'])

    def notification(self, title, ref='', level='info', repeat=True):
        # One open notification per reference/title, even after repeated polls.
        ident = hashlib.sha256(f'{title}:{ref}'.encode()).hexdigest()[:32]
        existing = self.get('notifications',ident)
        if existing and (not repeat or not existing.get('read')):
            return existing
        return self.put('notifications',{'title':title,'ref':ref,'level':level,'read':False},ident)

    def resolve_notifications(self,ref):
        for notice in self.list('notifications',10000):
            if notice.get('ref')==ref and not notice.get('read'):
                self.update('notifications',notice['id'],read=True)

    def save_record(self, kind, body, ident=None, version=None):
        if kind not in MODELS:
            raise ValueError('不支持此记录类型')
        model = MODELS[kind].model_validate(body)
        data = model.model_dump(mode='json')
        old = self.get(kind,ident) if ident else None
        if ident and not old:
            raise ValueError('记录不存在')
        for field, target in [('customer_id','customers'),('product_id','products'),('goal_id','goals'),('source_id','sources'),('order_id','orders')]:
            if data.get(field) and not self.get(target,data[field]):
                raise ValueError(f'{field} 对应记录不存在')
        if kind == 'orders':
            product = self.get('products',data['product_id'])
            if not product['approved'] or not product['available']:
                raise ValueError('订单只能使用已确认且在售的产品')
            if old and old['status'] in ('delivered','cancelled'):
                raise ValueError('已交付或已取消订单不能改写，请新建记录')
            # Preserve the originally quoted unit price when editing an order.
            unit = old['unit_price'] if old and old['product_id']==data['product_id'] else money(product['price'])
            data.update(unit_price=unit,total=money(Decimal(unit)*data['quantity']),product_name=product['name'],variant=product['variant'])
        if kind == 'tasks':
            from agents.base import BaseAgent
            if old and old['status'] not in ('planned','paused','error','interrupted','rejected'):
                raise ValueError('运行或待验收任务请先暂停或退回，不能修改指令')
            for dependency in data['dependencies']:
                if dependency == ident or not self.get('tasks',dependency):
                    raise ValueError('依赖任务不存在或形成自依赖')
                pending = [dependency]
                visited = set()
                while pending:
                    current = pending.pop()
                    if current == ident:
                        raise ValueError('任务依赖不能形成循环')
                    if current in visited:
                        continue
                    visited.add(current)
                    pending.extend((self.get('tasks',current) or {}).get('dependencies',[]))
            data.update(status='planned',artifacts=[],checks=[],error='',parent_id=old.get('parent_id','') if old else '')
            data['category']='consultation' if data['agent']!='manual' and BaseAgent.is_question(data['instruction']) else 'deliverable'
        if kind == 'goals' and data['status']=='achieved':
            if not old:
                raise ValueError('新目标不能直接标为达成')
            tasks = [t for t in self.list('tasks') if t.get('goal_id')==ident]
            if not tasks or any(t['status']!='accepted' for t in tasks):
                raise ValueError('目标关联任务尚未全部验收')
            from core.workflow import profile_fingerprint
            current=profile_fingerprint(self.ws.load_profile())
            if any(t.get('profile_fingerprint') and t['profile_fingerprint']!=current for t in tasks):
                raise ValueError('目标产物对应旧背景，请重新检查')
            revenue=sum((Decimal(r['amount']) for r in self.list('ledger',10000)
                         if r['kind']=='income' and r.get('goal_id')==ident),Decimal(0))
            if revenue < Decimal(data['target_revenue']):
                raise ValueError('关联此目标的已登记收入尚未达到目标')
        result = self.put(kind,data,ident,version)
        if kind=='tasks':
            from core.workflow import sync_plan
            sync_plan(self)
        if kind=='tickets' and data['status']!='resolved':
            self.notification('客户咨询待处理：'+data['subject'],result['id'],'urgent' if data['priority']=='urgent' else 'info')
        elif kind=='tickets' and data['status']=='resolved' or kind=='goals' and data['status']=='achieved':
            self.resolve_notifications(result['id'])
        return result

    def knowledge_context(self):
        lines = ['以下是商家确认的业务资料。未列出的价格、订单结果不得编造。']
        for p in self.list('products',100):
            if p['approved']:
                lines.append(f"产品[{p['id']}]：{p['name']} {p['variant']}，价格 {money(p['price'])} 元，{'在售' if p['available'] else '停售'}。{p['description']}")
        for record in self.list('knowledge',40):
            if record['approved']:
                lines.append(f"资料[{record['id']}]：{record['title']}：{record['content']}")
        for source in self.list('sources',20):
            if source['verified']:
                lines.append(f"核实来源[{source['id']}] {source['title']}（{source['date']}，{source['url']}）：{source['excerpt']}")
        return '\n'.join(lines)[:24000]

    def inquiry(self, source, target, text):
        """Idempotently create a real CRM inquiry; never auto-confirm an order."""
        customer_id = hashlib.sha256(('微信:'+target).encode()).hexdigest()[:32]
        ticket_id = hashlib.sha256(('wechat:'+source).encode()).hexdigest()[:32]
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM inbox WHERE source=?',(source,)).fetchone():
                return self.unpack(db.execute("SELECT * FROM records WHERE kind='tickets' AND id=?",(ticket_id,)).fetchone())
            now=time.time()
            def insert(kind,ident,data):
                db.execute('INSERT INTO records VALUES(?,?,?,?,?,1)',(kind,ident,json.dumps(data,ensure_ascii=False),now,now))
                db.execute('INSERT INTO audit(ts,action,kind,ref,detail) VALUES(?,?,?,?,?)',(now,'inquiry',kind,ident,'{}'))
            if not db.execute("SELECT 1 FROM records WHERE kind='customers' AND id=?",(customer_id,)).fetchone():
                insert('customers',customer_id,Customer(name=target).model_dump())
            compact=''.join(text.split())
            urgent=any(word in compact for word in ('退款','投诉','赔偿','转账','银行卡','身份证','验证码','订单号'))
            data={'customer_id':customer_id,'subject':compact[:100] or '新咨询','content':text,
                  'status':'open','priority':'urgent' if urgent else 'normal','resolution':'',
                  'source_message':source,'suggested_order':None}
            products=[self.unpack(r) for r in db.execute("SELECT * FROM records WHERE kind='products'")]
            matches=[p for p in products if p['approved'] and p['available']
                     and any(word and word in compact for word in [p['name'],*p['aliases']])
                     and (not p['variant'] or p['variant'] in compact)]
            if len(matches)==1 and any(word in compact for word in ('购买','下单','我要','我想要')):
                product=matches[0]
                order_id=hashlib.sha256(('order:'+source).encode()).hexdigest()[:32]
                order=Order(customer_id=customer_id,product_id=product['id'],quantity=1,
                    notes='由咨询识别的购买意向，数量与规格待人工确认；未通知客户，未下单。').model_dump(mode='json')
                order.update(unit_price=money(product['price']),total=money(product['price']),product_name=product['name'],variant=product['variant'])
                insert('orders',order_id,order)
                data['suggested_order']=order_id
            insert('tickets',ticket_id,data)
            db.execute('INSERT INTO inbox VALUES(?,?)',(source,ticket_id))
        ticket=self.get('tickets',ticket_id)
        self.notification('客户咨询待处理：'+ticket['subject'],ticket_id,'urgent' if urgent else 'info')
        return ticket

    def metrics(self):
        ledger = self.list('ledger',10000)
        income = sum((Decimal(r['amount']) for r in ledger if r['kind']=='income'),Decimal(0))
        expense = sum((Decimal(r['amount']) for r in ledger if r['kind']=='expense'),Decimal(0))
        orders = self.list('orders',10000)
        tickets = self.list('tickets',10000)
        customers = self.list('customers',10000)
        buyers = {o['customer_id'] for o in orders if o['status'] in ('confirmed','delivered')}
        usage = self.list('usage',10000)
        return {'income':money(income),'expense':money(expense),'profit':money(income-expense),
                'customers':len(customers),'open_tickets':sum(t['status']!='resolved' for t in tickets),
                'orders':len(orders),'delivered':sum(o['status']=='delivered' for o in orders),
                'conversion':round(len(buyers)/len(customers)*100,1) if customers else 0,
                'ai_calls':len(usage),'ai_tokens':sum(u.get('total_tokens',0) for u in usage),
                'basis':'收入成本为人工登记，订单状态为人工确认，未连接支付平台'}

    def usage(self, data):
        self.put('usage',data)

    def ai_limits(self):
        return self.get('settings', 'limits') or {'daily_calls': 200, 'daily_tokens': 1000000}

    def daily_ai_usage(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        with self.db() as db:
            records = [json.loads(row['data']) for row in db.execute(
                "SELECT data FROM records WHERE kind='usage' AND created>=? AND created<?",
                (start.timestamp(), end.timestamp()),
            )]
        # Old projects stored token counts before recording the provider flag.
        reported = [record for record in records if record.get('status') != 'pending'
                    and record.get('usage_reported', record.get('total_tokens', 0) > 0)]
        pending = sum(record.get('status') == 'pending' for record in records)
        return {
            'date': start.date().isoformat(),
            'calls': len(records),
            'reported_calls': len(reported),
            'pending_calls': pending,
            'unreported_calls': len(records) - len(reported) - pending,
            'input_tokens': sum(record.get('prompt_tokens', 0) for record in reported),
            'output_tokens': sum(record.get('completion_tokens', 0) for record in reported),
            'total_tokens': sum(record.get('total_tokens', 0) for record in reported),
        }

    def allow_ai(self):
        settings = self.ai_limits()
        usage = self.daily_ai_usage()
        if usage['calls'] >= settings['daily_calls'] or usage['total_tokens'] >= settings['daily_tokens']:
            self.notification('今日 AI 调用预算已达上限，请人工调整或明日继续',level='urgent')
            raise ValueError('今日 AI 调用预算已达上限')

    def state(self):
        return {kind:self.list(kind) for kind in (*MODELS,'notifications','usage','imports','edits')} | {'metrics':self.metrics()}
