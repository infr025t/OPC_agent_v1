// 验证：1) 经 Vite 代理的 WebSocket 实时推送 2) 助理 Agent 指令派发营销 Agent
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function j(path, opts = {}) {
  const res = await fetch("http://localhost:5173" + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) throw new Error(`${path} -> ${res.status}`);
  return res.json();
}

let pass = 0, fail = 0;
const ok = (c, l) => { c ? (pass++, console.log("✅", l)) : (fail++, console.log("❌", l)); };

async function main() {
  const { sid } = await j("/api/session", { method: "POST" });

  // 经 Vite 代理连接 WebSocket
  const events = [];
  const ws = new WebSocket("ws://localhost:5173/ws/" + sid);
  ws.onmessage = (e) => { const d = JSON.parse(e.data); if (d.type !== "ping") events.push(d); };
  await new Promise((r) => (ws.onopen = r));
  ok(ws.readyState === 1, "WebSocket 经 Vite 代理连接成功");

  await j(`/api/session/${sid}/profile`, {
    method: "POST",
    body: JSON.stringify({
      school: "深圳大学", major: "市场营销", province: "广东省", city: "深圳市", district: "南山区粤海街道",
      direction: "校园二手数码回收", background: "回收学生闲置手机电脑，翻新后低价转售，环保又省钱。",
    }),
  });

  // 等待分析完成
  for (let i = 0; i < 30; i++) {
    const r = await j(`/api/session/${sid}/analysis`);
    if (!r.analyzing && r.analysis) break;
    await sleep(1000);
  }

  // 助理收到"派发营销任务"指令 → 应调度营销 Agent
  const run = await j(`/api/session/${sid}/agent/assistant/run`, { method: "POST", body: JSON.stringify({ instruction: "派发营销任务" }) });
  ok(run.started, "助理 Agent 启动（派发营销任务）");

  // 营销 Agent 应被调度运行
  let dispatched = false;
  for (let i = 0; i < 30; i++) {
    const s = await j(`/api/session/${sid}`);
    if (s.running.includes("marketing")) { dispatched = true; break; }
    await sleep(1000);
  }
  ok(dispatched, "营销 Agent 已被助理调度启动");

  // 等待营销完成
  for (let i = 0; i < 240; i++) {
    const s = await j(`/api/session/${sid}`);
    if (!s.running.includes("marketing") && !s.running.includes("assistant")) break;
    await sleep(1000);
  }
  const s = await j(`/api/session/${sid}`);
  const files = [];
  const walk = (n) => (n || []).forEach((x) => { if (x.type === "file") files.push(x.path); walk(x.children); });
  walk(s.files);
  ok(files.some((f) => f.startsWith("sale/text/")), "经助理派发的营销任务产出了文案文件");

  // 检查助理日志中有"调用营销 Agent"记录
  const logs = await j(`/api/session/${sid}/logs?agent=assistant&limit=300`);
  ok(logs.logs.some((l) => l.message.includes("调用营销 Agent")), "助理日志记录了调度动作");
  ok(events.length > 10, `经代理收到 ${events.length} 条实时事件`);

  ws.close();
  console.log(`\n======== 代理/调度验证：${pass} 通过 / ${fail} 失败 ========`);
  process.exit(fail ? 1 : 0);
}

main().catch((e) => { console.error(e); process.exit(1); });
