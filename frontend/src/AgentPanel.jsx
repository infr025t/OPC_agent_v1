import React, { useEffect, useRef, useState } from "react";
import { api, fmtTime } from "./api.js";
import { Tip } from "./ui.jsx";
import {
  Bot, Megaphone, Code2, ClipboardList, CalendarDays, Send, X, Loader2, PenLine, Braces, CheckCircle2, Headphones,
} from "lucide-react";

export const AGENT_META = {
  customer: {
    icon: Headphones,
    name: '客服 Agent',
    desc: '个人微信 · 读取客户消息 · 回复草稿 · 自动回复与暂停',
    quick: [],
  },
  assistant: {
    icon: Bot,
    name: "助理 Agent",
    desc: "拆解目标 · 排计划 · 跟进进度 · 提醒关键节点 · 调度其他 Agent",
    quick: [
      { label: "制定计划", icon: ClipboardList, cmd: "生成计划" },
      { label: "派发营销任务", icon: Megaphone, cmd: "派发营销任务" },
      { label: "派发开发任务", icon: Code2, cmd: "派发开发任务" },
      { label: "导出日历", icon: CalendarDays, action: "ics" },
    ],
  },
  marketing: {
    icon: Megaphone,
    name: "营销 Agent",
    desc: "撰写营销文案 · 搜集营销素材 → 工作区 sale/text 与 sale/components",
    quick: [{ label: "生成文案 + 素材", icon: PenLine, cmd: "" }],
  },
  developer: {
    icon: Code2,
    name: "开发 Agent",
    desc: "在工作区 code/ 目录编写可运行的 MVP 代码",
    quick: [{ label: "生成 MVP 代码", icon: Braces, cmd: "" }],
  },
};

const TYPE_CLASS = {
  step: "log-step",
  info: "log-info",
  done: "log-done",
  warn: "log-warn",
  error: "log-error",
  feedback: "log-feedback",
};

function LogLine({ e, agentKey }) {
  const meta = AGENT_META[agentKey];
  let prefix = "";
  if (e.type === "feedback" && e.agent !== agentKey) {
    const from = AGENT_META[e.agent] ? AGENT_META[e.agent].name : e.agent;
    prefix = `📩 ${from} → 助理：`;
  }
  return (
    <div className={`log-line ${TYPE_CLASS[e.type] || "log-info"}`}>
      <span className="log-time">{fmtTime(e.ts)}</span>
      <span className="log-msg">
        {prefix}
        {e.message}
      </span>
      {e.data && e.data.file && <span className="log-file">📄 {e.data.file}</span>}
    </div>
  );
}

export default function AgentPanel({ agentKey, logs, running, onClose, onQuick, onSend, onOpenCalendar }) {
  const meta = AGENT_META[agentKey];
  const Icon = meta.icon;
  const listRef = useRef(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [logs.length, agentKey]);

  const send = async () => {
    const t = text.trim();
    if (!t || sending) return;
    setSending(true);
    await onSend(t);
    setSending(false);
    setText("");
  };

  return (
    <section className="agent-panel">
      <header className="ap-head">
        <span className="ap-title">
          <Icon size={18} />
          {meta.name}
        </span>
        <span className="ap-desc">{meta.desc}</span>
        <span className={`ap-status ${running ? "running" : ""}`}>
          {running ? (
            <>
              <Loader2 size={13} className="spin" /> 运行中
            </>
          ) : (
            <>
              <CheckCircle2 size={13} /> 空闲
            </>
          )}
        </span>
        <Tip label="关闭窗口" side="bottom">
          <button className="icon-btn" onClick={onClose} aria-label="关闭窗口">
            <X size={18} />
          </button>
        </Tip>
      </header>

      <div className="ap-quick">
        {meta.quick.map((q) => (
          <Tip key={q.label} label={q.label} side="top">
            <button
              className="chip-btn"
              disabled={running}
              onClick={() => (q.action === "ics" ? onOpenCalendar() : onQuick(q.cmd))}
            >
              <q.icon size={14} /> {q.label}
            </button>
          </Tip>
        ))}
      </div>

      <div className="ap-logs" ref={listRef}>
        {logs.length === 0 && (
          <div className="ap-empty">
            暂无日志。点击上方快捷按钮或输入指令，{meta.name} 的运行日志将在此实时滚动。
          </div>
        )}
        {logs.map((e) => (
          <LogLine key={e.id || `${e.ts}-${e.message}`} e={e} agentKey={agentKey} />
        ))}
      </div>

      <footer className="ap-input">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder={`向${meta.name}下达指令，例如：帮我制定计划…`}
        />
        <button className="icon-btn send" onClick={send} disabled={sending || !text.trim()} aria-label="发送指令">
          <Send size={17} />
        </button>
      </footer>
    </section>
  );
}
