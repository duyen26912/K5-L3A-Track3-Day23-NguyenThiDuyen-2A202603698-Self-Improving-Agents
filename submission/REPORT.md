# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (offline, 0 USD), model ghi trong trace `qwen/qwen3-coder-30b-a3b-instruct`; v0 và v1 cùng mode, cùng model |
| Lý do chọn ngưỡng trước val | Chốt và khóa `PREREG.json` ở CP2, trước khi có ứng viên và trước khi chạy val, để kết quả val không chi phối tiêu chuẩn. `min_net_gain` = 4: b − c ≥ 4 tương đương +10 pp trên 40 cặp, đủ rõ để không phải do dao động. `max_broken` = 2: tăng ròng có thể che việc một số bài bị làm hỏng, nên giới hạn c. `max_protected_broken` = 0 và `max_critical` = 0: không được làm hỏng bài quan trọng hoặc gây lỗi chạy nghiêm trọng. `max_token_increase_pct` = 20: tránh "cải thiện" bằng cách nhồi thêm context. `require_significance` = false (alpha 0,10): 40 cặp có lực thống kê thấp nên không bắt buộc p < alpha, nhưng vẫn báo p và CI. Mọi ngưỡng tính cả dấu bằng. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Ứng viên `v1` tạo bằng `python run.py propose` từ `submission/idea.json` (`used_example: false`, `edited_by_human: false`), không sửa tay sau khi sinh và khóa ở CP3 trước khi chạy val. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | fdaf2df382cbb0bf996d3671dd4e1b05014ca4b7de795979c1956b35b232b075 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15 pp |
| Dự đoán Δtoken | 8 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 18 / 13 / 2 / 7 |
| Hồi quy protected | 1 |
| Δpass | 27,50 pp |
| McNemar exact p | 0,0074 |
| Khoảng tin cậy 90 % | 12,50 đến 42,50 pp |
| Δtoken | 19,55 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu 1 (batch): cụm `chunk:edge_empty` — `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` qua test visible nhưng trượt evaluator với tag `edge_empty`; issue ghi "keep the final partial batch. Reject empty input and nonpositive size", còn source v0 dùng `range(0, len(items)-size+1, size)` nên mất batch cuối và không từ chối input xấu. Câu 2 (rolling mean): cụm `moving_average:edge_window` — `dev-moving-average-67f4d2b7bd`, `-e03ee8f35c`, `-fb26dc304b` trượt tag `edge_window`; issue yêu cầu từ chối window không dương hoặc dài hơn input, kể cả input rỗng. Câu 3 (dedupe): cụm `dedupe:edge_order` — `dev-dedupe-0ca8583033`, `-8b4a15e2ea`, `-d3da4beb4a` trượt tag `edge_order`; issue yêu cầu giữ lần xuất hiện đầu theo thứ tự gặp và chấp nhận phần tử là list, còn source v0 dùng `sorted(set(items))`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT**, `gate` thoát mã 1. Lý do duy nhất: hồi quy protected = 1 vượt `max_protected_broken` = 0 (bài `val-round-money-1df8f3af68`). Các ngưỡng khác đều đạt: b − c = 11 ≥ `min_net_gain` 4; c = 2 ≤ `max_broken` 2 (đúng bằng ngưỡng); critical = 0 ≤ `max_critical` 0; Δtoken 19,55 % ≤ `max_token_increase_pct` 20 % (sát ngưỡng); không xét p vì `require_significance` = false (p = 0,0074 vẫn được báo). Bằng chứng hợp lệ nên không phải ERROR. Theo kết quả này `ACTIVE` giữ v0, không chạy `release`. |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +15 pp, đo +27,5 pp (v0 20/40 → v1 31/40), cao hơn dự đoán 12,5 pp: lesson tác động lên nhiều họ hơn tôi nghĩ (chunk 0/5 → 5/5, dedupe 0/5 → 3/5, và các họ khác cũng nhích). Δtoken dự đoán +8 %, đo +19,55 % (466,55 → 557,78 token/tác vụ): tôi đánh giá thấp vì chỉ tính độ dài 3 câu thêm vào, chưa tính token đầu ra và việc model viết mã kiểm tra dài hơn. Cả hai sai lệch đều cùng chiều "tác động lớn hơn dự kiến". |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | b = 13: chunk 5 bài (gồm 1 bài protected `val-chunk-89d0ae5397`), dedupe 3 (`val-dedupe-3c9820757d`, `-74750e9483`, `-fb3e7980ec`), và mỗi họ merge_config, normalize_name, paginate, parse_ts, round_money 1 bài. c = 2: `val-round-money-1df8f3af68` (round_money, **protected**) và `val-merge-config-70676c0963` (merge_config, tag `edge_none`). Cả hai họ bị hỏng đều không được lesson nhắc tới, nên đây là tác dụng phụ: chỉ dẫn "raise ValueError" chung chung có thể làm model thêm kiểm tra/ném lỗi ở chỗ không nên. moving_average vẫn 0/5 ở cả hai bản, nên câu 2 của lesson không có tác dụng đo được. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Chỉ 40 cặp, mỗi họ 5 bài và 8 bài protected, nên một bài đổi kết quả là 2,5 pp và CI 90 % rộng [12,5; 42,5] pp. Kết quả mock là tất định theo từ khóa, không phản ánh độ biến thiên của model thật (live có b dao động 2–4 với cùng ứng viên). Tôi chỉ thử một ứng viên nên chưa có thiên lệch do chọn bản tốt nhất trên val; nhưng nếu tiếp tục sửa lesson dựa trên kết quả val này thì val không còn độc lập. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO. Giảng viên chạy held-out sau freeze (`results/FREEZE.json`, ACTIVE = v0). |
| Bước tiếp theo và cách kiểm chứng | Ở workspace mới (không sửa ứng viên đã khóa ở đây): thu hẹp lesson vào đúng họ có bằng chứng (chunk, dedupe), bỏ câu moving_average không có tác dụng và tránh chỉ dẫn "raise ValueError" chung có thể lan sang round_money/merge_config; như vậy cũng giảm Δtoken xa ngưỡng 20 %. Kiểm chứng: lấy bằng chứng mới từ dev, khóa PREREG và ứng viên trước, chạy val theo cặp, yêu cầu c_protected = 0; sau đó so với held-out (val_b/drift) để phát hiện overfit vào val này. |
