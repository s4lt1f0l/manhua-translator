# Manhua Translator — Design

Ngày: 2026-12-18

## 1. Mục đích

Công cụ dòng lệnh dịch manhua raw tiếng Trung sang tiếng Việt **để đọc riêng**.
Người dùng đưa link trang truyện cùng chương hoặc khoảng chương. Công cụ tự tải ảnh, nhận diện chữ, dịch, xóa chữ gốc và chèn chữ Việt.

Mọi model (OCR, dịch, inpaint) đều tự host, trên máy cá nhân hoặc Colab.
**Không gọi API bên ngoài** cho OCR hay dịch.

Chất lượng cần "đọc ổn": dịch đúng nghĩa, tên riêng nhất quán, chữ vừa bóng thoại, nền xóa tương đối sạch.
Không cần đẹp như bản scanlation.

## 2. Goals

- Có các lệnh sau:
  - `mt list <url>`: in danh sách chương (số chương, tiêu đề).
  - `mt translate <url> --chap 120` hoặc `--chap 120-135`: tải, dịch và xuất ảnh.
  - `mt render <thư mục chương>`: vẽ lại chữ sau khi người dùng sửa bản dịch trong JSON. Lệnh này không OCR hay dịch lại.
- Tên nhân vật, địa danh và chiêu thức dùng **âm Hán-Việt** và nhất quán qua các chương, nhờ glossary riêng cho từng bộ truyện.
- Cùng một codebase chạy được ở hai nơi:
  - **Laptop**: Core Ultra 7 155H, Intel Arc iGPU, NPU, 32GB RAM, **không có NVIDIA/CUDA**, Windows 11, Python 3.12.
  - **Google Colab** với GPU T4 CUDA.
- Chạy lại được giữa chừng (resume):
  - Mỗi bước lưu kết quả trung gian.
  - Chạy lại thì bỏ qua bước và chương đã xong.
  - Muốn chạy lại từ đầu thì dùng `--force`.
- Có thể dùng thư mục ảnh hoặc file `.cbz` có sẵn làm đầu vào: `mt translate <thư mục|file.cbz>`.
  Lệnh này bỏ qua bước tải. Nhờ vậy pipeline được build và test trước khi có adapter.
  *(Quyết định của builder.)*
- Tải và dịch là hai lệnh tách được:
  - `mt fetch <url> --chap ...` chỉ tải ảnh về `work/`;
  - `mt translate` dùng lại ảnh đã tải nếu có.
  - Nếu site chặn IP Colab: tải trên laptop, đẩy `work/` lên Drive, rồi dịch trên Colab.
  *(Quyết định của builder.)*
- Tốc độ là **mục tiêu mềm**, chất lượng ưu tiên hơn.
  - Đo theo **chương điển hình** (khoảng 30–60 bóng thoại):
    - laptop ≤ 20 phút/chương;
    - Colab ≤ 3 phút/chương.
  - Laptop chậm hơn mục tiêu thì vẫn giữ model 7B. Muốn dịch nhanh nhiều chương thì dùng Colab.
  *(Quyết định của builder. Người dùng đã nói "chất lượng vẫn ổn" và chọn C.)*

## 3. Non-goals (v1)

- GUI hoặc editor chỉnh tay từng bóng thoại.
- Typeset đẹp cấp scanlation.
- Dịch SFX (chữ hiệu ứng vẽ tay ngoài bóng thoại). v1 để nguyên các chữ này.
- Ngôn ngữ nguồn khác tiếng Trung.
- Đăng hoặc chia sẻ bản dịch.

## 4. Anti-goals (làm vậy là hỏng, dù chạy được)

- Gọi API dịch hoặc OCR bên ngoài, kể cả "tạm thời" hay làm fallback.
- Vượt paywall, đăng nhập, DRM hay chương trả phí. Chỉ lấy chương đọc miễn phí công khai.
  - **Được làm:** những gì một trình duyệt bình thường, không đăng nhập, vẫn làm để hiển thị chương miễn phí. Gồm:
    - chạy JS của trang;
    - giải mã danh sách ảnh đã pack/encode;
    - ghép lại ảnh bị xáo thành ô (tile);
    - dùng headless browser (Playwright) nếu trang bắt buộc phải chạy JS.
  - **Không làm:**
    - chương khóa hoặc trả phí;
    - bất cứ thứ gì cần tài khoản;
    - giải captcha;
    - giả mạo token hay phiên đăng nhập.
  *(Quyết định của builder.)*
- Pipeline chỉ chạy được trên Colab.
- Tên riêng mỗi trang dịch một kiểu.

## 5. Ràng buộc

- Mạng chỉ dùng cho hai việc:
  - tải chương từ trang truyện;
  - tải model lần đầu.
- Model cache ở hai nơi:
  - laptop: `%LOCALAPPDATA%/mt/models`;
  - Colab: Google Drive, để khỏi tải lại mỗi phiên.
- Gọi `llama-server` qua `localhost` vẫn tính là local, vì nó là tiến trình trên cùng máy.
- Tải chương phải lịch sự với trang truyện: rate limit (mặc định 1 request/giây), retry có backoff, header Referer/User-Agent như trình duyệt thường.

