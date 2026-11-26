import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Headphones, Link, Play, Pause, Plus, X, Save, Send, Loader2 } from 'lucide-react';
import { api, fmtTime } from './api.js';

const STATUS = { history: '历史消息 · 不自动回复', received: '待人工处理', draft: '待发送草稿', sending: '正在发送', sent: '已发送', uncertain: '结果未确认 · 请在微信核对', error: '生成失败' };

export default function CustomerServicePanel({ sid, onClose, inline=false }) {
  const [state, setState] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [dirty, setDirty] = useState(false);
  const [preview, setPreview] = useState(null);
  const [activeAction, setActiveAction] = useState('');
  const [stopping, setStopping] = useState(false);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const value = await api.customer(sid);
        if (alive) { setState(value); setForm((old) => old || value.config); setLoadError(''); }
      } catch (e) { if (alive) setLoadError('暂时无法连接本机服务，正在自动重连…'); }
    };
    load();
    const timer = setInterval(load, 2500);
    return () => { alive = false; clearInterval(timer); };
  }, [sid]);
  const edit = (key, value) => { setForm((old) => ({ ...old, [key]: value })); setDirty(true); };
  const act = async (action, data = {}, method) => {
    setBusy(true); setActiveAction(action); setError('');
    try {
      const value = await api.customer(sid, action, data, method);
      setState(value);
      if (action === '/config') { setForm(value.config); setDirty(false); }
    } catch (e) { setError(e.message); }
    finally { setBusy(false); setActiveAction(''); }
  };
  const pause = async () => {
    setStopping(true); setError('');
    try { setState(await api.customer(sid,'/stop',{})); }
    catch(e) { setError(e.message); }
    finally { setStopping(false); }
  };
  const cancellable = activeAction === '/start' || activeAction === '/self-test' || activeAction.startsWith('/messages/');
  const calibrate = async () => {
    setBusy(true); setError('');
    try { setPreview(await api.customer(sid, '/preview', {})); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  const autoBlockedReason = busy ? '正在处理操作，请稍候' : dirty ? '请先保存设置' : state?.running ? '请先暂停当前监听，再切换到自动回复' : !state?.connected ? '请先连接 / 读取' : '';
  return <section className={`agent-panel cs-panel ${inline?'cs-inline':''}`}>
    <header className="ap-head"><span className="ap-title"><Headphones size={18} />客服 Agent</span>
      <span className="ap-desc">个人微信 · 本机客户端接待</span>
      <span className={`ap-status ${state?.running ? 'running' : ''}`}>{state?.running ? (state.mode === 'auto' ? '自动回复中' : '仅监听') : state?.connected ? '已连接 · 已暂停' : '未连接'}</span>
      <button className="icon-btn" onClick={onClose} aria-label="关闭客服面板"><X size={18} /></button>
    </header>
    {error && <div className="folder-error" role="alert">{error}</div>}
    {!error && loadError && <div className="folder-error" role="alert">{loadError}</div>}
    {preview && <Calibration preview={preview} onClose={() => setPreview(null)} onApply={(layout) => { edit('layout', layout); setPreview(null); }} />}
    {!form ? <div className="ap-empty">{error ? '请检查本机后端服务，页面会自动重试。' : <><Loader2 className="spin" size={18} />正在加载客服配置…</>}</div> : <>
      <div className="cs-toolbar">
        <button className="chip-btn" disabled={busy || state.running} onClick={() => act('/config', form, 'PUT')}><Save size={14} />保存设置{dirty ? ' *' : ''}</button>
        <button className="chip-btn" disabled={busy || dirty || state.running || !form.target} onClick={() => act('/connect')}><Link size={14} />连接 / 读取</button>
        {form.adapter !== 'uia' && <button className="chip-btn" disabled={busy || dirty || state.running || !form.target} onClick={() => act('/check')}><Link size={14} />检查识别</button>}
        <button className="chip-btn" disabled={busy || dirty || state.running || !state.connected} onClick={() => act('/start', { mode: 'draft' })}><Play size={14} />仅监听</button>
        <button className="chip-btn cs-auto" disabled={!!autoBlockedReason} title={autoBlockedReason || '启动时重新检查当前微信窗口'} onClick={() => act('/start', { mode: 'auto' })}><Send size={14} />开启自动回复</button>
        <button className="chip-btn" disabled={stopping || (!state.running && !cancellable)} onClick={pause}><Pause size={14} />{stopping ? '正在暂停…' : '暂停'}</button>
        {form.target === '文件传输助手' && <button className="chip-btn" disabled={busy || dirty || state.running || !state.connected} onClick={() => act('/self-test')}><Send size={14}/>向文件传输助手发送测试文字</button>}
        {busy && <Loader2 size={16} className="spin" />}
      </div>
      {state.error && <div className="folder-error" role="alert">{state.error}</div>}
      {autoBlockedReason && !busy && <p className="cs-hint" style={{padding:'0 18px'}}>自动回复尚未开启：{autoBlockedReason}。</p>}
      {state.checks && <p className="cs-hint" style={{padding:'0 18px'}}>{state.checks.ready ? '识别检查：' : '检查未通过：'}{state.checks.message}</p>}
      <div className="cs-body">
        <div className="cs-settings">
          <p className="cs-hint">先在电脑微信中打开指定联系人的一对一聊天。连接后只处理新消息；关闭面板仍继续监听，结束接待请点“暂停”。</p>
          <fieldset disabled={state.running || busy}>
            <label className="field"><span className="field-label">接待联系人（与微信顶部备注名完全一致）</span>
              <input value={form.target} maxLength={100} placeholder="填写要接待的联系人" onChange={(e) => edit('target', e.target.value)} /></label>
            <label className="field"><span className="field-label">微信接入方式</span><select value={form.adapter || 'visual'} onChange={(e) => edit('adapter', e.target.value)}><option value="visual">本地截图识别（新版微信）</option><option value="uia">可访问性控件（兼容版本）</option></select></label>
            {form.adapter !== 'uia' && <div className="cs-calibration-settings"><button className="chip-btn" onClick={calibrate}><Link size={14} />校准微信窗口</button><p className="cs-hint">{form.layout ? `已校准 ${form.layout.width} × ${form.layout.height}，调整窗口大小后需重新校准。` : '先打开微信深色聊天窗口，校准标题、消息、输入和发送区域，然后保存。'} 识别在本机完成，仅处理纯文字。发送时会切换微信到前台，请避免同时操作微信。</p>{form.target === '文件传输助手' && <p className="cs-hint">自测模式：从手机发到文件传输助手的新文字会视为咨询，程序自身的回复不会触发循环。</p>}</div>}
            <label className="field"><span className="field-label">读取间隔（秒）</span>
              <input type="number" min={2} max={30} value={form.interval} onChange={(e) => edit('interval', Number(e.target.value))} /></label>
            <div className="cs-rule-heading">关键词回复（从上到下匹配）<button className="chip-btn" disabled={form.rules.length >= 50} onClick={() => edit('rules', [...form.rules, { keyword: '', reply: '' }])}><Plus size={13} />添加</button></div>
            {form.rules.map((rule, index) => <div className="cs-rule" key={index}>
              <input aria-label={`关键词 ${index + 1}`} placeholder="例如：营业时间" maxLength={100} value={rule.keyword} onChange={(e) => edit('rules', form.rules.map((r, i) => i === index ? { ...r, keyword: e.target.value } : r))} />
              <textarea aria-label={`回复 ${index + 1}`} placeholder="填写准确的回复内容" maxLength={1000} value={rule.reply} onChange={(e) => edit('rules', form.rules.map((r, i) => i === index ? { ...r, reply: e.target.value } : r))} />
              <button className="icon-btn" aria-label={`移除规则 ${index + 1}`} onClick={() => edit('rules', form.rules.filter((_, i) => i !== index))}><X size={14} /></button>
            </div>)}
            <label className="field"><span className="field-label">未匹配时的回复（留空则交给人工）</span><textarea value={form.fallback} maxLength={1000} onChange={(e) => edit('fallback', e.target.value)} /></label>
            <label className="cs-check"><input type="checkbox" checked={form.use_ai} onChange={(e) => edit('use_ai', e.target.checked)} />启用 AI 回复</label>
            {state.running && <p className="cs-hint">修改 AI 回复设置前，请先暂停客服。</p>}
            {form.use_ai && state.ai_available === false && <p className="cs-hint">AI 服务尚未配置，请检查本机模型配置后再启动。</p>}
            <p className="cs-hint">启用后，未命中规则的客户消息、最近对话文字和下方知识会发送给项目已配置的模型服务。</p>
            {form.use_ai && <label className="field"><span className="field-label">客服知识（产品、价格、服务范围）</span><textarea rows={5} value={form.knowledge} maxLength={12000} onChange={(e) => edit('knowledge', e.target.value)} /></label>}
          </fieldset>
          <p className="cs-hint">配置和消息记录保存在本机，重启后保留；重启后需要重新开启接待。切换聊天或识别校验失败时会停止，并显示原因。</p>
        </div>
        <div className="cs-inbox"><h3><Headphones size={16} />消息与回复 <span>最近 100 条</span></h3>
          {state.messages.length === 0 && <div className="ap-empty">暂无消息。保存联系人后点击“连接 / 读取”，再选择仅监听或自动回复。</div>}
          {state.messages.map((message) => <Message key={message.id} message={message} disabled={busy || state.running || dirty || message.target !== form.target} onDraft={(text) => act(`/messages/${message.id}/draft`, { text })} onSend={(text) => act(`/messages/${message.id}/send`, { text })} onResolve={(outcome) => act(`/messages/${message.id}/resolve`, { outcome })} />)}
        </div>
      </div>
    </>}
  </section>;
}

const REGIONS = { title: '聊天标题', messages: '消息列表', input: '输入框文字区', send: '发送按钮' };
function Calibration({ preview, onClose, onApply }) {
  const [layout, setLayout] = useState(preview.layout);
  const [region, setRegion] = useState('title');
  const [start, setStart] = useState(null);
  const [end, setEnd] = useState(null);
  const position = (event) => {
    const box = event.currentTarget.getBoundingClientRect();
    return [Math.max(0, Math.min(layout.width, Math.round((event.clientX-box.left)/box.width*layout.width))), Math.max(0, Math.min(layout.height, Math.round((event.clientY-box.top)/box.height*layout.height)))];
  };
  const finish = (event) => {
    if (!start) return;
    const point = position(event);
    const box = [Math.min(start[0],point[0]), Math.min(start[1],point[1]), Math.max(start[0],point[0]), Math.max(start[1],point[1])];
    if (box[2]-box[0] > 8 && box[3]-box[1] > 8) setLayout((old) => ({...old, [region]:box}));
    setStart(null); setEnd(null);
  };
  const rectangles = {...layout};
  if (start && end) rectangles[region] = [Math.min(start[0],end[0]),Math.min(start[1],end[1]),Math.max(start[0],end[0]),Math.max(start[1],end[1])];
  const [zoomLeft, zoomTop, zoomRight, zoomBottom] = rectangles[region];
  return createPortal(<div className="cs-calibration" role="dialog" aria-modal="true" aria-label="校准微信窗口">
    <div className="cs-calibration-card"><header><h3>校准微信窗口</h3><button className="icon-btn" onClick={onClose} aria-label="关闭校准"><X size={18}/></button></header>
      <div className="cs-calibration-body">
      <p className="cs-hint">检查四个区域。需要调整时，先选择区域，再在截图上拖动框选。标题仅包含联系人名；输入区不含底部工具栏。截图仅用于本地预览，不会保存或发送给模型。</p>
      <div className="cs-toolbar">{Object.entries(REGIONS).map(([key,label]) => <button key={key} className={`chip-btn ${region===key?'active':''}`} onClick={()=>setRegion(key)}>{label}</button>)}</div>
      <div className="cs-region-zoom" aria-label={`${REGIONS[region]}放大预览`} role="img">
        <div className="cs-region-zoom-content" style={{width:(zoomRight-zoomLeft)*2,height:Math.min(100,(zoomBottom-zoomTop)*2),backgroundImage:`url(${preview.image})`,backgroundSize:`${layout.width*2}px ${layout.height*2}px`,backgroundPosition:`-${zoomLeft*2}px -${zoomTop*2}px`}} />
      </div>
      <div className="cs-calibration-image" onPointerDown={(e)=>{ e.currentTarget.setPointerCapture(e.pointerId); setStart(position(e)); setEnd(position(e)); }} onPointerMove={(e)=>{if(start)setEnd(position(e));}} onPointerUp={finish} onPointerCancel={()=>{setStart(null);setEnd(null);}}>
        <img src={preview.image} draggable="false" alt="当前微信窗口校准预览" />
        {Object.entries(REGIONS).map(([key,label])=>{const [l,t,r,b]=rectangles[key];return <div key={key} className={`cs-region ${region===key?'selected':''}`} style={{left:`${l/layout.width*100}%`,top:`${t/layout.height*100}%`,width:`${(r-l)/layout.width*100}%`,height:`${(b-t)/layout.height*100}%`}}><span>{label}</span></div>;})}
      </div>
      </div>
      <footer><span className="cs-hint">保持微信当前窗口大小，确认后还需保存设置。</span><button className="chip-btn" onClick={()=>onApply(layout)}><Save size={14}/>使用这些区域</button></footer>
    </div>
  </div>, document.body);
}

function Message({ message, disabled, onDraft, onSend, onResolve }) {
  const [draft, setDraft] = useState(message.reply);
  useEffect(() => { setDraft(message.reply); }, [message.reply]);
  const canStage = ['history', 'received', 'error'].includes(message.status);
  return <article className={`cs-message cs-message-${message.status}`}>
    <div className="cs-message-meta"><b>{message.target}</b><time>{fmtTime(message.created)}</time><span className="cs-message-status">{STATUS[message.status] || message.status}</span></div>
    <p>{message.text}</p>
    {message.status === 'draft' ? <><textarea aria-label="回复草稿" value={draft} maxLength={1000} onChange={(e) => setDraft(e.target.value)} /><button className="chip-btn" disabled={disabled || !draft.trim()} onClick={() => onSend(draft)}><Send size={13} />发送此回复</button></>
      : canStage ? <><textarea aria-label="人工回复内容" value={draft} maxLength={1000} placeholder="先填写回复，创建草稿后再确认发送" onChange={(e) => setDraft(e.target.value)} /><button className="chip-btn" disabled={disabled || !draft.trim()} onClick={() => onDraft(draft)}><Save size={13} />创建回复草稿</button></>
      : message.status === 'uncertain' ? <div className="cs-resolution" role="group" aria-label="确认微信发送结果">
          {message.reply && <div className="cs-reply">待核对回复：{message.reply}</div>}
          <p className="cs-resolution-hint">发送结果未能自动确认。请先在微信聊天中核对这段回复，再选择实际结果，系统不会在此状态下重复发送。</p>
          <div className="cs-resolution-actions">
            <button className="chip-btn" disabled={disabled} onClick={() => onResolve('sent')}><Send size={13} />确认微信中已发送</button>
            <button className="chip-btn" disabled={disabled} onClick={() => onResolve('not_sent')}><Save size={13} />确认未发送并恢复草稿</button>
          </div>
        </div>
      : message.reply && <div className="cs-reply">回复：{message.reply}</div>}
    {message.error && <p className="cs-message-error">{message.error}</p>}
  </article>;
}
