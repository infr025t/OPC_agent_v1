import React, { useEffect, useMemo, useRef, useState } from "react";
import { api, connectWS } from "./api.js";
import { Tip, IconButton, ProgressBar } from "./ui.jsx";
import AgentPanel, { AGENT_META } from "./AgentPanel.jsx";
import FolderWorkspace from "./FolderWorkspace.jsx";
import CustomerServicePanel from "./CustomerServicePanel.jsx";
import BusinessPanel from './BusinessPanel.jsx';
import ChatPanel from './ChatPanel.jsx';
import { CostPanel, ServiceMenu } from './Services.jsx';
import { AnalysisModal, ProfileModal } from "./Modals.jsx";
import {
  Sparkles, BarChart3, FilePenLine, Home, FileText, Megaphone, Code2, CalendarDays,
  Download, Loader2, Bot, Target, MapPin, School, FolderTree, Activity, Wifi, WifiOff, BriefcaseBusiness, MessageSquareText, Headphones, LayoutGrid, CircleDollarSign,
} from "lucide-react";

const LEFT_TABS = [
  { key: "services", label: "服务菜单", icon: LayoutGrid },
  { key: "business", label: "经营中心", icon: BriefcaseBusiness },
  { key: "costs", label: "成本说明", icon: CircleDollarSign },
  { key: "chat", label: "AI 聊天", icon: MessageSquareText },
  { key: "customer", label: "客服 Agent", icon: Headphones },
  { key: "overview", label: "总览", icon: Home },
  { key: "plan", label: "计划文档", icon: FileText },
  { key: "sale", label: "营销工作区", icon: Megaphone },
  { key: "code", label: "开发工作区", icon: Code2 },
  { key: "calendar", label: "关键节点", icon: CalendarDays },
];

const AGENT_KEYS = ["assistant", "marketing", "developer", "customer"];
const mergeLogs = (oldLogs = [], newLogs = []) => [...new Map([...oldLogs, ...newLogs].map((e) => [e.id, e])).values()]
  .sort((a, b) => a.ts - b.ts).slice(-1000);
const runningMap = (keys = []) => Object.fromEntries(AGENT_KEYS.map((key) => [key, keys.includes(key)]));