## 6. Approaches đã cân nhắc

| | Cách | Được | Mất |
|---|---|---|---|
| A | Chạy hết trên laptop | Offline, ảnh không rời máy, lúc nào cũng dùng được | Chậm, chỉ dùng được model 7B |
| B | Chạy hết trên Colab | Nhanh, dùng được model 14B | Phiên hết giờ, có quota, cần mạng, phụ thuộc notebook |
| **C** | **Một codebase chạy cả hai nơi** | Laptop là nơi chạy chính; Colab dùng để benchmark model và dịch nhiều chương một lúc | Phải cài đặt cho 2 môi trường |

**Người dùng chọn C.**
Lý do: yêu cầu ban đầu là "chạy local". Colab chỉ để tăng tốc và để chọn model dựa trên dữ liệu thật.

## 7. Kiến trúc

Pipeline gồm nhiều stage. Mỗi stage có interface cố định và backend thay được:

```
source → preprocess → detect → ocr → translate → inpaint → typeset → output
```

### 7.1 Source adapters (`mt/sources/<site>.py`)

- Interface:
  - `match(url) -> bool`
  - `list_chapters(url) -> list[Chapter]`
  - `fetch_pages(chapter) -> list[bytes]`
- Registry tự chọn adapter theo domain. URL không có adapter nào khớp thì báo lỗi rõ ràng, kèm danh sách site được hỗ trợ.
- `Chapter` gồm:
  - `index`: thứ tự trong danh sách, đếm từ 1;
  - `number`: số parse từ tiêu đề kiểu `第120话`, có thể `None`;
  - `title`, `url`.
- `--chap` khớp theo `number`. Nếu chương không có `number` thì dùng `index`.
- Chương ngoại truyện hay số lẻ như 120.5: `--chap 120-121` lấy mọi chương có `number` nằm trong khoảng đó.
- Lỗi tải hoặc chương bị khóa: bỏ qua chương đó, ghi cảnh báo, chạy tiếp các chương còn lại.
- **Site cho adapter đầu tiên: chờ người dùng gửi link.**
  Mỗi site có cấu trúc riêng: link ảnh có thể bị mã hóa, có thể bị chặn bot. Phải khảo sát trang thật trước khi viết adapter.

### 7.2 Preprocess: ảnh cuộn dọc

Manhua thường chia một chương thành nhiều ảnh dài, và đường cắt có thể chạy ngang qua bóng thoại. Cách xử lý:

1. Ghép các trang thành một dải liên tục.
2. Cắt dải thành các cửa sổ cao khoảng 1.5× chiều rộng, các cửa sổ chồng lên nhau khoảng 20%.
3. Detect trên từng cửa sổ.
4. Gộp các box trùng nhau ở vùng chồng lấn.
5. Xử lý xong, cắt dải lại đúng ranh giới trang gốc khi xuất.

### 7.3 Detect

- Dùng **comic-text-detector** (ONNX). Kết quả là các text block kèm mask chữ.
- Mask lấy luôn từ detector, dùng cho bước inpaint.

### 7.4 OCR

- Dùng **PP-OCRv5** (giản thể và phồn thể) qua RapidOCR, chạy trên ONNX Runtime hoặc OpenVINO.
- Chữ dọc nhận biết theo tỉ lệ khung: block cao hơn rộng đáng kể thì xoay trước khi OCR.
- Mỗi block lưu text, confidence và bbox.
- Block có confidence thấp hoặc chỉ chứa ký tự rác/dấu câu thì bỏ, không dịch.

### 7.5 Dịch

- Model LLM chạy qua **llama.cpp** (`llama-server`):
  - laptop: build Vulkan, chạy trên Arc;
  - Colab: build CUDA.
  - Code gọi endpoint OpenAI-compatible trên `localhost`.
- Đơn vị dịch là **một lô block theo thứ tự đọc**, không phải một ảnh gốc, vì một ảnh gốc có thể chứa 3 hoặc 60 bóng thoại.
  - Cách chia lô:
    - đi theo thứ tự đọc trên dải ghép (từ trên xuống, từ phải sang trái trong cùng một hàng);
    - mỗi lô ≤ 25 block, và không cắt ngang giữa một cửa sổ preprocess.
  - "Trang trước" trong các điểm dưới đây nghĩa là lô trước.
  *(Quyết định của builder.)*
  - Gửi tất cả block của lô dưới dạng danh sách đánh số.
  - Yêu cầu model trả về JSON `{id: bản dịch}`.
  - JSON lỗi hoặc thiếu id thì retry tối đa 2 lần, sau đó dịch riêng từng block.
- Ngữ cảnh gửi kèm mỗi lượt:
  - các mục glossary có xuất hiện trong trang;
  - khoảng 20 dòng bản dịch gần nhất của trang trước.
- Văn phong: hội thoại tự nhiên.
  - Xưng hô theo bối cảnh (ta/ngươi cho truyện cổ trang, tôi/cậu cho hiện đại).
  - Mỗi bộ truyện có một dòng "style" trong config.
