# Spike B: dịch 1 chương trên Colab T4

- **Ngày chạy:** 2026-12-18
- **Chương:** Against the Gods, chương 633 — https://www.mgeko.cc/reader/en/against-the-gods-reuploaded-chapter-633-eng-li/
- **Notebook:** `notebooks/spike_colab_B.ipynb`. Bản này gộp các cell đã chạy cùng các lỗi đã sửa. Lưu ý: bản gộp **chưa** được chạy lại một lượt từ đầu đến cuối.
- **Kết quả:** `output/against-the-gods_ch633_vi.html`. Đây là 1 file duy nhất (12.8MB) chứa 55 trang ảnh nhúng sẵn, cuộn dọc liền mạch.
- **Glossary:** `series/against-the-gods/glossary.tsv`. File này được thêm **sau** lần chạy; lần chạy này mới chỉ dùng `Yun Che = Vân Triệt`.

## Pipeline đã chạy

1. **Tải ảnh:** lấy từ mgeko bằng `requests`. Thẻ `<img class="mgr-page">` chứa link ảnh công khai, chỉ cần header Referer.
2. **Ghép dải:** nối 55 ảnh thành một dải dọc 800×106.401 px.
3. **OCR:** RapidOCR (PP-OCRv6 det/rec small, ONNX Runtime **chạy CPU**). Cửa sổ cao 1600px, chồng nhau 400px. Chỉ giữ những dòng có tâm nằm trong vùng lõi của cửa sổ, để không đếm trùng.
4. **Gộp dòng thành bóng thoại:** dùng union-find dựa trên khoảng cách dọc, độ chồng ngang và chiều cao dòng.
5. **Lọc rác:** dùng regex bỏ credit và watermark của nhóm scan.
6. **Dịch Anh → Việt:**
   - Model Qwen3-14B Q4_K_M, chạy bằng llama.cpp `b13435` bản CUDA 12.8 trên T4.
   - Mỗi lô ≤ 25 bóng thoại, model trả về JSON, kèm 20 dòng dịch trước làm ngữ cảnh.
   - Tắt chế độ thinking (`enable_thinking: false`).
7. **Xóa chữ gốc:**
   - Bóng thoại nền đồng màu (độ lệch màu của viền < 20): tô bằng màu trung vị.
   - Các trường hợp còn lại: dùng `cv2.inpaint` (Telea).
8. **Chèn chữ:**
   - Font Patrick Hand.
   - Vùng chữ được nới rộng tới hết phần nền đồng màu của bóng thoại.
   - Cỡ chữ: thử từ lớn xuống nhỏ, lấy cỡ lớn nhất vừa vùng.
9. **Xuất file:** cắt dải lại đúng ranh giới trang gốc, rồi đóng tất cả vào 1 file HTML tự chứa.

## Hiệu suất (đo thật trong lần chạy)

| Bước | Thời gian | Ghi chú |
|---|---|---|
| Setup (pip, llama.cpp 243MB, cudart 594MB, model 9.0GB, font) | vài phút | Chỉ một lần mỗi phiên; chưa đo chính xác |
| OCR 55 trang | **206 s** | Chạy CPU, 2 core. Là nút cổ chai lớn nhất |
| Nạp model 14B lên GPU | 68–102 s | Chỉ một lần mỗi phiên |
| Dịch 78 bóng thoại (4 lần gọi model) | **196 s** | Gồm cả khoảng 60 s khởi động của lần gọi đầu |
| Xóa chữ, chèn chữ, cắt trang | chưa đo | Dưới 1 phút (quan sát) |
| Ghép HTML | 0.7 s | |

**Tốc độ model:**

| Lần gọi | Đọc prompt | Sinh chữ |
|---|---|---|
| Đầu tiên | 14 t/s | 11.5 t/s |
| Ổn định | ~630 t/s | **17–19 t/s** |

- Lần gọi đầu chậm có thể do CUDA khởi động hoặc JIT kernel. Giả thuyết này chưa được kiểm chứng.

**Tổng một chương:**
- Khoảng 7–8 phút khi model đã nạp sẵn.
- Phần lớn thời gian là OCR trên CPU và bước dịch.

## Mức tiêu tốn

**Token cho 1 chương:**
- Đọc vào khoảng 4.444 token (865 + 1.377 + 1.438 + 764).
- Sinh ra khoảng 1.959 token.

**Tài nguyên:**

| Loại | Mức dùng |
|---|---|
| GPU | 9.7 / 15 GB VRAM. Đủ chỗ để thêm OCR trên GPU |
| RAM | 4.5 / 12 GB |
| Ổ đĩa | 12 GB (model 9 GB, cudart 0.6 GB, llama.cpp 0.24 GB, ảnh) |

