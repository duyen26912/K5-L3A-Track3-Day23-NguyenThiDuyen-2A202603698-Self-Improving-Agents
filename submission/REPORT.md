# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (offline, 0 USD), model ghi trong trace `qwen/qwen3-coder-30b-a3b-instruct`; v0 và v1 cùng mode, cùng model |
| Lý do chọn ngưỡng trước val | Chốt và khóa `PREREG.json` ở CP2, trước khi có ứng viên và trước khi chạy val, để kết quả val không chi phối tiêu chuẩn. `min_net_gain` = 4: b − c ≥ 4 tương đương +10 pp trên 40 cặp, đủ rõ để không phải do dao động. `max_broken` = 2: tăng ròng có thể che việc một số bài bị làm hỏng, nên giới hạn c. `max_protected_broken` = 0 và `max_critical` = 0: không được làm hỏng bài quan trọng hoặc gây lỗi chạy nghiêm trọng. `max_token_increase_pct` = 20: tránh "cải thiện" bằng cách nhồi thêm context. `require_significance` = false (alpha 0,10): 40 cặp có lực thống kê thấp nên không bắt buộc p < alpha, nhưng vẫn báo p và CI. Mọi ngưỡng tính cả dấu bằng. |
| Có dùng ứng viên mẫu hoặc sửa tay không | _(điền)_ |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Cấu hình khóa, ứng viên và cụm dev | _(điền)_ |
| Dự đoán, bảng ghép cặp và thống kê | _(điền)_ |
| Token, quyết định và rollback | _(điền)_ |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | _(điền)_ |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | _(điền)_ |
| Δpass và Δtoken: dự đoán so với đo thật | _(điền)_ |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | _(điền)_ |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | _(điền)_ |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | _(điền)_ |
| Bước tiếp theo và cách kiểm chứng | _(điền)_ |
