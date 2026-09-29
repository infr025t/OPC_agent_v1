// CDP 交互测试 v2：Node 自行启动 headless Edge，点击 Agent 标签、触发计划、打开分析弹窗
import { spawn } from "node:child_process";

const EDGE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const PORT = 9223;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function getTarget() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json();
      const page = list.find((t) => t.type === "page" && t.url.includes("localhost:5173"));
      if (page) return page;
    } catch {}
    await sleep(500);
  }
  throw new Error("未找到页面 target");
}

async function main() {
  // 0. 自建会话并提交背景（保证脚本独立可跑）
  const created = await (await fetch("http://localhost:5173/api/session", { method: "POST" })).json();
  const sid = created.sid;
  await fetch(`http://localhost:5173/api/session/${sid}/profile`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      school: "武汉大学", major: "新闻传播学", province: "湖北省", city: "武汉市", district: "洪山区珞南街道",
      direction: "校园汉服文创", background: "结合校园文化与本地文旅，设计轻量汉服配饰与校园纪念品。",
    }),
  });

  // 1. 启动 Edge（stdio ignore，避免沙箱管道限制）
  const edge = spawn(
    EDGE,
    [
      "--headless=new", "--disable-gpu", `--remote-debugging-port=${PORT}`,
      "--user-data-dir=D:\\desktop\\coding\\OPC_agent_v1\\test\\edge-cdp2",
      `http://localhost:5173/?sid=${sid}`,
    ],
    { stdio: "ignore", windowsHide: true }
  );

  let target;
  try {
    target = await getTarget();
  } catch (e) {
    console.error("无法连接 Edge：", e.message);
    edge.kill();
    process.exit(1);
  }

  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0;
  const pending = new Map();
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    }
  };
  const send = (method, params = {}) =>
    new Promise((resolve) => {
      const mid = ++id;
      pending.set(mid, resolve);
      ws.send(JSON.stringify({ id: mid, method, params }));
    });
  const evalJs = async (expression) => {
    try {
      const r = await Promise.race([
        send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true }),
        sleep(8000).then(() => null),
      ]);
      if (!r) return "__TIMEOUT__";
      return r.result?.result?.value;
    } catch {
      return "__ERR__";
    }
  };

  let pass = 0, fail = 0;
  const ok = (c, l) => { c ? (pass++, console.log("✅", l)) : (fail++, console.log("❌", l)); };

  await sleep(2000);

  const tabs = await evalJs(`document.querySelectorAll('.agent-tab').length`);
  ok(tabs === 3, `底部渲染 ${tabs} 个 Agent 标签`);
  const rails = await evalJs(`document.querySelectorAll('.rail-btn').length`);
  ok(rails >= 5, `左侧渲染 ${rails} 个工作区标签`);

  await evalJs(`document.querySelectorAll('.agent-tab')[0].click()`);
  await sleep(800);
  const panelOpen = await evalJs(`!!document.querySelector('.agent-panel')`);
  ok(panelOpen, "点击标签后 Agent 面板打开");
  const logCount0 = await evalJs(`document.querySelectorAll('.log-line').length`);
  const emptyHint = await evalJs(`!!document.querySelector('.ap-empty')`);
  ok(logCount0 > 0 || emptyHint, `助理窗口渲染正常（历史日志 ${logCount0} 条，空态提示：${emptyHint}）`);

  // 右上角「分析报告」弹窗（放在运行计划之前，避免长时间运行干扰）
  await evalJs(`[...document.querySelectorAll('.top-actions .icon-btn')][0].click()`);
  await sleep(700);
  const modalText = await evalJs(`document.querySelector('.analysis-modal') ? document.querySelector('.analysis-modal').textContent : '__NO_MODAL__'`);
  ok(typeof modalText === "string" && modalText.includes("学校画像"), `分析报告弹窗打开并含学校画像（长度 ${modalText.length}）`);
  if (modalText === "__NO_MODAL__") {
    console.log("  诊断：页面是否存在按钮 ->", await evalJs(`document.querySelectorAll('.top-actions .icon-btn').length`));
  }
  await evalJs(`document.querySelector('.modal-head .icon-btn').click()`);
  await sleep(400);

  // 悬浮提示 data-tip
  const tipCount = await evalJs(`document.querySelectorAll('.tip-wrap').length`);
  ok(tipCount >= 15, `悬浮提示包装元素 ${tipCount} 个`);

  // 点击「制定计划」
  await evalJs(`[...document.querySelectorAll('.chip-btn')].find(b => b.textContent.includes('制定计划')).click()`);
  await sleep(2500);
  const logCount1 = await evalJs(`document.querySelectorAll('.log-line').length`);
  ok(logCount1 > 0 && logCount1 >= logCount0, `运行中日志实时增长：${logCount0} → ${logCount1}`);

  for (let i = 0; i < 60; i++) {
    const done = await evalJs(`[...document.querySelectorAll('.log-line')].some(l => l.textContent.includes('计划制定完成'))`);
    if (done === true) break;
    await sleep(1000);
  }
  const planDone = await evalJs(`[...document.querySelectorAll('.log-line')].some(l => l.textContent.includes('计划制定完成'))`);
  ok(planDone === true, "计划制定完成日志出现");

  // 关键节点页 + 下载按钮
  await evalJs(`[...document.querySelectorAll('.rail-btn')].find(b => b.getAttribute('aria-label') === '关键节点').click()`);
  await sleep(700);
  const calBtn = await evalJs(`!![...document.querySelectorAll('button')].find(b => b.textContent.includes('下载日历文件'))`);
  ok(calBtn, "关键节点页显示「下载日历文件」按钮");

  ws.close();
  edge.kill();
  console.log(`\n======== UI 交互验证 v2：${pass} 通过 / ${fail} 失败 ========`);
  process.exit(fail ? 1 : 0);
}

main().catch((e) => { console.error(e); process.exit(1); });
