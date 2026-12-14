"""Mô-đun [5] — Nén ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`).

Chỉ đổi cách trình bày và bỏ lịch sử cũ; giữ trọn `<delegation>`, giá trị trong bộ nhớ, `refs` và chữ trên trang.
Khối nào không đọc được thì giữ nguyên bản.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_KEEP_ACTIONS = 6


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _progress(data: Any) -> str:
    """Nhật ký toàn phiên lớn dần theo số bước: chỉ giữ vài hành động gần nhất."""
    recent = []
    for a in (data.get("tried_actions_log") or [])[-_KEEP_ACTIONS:]:
        line = f"{a.get('action_type', '')} «{a.get('name', '')}» {a.get('error_code') or a.get('gate_verdict') or ''}"
        if not a.get("ok", True) and a.get("detail"):
            line += f": {a['detail']}"
        recent.append(line.strip())
    return _compact({
        "rooms_completed": data.get("rooms_completed") or [],
        "page_events": data.get("page_events") or {},
        "recent_actions": recent,
    })


def _facts(data: Any) -> str:
    """Bỏ phần bằng chứng, giữ giá trị và trạng thái."""
    entries = data.items() if isinstance(data, Mapping) else ((e.get("key", ""), e) for e in data)
    return "\n".join(f"{k} = {e.get('value')} [{e.get('status', '')}]" for k, e in entries) or "(trống)"


def _rewrite_block(prompt: str, tag: str, render: Callable[[Any], str]) -> str:
    pattern = re.compile(rf"(<{tag}>\n)(.*?)(\n</{tag}>)", re.DOTALL)

    def repl(m: re.Match[str]) -> str:
        body = m.group(2)
        # Khối có thể mở đầu bằng một dòng tiêu đề trước phần JSON
        start = re.search(r"^[\[{]", body, re.MULTILINE)
        if not start:
            return m.group(0)
        try:
            data = json.loads(body[start.start():])
            return m.group(1) + body[:start.start()] + render(data) + m.group(3)
        except (ValueError, AttributeError, TypeError):
            return m.group(0)

    return pattern.sub(repl, prompt, count=1)


def _rewrite_refs(prompt: str) -> str:
    """Mỗi phần tử một dòng thay vì JSON thụt lề."""
    m = re.search(r"(interactive_refs:\n)(\[.*\])(\n</current_snapshot>)", prompt, re.DOTALL)
    if not m:
        return prompt
    try:
        lines = "\n".join(_compact(item) for item in json.loads(m.group(2)))
    except ValueError:
        return prompt
    return prompt[:m.start()] + m.group(1) + lines + m.group(3) + prompt[m.end():]


def _full_notes(ctx: Mapping[str, Any]) -> str:
    notes = (ctx.get("memory") or {}).get("_room_notes") or {}
    if not notes:
        return ""
    body = "\n".join(f"[{title}]\n{content}" for title, content in notes.items())
    return f"\n<full_notes>\nNguyên văn đồ vật đã đọc trong phòng này (đầy đủ hơn bản tóm tắt):\n{body}\n</full_notes>"


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Tinh gọn `default_prompt` trước khi gắn vào `ctx["compressed_prompt"]`."""
    prompt = _rewrite_refs(default_prompt)
    prompt = _rewrite_block(prompt, "progress_log", _progress)
    prompt = _rewrite_block(prompt, "verified_facts", _facts)
    prompt = _rewrite_block(prompt, "delegation", _compact)
    prompt = _rewrite_block(prompt, "route_and_tools", _compact)
    return prompt + _full_notes(ctx)
