import React, { useCallback, useEffect, useRef, useState } from 'react';
import { FolderOpen, FolderPlus, FilePlus2, RefreshCw, X, Loader2 } from 'lucide-react';
import FilePane from './FilePane.jsx';
import FolderAgentTools from './FolderAgentTools.jsx';
import { createLocalFile, directoryTree, loadFolders, readLocalFile, removeFolder, saveFolder } from './localFolders.js';

export default function FolderWorkspace({ sid, kind, title, icon: Icon, files, root, refreshKey }) {
  const scope = `${sid}:${kind}`;
  const [folders, setFolders] = useState([]);
  const [active, setActive] = useState(null);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [showGenerated, setShowGenerated] = useState(false);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    loadFolders(scope).then((items) => {
      if (alive.current) { setFolders(items); setActive(items[0]?.id || null); }
    }).catch(() => { if (alive.current) setError('无法读取已保存的文件夹，请允许浏览器使用本地存储后重试。'); })
      .finally(() => { if (alive.current) setReady(true); });
    return () => { alive.current = false; };
  }, [scope]);

  const add = async () => {
    setError('');
    if (!window.showDirectoryPicker) {
      setError('当前浏览器不支持文件夹访问，请使用 Chrome 或 Edge，并通过 localhost 或 HTTPS 打开。');
      return;
    }
    setBusy(true);
    try {
      const handle = await window.showDirectoryPicker({ mode: 'read' });
      for (const folder of folders) {
        if (await folder.handle.isSameEntry(handle)) {
          if (alive.current) { setActive(folder.id); setShowGenerated(false); }
          return;
        }
      }
      const item = { id: crypto.randomUUID(), scope, name: handle.name, handle, created: Date.now() };
      await saveFolder(item);
      if (alive.current) {
        setFolders((items) => [...items, item]); setActive(item.id); setShowGenerated(false);
      }
    } catch (e) {
      if (alive.current && e.name !== 'AbortError') setError(`添加失败：${e.message}`);
    } finally { if (alive.current) setBusy(false); }
  };

  const remove = async (folder) => {
    setError('');
    setBusy(true);
    try {
      await removeFolder(folder.id);
      if (alive.current) {
        setFolders((items) => items.filter((item) => item.id !== folder.id));
        if (active === folder.id) setActive(folders.find((item) => item.id !== folder.id)?.id || null);
      }
    } catch (e) { if (alive.current) setError(`移除失败：${e.message}`); }
    finally { if (alive.current) setBusy(false); }
  };
  const current = folders.find((item) => item.id === active);

  return <section className="pane folder-workspace">
    <div className="pane-head">
      <Icon size={16} /><span>{title}</span>
      <div className="folder-actions">
        <button className="chip-btn" onClick={() => setShowGenerated((value) => !value)}>
          {showGenerated ? '返回本地文件夹' : 'Agent 产出'}
        </button>
        <button className="chip-btn folder-add" onClick={add} disabled={!ready || busy}>
          {busy ? <Loader2 size={15} className="spin" /> : <FolderPlus size={15} />} 添加文件夹
        </button>
      </div>
    </div>
    {error && <div className="folder-error" role="alert">{error}</div>}
    {!ready ? <div className="folder-empty"><Loader2 className="spin" />正在恢复工作区…</div>
      : showGenerated ? <FilePane key="generated" sid={sid} files={files} root={root} refreshKey={refreshKey} />
      : <>
        {folders.length > 0 && <div className="folder-tabs" role="tablist" aria-label={`${title}文件夹`}>
          {folders.map((folder) => <div className={`folder-tab ${active === folder.id ? 'active' : ''}`} key={folder.id}>
            <button role="tab" aria-selected={active === folder.id} onClick={() => setActive(folder.id)}>
              <FolderOpen size={14} /><span>{folder.name}</span>
            </button>
            <button disabled={busy} aria-label={`移除工作区 ${folder.name}`} title="移除工作区（保留本地文件）" onClick={() => remove(folder)}><X size={13} /></button>
          </div>)}
        </div>}
        {current ? <LocalFolder key={current.id} sid={sid} folder={current} /> : <div className="folder-empty">
          <div className="folder-empty-icon"><FolderOpen size={32} /></div>
          <h3>尚未添加工作区</h3>
          <p>选择一个本地文件夹，开始查看你的{title === '计划文档' ? '计划文档' : '项目文件'}。</p>
          <button className="chip-btn folder-add" onClick={add} disabled={busy}><FolderPlus size={16} />添加文件夹</button>
          <small>文件夹记录自动保存 · 支持添加多个文件夹</small>
        </div>}
      </>}
  </section>;
}

