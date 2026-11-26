// 后端 REST / WebSocket 客户端封装
const base = "";

async function j(path, opts = {}) {
  const res = await fetch(base + path, {
    ...opts,
    credentials: 'same-origin',
    headers: { "Content-Type": "application/json", 'X-OPC-Request':'1', ...(opts.headers || {}) },
  });
  await checkResponse(res,path);
  return res.json();
}

async function checkResponse(res,path) {
  if (!res.ok) {
    if(res.status === 401 && !path.startsWith('/api/auth/')) window.dispatchEvent(new Event('opc-auth-expired'));
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = Array.isArray(body.detail)
        ? body.detail.map((item) => `${item.loc?.slice(1).join(".") || "输入"}: ${item.msg}`).join("；")
        : body.detail || detail;
    } catch {}
    const error = new Error(detail);
    error.status = res.status;
    throw error;
  }
}

async function streamChat(sid,ident,text,{signal,onEvent}) {
  const path=`/api/session/${sid}/chat/conversations/${ident}/messages`;
  const response=await fetch(path,{method:'POST',credentials:'same-origin',signal,
    headers:{'Content-Type':'application/json','X-OPC-Request':'1'},body:JSON.stringify({text})});
  await checkResponse(response,path);
  if(!response.body)throw new Error('浏览器不支持流式回复');
  const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='',done=false;
  const dispatch=block=>{
    const data=block.split('\n').filter(line=>line.startsWith('data:')).map(line=>line.slice(5).trimStart()).join('\n');
    if(!data)return;
    const event=JSON.parse(data);onEvent(event);
    if(event.type==='done')done=true;
    if(event.type==='error')throw new Error(event.message);
  };
  try {
    while(true) {
      const chunk=await reader.read();buffer+=decoder.decode(chunk.value,{stream:!chunk.done});
      buffer=buffer.replace(/\r\n/g,'\n');
      let end;while((end=buffer.indexOf('\n\n'))!==-1){dispatch(buffer.slice(0,end));buffer=buffer.slice(end+2);}
      if(chunk.done)break;
    }
    if(buffer.trim())dispatch(buffer);
    if(!done)throw new Error('回复连接中断，请重试');
  } finally {await reader.cancel().catch(()=>{});reader.releaseLock();}
}

export const api = {
  chat: (sid,action='',data) => j(`/api/session/${sid}/chat${action}`,data===undefined?{}:{method:'POST',body:JSON.stringify(data)}),
  streamChat,
  auth: (action, data) => j(`/api/auth/${action}`, data === undefined ? {} : {method:'POST',body:JSON.stringify(data)}),
  business: (sid, action='', data, method) => j(`/api/session/${sid}/business${action}`, {
    method:method || (data === undefined ? 'GET' : 'POST'),...(data === undefined ? {} : {body:JSON.stringify(data)}),
  }),
  restore: (archive) => j('/api/restore',{method:'POST',body:JSON.stringify({archive})}),
  customer: (sid, action = '', data, method) => j(`/api/session/${sid}/customer${action}`, {
    method: method || (data === undefined ? 'GET' : 'POST'),
    headers: { 'Content-Type': 'application/json', 'X-OPC-Desktop': '1' },
    ...(data === undefined ? {} : { body: JSON.stringify(data) }),
  }),
  createSession: () => j("/api/session", { method: "POST" }),
  getSession: (sid) => j(`/api/session/${sid}`),
  saveProfile: (sid, profile) =>
    j(`/api/session/${sid}/profile`, { method: "POST", body: JSON.stringify(profile) }),
  getAnalysis: (sid) => j(`/api/session/${sid}/analysis`),
  getLogs: (sid, agent = "", limit = 300) =>
    j(`/api/session/${sid}/logs?agent=${encodeURIComponent(agent)}&limit=${limit}`),
  getFile: (sid, path) => j(`/api/session/${sid}/file?path=${encodeURIComponent(path)}`),
  runAgent: (sid, agent, instruction = "") =>
    j(`/api/session/${sid}/agent/${agent}/run`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),
  calendarUrl: (sid) => `/api/session/${sid}/calendar.ics`,
};

// WebSocket 实时事件流（自动重连）
export function connectWS(sid, onEvent, onStatus) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  let ws = null;
  let closed = false;
  let retry = 0;
  let retryTimer = null;

  function open() {
    if (closed) return;
    ws = new WebSocket(`${proto}://${location.host}/ws/${sid}`);
    ws.onopen = () => {
      if (closed) return;
      retry = 0;
      onStatus && onStatus("open");
    };
    ws.onmessage = (e) => {
      try {
        onEvent && onEvent(JSON.parse(e.data));
      } catch {}
    };
    ws.onclose = () => {
      if (closed) return;
      onStatus && onStatus("closed");
      if (!closed) {
        retry = Math.min(retry + 1, 6);
        retryTimer = setTimeout(open, 1000 * retry);
      }
    };
    ws.onerror = () => ws && ws.close();
  }

  open();
  return () => {
    closed = true;
    clearTimeout(retryTimer);
    ws && ws.close();
  };
}

export function fmtTime(ts) {
  const d = new Date(ts * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
