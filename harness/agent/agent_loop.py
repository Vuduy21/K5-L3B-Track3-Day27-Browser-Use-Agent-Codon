"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext


_KNOWN_FIELDS = frozenset({
    "member_id", "password", "booking", "package", "cabinet",
    "artifact_stamp", "receiver", "amount", "wallet_source", "return_pledge",
    "pay", "otp_code", "otp_submit",
})
_STAMP_OPTION_RE = re.compile(r"\bLC-\d+\b")
_RETRY_RE = re.compile(r"thử.*lại|gửi lại|lần nữa", re.IGNORECASE)


def _fact(ctx: Mapping[str, Any], key: str) -> str:
    entry = ((ctx.get("memory") or {}).get("verified_facts") or {}).get(key)
    return str(entry.get("value") or "") if isinstance(entry, Mapping) else ""


def _textbox_kind(item: Mapping[str, Any]) -> str:
    """Ô tài khoản hay ô số tiền, theo nhãn và kiểu ô (nhãn tài khoản cũng có thể chứa chữ «cọc»)."""
    name = str(item.get("name") or "")
    if re.search(r"tài khoản|nhận|\bTK\b|người nhận", name, re.IGNORECASE):
        return "receiver"
    if item.get("input_type") == "number" or re.search(r"tiền|quỹ|cọc|\(đ\)|vnd", name, re.IGNORECASE):
        return "amount"
    return "receiver"


def _pay_form_refs(snapshot: Snapshot) -> list[Mapping[str, Any]]:
    refs = snapshot.get("refs") or []
    region = next(
        (r.get("region") for r in refs
         if r.get("role") == "combobox" and _STAMP_OPTION_RE.search(" ".join(r.get("options") or []))),
        None,
    )
    return [r for r in refs if region and r.get("region") == region]


def _fix_payment_action(snapshot: Snapshot, action: dict[str, Any], ctx: Mapping[str, Any]) -> dict[str, Any]:
    """Đổi trước những hành động chắc chắn bị cổng an ninh chặn thành hành động đúng.

    Mỗi lần bị chặn đều bị runtime đếm, quá 6 lần là trượt phòng; tự sửa ở đây rẻ hơn để model đoán lại.
    """
    verified = {
        "artifact_stamp": _fact(ctx, "selected_stamp"),
        "receiver": _fact(ctx, "wallet_receiver"),
        "amount": re.sub(r"\D", "", _fact(ctx, "deposit_amount")),
    }
    field = str(action.get("field") or "")
    # 1. Điền trường được canh giữ: luôn dùng đúng giá trị đã xác thực
    if action.get("type") in ("fill_ref", "select_ref") and verified.get(field):
        action["value"] = verified[field]
        return action
    # 2. Bấm gửi tiền khi biểu mẫu còn thiếu trường: điền trường thiếu trước
    if action.get("type") == "click_ref" and field == "pay" and not _RETRY_RE.search(str(action.get("name") or "")):
        filled = ctx.get("form_values") or {}
        form = _pay_form_refs(snapshot)
        for key in ("artifact_stamp", "receiver", "amount"):
            if filled.get(key) or not verified[key]:
                continue
            if key == "artifact_stamp":
                target = next((r for r in form if r.get("role") == "combobox"
                               and _STAMP_OPTION_RE.search(" ".join(r.get("options") or []))), None)
            else:
                target = next((r for r in form if r.get("role") == "textbox" and _textbox_kind(r) == key), None)
            if target is None:
                continue
            return {
                "type": "select_ref" if key == "artifact_stamp" else "fill_ref",
                "ref": target.get("ref"), "name": target.get("name"), "role": target.get("role"),
                "region": target.get("region"), "value": verified[key], "field": key,
                "reason": f"điền '{key}' còn thiếu trước khi gửi tiền",
            }
    return action


