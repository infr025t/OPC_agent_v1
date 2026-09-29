// 用 UTF-8 直接验证：智能分析 + 开发 Agent 代码产出（避免 PowerShell 编码干扰）
const BASE = "http://127.0.0.1:8000";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function j(path, opts = {}) {
  const res = await fetch(BASE + path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) throw new Error(`${path} -> ${res.status}`);
  return res.json();
}

async function main() {
  const { sid } = await j("/api/session", { method: "POST" });
  await j(`/api/session/${sid}/profile`, {
    method: "POST",
    body: JSON.stringify({
      school: "厦门大学", major: "经济学", province: "福建省", city: "厦门市", district: "思明区滨海街道",
      direction: "校园咖啡外卖", background: "平价精品咖啡，配送到教学楼与宿舍，主打15元以内。",
    }),
  });

  // 等待分析
  let analysis = null;
  for (let i = 0; i < 60; i++) {
    const r = await j(`/api/session/${sid}/analysis`);
    if (!r.analyzing && r.analysis) { analysis = r.analysis; break; }
    await sleep(2000);
  }
  console.log("分析引擎:", analysis?.generated_by);
  console.log("匹配度:", analysis?.demand?.fit_score);
  console.log("品类:", analysis?.demand?.category);

  // 开发 Agent
  await j(`/api/session/${sid}/agent/developer/run`, { method: "POST", body: JSON.stringify({ instruction: "" }) });
  for (let i = 0; i < 60; i++) {
    const s = await j(`/api/session/${sid}`);
    if (!s.running.includes("developer")) break;
    await sleep(5000);
  }
  const s = await j(`/api/session/${sid}`);
  const files = [];
  const walk = (n) => (n || []).forEach((x) => { if (x.type === "file") files.push(x.path); walk(x.children); });
  walk(s.files);
  const codeFiles = files.filter((f) => f.startsWith("code/"));
  console.log("code/ 文件:", codeFiles);
  for (const f of codeFiles) {
    const r = await j(`/api/session/${sid}/file?path=${encodeURIComponent(f)}`);
    const head = r.content.split("\n").slice(0, 4).join("\n");
    console.log(`--- ${f} ---\n${head}\n`);
  }
}

main().catch((e) => { console.error(e); process.exit(1); });
