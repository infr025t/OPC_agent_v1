"""工作区文件管理：每个会话一个工作区目录。

结构：
  workspaces/<sid>/
  ├── profile.json / analysis.json / plan.json
  ├── plan.md
  ├── sale/
  │   ├── text/        营销文案
  │   └── components/  营销素材
  ├── code/            开发代码
  ├── calendar/        key_nodes.ics
  └── logs/            各 Agent 日志
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent / "workspaces"


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", text).strip("_")
    return text[:40] or "workspace"


class Workspace:
    def __init__(self, sid: str):
        if not re.fullmatch(r"[0-9a-f]{10}", sid):
            raise ValueError("非法会话 ID")
        self.sid = sid
        self.dir = (ROOT / sid).resolve()
        if not self.dir.is_relative_to(ROOT.resolve()):
            raise ValueError("非法工作区路径")
        self.plan_file = self.dir / "plan.json"
        self.profile_file = self.dir / "profile.json"
        self.analysis_file = self.dir / "analysis.json"
        for sub in ("sale/text", "sale/components", "code", "logs", "calendar"):
            (self.dir / sub).mkdir(parents=True, exist_ok=True)

    # ---------- profile / analysis ----------
    def save_profile(self, profile: Dict[str, Any]) -> None:
        profile["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.profile_file.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_profile(self) -> Optional[Dict[str, Any]]:
        if self.profile_file.exists():
            return json.loads(self.profile_file.read_text(encoding="utf-8"))
        return None

    def save_analysis(self, analysis: Optional[Dict[str, Any]]) -> None:
        self.analysis_file.write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_analysis(self) -> Optional[Dict[str, Any]]:
        if self.analysis_file.exists():
            return json.loads(self.analysis_file.read_text(encoding="utf-8"))
        return None

    def save_plan(self, plan: Dict[str, Any]) -> None:
        self.plan_file.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_plan(self) -> Optional[Dict[str, Any]]:
        if self.plan_file.exists():
            return json.loads(self.plan_file.read_text(encoding="utf-8"))
        return None

    # ---------- 文件 ----------
    def write_file(self, rel_path: str, content: str) -> Path:
        p = self.resolve(rel_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def read_file(self, rel_path: str) -> Optional[str]:
        p = self.resolve(rel_path)
        if p.is_file():
            try:
                return p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                return p.read_text(encoding="utf-8", errors="replace")
        return None

    def resolve(self, rel_path: str) -> Path:
        base = self.dir.resolve()
        p = (base / rel_path).resolve()
        if not p.is_relative_to(base):
            raise ValueError("非法路径")
        return p

    def tree(self, rel: str = "") -> List[Dict[str, Any]]:
        base = self.resolve(rel) if rel else self.dir
        if not base.exists():
            return []
        nodes: List[Dict[str, Any]] = []
        for p in sorted(base.iterdir(), key=lambda x: (x.is_file(), x.name)):
            if p.is_symlink() or not p.resolve().is_relative_to(self.dir.resolve()):
                continue
            if p.name.startswith(".") or p.name == "__pycache__":
                continue
            node: Dict[str, Any] = {
                "name": p.name,
                "path": str(p.relative_to(self.dir)).replace("\\", "/"),
                "type": "dir" if p.is_dir() else "file",
            }
            if p.is_dir():
                node["children"] = self.tree(str(p.relative_to(self.dir)))
            else:
                node["size"] = p.stat().st_size
            nodes.append(node)
        return nodes

    def list_files(self, base_rel: str = "") -> List[str]:
        out: List[str] = []
        base = self.resolve(base_rel) if base_rel else self.dir
        if not base.exists():
            return out
        for p in sorted(base.rglob("*")):
            if p.is_file():
                out.append(str(p.relative_to(self.dir)).replace("\\", "/"))
        return out

    def stats(self) -> Dict[str, int]:
        files = self.list_files()
        return {
            "total": len(files),
            "copy": sum(1 for f in files if f.startswith("sale/text/")),
            "material": sum(1 for f in files if f.startswith("sale/components/")),
            "code": sum(1 for f in files if f.startswith("code/")),
        }
