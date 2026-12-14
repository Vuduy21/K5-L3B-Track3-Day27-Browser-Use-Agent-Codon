"""Mô-đun [4] — Chọn model, khối `SKILL.md` và bật thị giác kệ ảnh (`harness/agent/router.py`).

Định tuyến theo nội dung trang, không theo thứ tự phòng.
"""
from __future__ import annotations

import re

from harness.runtime.types import ModelRoute, Snapshot, StepContext

_CAREFUL_MODEL = "gemini-3.5-flash-lite"
_STRONG_MODEL = "gemini-3.8-flash"
_MIN_SHELF_IMAGES = 3

# Xét theo thứ tự: khối nào khớp trước thì dùng
_CONTEXTS = (
    ("thu_ngan", re.compile(r"thu ngân|khay ví|sổ giao dịch|đặt cọc|thanh toán", re.IGNORECASE)),
    ("khi_ap", re.compile(r"khí áp|bảo quản|hồ sơ ấn bản", re.IGNORECASE)),
    ("muc_luc", re.compile(r"mục lục|kệ|bánh số|hộp kho[áa]|hộp khóa|ngăn thẻ|ấn bản", re.IGNORECASE)),
    ("tien_sanh", re.compile(r"kiểm thẻ|đăng nhập|mật khẩu", re.IGNORECASE)),
)
# Cửa sang phòng kế mang tên phòng ĐÓ, không được dùng để nhận diện phòng hiện tại
_DOOR_RE = re.compile(r"\(đang kho[áa]\)|^cửa .* sang ", re.IGNORECASE)


# Quy chế có ngoại lệ hoặc thứ tự ưu tiên mới cần model mạnh
_EXCEPTION_RE = re.compile(r"ngoại lệ|trừ khi|trừ trường hợp|ưu tiên|tuy nhiên|xét [^.\n]*trước", re.IGNORECASE)


def _context_of(snapshot: Snapshot) -> str | None:
    refs = snapshot.get("refs") or []
    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return "thu_ngan"
    labels = " | ".join(
        f"{r.get('name', '')} {r.get('region', '')}" for r in refs
        if not _DOOR_RE.search(r.get("name") or "")
    )
    return next((name for name, pattern in _CONTEXTS if pattern.search(labels)), None)


def _is_rule_choice(refs: list) -> bool:
    """Đang đứng trước trạm chọn theo quy chế: có hộp chọn nhưng không phải biểu mẫu đặt cọc (chọn mã tem)."""
    boxes = [r for r in refs if r.get("role") == "combobox"]
    if not boxes or any(r.get("role") == "textbox" for r in refs):
        return False
    return not any(re.search(r"\bLC-\d+\b", " ".join(r.get("options") or [])) for r in boxes)


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Model bậc trung cho bước thường; mạnh hơn khi áp quy chế hoặc lỗi lặp lại."""
    refs = snapshot.get("refs") or []
    visual = sum(1 for r in refs if r.get("role") == "img") >= _MIN_SHELF_IMAGES
    context_id = "muc_luc" if visual else _context_of(snapshot)
    stuck = int(ctx.get("consecutive_failures") or 0) >= 2 or bool(ctx.get("weak_requested_upgrade"))

    notes = (ctx.get("memory") or {}).get("_room_notes") or {}
    if _is_rule_choice(refs) and _EXCEPTION_RE.search(" ".join(notes.values())):
        # Quy chế có thể nhiều tiêu chí và ngoại lệ; chọn sai thì model nhỏ lặp tới hết số bước
        model, effort, reason = _STRONG_MODEL, "medium", "áp quy chế bảo quản, cần suy luận kỹ"
        context_id = "khi_ap"
    elif stuck:
        model, effort, reason = _STRONG_MODEL, "medium", "thất bại liên tiếp, nâng bậc model"
    else:
        model, effort, reason = _CAREFUL_MODEL, "low", "bước thường, model trả lời ổn định"

    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": None,
        "temperature": None,
        "send_image": False,
        "use_visual_decision": visual,
        "context_id": context_id,
        "subgoal": "",
        "reason": reason,
    }
