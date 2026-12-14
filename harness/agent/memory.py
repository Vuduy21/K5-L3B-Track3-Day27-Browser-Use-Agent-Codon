"""Mô-đun [3] — Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`).

Quy tắc: chữ đọc được mới chỉ là giả thuyết; có bằng chứng mới thành sự thật. Sự thật bền (`durable`)
giữ xuyên phòng; trạng thái biểu mẫu (`ephemeral`) hết hạn khi trang báo lỗi hoặc dựng lại form.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure
from harness.runtime.types import Snapshot

_STAMP_RE = re.compile(r"\bLC-\d+\b")
# Bắt buộc có chữ "cọc" trong nhãn để không nhặt nhầm cột «Tài khoản nhận» của Sổ giao dịch hay số dư ví
_RECEIVER_RE = re.compile(r"tài khoản[^\n]*?cọc[^\n:]{0,40}[:\s]\s*((?-i:TK(?:-[A-Z0-9]+)*?-\d+))", re.IGNORECASE)
# Số phải đứng ngay sau nhãn: «mức cọc trên 200.000 đ» trong câu báo lỗi là ngưỡng, không phải mức phải nộp
_DEPOSIT_RE = re.compile(r"mức\s+(?:đặt\s+)?cọc(?:\s+quy định)?\s*[:\s]\s*(\d[\d.,]*)", re.IGNORECASE)
_DRAWER_RE = re.compile(r"ngăn kệ số\s*[:\s]\s*(\d)", re.IGNORECASE)
_LOCK_BUTTON_RE = re.compile(r"chốt kh[óo]a|chốt kho[áa]", re.IGNORECASE)
_NOTE_LIMIT = 1500
_UNLOCKED_RE = re.compile(r"đã mở (?:khóa|khoá)|mở khóa thành công|đã mở thành công", re.IGNORECASE)
_STILL_LOCKED_RE = re.compile(r"đang kh[óo]a|đang kho[áa]|chưa mở", re.IGNORECASE)


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Gộp 3 cờ chuyển trạng thái DOM (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(memory: dict[str, Any], key: str, value: str, *, step: int, exact_text: str = "") -> None:
    uh = memory["unverified_hypotheses"]
    uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    uh.append({
        "key": key,
        "value": value,
        "status": "unverified",
        "evidence": {"channel": "dom_text", "exact_text": exact_text or value, "step": step},
    })


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    channel: str = "dom_text",
    exact_text: str = "",
) -> None:
    facts = memory["verified_facts"]
    old = facts.get(key)
    # Giữ bằng chứng gốc nếu giá trị không đổi
    if isinstance(old, dict) and old.get("value") == value and old.get("status") == "verified_active":
        return
    evidence: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        evidence["exact_text"] = exact_text
    facts[key] = {
        "key": key,
        "value": value,
        "durability": "durable",
        "status": "verified_active",
        "evidence": evidence,
    }
    memory[key] = value


def _track_stamp(memory: dict[str, Any], text: str, refs: list, statuses: list, step: int) -> None:
    """Mã tem chỉ được thăng cấp sau khi ổ khóa mở (Nhóm A)."""
    codes = set(_STAMP_RE.findall(text))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    room = lines[0] if lines else ""
    proof = " ".join([text, *map(str, statuses)])
    # Danh sách chọn mã ở quầy thu ngân không phải bằng chứng đã nhìn thấy gáy sách
    has_stamp_select = any(_STAMP_RE.search(" ".join(r.get("options") or [])) for r in refs)

    if len(codes) == 1 and not has_stamp_select:
        code = next(iter(codes))
        _put_unverified(memory, "artifact_stamp_candidate", code, step=step)

    at_lock = any(_LOCK_BUTTON_RE.search(r.get("name") or "") for r in refs)
    said_unlocked = bool(_UNLOCKED_RE.search(proof)) and not _STILL_LOCKED_RE.search(proof)
    # Trên trang thật, mở khóa đúng thì chuyển thẳng sang phòng khác mà không có thông báo
    left_lock_room = bool(memory.get("_lock_room")) and bool(room) and room != memory.get("_lock_room")

    if said_unlocked or left_lock_room:
        candidate = next(
            (h.get("value") for h in memory["unverified_hypotheses"]
             if isinstance(h, dict) and h.get("key") == "artifact_stamp_candidate"),
            None,
        )
        stamp = next(iter(codes)) if said_unlocked and len(codes) == 1 else candidate
        if stamp:
            _put_verified(memory, "selected_stamp", stamp, step=step, channel="action_result")
            memory["unverified_hypotheses"][:] = [
                h for h in memory["unverified_hypotheses"]
                if not (isinstance(h, dict) and h.get("value") == stamp)
            ]
        memory.pop("_lock_room", None)
    elif at_lock:
        memory["_lock_room"] = room


def _keep_full_notes(memory: dict[str, Any], text: str, refs: list) -> None:
    """Giữ nguyên văn đồ vật đang mở (quy chế, hồ sơ, tờ dặn), theo từng phòng.

    Bản tóm tắt của runtime cắt ở 520 ký tự nên có thể mất các dòng ngoại lệ ở cuối.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    room = lines[0] if lines else ""
    if memory.get("_notes_room") != room:
        memory["_notes_room"] = room
        memory["_room_notes"] = {}
    title = next(
        (str(r.get("name"))[len("Cất lại:"):].strip() for r in refs if str(r.get("name") or "").startswith("Cất lại:")),
        "",
    )
    if title and "Cất lại" in text:
        body = text.rsplit("Cất lại", 1)[1].strip()
        if body:
            memory["_room_notes"][title] = body[:_NOTE_LIMIT]


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn."""
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = snapshot.get("refs") or []
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    # Câu cảnh báo không phải nguồn dữ kiện
    facts_text = text
    for alert in snapshot.get("alerts") or []:
        facts_text = facts_text.replace(str(alert), " ")
    for key, pattern in (("wallet_receiver", _RECEIVER_RE), ("deposit_amount", _DEPOSIT_RE), ("drawer_digit", _DRAWER_RE)):
        m = pattern.search(facts_text)
        if not m:
            continue
        value = m.group(1)
        if key == "deposit_amount":
            value = re.sub(r"\D", "", value)
        _put_verified(memory, key, value, step=step, exact_text=m.group(0))

    _keep_full_notes(memory, text, refs)
    _track_stamp(memory, text, refs, list(snapshot.get("statuses") or []), step)

    facts = memory["verified_facts"]
    if events["alert_appeared"] or events["form_rebuilt"] or any(r.get("aria_invalid") for r in refs):
        facts["form_state"] = {
            "key": "form_state",
            "value": "cần điền lại và kiểm tra biểu mẫu",
            "durability": "ephemeral",
            "status": "needs_reverify",
            "evidence": {"channel": "page_event", "step": step},
        }
    else:
        facts.pop("form_state", None)
    return memory
