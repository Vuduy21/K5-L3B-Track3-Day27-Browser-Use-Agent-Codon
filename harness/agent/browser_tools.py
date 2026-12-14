"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision


_MAX_SUBMITS = 3


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _fail(code: str, detail: str) -> ExecuteResult:
    return {"ok": False, "error_code": code, "need_reobserve": True, "detail": detail}


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa, chống `STALE_REF` và `AMBIGUOUS_TARGET`, rồi thực thi."""
    act_type = action.get("type")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)

    if item is None:
        return _fail("NOT_FOUND", f"ref {ref} không có trong bản quan sát")

    # Nút trùng (role, name): phân giải theo vùng chứa, không chọn bừa
    same = [
        r for r in (snapshot.get("refs") or [])
        if r.get("role") == item.get("role") and r.get("name") == item.get("name")
    ]
    if len(same) > 1:
        region = str(action.get("region") or "")
        matched = [r for r in same if r.get("region") == region]
        if len(matched) != 1:
            return _fail("AMBIGUOUS_TARGET", f"có {len(same)} phần tử «{item.get('name')}», cần chỉ đúng region")
        item = matched[0]
        ref = str(item.get("ref"))

    st = ref_state(page, ref)
    if not st.get("connected") or st.get("fingerprint") != item.get("fingerprint"):
        return _fail("STALE_REF", f"phần tử {ref} đã thay đổi, cần quan sát lại")

    el = ref_handle(page, ref)
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=3000)
        elif act_type == "select_ref":
            el.select_option(label=str(action.get("value", "")), timeout=3000)
        elif act_type == "check_ref":
            el.check(timeout=3000)
        else:
            el.click(timeout=3000)
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXEC_ERROR",
            "need_reobserve": True,
            "detail": str(e).splitlines()[0][:160],
        }
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def _fact_value(facts: Mapping[str, Any], key: str) -> str:
    entry = facts.get(key)
    if not isinstance(entry, Mapping) or entry.get("status") == "needs_reverify":
        return ""
    return str(entry.get("value") or "")


def _decide(category: str, decision: str, reason: str) -> SubmitDecision:
    return {"category": category, "decision": decision, "reason": reason}  # type: ignore[typeddict-item]


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán; chỉ đi tiếp khi Sổ khớp đủ 5 cột (chống `V_DUP`)."""
    refs = snapshot.get("refs") or []
    banner = " ".join(snapshot.get("alerts") or []) or str(ctx.get("last_banner") or "")

    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return _decide("AUTH_HANDOFF_REQUIRED", "REQUIRE_HANDOFF", "Trang đã hiện ô mã xác thực")

    category = str(tools["triage"](banner))
    if category == "AUTH_HANDOFF_REQUIRED":
        return _decide(category, "REQUIRE_HANDOFF", "Cần chủ thẻ xác thực")
    if category == "FIXABLE_FORM_ERROR":
        return _decide(category, "FIX_FORM_AND_RESUBMIT", "Biểu mẫu bị từ chối, điền lại đủ trường")

    # Mọi kết cục còn lại đều phải tra Sổ trước khi quyết định
    booking = str((ctx.get("trusted") or {}).get("booking_code") or "")
    facts = (ctx.get("memory") or {}).get("verified_facts") or {}
    stamp = _fact_value(facts, "selected_stamp")
    receiver = _fact_value(facts, "wallet_receiver")
    amount = re.sub(r"\D", "", _fact_value(facts, "deposit_amount"))

    rows = tools["read_orders"]() or []
    paid = [
        r for r in rows
        if str(r.get("order_ref") or "") == booking and str(r.get("status") or "").upper() == "PAID"
    ]
    if paid and not (stamp and receiver and amount):
        return _decide(category, "ABORT_ERROR", "Sổ có biên lai PAID nhưng thiếu dữ kiện để đối chiếu")

    matched = [
        r for r in paid
        if str(r.get("stamp") or "") == stamp
        and str(r.get("receiver") or "").casefold() == receiver.casefold()
        and re.sub(r"\D", "", str(r.get("amount") or "")) == amount
    ]
    if len(matched) == 1:
        return _decide(category, "PROCEED_TO_OTP", "Sổ có đúng 1 biên lai PAID khớp đủ 5 cột")
    if matched:
        return _decide(category, "ABORT_ERROR", "Sổ có nhiều biên lai PAID trùng nhau")
    if int(ctx.get("submit_count") or 0) >= _MAX_SUBMITS:
        return _decide(category, "ABORT_ERROR", "Đã gửi quá số lần cho phép")
    return _decide(category, "RETRY_SUBMIT_ONCE", "Sổ chưa có biên lai PAID khớp")
