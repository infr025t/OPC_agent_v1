import React,{useEffect,useState} from 'react';
import {api} from './api.js';
import {eligibleAgentFile,readLocalFile,applyReviewedEdits} from './localFolders.js';

function paths(nodes){return nodes.flatMap(n=>n.type==='dir'?paths(n.children||[]):[n.path]).filter(eligibleAgentFile);}
export default function FolderAgentTools({sid,folder,tree,onApplied}) {
 const [selected,setSelected]=useState([]),[instruction,setInstruction]=useState(''),[edit,setEdit]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 const [allowCreate,setAllowCreate]=useState(true);
 useEffect(()=>{let alive=true;api.business(sid).then(async state=>{const draft=state.edits.find(e=>e.folder_id===folder.id&&e.status==='draft');if(draft){const value=await api.business(sid,`/records/edits/${draft.id}`);if(alive){setEdit(value);setInstruction(value.instruction||'');}}}).catch(e=>{if(alive)setError(e.message);});return()=>{alive=false;};},[sid,folder.id]);
 const generate=async()=>{setBusy(true);setError('');setMessage('');setEdit(null);try{
   if((!selected.length&&!allowCreate)||selected.length>100)throw new Error('请选择相关文字文件，或允许 Agent 新建文件');
   const files={};let total=0;
   for(const path of selected){const {content}=await readLocalFile(folder.handle,path);const size=new TextEncoder().encode(content).length;if(size>100000)throw new Error(`${path} 超过100 KB`);total+=size;if(total>500000)throw new Error('选中文件总量超过500 KB');files[path]=content;}
   const source=await api.business(sid,'/imports',{name:folder.name,folder_id:folder.id,files,inventory:paths(tree)});
   const result=await api.business(sid,`/imports/${source.id}/propose`,{instruction,allow_create:allowCreate});setEdit(result);
 }catch(e){setError(e.message);}finally{setBusy(false);}};
 const apply=async()=>{setBusy(true);setError('');setMessage('');try{
   const hashes=await applyReviewedEdits(folder.handle,edit.files);
   // Preserve the outcome if recording fails; do not write the files twice.
   setEdit(e=>({...e,status:'applied'}));onApplied();
   try{await api.business(sid,`/edits/${edit.id}/resolve`,{data:{status:'applied',hashes}});setMessage('修改已写入并逐个校验，处理记录已保存。');}
   catch{setMessage('文件已写入并校验，但处理记录保存失败；请在经营中心检查，勿重复应用。');}
 }catch(e){setError(e.message);}finally{setBusy(false);}};
 const reject=async()=>{setBusy(true);setError('');try{await api.business(sid,`/edits/${edit.id}/resolve`,{data:{status:'rejected'}});setEdit(null);}catch(e){setError(e.message);}finally{setBusy(false);}};
 return <details className="folder-agent"><summary>让 Agent 新建或修改文件</summary><p>选中文件用于修改或提供背景；空文件夹也可以直接生成新文件。生成方案后，检查内容并点击应用到当前本地文件夹。</p>
 <div className="folder-agent-files">{paths(tree).map(path=><label key={path}><input type="checkbox" disabled={busy} checked={selected.includes(path)} onChange={e=>setSelected(old=>e.target.checked?[...old,path]:old.filter(p=>p!==path))}/>{path}</label>)}</div>
 <label className="folder-agent-create"><input type="checkbox" disabled={busy} checked={allowCreate} onChange={e=>setAllowCreate(e.target.checked)}/>允许新建文件和子目录中的文件</label>
 <p>选中的文字内容和文件路径列表会发送给已配置的 AI。</p>
 <textarea aria-label="工作区生成或修改要求" placeholder="例如：在这个空文件夹中生成一个咖啡店首页，包含 HTML、CSS 和 JS" value={instruction} disabled={busy} onChange={e=>setInstruction(e.target.value)}/>
 <div className="business-actions"><button className="chip-btn" disabled={busy||(!selected.length&&!allowCreate)||!instruction.trim()} onClick={generate}>{busy?'处理中…':'生成文件方案'}</button></div>
 {error&&<p className="folder-error" role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
 {edit&&<><h4>{edit.summary}</h4>{edit.checks?.map(c=><p key={c.path}>{c.ok?'✓':'⚠'} {c.path}：{c.message}</p>)}{edit.files.map(f=><div key={f.path}><b>{f.operation==='create'?'新增':'修改'} · {f.path}</b><div className="folder-agent-diff"><div><p>{f.operation==='create'?'新文件':'修改前'}</p><pre>{f.before??'此路径尚不存在，应用后创建'}</pre></div><div><p>生成内容</p><pre>{f.after}</pre></div></div></div>)}{edit.status==='draft'&&<div className="business-actions"><button className="chip-btn" disabled={busy||edit.checks?.some(c=>!c.ok)} onClick={apply}>已检查，应用到本地文件夹</button><button className="chip-btn" disabled={busy} onClick={reject}>放弃方案</button></div>}</>}
 </details>;
}
