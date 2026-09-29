// 通用 UI 组件：悬浮提示、图标按钮、进度条、人口结构条、迷你 Markdown 渲染
import React from "react";

// 悬浮提示包装器
export function Tip({ label, children, side = "top" }) {
  return (
    <span className="tip-wrap" data-tip={label} data-side={side}>
      {children}
    </span>
  );
}

export function IconButton({ icon: Icon, label, onClick, active, danger, disabled, className = "" }) {
  return (
    <Tip label={label} side="bottom">
      <button
        className={`icon-btn ${active ? "active" : ""} ${danger ? "danger" : ""} ${className}`}
        onClick={onClick}
        disabled={disabled}
        aria-label={label}
      >
        <Icon size={20} strokeWidth={2} />
      </button>
    </Tip>
  );
}

export function ProgressBar({ value, label }) {
  return (
    <div className="pbar-wrap">
      {label && (
        <div className="pbar-head">
          <span>{label}</span>
          <span className="pbar-val">{value}%</span>
        </div>
      )}
      <div className="pbar">
        <div className="pbar-fill" style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
      </div>
    </div>
  );
}

// 人口年龄结构条形
export function AgeBars({ age }) {
  if (!age) return null;
  const items = [
    ["0-14 岁", age.youth, "#38bdf8"],
    ["15-59 岁", age.working, "#34d399"],
    ["60 岁以上", age.elder, "#fbbf24"],
  ];
  return (
    <div className="age-bars">
      {items.map(([label, v, color]) => (
        <div className="age-row" key={label}>
          <span className="age-label">{label}</span>
          <div className="age-track">
            <div className="age-fill" style={{ width: `${v}%`, background: color }} />
          </div>
          <span className="age-num">{v}%</span>
        </div>
      ))}
    </div>
  );
}

// 迷你 Markdown 渲染（#/##/###、- 列表、1. 列表、**加粗**、`代码`）
export function Md({ text }) {
  if (!text) return null;
  const nodes = [];
  let listBuf = null; // { type: 'ul'|'ol', items: [], key }
  const flushList = () => {
    if (listBuf) {
      const { type, items, key } = listBuf;
      nodes.push(
        type === "ul" ? (
          <ul key={`ul${key}`} className="md-list">{items}</ul>
        ) : (
          <ol key={`ol${key}`} className="md-list">{items}</ol>
        )
      );
      listBuf = null;
    }
  };

  String(text)
    .split("\n")
    .forEach((raw, i) => {
      const line = raw.trim();
      if (!line) {
        flushList();
        return;
      }
      const h3 = line.match(/^###\s+(.*)$/);
      if (h3) {
        flushList();
        nodes.push(<h4 key={`h${i}`}>{inline(h3[1])}</h4>);
        return;
      }
      const h2 = line.match(/^##\s+(.*)$/);
      if (h2) {
        flushList();
        nodes.push(<h3 key={`h${i}`}>{inline(h2[1])}</h3>);
        return;
      }
      const h1 = line.match(/^#\s+(.*)$/);
      if (h1) {
        flushList();
        nodes.push(<h2 key={`h${i}`}>{inline(h1[1])}</h2>);
        return;
      }
      const ul = line.match(/^[-*]\s+(.*)$/);
      if (ul) {
        if (!listBuf || listBuf.type !== "ul") {
          flushList();
          listBuf = { type: "ul", items: [], key: i };
        }
        listBuf.items.push(<li key={`li${i}`}>{inline(ul[1])}</li>);
        return;
      }
      const ol = line.match(/^\d+[.、)]\s+(.*)$/);
      if (ol) {
        if (!listBuf || listBuf.type !== "ol") {
          flushList();
          listBuf = { type: "ol", items: [], key: i };
        }
        listBuf.items.push(<li key={`li${i}`}>{inline(ol[1])}</li>);
        return;
      }
      flushList();
      nodes.push(<p key={`p${i}`}>{inline(line)}</p>);
    });
  flushList();
  return <div className="md">{nodes}</div>;
}

function inline(s) {
  const parts = [];
  const re = /\*\*(.+?)\*\*|`([^`]+)`/g;
  let last = 0;
  let m;
  let k = 0;
  while ((m = re.exec(s))) {
    if (m.index > last) parts.push(s.slice(last, m.index));
    if (m[1] !== undefined) parts.push(<strong key={k++}>{m[1]}</strong>);
    else parts.push(<code key={k++}>{m[2]}</code>);
    last = m.index + m[0].length;
  }
  if (last < s.length) parts.push(s.slice(last));
  return parts.length ? parts : s;
}
