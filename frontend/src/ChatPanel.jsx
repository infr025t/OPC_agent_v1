import React,{useEffect,useRef,useState} from 'react';
import {MessageSquareText,Plus,Send,Square,Bot,UserRound,Loader2} from 'lucide-react';
import {api} from './api.js';
import {Md} from './ui.jsx';

export default function ChatPanel({sid}) {
  const [state,setState]=useState(null),[current,setCurrent]=useState(null),[messages,setMessages]=useState([]);
  const [text,setText]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const controller=useRef(null),list=useRef(null),alive=useRef(true),request=useRef(0);
  useEffect(()=>{
    alive.current=true;
    const token=++request.current;
    api.chat(sid).then(async value=>{
      if(!alive.current||token!==request.current)return;setState(value);
      if(value.conversations.length){const row=await api.chat(sid,`/conversations/${value.conversations[0].id}`);if(alive.current&&token===request.current){setCurrent(row.id);setMessages(row.messages);}}
    }).catch(e=>{if(alive.current&&token===request.current)setError(e.message);}).finally(()=>{if(alive.current&&token===request.current)setLoading(false);});
    return()=>{alive.current=false;controller.current?.abort();++request.current;};
  },[sid]);
  useEffect(()=>{if(list.current)list.current.scrollTop=list.current.scrollHeight;},[messages]);
  const select=async ident=>{
    if(busy)return;const token=++request.current;setLoading(true);setError('');
    try{const row=await api.chat(sid,`/conversations/${ident}`);if(alive.current&&token===request.current){setCurrent(ident);setMessages(row.messages);}}
    catch(e){if(alive.current&&token===request.current)setError(e.message);}finally{if(alive.current&&token===request.current)setLoading(false);}
  };
  const newChat=()=>{if(busy)return;++request.current;setLoading(false);setCurrent(null);setMessages([]);setText('');setError('');};
  const send=async event=>{
    event?.preventDefault();const value=text.trim();if(!value||busy||loading)return;
    setBusy(true);setError('');setText('');controller.current=new AbortController();
    let ident=current,started=false;
    try {
      if(!ident){const row=await api.chat(sid,'/conversations',{});if(!alive.current)return;ident=row.id;setCurrent(ident);}
      await api.streamChat(sid,ident,value,{signal:controller.current.signal,onEvent:event=>{
        if(!alive.current)return;
        if(event.type==='start'){
          started=true;setMessages(old=>[...old,event.user,event.assistant]);
          setState(old=>({...old,conversations:[{id:ident,title:event.title},...(old?.conversations||[]).filter(row=>row.id!==ident)]}));
        } else if(event.type==='delta')setMessages(old=>old.map((message,index)=>index===old.length-1?{...message,content:message.content+event.text}:message));
        else if(event.type==='done')setMessages(old=>old.map((message,index)=>index===old.length-1?event.message:message));
      }});
    }catch(e){
      if(alive.current){
        const stopped=e.name==='AbortError';if(!stopped)setError(e.message);
        if(started)setMessages(old=>old.map((message,index)=>index===old.length-1?{...message,status:stopped?'interrupted':'error'}:message));
        else setText(value);
      }
    }finally{controller.current=null;if(alive.current)setBusy(false);}
  };
  return <section className="chat-pane">
    <header className="pane-head"><MessageSquareText size={19}/><h2>AI 聊天</h2><span className="pane-extra">{state?.available?state.model:'等待模型配置'}</span></header>
    <div className="chat-layout">
      <aside className="chat-sidebar"><button className="chip-btn" disabled={busy||loading} onClick={newChat}><Plus size={15}/>新对话</button>
        <nav aria-label="聊天记录">{state?.conversations.map(row=><button key={row.id} className={`chat-conversation ${current===row.id?'active':''}`} aria-current={current===row.id?'true':undefined} disabled={busy} onClick={()=>select(row.id)}><MessageSquareText size={14}/><span>{row.title}</span></button>)}</nav>
      </aside>
      <div className="chat-main">
        <div className="chat-messages" ref={list} role="log" aria-label="AI 对话消息" aria-live="polite">
          {loading?<div className="chat-empty"><Loader2 className="spin" size={24}/>正在加载对话…</div>:!messages.length?<div className="chat-empty"><div className="folder-empty-icon"><MessageSquareText size={28}/></div><h3>有什么想一起解决的？</h3><p>聊创业想法、产品方案或代码问题。回复实时显示，对话自动保存。</p></div>:messages.map(message=><article key={message.id} className={`chat-message ${message.role}`}>
            <div className="chat-avatar">{message.role==='user'?<UserRound size={17}/>:<Bot size={17}/>}</div>
            <div className="chat-bubble"><div className="chat-message-role">{message.role==='user'?'你':'OPC 智伴'}</div>{message.content?<Md text={message.content}/>:message.status==='streaming'?<span className="chat-waiting"><Loader2 size={15} className="spin"/>正在思考…</span>:<span className="business-hint">未生成回复</span>}
              {message.status==='interrupted'&&<small>回复已停止</small>}{message.status==='error'&&<small>{message.error||'回复生成失败'}</small>}
            </div>
          </article>)}
        </div>
        {error&&<div className="folder-error" role="alert">{error}</div>}
        {state&&!state.available&&<p className="chat-config-hint">尚未配置 AI 服务，请检查本机的模型配置。</p>}
        <form className="chat-composer" onSubmit={send}><textarea aria-label="聊天内容" placeholder="输入消息，Enter 发送，Shift + Enter 换行" value={text} disabled={busy||loading} rows={3} maxLength={10000} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send();}}}/>
          <div className="chat-composer-actions"><small>回答供参考，重要信息请核实。</small>{busy?<button type="button" className="chip-btn" onClick={()=>controller.current?.abort()}><Square size={14}/>停止生成</button>:<button className="primary-btn" type="submit" disabled={loading||!text.trim()||!state?.available}><Send size={15}/>发送</button>}</div>
        </form>
      </div>
    </div>
  </section>;
}
