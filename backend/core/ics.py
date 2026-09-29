"""生成 iCalendar(.ics) 文件：关键节点导入日历后自动提醒。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List


def build_ics(nodes: List[Dict[str, Any]], title: str = "创业关键节点") -> str:
    now = datetime.now().strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//OPC Agent//创业关键节点//CN",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{title}",
    ]
    for i, node in enumerate(nodes):
        d = str(node.get("date", "")).replace("-", "")
        if len(d) != 8:
            continue
        summary = str(node.get("title", "关键节点")).replace("\n", " ").replace(",", "，")
        desc = str(node.get("desc", "")).replace("\n", " ").replace(",", "，")
        lines += [
            "BEGIN:VEVENT",
            f"UID:opc-node-{i}-{now}",
            f"DTSTAMP:{now}",
            f"DTSTART;VALUE=DATE:{d}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:{desc}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:提醒：{summary}",
            "TRIGGER:-P1D",
            "END:VALARM",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:今日节点：{summary}",
            "TRIGGER:-PT0S",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