export default function Workspace({ sid, onReset }) {
  const [session, setSession] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [leftTab, setLeftTab] = useState("business");
  const [businessTab, setBusinessTab] = useState("overview");
  const [activeAgent, setActiveAgent] = useState(null);
  const [logs, setLogs] = useState({ assistant: [], marketing: [], developer: [] });
  const [unread, setUnread] = useState({ assistant: 0, marketing: 0, developer: 0 });
  const [running, setRunning] = useState({});
  const [wsStatus, setWsStatus] = useState("connecting");
  const [showAnalysis, setShowAnalysis] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [analysisMsg, setAnalysisMsg] = useState("");
  const [fileRefresh, setFileRefresh] = useState(0);
  const refreshTimer = useRef(null);
  const activeAgentRef = useRef(null);

  const openAgent = (key) => {
    activeAgentRef.current = key;
    setActiveAgent(key);
    setUnread((u) => ({ ...u, [key]: 0 }));
  };
  const closeAgent = () => {
    activeAgentRef.current = leftTab==='customer'?'customer':null;
    setActiveAgent(null);
  };
  const navigateMain = (key, section = 'overview') => {
    if (key === 'business') setBusinessTab(section);
    closeAgent();setLeftTab(key);activeAgentRef.current=key==='customer'?'customer':null;
    if(key==='customer')setUnread(old=>({...old,customer:0}));
  };

  const profile = session?.profile || null;
  const analysis = session?.analysis || null;
  const analyzing = session?.analyzing || false;
  const plan = session?.plan || null;
  const files = session?.files || [];
  const stats = session?.stats || {};

  // ---------- 初始数据 ----------
  useEffect(() => {
    let alive = true;
    api.getSession(sid).then((s) => {
      if (alive) { setSession(s); setRunning(runningMap(s.running)); }
    }).catch((e) => { if (alive) setLoadError(e.message); });
    for (const k of AGENT_KEYS) {
      api.getLogs(sid, k).then((r) => {
        if (alive) setLogs((prev) => ({ ...prev, [k]: mergeLogs(prev[k], r.logs) }));
      }).catch(() => {});
    }
    return () => {
      alive = false;
    };
  }, [sid]);

  // ---------- WebSocket 实时事件 ----------
  useEffect(() => {
    let alive = true;
    const off = connectWS(
      sid,
      (e) => {
        if (!alive) return;
        if (e.type === "ping") return;

        if (e.type === "analysis") {
          if (e.data?.status === "done" && e.data.analysis) {
            setSession((s) => ({ ...s, analysis: e.data.analysis, analyzing: false }));
            setAnalysisMsg("");
            scheduleRefresh();
          } else if (e.data?.status === "analyzing") {
            setSession((s) => ({ ...s, analyzing: true }));
            setAnalysisMsg(e.message || "");
          } else if (e.data?.status === "error") {
            setSession((s) => ({ ...s, analyzing: false, analysis_error: e.message }));
          }
          return;
        }

        // Agent 日志
        if (AGENT_KEYS.includes(e.agent)) {
          for (const key of new Set([e.agent, e.target].filter((k) => AGENT_KEYS.includes(k)))) {
            setLogs((prev) => ({ ...prev, [key]: mergeLogs(prev[key], [e]) }));
            if (activeAgentRef.current !== key) {
              setUnread((u) => ({ ...u, [key]: (u[key] || 0) + 1 }));
            }
          }
          if (e.type === "state") {
            setRunning((r) => ({ ...r, [e.agent]: e.data.running }));
            scheduleRefresh();
          }
          if (e.type === "done" || e.type === "error") {
            setRunning((r) => ({ ...r, [e.agent]: false }));
            scheduleRefresh();
          }
          if (e.data?.file) scheduleRefresh();
        }
      },
      (status) => {
        if (!alive) return;
        setWsStatus(status);
        if (status === "open") {
          scheduleRefresh();
          for (const key of AGENT_KEYS) {
            api.getLogs(sid, key).then((r) => {
              if (alive) setLogs((prev) => ({ ...prev, [key]: mergeLogs(prev[key], r.logs) }));
            }).catch(() => {});
          }
        }
      }
    );
    return () => {
      alive = false;
      off();
      clearTimeout(refreshTimer.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sid]);

  // 分析中的轮询兜底（WebSocket 断线时仍能拿到结果）
  useEffect(() => {
    if (!analyzing) return;
    const t = setInterval(async () => {
      try {
        const r = await api.getAnalysis(sid);
        setSession((s) => ({ ...s, ...r }));
        if (!r.analyzing && r.analysis) setAnalysisMsg("");
      } catch {}
    }, 3000);
    return () => clearInterval(t);
  }, [analyzing, sid]);

  const scheduleRefresh = () => {
    clearTimeout(refreshTimer.current);
    refreshTimer.current = setTimeout(async () => {
      try {
        const s = await api.getSession(sid);
        setSession(s);
        setRunning(runningMap(s.running));
        setFileRefresh((n) => n + 1);
      } catch {}
    }, 1200);
  };

  // ---------- 交互 ----------
  const toggleAgent = (key) => {
    if(key==='customer'){navigateMain('customer');return;}
    if (activeAgent === key) {
      closeAgent();
    } else {
      openAgent(key);
    }
  };

  const runAgent = async (agent, instruction = "") => {
    try {
      const r = await api.runAgent(sid, agent, instruction);
      if (r.started) {
        setRunning((prev) => ({ ...prev, [agent]: true }));
        setUnread((u) => ({ ...u, [agent]: 0 }));
      } else {
        setLogs((prev) => ({
          ...prev,
          [agent]: [...(prev[agent] || []), { id: `err-${Date.now()}`, ts: Date.now() / 1000, agent, type: "warn", message: r.message }],
        }));
      }
    } catch (e) {
      setLogs((prev) => ({
        ...prev,
        [agent]: [...(prev[agent] || []), { id: `err-${Date.now()}`, ts: Date.now() / 1000, agent, type: "error", message: `请求失败：${e.message}` }],
      }));
    }
  };

  const saveProfile = async (form) => {
    await api.saveProfile(sid, form);
    setSession((s) => ({ ...s, analyzing: true, analysis: null, analysis_error: null, profile: form }));
    setAnalysisMsg("背景已更新，正在重新分析…");
  };

  const openCalendar = () => window.open(api.calendarUrl(sid), "_blank");

  // ---------- 主区域 ----------
  const renderMain = () => {
    switch (leftTab) {
      case 'business':
        return <BusinessPanel key={businessTab} sid={sid} initialTab={businessTab}
          onOpenCosts={() => navigateMain('costs')}/>;
      case 'services':
        return <ServiceMenu onNavigate={navigateMain} onOpenAssistant={() => openAgent('assistant')}/>;
      case 'costs':
        return <CostPanel key={sid} sid={sid} onNavigate={navigateMain}/>;
      case 'chat':
        return <ChatPanel key={sid} sid={sid}/>;
      case 'customer':
        return <CustomerServicePanel key={sid} sid={sid} inline onClose={()=>navigateMain('business')}/>;
      case "overview":
        return <Overview session={session} plan={plan} analysis={analysis} logs={logs} />;
      case "plan":
      case "sale":
      case "code": {
        const tab = LEFT_TABS.find((item) => item.key === leftTab);
        const generatedFiles = leftTab === "plan"
          ? files.filter((item) => ["plan.md", "plan.json"].includes(item.path)) : files;
        return <FolderWorkspace key={`${sid}:${leftTab}`} sid={sid} kind={leftTab}
          title={tab.label} icon={tab.icon} files={generatedFiles}
          root={leftTab === "plan" ? "" : leftTab} refreshKey={fileRefresh} />;
      }
      case "calendar":
        return <CalendarPane plan={plan} openCalendar={openCalendar} />;
      default:
        return null;
    }
  };

  if (!session) {
    return (
      <div className="ws-loading">
        {loadError ? <div role="alert">加载失败：{loadError} <button onClick={() => window.location.reload()}>重试</button></div>
          : <><Loader2 size={26} className="spin" /> 正在载入工作区…</>}
      </div>
    );
  }

  return (
    <div className="ws">
      {/* 顶栏 */}
      <header className="ws-top">
        <div className="brand">
          <Sparkles size={20} />
          <span>OPC 创业智伴</span>
          {profile && <span className="brand-sub">· {profile.direction}</span>}
          <span className={`ws-dot ${wsStatus === "open" ? "on" : ""}`} title="实时连接">
            {wsStatus === "open" ? <Wifi size={13} /> : <WifiOff size={13} />}
          </span>
        </div>
        <div className="top-actions">
          {session.analysis_error && <span role="alert" className="ob-error" title={session.analysis_error}>{session.analysis_error}</span>}
          {analyzing && (
            <span className="analyzing-chip">
              <Loader2 size={13} className="spin" /> {analysisMsg || "正在分析…"}
            </span>
          )}
          <IconButton icon={BarChart3} label="分析报告" onClick={() => setShowAnalysis(true)} />
          <IconButton icon={FilePenLine} label="背景信息（可编辑，保存后重新分析）" onClick={() => setShowProfile(true)} />
        </div>
      </header>

      <div className="ws-body">
        {/* 左侧纵向标签：工作区选择 */}
        <nav className="side-rail" aria-label="主导航">
          {LEFT_TABS.map((t) => (
            <Tip key={t.key} label={t.label} side="right">
              <button
                className={`rail-btn ${leftTab === t.key ? "active" : ""}`}
                onClick={() => navigateMain(t.key)}
                aria-label={t.label}
                aria-current={leftTab === t.key ? "page" : undefined}
                title={t.label}
              >
                <t.icon size={20} />
                <span className="rail-label">{t.label}</span>
              </button>
            </Tip>
          ))}
          <div className="rail-spacer" />
          <Tip label="重新录入背景（返回一级页面）" side="right">
            <button className="rail-btn subtle" onClick={onReset} aria-label="重新录入" title="重新录入背景">
              <FilePenLine size={18} />
            </button>
          </Tip>
        </nav>

        {/* 主内容 */}
        <main className="ws-main">{renderMain()}</main>
      </div>

      {/* Agent 窗口（底部标签打开） */}
      {activeAgent && activeAgent !== 'customer' && (
        <AgentPanel
          agentKey={activeAgent}
          logs={logs[activeAgent] || []}
          running={!!running[activeAgent]}
          onClose={closeAgent}
          onQuick={(cmd) => runAgent(activeAgent, cmd)}
          onSend={(text) => runAgent(activeAgent, text)}
          onOpenCalendar={openCalendar}
        />
      )}

      {/* 底部横向标签：四个 Agent */}
      <footer className="agent-bar">
        {AGENT_KEYS.map((k) => {
          const meta = AGENT_META[k];
          return (
            <Tip key={k} label={meta.desc} side="top">
              <button
                className={`agent-tab ${activeAgent === k || k==='customer'&&leftTab==='customer' ? "active" : ""}`}
                onClick={() => toggleAgent(k)}
                aria-label={meta.name}
                aria-pressed={activeAgent===k||k==='customer'&&leftTab==='customer'}
              >
                <span className="agent-ic">
                  <meta.icon size={18} />
                </span>
                <span className="agent-name">{meta.name.replace(' Agent','')}<span className="agent-suffix"> Agent</span></span>
                {running[k] && <span className="pulse-dot" title="运行中" />}
                {unread[k] > 0 && activeAgent !== k && <span className="badge">{unread[k] > 99 ? "99+" : unread[k]}</span>}
              </button>
            </Tip>
          );
        })}
      </footer>

      {showAnalysis && (
        <AnalysisModal analysis={analysis} analyzing={analyzing} onClose={() => setShowAnalysis(false)} />
      )}
      {showProfile && (
        <ProfileModal profile={profile} onClose={() => setShowProfile(false)} onSaved={saveProfile} />
      )}
    </div>
  );
}

// ============================ 总览 ============================
function Overview({ session, plan, analysis, logs }) {
  const profile = session?.profile;
  const stats = session?.stats || {};
  const demand = analysis?.demand;
  const location = analysis?.location;
  const school = analysis?.school;
  const nodes = plan?.nodes || [];
  const today = new Date().toISOString().slice(0, 10);
  const nextNode = nodes.find((n) => n.date >= today) || nodes[nodes.length - 1];

  return (
    <div className="overview">
      <section className="ov-hero">
        <h2>{profile.direction}</h2>
        <p className="ov-position">{plan?.positioning || "让助理 Agent 生成计划，获得项目定位"}</p>
        <div className="ov-chips">
          <span className="chip"><School size={13} /> {profile.school} · {profile.major}</span>
          <span className="chip"><MapPin size={13} /> {profile.province}{profile.city}{profile.district}</span>
          <span className="chip"><Target size={13} /> {demand ? `${demand.category} · 匹配度 ${demand.fit_score}` : "分析进行中…"}</span>
        </div>
      </section>

      {analysis && <p className="business-hint">人口和学校资料为未实时核实的参考表；匹配分数为建议。请在经营中心保存实际来源与客户反馈后验证。</p>}
      <div className="ov-grid">
        <div className="ov-card">
          <h3><Target size={15} /> 需求匹配度</h3>
          {demand ? (
            <>
              <div className="ov-score">{demand.fit_score}<span>/100</span></div>
              <p className="ov-sub">目标人群：{demand.groups}</p>
            </>
          ) : (
            <p className="ov-sub">等待分析完成…</p>
          )}
        </div>

        <div className="ov-card">
          <h3><FolderTree size={15} /> 计划进度</h3>
          {plan ? (
            <ProgressBar value={plan.progress || 0} label={plan.progress >= 100 ? "里程碑达成" : "执行中"} />
          ) : (
            <p className="ov-sub">在「助理 Agent」中点击「制定计划」</p>
          )}
        </div>

        <div className="ov-card">
          <h3><CalendarDays size={15} /> 最近关键节点</h3>
          {nextNode ? (
            <>
              <p className="ov-node-date">📅 {nextNode.date}</p>
              <p className="ov-node-title">{nextNode.title}</p>
              <p className="ov-sub">{nextNode.desc}</p>
            </>
          ) : (
            <p className="ov-sub">暂无节点（制定计划后自动生成日历提醒）</p>
          )}
        </div>

        <div className="ov-card">
          <h3><BarChart3 size={15} /> 人口概况</h3>
          {location ? (
            <>
              <div className="ov-stat-row"><span>常住人口</span><b>约 {location.pop} 万</b></div>
              <div className="ov-stat-row"><span>劳动人口(15-59)</span><b>{location.age.working}%</b></div>
              <div className="ov-stat-row"><span>大学生占比</span><b>{location.student_ratio}%</b></div>
              <div className="ov-stat-row"><span>人均收入</span><b>{location.income} 万/年</b></div>
            </>
          ) : (
            <p className="ov-sub">等待分析完成…</p>
          )}
        </div>

        <div className="ov-card">
          <h3><FolderTree size={15} /> 工作区文件</h3>
          <div className="ov-stat-row"><span>全部文件</span><b>{stats.total || 0}</b></div>
          <div className="ov-stat-row"><span>营销文案 sale/text</span><b>{stats.copy || 0}</b></div>
          <div className="ov-stat-row"><span>营销素材 sale/components</span><b>{stats.material || 0}</b></div>
          <div className="ov-stat-row"><span>开发代码 code/</span><b>{stats.code || 0}</b></div>
        </div>

        <div className="ov-card">
          <h3><Activity size={15} /> Agent 动态</h3>
          {AGENT_KEYS.map((k) => {
            const list = logs[k] || [];
            const last = list[list.length - 1];
            return (
              <div className="ov-agent-row" key={k}>
                <span className="ov-agent-name">{AGENT_META[k].name}</span>
                <span className="ov-agent-last">{last ? last.message : "—"}</span>
              </div>
            );
          })}
        </div>
      </div>

      <p className="ov-foot-note">
        引擎：{session.llm_provider} ｜ 提示：底部标签打开 Agent 窗口；客服可单独配置微信接待，左侧标签切换工作区视图。
      </p>
    </div>
  );
}

// ============================ 关键节点 ============================
function CalendarPane({ plan, openCalendar }) {
  const nodes = plan?.nodes || [];
  const today = new Date().toISOString().slice(0, 10);
  return (
    <div className="pane calendar-pane">
      <div className="pane-head">
        <CalendarDays size={16} /> 关键节点 · 日历提醒
      </div>
      <div className="cal-body">
        <button className="ob-submit cal-download" onClick={openCalendar} disabled={nodes.length === 0}>
          <Download size={16} /> 下载日历文件（.ics）
        </button>
        <p className="cal-hint">
          {nodes.length === 0
            ? "尚无节点：请先打开底部「助理 Agent」并点击「制定计划」。"
            : "下载后导入手机/电脑日历，每个节点前 1 天与当天会自动弹出提醒。"}
        </p>

        {nodes.map((n, i) => {
          const passed = n.date < today;
          return (
            <div className={`cal-node ${passed ? "passed" : ""}`} key={i}>
              <span className="cal-date">{n.date}</span>
              <div className="cal-info">
                <b>{n.title}</b>
                <p>{n.desc}</p>
              </div>
              <span className="cal-flag">{passed ? "已过" : i === 0 ? "今天" : "待办"}</span>
            </div>
          );
        })}

        <div className="cal-howto">
          <h3>📲 各日历导入方式</h3>
          <ul>
            <li><b>iPhone：</b>用 Safari 打开 .ics 文件 → 添加全部事件</li>
            <li><b>安卓/华为/小米：</b>下载后点击文件 → 选择「日历」打开并导入</li>
            <li><b>Outlook：</b>文件 → 打开和导出 → 导入/导出 → 导入 iCalendar(.ics)</li>
            <li><b>Google 日历：</b>设置 → 导入与导出 → 导入 .ics 文件</li>
          </ul>
          <p className="cal-note">导入前请确认提醒（REMINDER/ALARM）开关已打开，系统已为每个节点配置「提前 1 天」提醒。</p>
        </div>
      </div>
    </div>
  );
}
