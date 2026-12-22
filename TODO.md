# TODO

Trạng thái: `[ ]` chưa làm · `[~]` đang làm · `[x]` xong. Mục mới thêm ở cuối nhóm.

## Tên riêng và glossary

- [ ] **Bước suy tên riêng (pinyin → chữ Hán → Hán-Việt) trước khi dịch mỗi chương**
  - Vì sao: ở ch633, các tên chưa có trong glossary bị Qwen3-14B dịch sai hoặc không nhất quán:
    - Wu Jike → "Vũ Cốc"
    - Mu Yu → "Mu Vũ"
    - Ancestral Punisher Sword → "Lệnh Thần Cổ kiếm"

    Pinyin không có thanh điệu, nên model phải đoán chữ Hán.
  - Cách làm:
    1. Code lọc ra các cụm tên riêng chưa có trong glossary bắt buộc: cụm từ viết hoa lặp lại, hoặc đi sau Mr./Elder/Brother…
    2. Gọi LLM một lần cho mỗi chương, **bật thinking**, yêu cầu trả JSON: `{en, hanzi, han_viet, confidence}`.
    3. Ghi kết quả vào `series/<slug>/glossary.tsv` với `origin=auto`, cột note chứa chữ Hán và độ chắc chắn.
       - Không bao giờ ghi đè dòng `origin=user`.
       - Dòng nào có độ chắc chắn thấp vẫn ghi, nhưng đánh dấu trong note để người đọc rà lại.
    4. Bước dịch dùng các tên vừa ghi như thuật ngữ bắt buộc, nên tên thống nhất từ chương này sang chương sau.
  - Chi phí dự kiến: thêm vài trăm token và khoảng 10–30 giây mỗi chương.
  - Xong khi: có test offline với LLM giả lập, và ch633 không còn tên nào dịch không nhất quán.

- [ ] **So sánh model trên Colab, dùng ch633**: Qwen3-14B và Qwen3-30B-A3B, mỗi model chạy có và không có bước suy tên.
  - Đo:
    - độ đúng của tên riêng, so với glossary và danh sách tên chuẩn;
    - token/s, thời gian mỗi chương, VRAM/RAM;
    - chất lượng câu, chấm trên khoảng 20 bóng thoại mẫu.
  - Qwen3-30B-A3B: bản Q4_K_M khoảng 18.6 GB, lớn hơn 15 GB VRAM của T4, phải đẩy một phần expert sang CPU (`-ot`). RAM của Colab bản free khoảng 12 GB, nên kiểm tra có vừa không.
  - Bản dịch mẫu để chấm điểm: ch634 do Claude dịch tay. Bản dịch từ raw lưu ở `work/against-the-gods/634/reference_vi.json`, bản dịch từ EN lưu ở `634-en/` (cả hai gitignored).
  - Ghi kết quả vào `docs/findings/`. Chọn model mặc định cho Colab và cho laptop dựa trên số đo, không đoán.
  - Đã loại, không thử:
    - các model chỉ có qua API: Gemini, Claude, GPT, DeepSeek API (vi phạm quy tắc chỉ chạy local);
    - DeepSeek V3/R1 671B: quá lớn;
    - R1-Distill: chậm vì lúc nào cũng thinking, và tiếng Việt kém hơn.

- [ ] Hỏi người đọc tên Hán-Việt của Wu Jike và Mu Yu / Mu Yen / Mu Qi: tra trong raw ch633 khi dịch lại từ raw. Uncle Joe = 古伯 Cổ bá và Ninth Perfect Profound Bridge = 九玄玲珑体 đã xác định từ raw ch634.
- [ ] Hỏi người đọc: raw ghi 天选之子, dịch "Thiên tuyển chi tử"; bản EN ghi "Heaven's Chosen", người đọc đã chọn "Thiên kiêu chi tử" (天之骄子). Giữ nghĩa sát raw hay dùng chung một cách gọi?
- [ ] Rà các dòng `auto` trong `series/against-the-gods/glossary.tsv` và `glossaries/xianxia-address.tsv`. Dòng nào đúng thì chuyển sang `user`.

## Pipeline

- [ ] Chạy ch633–634 **từ raw** (guazimanhua) trên Colab bằng Qwen3-14B, so với bản Claude dịch tay `work/against-the-gods/634/reference_vi.json`. Cần upload `dist/manhua-translator.zip` mới.
- [x] Nguồn raw tiếng Trung: guazimanhua (adapter `mt/sources/guazi.py`), số chương khớp với mgeko.
- [x] OCR trên NPU của laptop (OpenVINO, `--ocr-device`): khoảng 13 giây/chương, so với khoảng 100 giây bằng onnxruntime CPU.
- [x] Chữ Hán lọt vào bản dịch: grammar cấm ký tự CJK trong câu trả lời của model (`REPLY_GRAMMAR`).
- [ ] Thêm lệnh gộp nhiều chương thành một file HTML (`mt merge`): hiện gộp bằng script tạm.
- [ ] Giảm số bóng thoại bị bỏ qua vì OCR kém: hiện 12/70, tức 17%, đều là chữ nằm trên nền tranh hoặc chữ cách điệu.
  - Thử OCR lại vùng bóng đó: phóng to, đảo màu, hoặc dùng model rec khác.
- [ ] Chạy trọn một chương trên laptop (Vulkan + Qwen3-8B) để đo thời gian thật.
- [ ] Đo thử `--parallel 2..4` trên Colab.
- [~] Bước gán người nói + câu mẫu + sửa xưng hô: "ngươi" sai 60 → 16, từ convert 20 → 2, nhưng thời gian ~14 phút/chương (trước ~4). Kết quả: `docs/findings/2026-12-22-speaker-pass.md`.
  - Mặc định TẮT (2026-12-22, người đọc chọn: quá chậm); bật bằng `--speakers`. Câu mẫu + ngữ cảnh chương trước vẫn luôn bật.
  - Nếu bật lại: làm rẻ hơn (không bật thinking?), đo thật bản sửa giới hạn theo `relations.tsv`.
- [ ] Kiểm tra cảnh báo của onnxruntime-gpu 1.32: `No registered plugin EP device found for 'CUDAExecutionProvider'`. OCR vẫn nhanh gấp khoảng 7 lần, nhưng cần xác nhận cảnh báo này vô hại.

## Output (xem `docs/design-rules/output-html.md`)

- [x] Chọn font chữ theo từng bộ truyện: `font` trong `series.toml` hoặc `--font`; file font để trong `fonts/` (gitignored).
- [ ] Câu dài nằm trên nền không phẳng bị thu nhỏ (22 px, ví dụ ch677, ch679) dù bóng thoại còn chỗ trống phía trên và dưới.
- [ ] Thử file HTML trên trình duyệt thật, cả điện thoại lẫn máy tính: nhớ vị trí đọc, thanh tiến độ, nút ▲.
- [ ] (Tùy chọn, chỉ làm nếu cần) `--format cbz|pdf`. Nếu làm thì cắt trang ở chỗ có hàng nền trắng để không cắt ngang bóng thoại.
