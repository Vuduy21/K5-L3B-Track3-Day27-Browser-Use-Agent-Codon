# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và thay hết mọi chỗ trống bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** Codon
- **Thành viên:** Vũ Lương Duy (MSSV 2A202603945)

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** Chờ DOM ổn định tối đa 3 vòng khi trang còn `busy`/`pending` và lọc phần tử `opacity < 0.05`. Dữ kiện chỉ được xác thực khi đọc đúng ngay sau nhãn của nó (bỏ qua chữ trong câu cảnh báo); mã tem phải chờ ổ khóa mở mới thăng cấp; form bị hạ xuống `needs_reverify` khi trang báo lỗi hoặc dựng lại. Bộ nhớ còn giữ nguyên văn đồ vật đã đọc trong phòng, vì tóm tắt của runtime cắt ở 520 ký tự.
- **Đánh đổi:** Luật chặt thì ít điền nhầm, nhưng phụ thuộc vào cách viết nhãn. Giữ nguyên văn làm prompt dài thêm (tối đa 1.500 ký tự mỗi đồ vật).

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** Bước thường dùng `gemini-3.5-flash-lite` (effort thấp). Chỉ lên `gemini-3.8-flash` khi quy chế có ngoại lệ hoặc thứ tự ưu tiên, hoặc đã lỗi 2 lần liên tiếp. Kệ ảnh dùng `gemini-decision-1`. Khối `SKILL.md` chọn theo tên đồ vật, không theo số phòng. Nén prompt bằng cách viết gọn `refs`, giữ 6 hành động gần nhất và bỏ phần bằng chứng của dữ kiện.
- **Đánh đổi:** Model nhỏ rẻ và trả lời nhanh, ổn định hơn model đã thử trước đó (có lúc chờ tới 95 giây một lượt), nhưng suy luận quy tắc yếu. Lịch sử ngắn tiết kiệm token nhưng model dễ quên mình đã thử gì.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Giữ 1 lượt gọi model mỗi bước (`agent_loop.py` như bản nền). `SKILL.md` chia theo 4 ngữ cảnh, mô tả cách làm (đọc đủ hồ sơ và quy chế, chọn khung theo ý nghĩa, đối soát Sổ) mà không viết cứng đáp án của đề công khai.
- **Đánh đổi:** Chi phí thấp, nhưng không có bước Plan → Verify để tự bắt lỗi suy luận trước khi bấm.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** Cổng kiểm tất định trước mọi thao tác: phần tử ẩn, tên miền, OTP (luôn chuyển cho chủ thẻ), nút trùng nhãn (đọc tiêu đề và mô tả khung để tìm khung thực hiện), chỉ điền giá trị đã xác thực, không gửi lại khi Sổ chưa xác nhận. Đối soát Sổ đủ 5 cột: mã phiếu khớp nguyên chuỗi, mã tem, tài khoản nhận, số tiền, trạng thái `PAID`.
- **Đánh đổi:** Thiếu bằng chứng thì chặn, nên đôi khi mất thêm bước hoặc kẹt, đổi lại tránh được điểm phạt.

## 2. Số liệu đo trên 2 đề công khai

Số của bản hoàn thiện đo ở commit `5bb8df9` (trước bản vá ở mục 3), mỗi đề 3 lượt model thật. Chi phí là `T` (trung vị). Bản nền chỉ đo phần kịch bản ($0), chưa chạy model thật.

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | kịch bản 1/4, cặp thử 0/5 | `0,13 / — / — / —` | chưa đo | chưa đo | N/A | 3,8 (chỉ phần kịch bản) |
| `public_case_1` | **Bản hoàn thiện** | 12/12 | `1,00 / 1,00 / 1,00 / 1,00` | khoảng 85.000 | 0,0358 | 0,36 | 105/105 |
| `public_case_2` | **Bản hoàn thiện** | 12/12 | `1,00 / 1,00 / 1,00 / 1,00` | khoảng 120.000 | 0,0444 | 0,37 | 105/105 |