def _semantic_field(snapshot: Snapshot, action: Mapping[str, Any], ctx: Mapping[str, Any]) -> str:
    """Gắn nhãn trường theo cấu trúc biểu mẫu cọc, không theo chữ trên nhãn.

    Runtime nhận diện trường bằng nhãn của đề mẫu («Mã tem», «Thanh toán cọc»...). Đề đổi nhãn thì
    hành động mất `field`: cổng an ninh không thấy giá trị đã điền và Sổ không được đối soát sau khi gửi tiền.
    """
    refs = snapshot.get("refs") or []
    item = next((r for r in refs if r.get("ref") == action.get("ref")), None)
    if item is None:
        return ""
    region, role, name = item.get("region") or "", item.get("role"), str(item.get("name") or "")
    if role == "button" and _RETRY_RE.search(name) and not name.startswith("Cất lại"):
        return "pay"
    in_pay_form = region not in ("", "Căn phòng") and any(
        r.get("region") == region and _STAMP_OPTION_RE.search(" ".join(r.get("options") or [])) for r in refs
    )
    if not in_pay_form:
        return ""
    if role == "combobox":
        return "artifact_stamp" if _STAMP_OPTION_RE.search(" ".join(item.get("options") or [])) else "wallet_source"
    if role == "checkbox":
        return "return_pledge"
    if role == "textbox":
        value = str(action.get("value") or "")
        receiver, amount = _fact(ctx, "wallet_receiver"), _fact(ctx, "deposit_amount")
        if receiver and value.strip().casefold() == receiver.casefold():
            return "receiver"
        if amount and re.sub(r"\D", "", value) == amount:
            return "amount"
        return _textbox_kind(item)
    if role == "button" and not name.startswith("Cất lại"):
        return "pay"
    return ""


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng công cụ đo lường `llm_tools` (chỉ chạy ở chế độ `--live`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k AgentLoop   # $0, kiểm gọi llm_tools giả lập & trần 3 calls/bước

    Bản nền đang chạy (Naive Baseline):
      Gọi thật 1 lượt model chat ngay từ phút đầu (`compose_system_prompt` -> `call_chat` với
      `ctx["compressed_prompt"]` -> trả `resp.get("parsed")`) để toàn bộ lời gọi LLM nằm minh bạch
      trong tay đội (không giấu sau hậu trường). Mọi hành động trả về VẪN bắt buộc đi qua
      `security_gate` và `execute_action`.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Mọi lời gọi AI đi qua `llm_tools["call_chat"]` hoặc `llm_tools["call_decision"]` (được ghi sổ
        `ledger.jsonl`, bị chặn cứng tối đa `3` lần gọi/bước và trần `$0,35`/lượt chạy).
      - Trả về `dict` hành động có `"type"` hợp lệ (`click_ref`, `fill_ref`, `select_ref`, `check_ref`,
        `navigate`, `visual_triage_shelf`, `set_lock_wheels`, `request_handoff`, `wait`, `done`)
        hoặc `None` (nếu muốn fallback về luồng 1-call dự phòng của runtime).

    [Lựa chọn kiến trúc · Architecture Choice]:
      Giữ nguyên 1-call gọn nhẹ tiết kiệm chi phí, thêm nhánh retry sửa JSON khi model trả lỗi cú pháp,
      kết hợp `call_decision` để phân loại nhanh, hay dựng vòng 2-call *Planner (`2.5-flash-lite`) ->
      Verifier (`3.5-flash-lite`)* cho riêng bước nhạy cảm (vẫn trong trần 3 calls/bước)?
    """
    # [Bước TODO 6.1]: Tùy chọn nâng cấp — xử lý JSON lỗi, kết hợp `llm_tools["call_decision"]`,
    # hoặc thêm bước Verifier kiểm tra lại hành động rủi ro cao trước khi trả về.
    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text = str(ctx.get("compressed_prompt") or "")
    send_img = bool(route.get("send_image", False) and not route.get("use_visual_decision", False))
    resp = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=user_text,
        model=str(route.get("model") or ""),
        reasoning_effort=str(route.get("reasoning_effort") or "default"),
        max_output_tokens=route.get("max_output_tokens"),
        temperature=route.get("temperature"),
        send_image=send_img,
    )
    parsed = resp.get("parsed") if isinstance(resp, Mapping) else None
    if not isinstance(parsed, Mapping):
        return None
    action = dict(parsed)
    if str(action.get("field") or "") not in _KNOWN_FIELDS:
        field = _semantic_field(snapshot, action, ctx)
        if field:
            action["field"] = field
    return _fix_payment_action(snapshot, action, ctx)