**Chi phí Colab** (ước lượng, chưa đối chiếu bảng giá hiện tại):
- Gói Free: miễn phí nhưng GPU T4 không được đảm bảo và bị giới hạn giờ dùng.
- Gói trả phí: T4 tiêu khoảng 2 compute unit/giờ, tương đương khoảng 0,2 USD/giờ. Một chương 7–8 phút tốn khoảng 0,25 CU, tức khoảng 0,02–0,03 USD.
- Chưa tính phần setup và nạp model mỗi phiên, khoảng 3–5 phút.

**Mạng:**
- Mỗi phiên tải khoảng 9.9 GB, có thể tránh bằng cách lưu cache trên Google Drive.
- Mỗi chương tải khoảng 10 MB ảnh.

## Độ chính xác (kiểm tra thủ công trên 70 bóng thoại sau lọc)

### OCR
- Điểm tin cậy trung bình 0.971.
- **12/70 bóng thoại (17%)** có dòng với điểm < 0.85. Cả 12 bóng này đều thực sự bị đọc sai. Ví dụ: `WIOTTT PTICT OUVSI`, `VOUE TOP 11IM 001S110001`.
  - Gần như toàn bộ là chữ viết tay, chữ nghiêng, hoặc chữ nằm trên nền tranh.
- Chữ cách điệu (nghiêng, đậm, hiệu ứng) bị **bỏ sót một phần**. Ví dụ trang 43: `TOP TALENT!` vẫn còn nguyên chữ tiếng Anh, chữ dịch đè lên phần còn sót.
- Lỗi nhẹ ở chữ in hoa trong bóng thoại: `ATSUCH`, `S0,`, `YOUSOON`, `YUN CHI`. LLM vẫn tự hiểu đúng ý.

### Dịch
- Câu thoại thường **trôi chảy, đúng văn phong cổ trang**, đúng nghĩa với các bóng có OCR sạch.
- **Khi OCR rác, model bịa nội dung**, ví dụ `WIOTTT PTICT OUVSI` thành "sẽ... bảo vệ khu vực này". Hoặc giữ nguyên rác trong câu dịch (trang 49).
- **Tên riêng và thuật ngữ sai hoặc không nhất quán.** Có khoảng 10 thuật ngữ, chi tiết trong `glossary.tsv`:

  | Tên gốc | Model dịch | Bản Việt quen thuộc |
  |---|---|---|
  | Eternal Heaven | Thiên Hằng | Trụ Thiên |
  | Primal Chaos | Hư Vô Nguyên Thủy | Hỗn Độn |
  | Dragon Monarch | Long Vương | Long Hoàng |
  | Dragon Queen | Long Vương (sai người) | — |
  | Cang Shitian | giữ nguyên | — |
  | Jasmine | giữ nguyên | — |

  Model **không tự biết** tên Việt quen thuộc, nên glossary là bắt buộc. Các mục trong glossary hiện đều là `auto`, cần người đọc xác nhận.
- Xưng hô lẫn lộn giữa "ngài" và "ngươi" trong cùng một cuộc đối thoại.

### Xóa chữ và chèn chữ
- **61/70 bóng nền đồng màu**: sạch. Đã soi tận mắt trang 2, 37, 49: chữ vừa bóng, đủ dấu, căn giữa đẹp.
- **9/70 bóng nằm trên nền tranh** dùng Telea. Có ít nhất 2 lỗi thấy rõ:
  - Trang 10: Telea bôi nhòe một bóng thoại có viền gradient, và chữ dịch đặt lệch xuống dưới.
  - Trang 43: Telea bôi nhòe phần chữ cách điệu.
- Watermark của site gốc và nhóm scan **được giữ nguyên trên ảnh**. Đây là chủ ý: chỉ không dịch chúng.

## Lỗi và bẫy đã gặp, đã sửa trong notebook

1. **Cổng 8080 đã bị Colab dùng.** llama-server không bind được và thoát ngay. Đổi sang cổng 8091.
2. **Vòng chờ health không kiểm tra tiến trình.** Server chết từ đầu nhưng cell vẫn chờ suốt 10 phút. Giờ vòng chờ kiểm tra `poll()` và có timeout 300 s.
3. **Bản llama.cpp CUDA dựng sẵn cần CUDA 12** (`libcudart.so.12`, `libcublas*.so.12`). Colab, driver 580, không có sẵn các thư viện này.
   - `libggml-cuda.so` không nạp được, và llama.cpp **âm thầm chạy trên CPU**, tốc độ khoảng 1 t/s.
   - Cách sửa: tải gói `cudart-llama-*-cuda-12.8` và thêm `/usr/lib64-nvidia` vào `LD_LIBRARY_PATH`.
