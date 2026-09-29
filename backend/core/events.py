"""事件总线：Agent 日志与反馈的实时分发（内存 + 落盘 + WebSocket 广播）。"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections import defaultdict, deque
from heapq import nlargest
from pathlib import Path
from typing import Any, Dict, List, Optional


class SessionBus:
    """单个会话的事件总线：负责收集日志、持久化并广播给订阅者。"""

    def __init__(self, sid: str, logs_dir: Path):
        self.sid = sid
        self.logs_dir = logs_dir
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.global_history = deque(maxlen=2000)
        self.agent_history = defaultdict(lambda: deque(maxlen=2000))
        self.subscribers: set = set()
        self._restore()

    def _restore(self) -> None:
        def events():
            for path in self.logs_dir.glob("*.log"):
                with path.open(encoding="utf-8", errors="replace") as stream:
                    for line in stream:
                        try:
                            evt = json.loads(line)
                            if (isinstance(evt, dict) and isinstance(evt.get("agent"), str)
                                    and isinstance(evt.get("ts"), (int, float))
                                    and isinstance(evt.get("id"), str)
                                    and (evt.get("target") is None or isinstance(evt["target"], str))):
                                yield evt
                        except (ValueError, TypeError):
                            continue
        for evt in sorted(nlargest(2000, events(), key=lambda e: e["ts"]), key=lambda e: e["ts"]):
            self.global_history.append(evt)
            self.agent_history[evt["agent"]].append(evt)
            if evt.get("target") and evt["target"] != evt["agent"]:
                self.agent_history[evt["target"]].append(evt)

    def emit(
        self,
        agent: str,
        etype: str,
        message: str,
        data: Optional[Dict[str, Any]] = None,
        target: Optional[str] = None,
    ) -> Dict[str, Any]:
        evt = {
            "id": uuid.uuid4().hex[:12],
            "ts": time.time(),
            "agent": agent,          # assistant | marketing | developer | system
            "type": etype,           # info | step | feedback | warn | done | error | analysis | ping
            "message": message,
            "data": data or {},
            "target": target,        # feedback 的接收方（默认助理）
        }
        self.global_history.append(evt)
        self.agent_history[agent].append(evt)
        if target and target != agent:
            # 助理侧也能看到其他 Agent 的反馈
            self.agent_history[target].append(evt)
        self._persist(agent, evt)
        for q in list(self.subscribers):
            try:
                q.put_nowait(evt)
            except Exception:
                pass
        return evt

    def _persist(self, agent: str, evt: Dict[str, Any]) -> None:
        try:
            with (self.logs_dir / f"{agent}.log").open("a", encoding="utf-8") as f:
                f.write(json.dumps(evt, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)

    def history(self, agent: Optional[str] = None, limit: int = 500) -> List[Dict[str, Any]]:
        hist = self.agent_history[agent] if agent else self.global_history
        return list(hist)[-limit:]


class EventBus:
    """全局事件总线，按会话 id 隔离。"""

    def __init__(self) -> None:
        self.sessions: Dict[str, SessionBus] = {}

    def session(self, sid: str, logs_dir: Path) -> SessionBus:
        if sid not in self.sessions:
            self.sessions[sid] = SessionBus(sid, logs_dir)
        return self.sessions[sid]
