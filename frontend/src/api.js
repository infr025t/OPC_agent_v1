// 后端 REST / WebSocket 客户端封装
const base = "";

async function j(path, opts = {}) {
  const res = await fetch(base + path, {
    ...opts,
    credentials: 'same-origin',
    headers: { "Content-Type": "application/json", 'X-OPC-Request':'1', ...(opts.headers || {}) },
  });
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
  return res.json();
}

export const api = {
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
