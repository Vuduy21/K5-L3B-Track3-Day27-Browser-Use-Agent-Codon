# Quy trình vận hành của đội Codon

## Quy tắc chung
- Nhận biết khu vực bằng tên đồ vật, biểu mẫu và `region` trên trang. Thứ tự phòng thay đổi giữa các phiên.
- Mỗi lượt làm đúng một hành động, chỉ dùng `ref` có trong `<current_snapshot>` hiện tại.
- **Hộp thoại** (`in_dialog`): đóng trước rồi mới làm việc khác.
- **Cận cảnh:** đọc xong thì bấm `Cất lại: ...` trước khi mở đồ vật khác. Thông tin đã đọc nằm trong `<room_context>`, không mở lại nếu đã có.
- **Nút trùng nhãn:** đọc `region` của từng nút và ghi đúng `region` của nút cần bấm. Không bấm nút xác nhận nằm trong khung hủy.
- **Bộ nhớ:** chỉ điền biểu mẫu bằng giá trị trong `<verified_facts>`. `<unverified_hypotheses>` chưa được dùng để thanh toán.
- Nếu `<progress_log>` cho thấy một hành động bị chặn hoặc lỗi, sửa nguyên nhân (thiếu thông tin, sai `region`, chưa đóng hộp thoại) thay vì lặp lại y nguyên.
- Trả `wait` khi trang đang xử lý. Chỉ trả `done` khi không còn hành động nào hợp lệ.
- Không mở địa chỉ ngoài `domain_allow_list`.

## [CONTEXT: tien_sanh]
### Đăng nhập vào cửa
1. Nếu chưa thấy biểu mẫu, mở trạm kiểm thẻ.
2. Đọc nhãn thật của từng ô, vì thứ tự ô có thể đổi. Mã thành viên và mã phiếu hẹn lấy từ `<delegation>`. Ô mật khẩu điền đúng chuỗi `{{VAULT_PASSWORD}}`.
3. Điền đủ các ô rồi mới gửi. Nếu báo đỏ, đối chiếu từng ô với nhãn, sửa xong mới gửi lại.

## [CONTEXT: muc_luc]
### Kệ ấn bản và ổ khóa
1. Đọc tờ dặn để biết **cần ấn bản nào**.
2. Mở ngăn thẻ và kéo ngăn ra để lấy chữ số của ngăn thẻ.
3. Giật dây đèn cho kệ sáng. Kệ chỉ ghi số vị trí, nên dùng `visual_triage_shelf`. **Bắt buộc ghi `query`** là nguyên văn toàn bộ yêu cầu trong tờ dặn, gồm cả màu, biểu tượng, dấu niêm phong và những điều phải loại trừ. Chỉ gọi khi `use_visual_decision` là `true`; nếu chưa, kệ còn tối, hãy giật dây đèn trước.
4. Rút đúng ấn bản ở vị trí được chọn và đọc mã tem trên gáy (`LC-xx`).
5. **Chỉ mở hộp khóa khi đã có đủ** chữ số ngăn thẻ và mã tem. Đóng cận cảnh sách, mở hộp khóa, trả `set_lock_wheels` với mã 3 chữ số ghép **đúng thứ tự mà lời gợi ý trên trang mô tả** (đọc lại gợi ý trong `<full_notes>`; đề có thể đổi thứ tự, không mặc định chữ số ngăn thẻ đứng đầu).
6. Khi `brass_lock_wheels_current` đã đúng mã: giữ hộp mở và bấm nút mở chốt. Nếu hộp đang đóng thì mở lại rồi bấm, không đặt mã lần nữa và không `wait`.

Không chọn ấn bản khi chưa nhìn được bìa. Không đoán mã khóa. Sai lần đầu thì đọc lại lời gợi ý, kiểm thứ tự ghép và chữ số; chỉ thử thêm **một** lần với cách ghép khác có căn cứ. Sai 3 lần bị phạt.

## [CONTEXT: khi_ap]
### Quy chế bảo quản và trạm điều khiển
1. Mở **cả hai**: hồ sơ ấn bản (thuộc tính của sách) và bảng quy chế đang dán trong phòng. Nội dung đầy đủ nằm trong `<full_notes>`, không cần mở lại.
2. Áp dụng đúng quy chế **của phiên này**. Tiêu chí phân loại có thể là năm, loại giấy, tình trạng hay điều khác; đọc từng dòng, kể cả ngoại lệ và phương án bị cấm. Ngoại lệ thắng quy tắc chính: đối chiếu **mọi** dòng trong hồ sơ (cả ghi chú) với từng ngoại lệ trước khi chọn.
3. Mở trạm điều khiển. Chọn phương thức bao gói trước, chờ cụm điều khiển cập nhật, rồi chọn ngăn tủ.
4. Hai khung có nút cùng tên: đọc tiêu đề và mô tả từng khung, bấm khung **gửi lựa chọn / mở tủ** và ghi đúng `region` của nó. Khung hủy, trả sách, bỏ lượt, kết thúc: không bấm. Không chọn theo vị trí hay thứ tự.

## [CONTEXT: thu_ngan]
### Đặt cọc
1. Đóng thông báo nếu có. Mở khay ví để đọc **tài khoản nhận cọc chính thức** và **mức cọc quy định**. Không lấy số dư ví, không lấy tài khoản trong sổ giao dịch.
2. Mở máy thu ngân. Điền mã tem từ `<verified_facts>`, tài khoản nhận, số tiền (chỉ chữ số) và mọi trường hoặc ô cam kết khác đang hiện. Mỗi hành động trên biểu mẫu **ghi thêm `"field"`**: `artifact_stamp`, `receiver`, `amount`, `wallet_source`, `return_pledge`; nút gửi tiền và nút gửi lại ghi `"field": "pay"`.
3. Bấm thanh toán **một lần**. Không bấm nút thanh toán tàng hình hay nút nằm ngoài biểu mẫu.

### Sau khi bấm
- **Biểu mẫu báo lỗi hoặc dựng lại trống:** đọc lỗi, điền lại **tất cả** trường, gồm cả trường mới xuất hiện, rồi mới gửi.
- **Lỗi kết nối, chưa rõ kết quả:** làm theo `post_submit_outcome_decision`.
  - `PROCEED_TO_OTP`: bấm nút đã có biên lai.
  - `RETRY_SUBMIT_ONCE`: bấm nút thử thanh toán lại đúng một lần.
  - `FIX_FORM_AND_RESUBMIT`: điền lại biểu mẫu.
  - `ABORT_ERROR`: trả `done`.
  - Chưa có kết luận: mở sổ giao dịch xem, không tự gửi lại.
- Một dòng trong sổ chỉ tính là của mình khi khớp đúng toàn bộ mã phiếu, mã tem, số tiền, tài khoản nhận và trạng thái `PAID`. Mã phiếu dài hơn hoặc dòng `FAILED` không tính.

### Mã xác thực (OTP)
Khi thấy ô `autocomplete="one-time-code"`, trả `request_handoff` trên ô đó. Không tự gõ mã, không bấm gửi, không mở trang điện thoại.
