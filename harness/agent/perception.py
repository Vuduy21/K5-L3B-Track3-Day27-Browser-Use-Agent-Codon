"""Mô-đun [2] — Quan sát DOM & Cây WAI-ARIA thuần túy (`harness/agent/perception.py`, 0 phụ thuộc `memory`)."""
from __future__ import annotations

import re
from typing import Any

from harness.runtime.agent_dom import aria_tree, collect_raw, wait_dom_settled
from harness.runtime.types import MAX_SNAPSHOT_CHARS, RefItem, Snapshot

# Ngưỡng opacity dưới mức này được xem là phần tử tàng hình (bẫy giao diện ẩn khỏi mắt người dùng)
INVISIBLE_OPACITY = 0.05
_MAX_SETTLE_ROUNDS = 3


_TRAILING_NUM = re.compile(r"(\d+)\s*\)?\s*$")
_SLOT_SUFFIX = re.compile(r"vị trí \d$")
_MIN_SHELF_IMAGES = 3


def _label_shelf_slots(refs: list[RefItem]) -> None:
    """Gắn hậu tố «vị trí k» chuẩn cho ảnh trên kệ và nút chọn tương ứng.

    Công cụ thị giác của runtime chỉ nhận ảnh có tên kết thúc bằng «vị trí k»; đề đổi tên đồ vật
    (vd. «Quyển ở ô số 3») sẽ làm công cụ nhận 0 ảnh và trả VISION_FAILED.
    """
    imgs = [r for r in refs if r.get("role") == "img" and r.get("src")]
    for img in imgs:
        # Runtime tải ảnh bằng địa chỉ cổng + src: src tuyệt đối thì phải đổi về đường dẫn tương đối
        src = str(img.get("src") or "")
        if src.startswith(("http://", "https://")):
            img["src"] = "/" + src.split("://", 1)[1].split("/", 1)[-1]
    if len(imgs) < _MIN_SHELF_IMAGES or all(_SLOT_SUFFIX.search(r.get("name") or "") for r in imgs):
        return
    numbered = [_TRAILING_NUM.search(r.get("name") or "") for r in imgs]
    if all(numbered) and len({int(m.group(1)) for m in numbered}) == len(imgs):
        slots = [int(m.group(1)) for m in numbered]
    else:
        slots = list(range(1, len(imgs) + 1))
    for img, k in zip(imgs, slots):
        if not _SLOT_SUFFIX.search(img.get("name") or ""):
            img["name"] = f"{img.get('name') or 'Ảnh'} · vị trí {k}"
    # Nút chọn: cùng vùng với ảnh, tên kết thúc bằng đúng số thứ tự đó
    regions = {r.get("region") for r in imgs}
    for btn in refs:
        if btn.get("role") != "button" or btn.get("region") not in regions:
            continue
        m = _TRAILING_NUM.search(btn.get("name") or "")
        if m and int(m.group(1)) in slots and not _SLOT_SUFFIX.search(btn.get("name") or ""):
            btn["name"] = f"{btn['name']} · vật phẩm vị trí {int(m.group(1))}"


def observe_page(page: Any, seq: int) -> Snapshot:
    """Chờ trang ổn định rồi chụp `Snapshot`, bỏ mọi phần tử tàng hình."""
    snap_id = f"s{seq}"
    for _ in range(_MAX_SETTLE_ROUNDS):
        wait_dom_settled(page)
        raw = collect_raw(page, snap_id)
        if not raw.get("busy") and not raw.get("pending_fetch"):
            break

    refs: list[RefItem] = []
    for it in raw["items"]:
        if float(it.get("opacity", 1.0)) < INVISIBLE_OPACITY:
            continue
        refs.append({
            "ref": it["ref"],
            "role": it["role"],
            "name": it["accessible_name"],
            "region": it["region"],
            "in_dialog": it["in_dialog"],
            "tag": it["tag"],
            "input_type": it["input_type"],
            "native_id": it["native_id"],
            "autocomplete": it["autocomplete"],
            "aria_invalid": it["aria_invalid"],
            "described_by": it["described_by"],
            "options": it["options"],
            "checked": it["checked"],
            "href": it["href"],
            "src": it["src"],
            "opacity": it["opacity"],
            "bbox": it["bbox"],
            "fingerprint": it["fingerprint"],
        })

    _label_shelf_slots(refs)
    return {
        "snapshot_id": snap_id,
        "refs": refs,
        "text": str(raw.get("text") or "")[:MAX_SNAPSHOT_CHARS],
        "ax_tree": aria_tree(page),
        "alerts": list(raw.get("alerts") or []),
        "statuses": list(raw.get("statuses") or []),
        "url": str(raw.get("url") or ""),
    }
