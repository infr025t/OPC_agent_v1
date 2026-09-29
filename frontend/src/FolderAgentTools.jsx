import React,{useEffect,useState} from 'react';
import {api} from './api.js';
import {eligibleAgentFile,readLocalFile,applyReviewedEdits} from './localFolders.js';

function paths(nodes){return nodes.flatMap(n=>n.type==='dir'?paths(n.children||[]):[n.path]).filter(eligibleAgentFile);}
export default function FolderAgentTools({sid,folder,tree,onApplied}) {
 const [selected,setSelected]=useState([]),[instruction,setInstruction]=useState(''),[edit,setEdit]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 useEffect(()=>{let alive=true;api.business(sid).then(async state=>{const draft=state.edits.find(e=>e.folder_id===folder.id&&e.status==='draft');if(draft){const value=await api.business(sid,`/records/edits/${draft.id}`);if(alive){setEdit(value);setInstruction(value.instruction||'');}}}).catch(e=>{if(alive)setError(e.message);});return()=>{alive=false;};},[sid,folder.id]);
 const generate=async()=>{setBusy(true);setError('');setMessage('');setEdit(null);try{
   if(!selected.length||selected.length>100)throw new Error('请选择1至100个相关文字文件');
   const files={};let total=0;
   for(const path of selected){const {content}=await readLocalFile(folder.handle,path);const size=new TextEncoder().encode(content).length;if(size>100000)throw new Error(`${path} 超过100 KB`);total+=size;if(total>500000)throw new Error('选中文件总量超过500 KB');files[path]=content;}
   const source=await api.business(sid,'/imports',{name:folder.name,folder_id:folder.id,files});
   const result=await api.business(sid,`/imports/${source.id}/propose`,{instruction});setEdit(result);
 }catch(e){setError(e.message);}finally{setBusy(false);}};
 const apply=async()=>{setBusy(true);setError('');setMessage('');try{
   const hashes=await applyReviewedEdits(folder.handle,edit.files);
   // Preserve the outcome if recording fails; do not write the files twice.
   setEdit(e=>({...e,status:'applied'}));onApplied();
   try{await api.business(sid,`/edits/${edit.id}/resolve`,{data:{status:'applied',hashes}});setMessage('修改已写入并逐个校验，处理记录已保存。');}
   catch{setMessage('文件已写入并校验，但处理记录保存失败；请在经营中心检查，勿重复应用。');}
 }catch(e){setError(e.message);}finally{setBusy(false);}};
 const reject=async()=>{setBusy(true);setError('');try{await api.business(sid,`/edits/${edit.id}/resolve`,{data:{status:'rejected'}});setEdit(null);}catch(e){setError(e.message);}finally{setBusy(false);}};
 return <details className="folder-agent"><summary>让 Agent 修改此工作区</summary><p>仅选中的文字会保存到本项目，并发送给已配置的 AI。隐藏文件、凭据和依赖目录已排除。生成后检查下面的前后内容，再点击应用；只修改已有文件。</p>
 <div className="folder-agent-files">{paths(tree).map(path=><label key={path}><input type="checkbox" disabled={busy} checked={selected.includes(path)} onChange={e=>setSelected(old=>e.target.checked?[...old,path]:old.filter(p=>p!==path))}/>{path}</label>)}</div>
 <textarea aria-label="工作区修改要求" placeholder="描述需要修复或改进的具体内容" value={instruction} disabled={busy} onChange={e=>setInstruction(e.target.value)}/>
 <div className="business-actions"><button className="chip-btn" disabled={busy||!selected.length||!instruction.trim()} onClick={generate}>{busy?'处理中…':'发送选中文件，生成修改方案'}</button></div>
 {error&&<p className="folder-error" role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
 {edit&&<><h4>{edit.summary}</h4>{edit.checks?.map(c=><p key={c.path}>{c.ok?'✓':'⚠'} {c.path}：{c.message}</p>)}{edit.files.map(f=><div key={f.path}><b>{f.path}</b><div className="folder-agent-diff"><div><p>修改前</p><pre>{f.before}</pre></div><div><p>修改后</p><pre>{f.after}</pre></div></div></div>)}{edit.status==='draft'&&<div className="business-actions"><button className="chip-btn" disabled={busy||edit.checks?.some(c=>!c.ok)} onClick={apply}>已检查，应用到本地文件夹</button><button className="chip-btn" disabled={busy} onClick={reject}>放弃方案</button></div>}</>}
 </details>;
}
