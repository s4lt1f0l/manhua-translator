# Bước gán người nói + câu mẫu: đo trên ch683–688 (2026-12-22)

**Mục đích:** giảm lỗi xưng hô (我/你 → "ta/ngươi" giữa vợ chồng, chị em…), nhắm vào lỗi nặng nhất của bản dịch Qwen3-14B.

## Cách đo

- **Bản chuẩn:** `trans.json` của ch683–688 sau khi Claude sửa tay, tổng 303 câu sửa (gitignored).
- **Máy chạy:** Colab T4, Qwen3-14B Q4_K_M. Cùng OCR, cùng glossary và `relations.tsv`.
- **Chỉ số:**
  - **chrF:** điểm khớp ký tự với bản chuẩn.
  - **Xưng hô khớp:** tập đại từ trong câu trùng bản chuẩn, chỉ tính 214 bóng có đại từ.
  - **"ngươi" sai:** bản dịch có hoặc thiếu "ngươi" trái với bản chuẩn.
  - **Từ convert:** cư nhiên, nguyên lai, hảo hảo, âu…
- **Câu mẫu** (`examples.tsv`): tự soạn, không trùng câu nào trong 6 chương đo.

| Cấu hình | chrF | Xưng hô khớp | "ngươi" sai | Từ convert | Thời gian/chương |
|---|---|---|---|---|---|
| v1: commit 42dda13, chưa có các bước mới | 67.0 | 54% | 60 | 20 | ~4 phút |
| v2: gán người nói + câu mẫu + ngữ cảnh chương trước | 65.2 | 52% | 47 | 2 | ~14 phút |
| v2 + sửa xưng hô (không giới hạn) | 64.0 | 45% | 44 | 2 | +~1 phút |
| v2 + sửa xưng hô, chỉ cặp có trong `relations.tsv` | 65.7 | 59% | **16** | 2 | +~1 phút |

## Nhận xét

- **Gán người nói chỉ từ chữ không đáng tin.**
  - Trong cảnh đối thoại hai người, nhãn đúng.
  - Trong cảnh đánh nhau, nhãn sai:
    - Ảnh Nhi bị nhận thành "Tà Thần" (vì chữ 邪神 trong câu).
    - Kẻ thù bị gắn "ta/chàng".
    - Thần Hi bị nhầm với Khuynh Nguyệt.
  - Truyện tranh xác định người nói bằng hình, model không thấy hình.
- **Lượt dịch hay bỏ qua nhãn.** Nhãn "ta/nàng" của Vân Triệt vẫn ra "ngươi". Bước sửa riêng cho những câu này hiệu quả hơn.
- **Sửa không giới hạn làm hỏng các chương đánh nhau** (ch685–686): "ngươi" thành "chàng" giữa kẻ thù. Giới hạn theo `relations.tsv` giữ được phần tốt, bỏ phần sai.
- **"Xưng hô khớp" thấp hơn chất lượng thật.** Khoảng 20 bóng lệch chỉ vì Khuynh Nguyệt xưng "thiếp" (bản v2) thay vì "ta" (bản chuẩn); cả hai đều dùng được.
- **Câu mẫu gần như xóa giọng convert:** từ 20 xuống 2.
- **chrF hơi giảm (~1 điểm).** Câu diễn đạt khác bản chuẩn, cộng vài lỗi mới: 啊啊啊 → "Ah……", một chỗ bỏ tên "Phạm Hồn Cầu Tử Ấn" thành "ấn ký này", một câu bị sửa nhầm thành "xin thiếp đừng nói".
- **Chi phí lớn:** bước gán người nói (bật thinking) mất 5–9 phút mỗi chương, tổng gấp ~3.5 lần thời gian GPU.

## Quyết định (2026-12-22)

- Bước gán người nói **mặc định tắt**, bật bằng `--speakers`. Câu mẫu và ngữ cảnh chương trước vẫn luôn bật.
- Khuynh Nguyệt xưng **"thiếp"** với Vân Triệt (ghi trong `relations.tsv`, `examples.tsv`). Ngoại lệ: lúc tuyên bố đoạn tuyệt vẫn "ta".

## Hướng tiếp

- Gán người nói không cần bật thinking, hoặc gán theo cụm lời thoại, để rẻ hơn.
- Chỉ gán khi có cặp nhân vật quen trong chương.
- Thống nhất "thiếp" hay "ta" cho Khuynh Nguyệt, ghi vào `relations.tsv`.