function LocalFolder({ sid, folder }) {
  const [tree, setTree] = useState([]);
  const [status, setStatus] = useState('loading');
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [showNewFile,setShowNewFile] = useState(false);
  const request = useRef(0);
  const refresh = useCallback(async (authorize = false) => {
    const token = ++request.current;
    setStatus('loading'); setError('');
    try {
      const permission = authorize
        ? await folder.handle.requestPermission({ mode: 'read' })
        : await folder.handle.queryPermission({ mode: 'read' });
      if (token !== request.current) return;
      if (permission !== 'granted') { setStatus('permission'); return; }
      const nodes = await directoryTree(folder.handle);
      if (token === request.current) { setTree(nodes); setStatus('ready'); setRevision((value) => value + 1); }
    } catch (e) {
      if (token === request.current) { setError(e.message); setStatus('error'); }
    }
  }, [folder.handle]);
  useEffect(() => { refresh(); return () => { ++request.current; }; }, [refresh]);
  const readFile = useCallback((path) => readLocalFile(folder.handle, path), [folder.handle]);
  return <>
    <div className="folder-location"><span><FolderOpen size={14} />{folder.name} · 本地文件夹</span>
      <div className="folder-actions"><button className="chip-btn" disabled={status !== 'ready'} onClick={()=>setShowNewFile(true)}><FilePlus2 size={14}/>新建文件</button>
      <button className="chip-btn" disabled={status === 'loading'} onClick={() => refresh(true)}><RefreshCw size={13} />刷新</button></div>
    </div>
    {showNewFile&&<NewFile folder={folder} onClose={()=>setShowNewFile(false)} onCreated={()=>{setShowNewFile(false);refresh();}}/>}
    {status === 'loading' ? <div className="folder-empty"><Loader2 className="spin" />正在读取文件夹…</div>
      : status === 'permission' || status === 'error' ? <div className="folder-empty">
        <FolderOpen size={32} /><h3>{status === 'permission' ? '重新连接文件夹' : '暂时无法读取文件夹'}</h3>
        <p role={error ? 'alert' : undefined}>{error || '点击下方按钮，允许浏览器读取已保存的文件夹。'}</p>
        <button className="chip-btn" onClick={() => refresh(true)}>重新连接</button>
      </div> : <><FolderAgentTools sid={sid} folder={folder} tree={tree} onApplied={()=>refresh()}/><FilePane files={tree} readFile={readFile} refreshKey={revision} emptyText="此文件夹为空" /></>}
  </>;
}

function NewFile({folder,onClose,onCreated}) {
  const [path,setPath]=useState(''),[content,setContent]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const submit=async event=>{
    event.preventDefault();setBusy(true);setError('');
    try {await createLocalFile(folder.handle,path.trim(),content);onCreated();}
    catch(e){setError(e.message);}finally{setBusy(false);}
  };
  return <div className="business-modal"><form className="business-form new-file-form" role="dialog" aria-modal="true" aria-labelledby="new-file-title" onSubmit={submit}>
    <header><h3 id="new-file-title">新建文件</h3><button type="button" className="icon-btn" disabled={busy} aria-label="关闭新建文件" onClick={onClose}><X size={18}/></button></header>
    <p className="business-hint">保存到 {folder.name}。可填写子目录路径，目录会自动创建。</p>
    <label>文件路径<input autoFocus required maxLength={240} placeholder="例如：src/app.js 或 README.md" value={path} disabled={busy} onChange={e=>setPath(e.target.value)}/></label>
    <label>文件内容<textarea rows={8} placeholder="输入文件内容，也可以先创建空文件" value={content} disabled={busy} onChange={e=>setContent(e.target.value)}/></label>
    {error&&<p className="folder-error" role="alert">{error}</p>}
    <button type="submit" className="primary-btn" disabled={busy||!path.trim()}>{busy?'正在创建…':'创建文件'}</button>
  </form></div>;
}
