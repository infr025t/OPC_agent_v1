"""Artifact checks and persistent task state; no generated code is executed."""
from __future__ import annotations
import ast
import hashlib
import json
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from core.business import Task, money

def profile_fingerprint(profile):
    return hashlib.sha256(json.dumps(profile,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def file_state(workspace):
    result = {}
    for rel in workspace.list_files():
        if rel.startswith(('logs/','imports/')) or rel.startswith('.') or Path(rel).suffix in ('.sqlite3','.db'):
            continue
        path = workspace.resolve(rel)
        if path.is_symlink() or path.stat().st_size > 5*1024*1024:
            continue
        result[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result

class HtmlCheck(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = set()
        self.references = []
    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        attrs = dict(attrs)
        if tag=='script' and attrs.get('src'):
            self.references.append(attrs['src'])
        if tag=='link' and attrs.get('rel')=='stylesheet' and attrs.get('href'):
            self.references.append(attrs['href'])

def validate(workspace, artifacts):
    checks = []
    for item in artifacts:
        rel = item['path']
        try:
            path = workspace.resolve(rel)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:
                raise ValueError('产物已变化或不存在')
            content = path.read_text(encoding='utf-8')
            if not content.strip():
                raise ValueError('产物为空')
            ext = path.suffix.lower()
            if ext == '.js':
                node = shutil.which('node')
                if not node:
                    raise ValueError('缺少 JavaScript 语法检查环境')
                result = subprocess.run([node,'--check',str(path)],capture_output=True,text=True,timeout=10)
                if result.returncode:
                    raise ValueError('JavaScript 语法检查失败：'+result.stderr[-800:])
            elif ext == '.py':
                ast.parse(content)
            elif ext == '.json':
                json.loads(content)
            elif ext == '.html':
                parser = HtmlCheck()
                parser.feed(content)
                if not {'html','head','body'} <= parser.tags:
                    raise ValueError('HTML 缺少完整页面结构')
                for reference in parser.references:
                    if reference.startswith(('http:','https:','//','data:')):
                        continue
                    relative = reference.split('?')[0].split('#')[0]
                    target = (path.parent / relative).resolve()
                    if not target.is_relative_to(workspace.dir.resolve()) or not target.is_file():
                        raise ValueError('页面引用的本地文件不存在或越界：'+relative)
            message='文件存在，内容及支持的静态语法检查通过；尚未运行或上线' if ext in ('.js','.py','.json','.html') else '仅检查文件完整性和非空；此格式未进行语法、运行或上线验证'
            checks.append({'path':rel,'ok':True,'message':message})
        except Exception as exc:
            checks.append({'path':rel,'ok':False,'message':str(exc)[:1000]})
    return checks

def queue_task(store, task_id):
    task = store.get('tasks',task_id)
    if not task or task['status'] not in ('planned','paused','rejected','error','interrupted'):
        raise ValueError('当前任务不能启动')
    if task['agent']=='manual':
        raise ValueError('人工任务请提交完成凭据后验收')
    return store.update('tasks',task_id,status='queued',error='')

def accept_task(store, task_id, outcome, evidence):
    task = store.get('tasks',task_id)
    if not task or task['status'] != 'review':
        raise ValueError('任务尚未进入待验收状态')
    if not evidence.strip():
        raise ValueError('请填写验收结果和依据')
    if outcome=='accept':
        if task.get('profile_fingerprint') and task['profile_fingerprint']!=profile_fingerprint(store.ws.load_profile()):
            raise ValueError('创业背景已变化，此产物对应旧背景，请退回并重新生成')
        checks = validate(store.ws,task.get('artifacts',[]))
        if any(not c['ok'] for c in checks):
            store.update('tasks',task_id,checks=checks)
            raise ValueError('产物检查失败或已发生变化，请先修复后验收')
        store.update('tasks',task_id,status='accepted',acceptance=evidence,checks=checks)
        store.resolve_notifications(task_id)
    elif outcome=='reject':
        store.update('tasks',task_id,status='rejected',acceptance=evidence)
    else:
        raise ValueError('无效验收结果')
    sync_plan(store)

def sync_plan(store):
    plan = store.ws.load_plan()
    if not plan:
        return
    tasks = [t for t in store.list('tasks',10000) if t.get('category')!='consultation' and t['agent'] in ('marketing','developer')]
    current=profile_fingerprint(store.ws.load_profile())
    def valid(t):
        return t['status']=='accepted' and (not t.get('profile_fingerprint') or t['profile_fingerprint']==current)
    accepted = [t for t in tasks if valid(t)]
    plan['progress'] = round(len(accepted)/len(tasks)*100) if tasks else 0
    plan['progress_basis'] = '已人工验收的营销与开发交付任务 / 已创建交付任务；不代表经营收入或上线'
    for phase in plan.get('phases',[]):
        agent = {'产品/服务 MVP 搭建':'developer','营销预热与冷启动':'marketing'}.get(phase['name'])
        if agent:
            relevant = [t for t in tasks if t['agent']==agent]
            phase['status'] = '已验收' if relevant and all(valid(t) for t in relevant) else '背景已变化' if any(t['status']=='accepted' and not valid(t) for t in relevant) else '待验收' if any(t['status']=='review' for t in relevant) else '未验收'
    store.ws.save_plan(plan)

def complete_run(session, ident, before):
    store = session.business
    task = store.get('tasks',ident)
    after = file_state(session.ws)
    prefix = {'marketing':'sale/','developer':'code/','assistant':'plan'}.get(task['agent'],'')
    artifacts = [{'path':path,'sha256':digest,'origin':'ai' if session.llm.available else 'template'}
                 for path,digest in after.items() if before.get(path)!=digest
                 and (path.startswith(prefix) or task['agent']=='assistant' and path.startswith('calendar/'))]
    checks = validate(session.ws,artifacts)
    children = [t for t in store.list('tasks') if t.get('parent_id')==ident]
    if children:
        status = 'waiting'
    elif task.get('category')=='consultation':
        status = 'answered'
    elif not artifacts and task['agent'] in ('marketing','developer'):
        status = 'error'
    else:
        status = 'review'
    if any(not c['ok'] for c in checks):
        status = 'error'
    result = store.update('tasks',ident,status=status,artifacts=artifacts,checks=checks,
                          error=('未生成新的交付产物，请检查任务范围或已有文件' if not artifacts else '产物检查未通过') if status=='error' else '',finished_at=__import__('time').time())
    if status in ('review','error'):
        store.notification('任务待验收：'+task['title'] if status=='review' else '任务检查失败：'+task['title'],ident,'urgent' if status=='error' else 'info')
    sync_plan(store)
    return result