- **Glossary** (`series/<slug>/glossary.tsv`, có thể sửa bằng tay):
  - Mỗi dòng có dạng `原文<TAB>Hán-Việt<TAB>nguồn`, trong đó nguồn là `auto` hoặc `user`.
  - Trước khi dịch mỗi chương, LLM liệt kê tên riêng mới (người, địa danh, môn phái, chiêu thức).
  - Tên mới được chuyển âm bằng **từ điển Hán-Việt theo từng chữ** (dữ liệu mở, đóng gói kèm). Ví dụ: 萧炎 → Tiêu Viêm.
  - Kết quả ghi vào glossary với nguồn `auto`.
  - Mục `user` không bao giờ bị ghi đè.
- Model:
  - Bắt đầu với dòng Qwen instruct, vì Qwen giỏi tiếng Trung.
  - Ứng viên: bản ~7B Q4_K_M cho laptop, bản ~14B cho Colab.
  - Chọn bản cuối cùng **sau benchmark** (mục 9), không chốt trước.

### 7.6 Inpaint

- Bóng thoại nền gần như đồng màu: tô bằng màu nền. Tức là nếu viền quanh mask có độ lệch chuẩn màu thấp thì fill màu trung vị. Cách này nhanh và đủ sạch cho phần lớn bóng thoại manhua.
- Các trường hợp còn lại dùng **LaMa** (ONNX) trên crop quanh block, không chạy trên cả trang.

### 7.7 Typeset

- Dùng Pillow. Font open-license, hỗ trợ đủ dấu tiếng Việt. Builder tự chọn, gợi ý: Patrick Hand, Be Vietnam Pro.
- Vùng đặt chữ = bbox của block gốc, nới ra trong giới hạn bóng thoại nếu xác định được.
- Tìm cỡ chữ lớn nhất vừa vùng bằng binary search, ngắt dòng theo từ, căn giữa.
- Chữ nằm trên nền tranh (không phải bóng thoại đồng màu) thì thêm viền (stroke) tương phản.

### 7.8 Output và thư mục làm việc

```
work/<series-slug>/<chap>/
  raw/001.jpg ...          # ảnh tải về
  detect.json  ocr.json  trans.json   # kết quả từng stage (cache/resume)
  out/001.jpg ...          # ảnh đã dịch
series/<series-slug>/
  glossary.tsv  config.toml   # style, model override
```

- `trans.json` là file người dùng sửa bằng tay.
- `mt render` đọc `trans.json` rồi chạy lại inpaint và typeset.
- Tùy chọn `--cbz` đóng gói thêm một file `.cbz` cho mỗi chương.

### 7.9 Thiết bị

Tùy chọn `--device auto|cpu|gpu`:

| | ONNX Runtime | llama.cpp |
|---|---|---|
| Laptop | provider OpenVINO (GPU Arc). Lỗi thì rơi về CPU. | Vulkan |
| Colab | CUDA | CUDA |

Các backend được giấu sau một lớp `Device`/`Runtime` mỏng. Stage code không biết mình đang chạy ở đâu.

### 7.10 Colab

- Notebook `colab/mt.ipynb` làm các việc sau:
  1. Mount Drive.
  2. Cài package.
  3. Tải model vào Drive nếu chưa có.
  4. Chạy `mt translate`.
  5. Ghi kết quả ra Drive.
- Trong lúc phát triển, Claude điều khiển notebook qua Colab MCP để benchmark.
- Cách đưa code lên Colab: **builder tự quyết**, chọn cách đơn giản nhất chạy được. Ví dụ: zip lên Drive rồi `pip install`, hoặc ghi file qua MCP.

## 8. Testing

- Unit test:
  - Adapter: dùng HTML/JSON ghi sẵn làm fixture, không gọi mạng khi test.
  - Parse số chương.
  - Gộp box ở vùng chồng lấn.
  - Chuyển âm Hán-Việt.
  - Parse JSON trả về từ LLM, kèm retry.
  - Thuật toán fit chữ.
- Integration test: chạy 1 trang mẫu qua toàn bộ pipeline với model thật, đánh dấu `slow`.

## 9. Benchmark chọn model

- Bộ mẫu: 2 chương thật từ site đầu tiên.
- Chạy trên Colab: so sánh các ứng viên 7B và 14B về chất lượng dịch, cùng prompt và glossary.
- Đo tốc độ của bản 7B trên laptop.
- Người dùng đọc output song song rồi chọn. Mặc định ghi vào config.

## 10. Còn mở

- **Site truyện cho adapter đầu tiên**: chờ người dùng gửi link (người dùng quyết).
  - Pipeline (từ preprocess đến output) không phụ thuộc vào site, vì đã có đầu vào là thư mục ảnh. Phần này build được trước.
  - Adapter và benchmark (mục 9) làm sau khi có link.
  - Có cần Playwright hay bước ghép tile hay không: quyết định sau khi khảo sát site.
- Phiên bản model cụ thể: chốt sau benchmark.
- Font, ngưỡng confidence OCR, kích thước cửa sổ preprocess: builder tự quyết rồi tinh chỉnh trên dữ liệu thật.
