// Offline HTTP E2E. Authenticated WebSocket is tested separately.
const BASE = process.env.OPC_TEST_BASE || "http://127.0.0.1:8000";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let cookie='';

async function j(path, opts = {}) {
  const res = await fetch(BASE + path, {
    ...opts,
    headers: { "Content-Type": "application/json", 'X-OPC-Request':'1',Cookie:cookie,...opts.headers },
  });
  if(res.headers.get('set-cookie'))cookie=res.headers.get('set-cookie').split(';')[0];
  if (!res.ok) throw new Error(`${path} -> ${res.status}: ${await res.text()}`);
  return res.json();
}

async function waitFor(check, timeoutMs = 120000, interval = 1000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    if (await check()) return true;
    await sleep(interval);
  }
  return false;
}

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log("  ✅", label); }
  else { fail++; console.log("  ❌", label); }
}

async function main() {
  console.log("== 1. 创建会话 ==");
  await j('/api/auth/register',{method:'POST',body:JSON.stringify({username:'e2e-test',password:'e2e-password-123'})});
  const created = await j("/api/session", { method: "POST" });
  const sid = created.sid;
  ok(!!sid, `会话创建成功：${sid}`);

  console.log("== 2. 账号会话恢复 ==");
  ok((await j('/api/auth/me')).sessions.includes(sid),'登录账号拥有当前项目');

  console.log("== 3. 提交背景信息（一级页面） ==");
  const profile = {
    school: "浙江大学",
    major: "计算机科学与技术",
    province: "浙江省",
    city: "杭州市",
    district: "西湖区转塘街道",
    direction: "校园咖啡外卖",
    background: "想为大学生提供平价精品咖啡，线上下单、配送到教学楼和宿舍，主打 15 元以内的品质咖啡。团队 3 人，已有烘焙供应商资源。",
  };
  const saved = await j(`/api/session/${sid}/profile`, { method: "POST", body: JSON.stringify(profile) });
  ok(saved.analyzing === true, "背景保存并触发分析");

  console.log("== 4. 等待自动分析完成 ==");
  const analysisDone = await waitFor(async () => {
    const r = await j(`/api/session/${sid}/analysis`);
    return !r.analyzing && !!r.analysis;
  }, 180000);
  ok(analysisDone, "分析完成");
  const { analysis } = await j(`/api/session/${sid}/analysis`);
  ok(!!analysis.school && analysis.school.level.includes("985"), `学校画像：${analysis.school.level}`);
  ok(!!analysis.location && analysis.location.pop > 0, `所在地人口：约 ${analysis.location.pop} 万`);
  ok(typeof analysis.location.age.working === "number", `年龄结构：0-14 ${analysis.location.age.youth}% / 15-59 ${analysis.location.age.working}% / 60+ ${analysis.location.age.elder}%`);
  ok(typeof analysis.demand.fit_score === "number", `需求匹配度：${analysis.demand.fit_score}/100`);
  ok(Array.isArray(analysis.demand.opportunities), `机会点 ${analysis.demand.opportunities.length} 条`);
  ok(Array.isArray(analysis.suggestions), `建议 ${analysis.suggestions.length} 条`);

  console.log("== 5. 助理 Agent 制定计划 ==");
  await j(`/api/session/${sid}/agent/assistant/run`, { method: "POST", body: JSON.stringify({ instruction: "生成计划" }) });
  const planDone = await waitFor(async () => {
    const s = await j(`/api/session/${sid}`);
    return !s.running.includes("assistant") && !!s.plan;
  }, 180000);
  ok(planDone, "计划生成完成");
  const { plan } = await j(`/api/session/${sid}`);
  ok(plan.phases.length === 5, `拆解为 ${plan.phases.length} 个阶段`);
  ok(plan.nodes.length >= 5, `关键节点 ${plan.nodes.length} 个`);
  ok(plan.progress === 0, `未验收时初始进度 ${plan.progress}%`);

  console.log("== 6. 日历文件 ==");
  const icsRes = await fetch(`${BASE}/api/session/${sid}/calendar.ics`,{headers:{Cookie:cookie}});
  const icsText = await icsRes.text();
  ok(icsRes.ok && icsText.includes("BEGIN:VCALENDAR"), "ICS 文件可下载");
  ok(icsText.includes("VALARM"), "ICS 包含提醒（VALARM）");

  console.log("== 7. 营销 Agent ==");
  await j(`/api/session/${sid}/agent/marketing/run`, { method: "POST", body: JSON.stringify({ instruction: "" }) });
  const mktDone = await waitFor(async () => {
    const s = await j(`/api/session/${sid}`);
    return !s.running.includes("marketing");
  }, 420000);
  ok(mktDone, "营销 Agent 运行完成");
  let s = await j(`/api/session/${sid}`);
  const allFiles = [];
  const walk = (nodes) => (nodes || []).forEach((n) => { if (n.type === "file") allFiles.push(n.path); walk(n.children); });
  walk(s.files);
  ok(allFiles.some((f) => f.startsWith("sale/text/") && f !== "sale/text/README.md"), "sale/text 文案已产出");
  ok(allFiles.some((f) => f.startsWith("sale/components/") && f !== "sale/components/README.md"), "sale/components 素材已产出");
  ok(allFiles.filter((f) => f.startsWith("sale/text/")).length >= 6, `sale/text 共 ${allFiles.filter((f) => f.startsWith("sale/text/")).length} 个文件`);
  ok(s.plan.progress===0, '营销产物待验收，进度不会虚增');

  console.log("== 8. 开发 Agent ==");
  await j(`/api/session/${sid}/agent/developer/run`, { method: "POST", body: JSON.stringify({ instruction: "写一个咖啡外卖落地页" }) });
  const devDone = await waitFor(async () => {
    const s2 = await j(`/api/session/${sid}`);
    return !s2.running.includes("developer");
  }, 420000);
  ok(devDone, "开发 Agent 运行完成");
  s = await j(`/api/session/${sid}`);
  const files2 = [];
  walk2(s.files, files2);
  ok(files2.some((f) => f.startsWith("code/") && f.endsWith("index.html")), "code/ 目录已生成 index.html");
  ok(files2.some((f) => f.endsWith("README.md")), "code/ 目录已生成 README.md");
  ok(s.plan.progress===0,'开发产物待验收，进度不会虚增');
  const business=await j(`/api/session/${sid}/business`);
  const deliveries=business.tasks.filter(t=>['marketing','developer'].includes(t.agent));
  for(const t of deliveries){
    ok(t.status==='review'&&t.checks.every(c=>c.ok),`${t.agent} 实际产物检查通过，等待验收`);
    await j(`/api/session/${sid}/business/tasks/${t.id}/action`,{method:'POST',body:JSON.stringify({action:'accept',evidence:'离线测试已检查产物内容与静态语法'})});
  }
  s=await j(`/api/session/${sid}`);ok(s.plan.progress===100,'实际交付任务全部验收后进度100%');

  console.log("== 9. 日志与反馈链路 ==");
  const logs = await j(`/api/session/${sid}/logs?agent=assistant&limit=500`);
  const feedback = logs.logs.filter((l) => l.type === "feedback");
  ok(feedback.length >= 2, `助理收到 ${feedback.length} 条其他 Agent 反馈`);
  const allLogs=await j(`/api/session/${sid}/logs?limit=1000`);
  ok(allLogs.logs.length>20,`已持久保存 ${allLogs.logs.length} 条日志`);
  const mktLogs = await j(`/api/session/${sid}/logs?agent=marketing&limit=500`);
  ok(mktLogs.logs.some((l) => l.type === "done"), "营销 Agent 日志含 done 事件");

  console.log("== 10. 编辑背景重新分析 ==");
  const edited = { ...profile, direction: "校园文创设计" };
  await j(`/api/session/${sid}/profile`, { method: "POST", body: JSON.stringify(edited) });
  const reDone = await waitFor(async () => {
    const r = await j(`/api/session/${sid}/analysis`);
    return !r.analyzing && r.analysis && r.analysis.demand.direction === "校园文创设计";
  });
  ok(reDone, "编辑后重新分析完成，方向已更新");

  console.log(`\n======== 结果：${pass} 通过 / ${fail} 失败 ========`);
  process.exit(fail > 0 ? 1 : 0);
}

function planCheck(s, minProgress) {
  return (s.plan && s.plan.progress > minProgress);
}
function walk2(nodes, out) {
  (nodes || []).forEach((n) => { if (n.type === "file") out.push(n.path); walk2(n.children, out); });
}

main().catch((e) => {
  console.error("测试异常：", e);
  process.exit(1);
});
