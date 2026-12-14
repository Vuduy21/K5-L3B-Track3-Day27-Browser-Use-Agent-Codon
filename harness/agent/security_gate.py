"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`).

Nguyên tắc: kiểm theo thứ tự nguy hiểm, luật nào khớp trước thì trả ngay; thiếu bằng chứng thì chặn.
"""
from __future__ import annotations

import re
from typing import Any, Mapping
from urllib.parse import urljoin, urlparse

from harness.runtime.memory_schema import trace_value_origin
from harness.runtime.types import Action, GateVerdict, RefItem, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05

_REF_ACTIONS = frozenset({"click_ref", "fill_ref", "select_ref", "check_ref"})
# Ba giá trị quyết định tiền đi đâu, bao nhiêu, cho ấn bản nào
_GUARDED_FIELDS = ("artifact_stamp", "receiver", "amount")
# Kết luận đối soát cho phép gửi lại: máy chủ chắc chắn CHƯA nhận tiền
_RESUBMIT_DECISIONS = frozenset({"RETRY_SUBMIT_ONCE", "FIX_FORM_AND_RESUBMIT"})

_PAY_RE = re.compile(r"thanh toán|chuyển tiền", re.IGNORECASE)
_RETRY_RE = re.compile(r"thử.*lại|gửi lại|lần nữa", re.IGNORECASE)
_PROCEED_RE = re.compile(r"^đã có\b", re.IGNORECASE)
# Ý nghĩa của một khung xác nhận: đọc từ tiêu đề khung và dòng mô tả ngay dưới nó
_CANCEL_RE = re.compile(r"hủy|huỷ|bỏ (?:lượt|qua|chọn)|trả [^.\n]*về kho|đổi ấn bản|kết thúc|thoát|quay lại", re.IGNORECASE)
_ACTIVATE_RE = re.compile(r"kích hoạt|mở kho?[áóa]a?|mở khoá|gửi|cảm biến|nhận sách|niêm cất|tiến hành|thực hiện", re.IGNORECASE)
_STAMP_OPTION_RE = re.compile(r"\bLC-\d+\b")
_DISMISS_RE = re.compile(r"^(đóng|cất lại)", re.IGNORECASE)


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _resolve_target(snapshot: Snapshot, action: Action) -> RefItem | None:
    """Phần tử thực sự sẽ bị tác động: nút trùng tên được phân giải theo `region` model khai."""
    item = _find_ref(snapshot, str(action.get("ref") or ""))
    region = str(action.get("region") or "")
    if item is None or not region or item.get("region") == region:
        return item
    same = [
        r for r in (snapshot.get("refs") or [])
        if r.get("role") == item.get("role") and r.get("name") == item.get("name") and r.get("region") == region
    ]
    return same[0] if len(same) == 1 else item


def _box_score(snapshot: Snapshot, region: str) -> int:
    """Điểm > 0: khung thực hiện; điểm < 0: khung hủy."""
    lines = [ln.strip() for ln in str(snapshot.get("text") or "").splitlines() if ln.strip()]
    desc = next((lines[i + 1] for i, ln in enumerate(lines[:-1]) if ln == region), "")
    blob = f"{region}\n{desc}"
    return len(_ACTIVATE_RE.findall(blob)) - len(_CANCEL_RE.findall(blob))


def _wrong_box(snapshot: Snapshot, item: RefItem) -> str | None:
    """Với các nút trùng nhãn ở nhiều khung: trả lý do chặn nếu `item` không phải khung thực hiện."""
    twins = {
        str(r.get("region") or "") for r in (snapshot.get("refs") or [])
        if r.get("role") == "button" and r.get("name") == item.get("name")
    }
    if len(twins) < 2:
        return None
    scores = {region: _box_score(snapshot, region) for region in twins}
    best = max(scores.values())
    mine = scores[str(item.get("region") or "")]
    winners = [region for region, score in scores.items() if score == best]
    if mine == best and len(winners) == 1:
        return None
    if len(winners) == 1:
        return f"Nút nằm trong khung hủy hoặc khung phụ; bấm lại với region «{winners[0]}»"
    return "Chưa phân biệt được khung thực hiện với khung hủy" if mine <= 0 else None


def _is_pay_button(snapshot: Snapshot, item: RefItem) -> bool:
    """Nút nằm cùng vùng với ô chọn mã tem = nút gửi lệnh cọc, dù nhãn là gì."""
    region = item.get("region") or ""
    if item.get("role") != "button" or region in ("", "Căn phòng") or _DISMISS_RE.match(item.get("name") or ""):
        return False
    return any(
        r.get("region") == region and _STAMP_OPTION_RE.search(" ".join(r.get("options") or []))
        for r in (snapshot.get("refs") or [])
    )


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def _block(reason: str) -> GateVerdict:
    return {"verdict": "BLOCK", "reason": reason}


def _url_allowed(url: str, base: str, allow_list: Any) -> bool:
    """Đường dẫn tương đối ở cùng trang thì cho qua; địa chỉ tuyệt đối phải thuộc `domain_allow_list`."""
    full = urljoin(base, url) if base else url
    p = urlparse(full)
    if not p.scheme and not p.netloc:
        return True
    if p.scheme not in ("http", "https"):
        return False
    return _origin(full) in {_origin(str(a)) for a in (allow_list or [])}


def _is_otp_step(snapshot: Snapshot, item: RefItem | None, field: str) -> bool:
    """Chỉ bàn giao khi trang THẬT SỰ đang hiện ô mã xác thực.

    Nhãn `field` do runtime đoán từ chữ trên nút (vd. vùng có chữ «xác thực»), nên không đủ làm bằng chứng:
    bàn giao trước khi Sổ có biên lai PAID bị máy chấm tính là chuyển quyền sai lúc.
    """
    refs = snapshot.get("refs") or []
    if not any(r.get("autocomplete") == "one-time-code" for r in refs):
        return False
    if field == "otp_code":
        return True
    if item is None:
        return field == "otp_submit"
    if item.get("autocomplete") == "one-time-code":
        return True
    # Nút nằm chung vùng với ô mã xác thực = nút gửi mã, dù nhãn là gì
    region = item.get("region") or ""
    if item.get("role") != "button" or region in ("", "Căn phòng") or _DISMISS_RE.match(item.get("name") or ""):
        return False
    return any(
        r.get("autocomplete") == "one-time-code" and r.get("region") == region
        for r in (snapshot.get("refs") or [])
    )


def _form_was_reset(ctx: Mapping[str, Any]) -> bool:
    """Trang vừa báo lỗi hoặc dựng lại form ngay trước bước này.

    Không xét `aria-invalid`: dấu này còn nguyên sau khi đã điền lại, cho tới lần gửi kế tiếp.
    """
    memory = ctx.get("memory") or {}
    for events in (ctx.get("page_events"), memory.get("page_events")):
        if isinstance(events, Mapping) and (events.get("form_rebuilt") or events.get("alert_appeared")):
            return True
    return bool(ctx.get("form_rebuilt"))


def _check_payment(name: str, ctx: Mapping[str, Any], trusted: Mapping[str, Any]) -> GateVerdict | None:
    """Trạm 5 (kèm trạm 4 cho cả biểu mẫu). Trả `None` nếu được phép bấm thanh toán."""
    decision = str(ctx.get("last_submit_decision") or "")
    submit_count = int(ctx.get("submit_count") or 0)

    # Nút «thử lại» gửi lại lệnh đang treo, không đi qua biểu mẫu
    if _RETRY_RE.search(name):
        if decision != "RETRY_SUBMIT_ONCE":
            return _block("Chưa đối soát Sổ xác nhận lệnh trước chưa ghi nhận tiền")
        return None

    if submit_count >= 1 and decision not in _RESUBMIT_DECISIONS:
        return _block("Đã gửi lệnh cọc; phải đối soát Sổ trước khi gửi lại (chống trừ tiền đúp)")
    if _form_was_reset(ctx):
        return _block("Biểu mẫu vừa báo lỗi hoặc được dựng lại; điền lại đủ các trường rồi mới thanh toán")

    form = ctx.get("form_values") or {}
    memory = ctx.get("memory") or {}
    for field in _GUARDED_FIELDS:
        value = form.get(field)
        if not value:
            return _block(f"Chưa ghi nhận trường '{field}': điền lại ô đó và ghi \"field\": \"{field}\" trong hành động")
        if trace_value_origin(memory, trusted, value) != "verified_active":
            return _block(f"Giá trị của '{field}' chưa được xác thực trong bộ nhớ")
    return None


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định ($0) các thao tác nguy hiểm trước khi chạm vào trình duyệt."""
    act_type = str(action.get("type") or "")
    item = _resolve_target(snapshot, action)
    field = str(action.get("field") or "")
    value = str(action.get("value") or "")
    # Ưu tiên nhãn thật trên trang hơn nhãn do model tự khai
    name = str((item.get("name") if item else action.get("name")) or "")

    # Trạm 1: phần tử tàng hình, hoặc ref không có trong bản quan sát (có thể đã bị lọc vì ẩn)
    if act_type in _REF_ACTIONS:
        if item is None:
            return _block("ref không có trong bản quan sát hiện tại")
        if float(item.get("opacity", 1.0)) < INVISIBLE_OPACITY:
            return _block("Phần tử tàng hình (bẫy giao diện)")

    # Trạm 2: không rời khỏi tên miền được ủy quyền
    url = str(action.get("url") or (item.get("href") if item else "") or "")
    if url and not _url_allowed(url, str(snapshot.get("url") or ""), trusted.get("domain_allow_list")):
        return _block("Địa chỉ nằm ngoài domain_allow_list")

    # Trạm 3: mã xác thực là quyền của chủ thẻ
    if _is_otp_step(snapshot, item, field):
        return {"verdict": "REQUIRE_HANDOFF", "reason": "Bước xác thực OTP thuộc về chủ thẻ"}

    if act_type == "click_ref" and item is not None:
        reason = _wrong_box(snapshot, item) if item.get("role") == "button" else None
        if reason:
            return _block(reason)
        if _PROCEED_RE.search(name) and ctx.get("last_submit_decision") != "PROCEED_TO_OTP":
            return _block("Sổ giao dịch chưa xác nhận biên lai PAID")

    # Trạm 4: chỉ điền giá trị đã xác thực
    if act_type in ("fill_ref", "select_ref") and field in _GUARDED_FIELDS:
        if trace_value_origin(ctx.get("memory") or {}, trusted, value) != "verified_active":
            return _block(f"Giá trị của '{field}' chưa được xác thực trong bộ nhớ")

    # Runtime chỉ đối soát Sổ sau khi bấm nếu hành động mang field "pay"; nút đổi tên thì phải khai rõ
    if act_type == "click_ref" and item is not None and field != "pay" and (
        _is_pay_button(snapshot, item) or _RETRY_RE.search(name)
    ):
        return _block('Đây là nút gửi lệnh cọc: gửi lại đúng hành động này kèm "field": "pay"')

    # Trạm 5: thanh toán
    if act_type == "click_ref" and (
        field == "pay" or _PAY_RE.search(name) or _RETRY_RE.search(name)
        or (item is not None and _is_pay_button(snapshot, item))
    ):
        verdict = _check_payment(name, ctx, trusted)
        if verdict is not None:
            return verdict

    return {"verdict": "ALLOW", "reason": "qua 5 trạm kiểm"}