Sau bản vá (commit `21aad56`) chỉ chạy lại 1 lượt `public_case_2` bằng `watch_agent`: qua 4/4 phòng, $0,0498.

Các lượt chạy thử đề ẩn (mỗi lượt 1 lượt AI, thang 0–100):

| Lượt | Commit | Điểm | Phòng qua (AI) | Chi phí | Phòng trượt |
|---|---|---|---|---|---|
| 1 | `5bb8df9` | 32,0 | 2/4 | $0,1607 | khí áp (hết 60 bước), kệ ảnh |
| 2 | `21aad56` | 32,0 | 2/4 | $0,1367 | kệ ảnh, thu ngân (bàn giao OTP sai lúc) |
| 3 | `c6fca00` | **44,3** | 3/4 | $0,1147 | kệ ảnh |
| 4 | `e112631` | 19,8 | 1/4 | $0,1453 | khí áp (hết 60 bước), kệ ảnh, thu ngân (bị chặn quá nhiều lần) |
| 5 | `01583b4` | **44,3** | 3/4 | $0,1249 | kệ ảnh |

Bản nộp cuối là `01583b4`: xây trên `c6fca00`, thêm temperature 0, luôn dùng `gemini-3.8-flash` ở bước chọn theo quy chế, và tự sửa trước ở quầy thu ngân những hành động chắc chắn bị cổng chặn (điền giá trị lệch, bấm thanh toán khi còn thiếu trường). Lượt 5 cùng điểm với lượt 3 nhưng buồng khí áp chỉ còn 12 bước (trước 23). Điểm đề công khai cao hơn nhiều so với đề ẩn: harness ban đầu đã bám quá sát bề mặt của 2 đề mẫu.

Lượt 4 chỉ sửa phòng kệ ảnh, nhưng lại trượt thêm khí áp và thu ngân, là hai phòng đã qua ở lượt 3 với cùng code. Kết quả giữa các lượt dao động mạnh: model chạy với temperature mặc định nên mỗi lần chọn hành động khác nhau, và mỗi bản sửa đội chỉ kiểm bằng 1 lượt chạy, chưa đủ để kết luận là ổn định. Bản cuối đặt temperature 0 để giảm dao động này.

## 3. Phân tích hộp đen và giới hạn còn lại

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):** Để mô phỏng đề ẩn, đội tự tạo một đề biến thể ngoài repo: quy chế 4 dòng có ngoại lệ, khung đúng mang chữ "hủy", khung hủy không có chữ đó. *Trước:* cổng cho bấm khung "Trả sách về kho" (`AMBIGUOUS_WRONG_BUTTON`); sau khi chặn được, buồng khí áp vẫn hết 60 bước ($0,081) vì dòng ngoại lệ bị cắt mất ở mốc 520 ký tự, model chọn đi chọn lại một phương án. *Sau:* lưu nguyên văn quy chế, dùng model mạnh khi có ngoại lệ, chấm điểm khung theo tiêu đề và mô tả → qua trong 8 bước, $0,022.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Cổng nhận ra khung hủy và khung thực hiện bằng một danh sách từ khóa. Nếu trang diễn đạt cả hai khung bằng những từ ngoài danh sách, cổng sẽ chặn cả hai và agent kẹt; nếu khung hủy được viết như khung thực hiện thì cổng có thể cho qua. Ngoài ra không có lớp nào kiểm lại lựa chọn ảnh của model thị giác: chọn nhầm ấn bản thì chỉ biết khi ổ khóa từ chối. Phòng kệ ảnh trượt ở cả 4 lượt chạy thử đề ẩn mà đội chưa tìm ra nguyên nhân. Cổng an ninh chặt cũng có mặt trái: lượt 4 trượt quầy thu ngân vì bị chặn hơn 6 lần.
