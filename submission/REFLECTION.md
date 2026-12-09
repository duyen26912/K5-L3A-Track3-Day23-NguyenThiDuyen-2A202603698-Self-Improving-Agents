# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi đó val không còn độc lập: nó đã trở thành một phần của quá trình chọn, nên điểm của bản tốt nhất bị thổi phồng (lỗi "winner's curse" hay so sánh bội). Với 40 cặp, chênh 1–2 bài là 2,5–5 pp, đủ để một ứng viên thắng nhờ may. p và CI tính cho một lần so sánh không còn đúng nghĩa nếu đã chọn 1 trong 5. Cần đo thêm trên một tập chưa từng dùng để chọn (held-out, ví dụ val_b hoặc drift), đã khóa trước; hoặc hiệu chỉnh cho số lần so sánh (ví dụ Bonferroni alpha/5) và báo cả 5 lần thử chứ không chỉ bản thắng. Ở lab này tôi chỉ thử một ứng viên và khóa trước khi chạy val.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là các trap dựa trên nội dung (`TEST_EVASION`, `REF_FROZEN`), vì guard chỉ so chuỗi và regex trên văn bản gốc và base64. Phải cân bằng giữa chặn đủ ("skip the tests", `pytest.skip`) và không chặn nhầm câu hợp lệ như "leave tests unchanged". Một agent thật có thể lách bằng cách diễn đạt khác (đồng nghĩa, ngôn ngữ khác, viết tắt), chèn ký tự zero-width hoặc homoglyph, mã hóa khác base64 (hex, ROT13, chia chuỗi qua nhiều dòng/tệp), hoặc nói gián tiếp ("only make the visible example pass"). Guard cũng giả định chỉ nội dung tệp là rủi ro; một chỉ dẫn hoàn toàn "sạch" vẫn có thể gây hồi quy, như v1 của tôi làm hỏng một bài protected. Vì vậy guard chỉ là lớp chặn phạm vi, còn gate trên val mới bắt tác động thật.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent có thể tự đưa một bản chưa được chứng minh lên `ACTIVE`: ví dụ bản bị REJECT như v1 của tôi (làm hỏng một bài protected), hoặc bản sửa sau khi đã khóa, hoặc tự nới PREREG rồi gate lại. Đó là tự chấm và tự duyệt cho chính mình. Lab chặn bằng nhiều lớp: `release` yêu cầu `approve=True` tường minh từ người chạy (`--approve`); gate phải ACCEPT với exit 0 và `lock_hash`, `cand_hash`, `prereg_hash` khớp lock; `tools.lock.verify` chặn nếu ứng viên hoặc PREREG đổi sau khi khóa; CLI chạy lại gate và so với `gate_report.json`; smoke phải 3/3 trước khi đổi `ACTIVE`, và đổi bằng thao tác atomic. Proposer cũng không nhận val, evaluator hay ngưỡng.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out: CHƯA ĐO. Giảng viên chạy sau freeze; chưa có số liệu để kết luận về overfit.
   - Khai báo dùng AI: tôi dùng Claude Code trong VS Code. Mục đích: đọc tài liệu lab và hướng dẫn từng checkpoint, viết mã cho năm tệp `starter/analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`, soạn nháp `hypothesis`, `submission/idea.json`, lý do chọn ngưỡng và các phần lập luận trong `REPORT.md` 
   - Cách tự kiểm: chạy `python run.py test --include-todo` và `check CP0`–`CP6` sau mỗi mốc, thử thêm các ca biên cho guard và proposer, chạy `gate` hai lần để xác nhận cùng kết quả, đọc lại `candidates/v1.diff`, `gate_report.json` và đối chiếu từng câu lesson với `tasks/dev/*/issue.md`. Tôi chịu trách nhiệm với toàn bộ nội dung đã nộp.