4. **Log llama.cpp không in chữ "CUDA"** ở mức verbosity mặc định, nên không dùng log để kiểm tra GPU được. Hãy kiểm tra bằng `nvidia-smi memory.used` (> 5 GB) hoặc `llama-server --list-devices`.
5. **Colab MCP mất kết nối giữa chừng.** Khi nối lại, giao diện notebook hiện trống, nhưng kernel và `/content` vẫn còn nguyên. Hãy kiểm tra biến trong kernel trước khi chạy lại.
6. **`files.download()` lấy file từ Colab về máy local được**: file vào thư mục Downloads của trình duyệt.
7. ~~mgeko trả 55 ảnh cho Colab nhưng 38 ảnh cho máy local~~ **Đã đính chính:** nhận xét này sai, do lệnh `head -40` cắt bớt kết quả khi kiểm tra trên máy local.
   - Cùng một trang luôn có 56 thẻ `mgr-page`: 55 trang truyện cộng 1 banner `credits-mgeko.png`. Banner này có thứ tự thuộc tính khác.
   - Adapter bỏ qua banner credit.

## Hệ quả cho thiết kế (`docs/superpowers/specs/2026-12-18-manhua-translator-design.md`)

- **Nguồn thực tế là bản scan tiếng Anh**, không phải raw tiếng Trung. Thiết kế hiện chỉ tính tiếng Trung.
  - Cần quyết định có hỗ trợ cả hai nguồn không.
  - Nếu có, OCR và glossary phải theo ngôn ngữ nguồn: tên tiếng Anh/pinyin ánh xạ sang Hán-Việt, không chỉ chữ Hán.
- **Đầu ra: 1 file cho mỗi chương**, theo yêu cầu người dùng. HTML tự chứa đang dùng tốt.
  - Không dùng được ảnh JPG dài: dải 106k px vượt giới hạn 65.535 px của JPEG.
  - Phương án khác nếu cần: PDF hoặc CBZ.
- **Ưu tiên cải thiện**, theo mức ảnh hưởng:
  1. Glossary được nạp tự động.
  2. Bỏ qua (không dịch, không xóa) các bóng có OCR < 0.75. Hoặc gửi kèm điểm tin cậy cho LLM và cho phép trả về "không dịch".
  3. Chạy OCR trên GPU (onnxruntime-gpu) hoặc dùng detector riêng cho chữ truyện (comic-text-detector) để bắt được chữ cách điệu.
  4. Dùng LaMa thay cho Telea với chữ trên nền tranh.
  5. Gọi song song nhiều lô (`-np 4`).
- **Cache trên Drive** để không phải tải lại 9.9 GB mỗi phiên.

## Cập nhật: chạy bằng pipeline `mt` (Colab T4, 2026-12-18)

Lệnh: `mt translate <link chương 633>`, model Qwen3-14B Q4_K_M, OCR bằng onnxruntime-gpu.

| Bước | Spike | Pipeline `mt` |
|---|---|---|
| Tải 55 trang | — | 27.6 s |
| OCR | 206 s (CPU) | **29.8 s (CUDA)**, 70 bóng thoại, điểm OCR trung bình 0.971 |
| Nạp model | 68–102 s | 50 s |
| Dịch | 196 s, 78 bóng | **84 s**, 70 bóng, 3 lượt gọi, 3,831 token prompt + 1,510 token sinh, ~19 token/s |
| Xóa chữ, chèn chữ, xuất file | — | 4.5 s, file HTML 10.4 MB |
| **Tổng mỗi chương** (model đã nạp sẵn) | ~7–8 phút | **~2.5 phút** |

**Chất lượng:**
- Glossary bắt buộc được áp dụng đúng: Thương Thích Thiên, Trụ Thiên Thần Đế, Trụ Thiên Châu, Hỗn Độn, Bức tường Hỗn Độn, Long Hoàng, Long Hậu, Đông Thần Vực, Huyền Thần Đại Hội, Vân Triệt, Mạt Lỵ.
- 12/70 bóng có độ tin cậy OCR thấp. Pipeline bỏ qua các bóng này và giữ nguyên chữ tiếng Anh, nên không còn tình trạng model bịa nội dung.
  - Đổi lại, 17% số bóng không được dịch.
- Tên chưa có trong glossary bị dịch không nhất quán:
  - Wu Jike: chỗ giữ nguyên "Wu Jike", chỗ dịch thành "Vũ Cốc".
  - "Mr. Mu Yu" bị dịch thành "Chủ Mu Vũ".
  - Ancestral Punisher Sword bị dịch thành "Lệnh Thần Cổ kiếm".
  - Cần thêm các tên này vào glossary.
- Onnxruntime-gpu 1.32 in cảnh báo `No registered plugin EP device found for 'CUDAExecutionProvider'`, nhưng OCR vẫn nhanh gấp khoảng 7 lần. Nghĩa là GPU vẫn được dùng. Có thể bỏ qua cảnh báo này.

**Ước tính cho 100 chương** (dựa trên số đo trên):
- Khoảng 2.5 phút × 100 ≈ **4–4.5 giờ GPU**, cộng khoảng 5 phút cài đặt mỗi phiên.
- Khoảng 540k token.
- Output khoảng 1 GB.
