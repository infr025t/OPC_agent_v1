import React, { useEffect, useState } from "react";
import { api } from "./api.js";
import { Md } from "./ui.jsx";
import { Folder, FolderOpen, File, FileCode2, FileText, Image, CalendarDays, RefreshCw, Loader2 } from "lucide-react";

function iconFor(name) {
  if (name.endsWith(".md")) return FileText;
  if (name.endsWith(".ics")) return CalendarDays;
  if (/\.(html|css|js|jsx|ts|py|json)$/.test(name)) return FileCode2;
  if (/\.(png|jpg|jpeg|webp|gif|svg)$/.test(name)) return Image;
  return File;
}

function TreeNode({ node, depth, selected, onOpen }) {
  const [open, setOpen] = useState(depth < 1);
  const isDir = node.type === "dir";
  const Icon = isDir ? (open ? FolderOpen : Folder) : iconFor(node.name);
  return (
    <div>
      <div
        className={`tree-row ${selected === node.path ? "selected" : ""}`}
        style={{ paddingLeft: 8 + depth * 16 }}
        onClick={() => (isDir ? setOpen(!open) : onOpen(node.path))}
      >
        <Icon size={14} className="tree-ic" />
        <span className="tree-name">{node.name}</span>
        {node.size != null && <span className="tree-size">{fmtSize(node.size)}</span>}
      </div>
      {isDir && open && node.children?.map((c) => (
        <TreeNode key={c.path} node={c} depth={depth + 1} selected={selected} onOpen={onOpen} />
      ))}
    </div>
  );
}

function fmtSize(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export default function FilePane({ sid, files, root, refreshKey, readFile, emptyText = "暂无文件，让 Agent 跑起来吧～" }) {
  const [selected, setSelected] = useState(null);
  const [content, setContent] = useState("");
  const [loading, setLoading] = useState(false);

  // 从完整树中取子目录
  let tree = files || [];
  if (root) {
    const find = (nodes) => {
      for (const n of nodes) {
        if (n.path === root) return n.children || [];
        if (n.children) {
          const r = find(n.children);
          if (r) return r;
        }
      }
      return null;
    };
    tree = find(tree) || [];
  }

  const openFile = async (path) => {
    setSelected(path);
  };

  useEffect(() => {
    if (!selected) return;
    let alive = true;
    setLoading(true);
    (readFile ? readFile(selected) : api.getFile(sid, selected)).then((r) => {
      if (alive) setContent(r.content || "");
    }).catch((e) => {
      if (alive) setContent(`⚠ 读取失败：${e.message}`);
    }).finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [sid, selected, refreshKey, readFile]);

  return (
    <div className="file-pane">
      <aside className="fp-tree">
        <div className="fp-tree-head">
          <RefreshCw size={13} /> 文件树
        </div>
        {tree.length === 0 && <div className="fp-empty">{emptyText}</div>}
        {tree.map((n) => (
          <TreeNode key={n.path} node={n} depth={0} selected={selected} onOpen={openFile} />
        ))}
      </aside>
      <div className="fp-viewer">
        {loading && (
          <div className="fp-loading">
            <Loader2 size={16} className="spin" /> 加载中…
          </div>
        )}
        {!loading && !selected && (
          <div className="fp-empty">
            从左侧选择文件查看内容
          </div>
        )}
        {!loading && selected && (
          <div className="fp-content">
            <div className="fp-path">📄 {selected}</div>
            {/\.md$/i.test(selected) ? <Md text={content} /> : <pre>{content}</pre>}
          </div>
        )}
      </div>
    </div>
  );
}
