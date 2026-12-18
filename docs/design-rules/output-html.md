# Quy tắc thiết kế: file output của mỗi chương

Ngày quyết định: 2026-12-18. Người đọc chọn đọc **trên trình duyệt**.
Code thực hiện: `mt/export.py` (`write_html`). Test kiểm tra: `tests/test_render_pipeline.py`.

## 1. Định dạng

- **R1. Mỗi chương là 1 file HTML tự chứa.**
  - Ảnh các trang được nhúng base64 vào thẻ `<img>`.
  - Không tham chiếu tài nguyên bên ngoài: không CDN, không font web, không file ảnh rời.
  - Mở offline được, bằng mọi trình duyệt, trên cả máy tính và điện thoại.
- **R2. Tên file là `{series-slug}_ch{label}_vi.html`.** Ví dụ: `against-the-gods_ch633_vi.html`, `..._ch560.5_vi.html`.
- **R3. Không ghép cả chương thành 1 ảnh dài.**
  - Một chương dài khoảng 106.000 px.
  - JPEG chỉ cao tối đa 65.535 px, WebP tối đa 16.383 px.
  - PNG thì không giới hạn, nhưng file quá 100 MB, điện thoại mở rất chậm hoặc bị treo.
- **R4. Ghi file nguyên tử.** Ghi ra `*.tmp` trước, xong mới đổi tên thành file thật. Nhờ vậy chạy hỏng giữa chừng cũng không để lại file HTML dở dang.

Các định dạng đã cân nhắc và bỏ, vì người đọc dùng trình duyệt chứ không dùng app đọc truyện:
- **CBZ:** cần app như Mihon hoặc Perfect Viewer.
- **PDF:** cuộn có khe giữa các trang, và mỗi trang giới hạn khoảng 200 inch.
- **EPUB:** hiển thị truyện tranh kém.

Nếu sau này cần thì thêm `--format cbz|pdf` và giữ HTML làm mặc định.

## 2. Ảnh nhúng

- **R5. Mặc định WebP, chất lượng 80** (`Settings.image_format="webp"`, `image_quality=80`).
  - Đo trên 55 trang thật của chương 633:

    | Định dạng | Kích thước ảnh | Sau base64 | Thời gian nén |
    |---|---|---|---|
    | JPEG q85 | 7.7 MB | 10.3 MB | 0.4 s |
    | **WebP q80** | **6.3 MB** | **8.3 MB** | 8.4 s |
    | WebP q85 | 7.3 MB | 9.8 MB | 8.7 s |

  - Nhẹ hơn khoảng 20%, đổi lại mỗi chương nén lâu hơn khoảng 9 giây. Chấp nhận được.
- **R6. Trang cao hơn 16.383 px thì dùng JPEG cho riêng trang đó.** Lý do là giới hạn của WebP. Các trang khác vẫn là WebP.
- **R7. Chỉ nén một lần, từ ảnh đã chèn chữ.**
  - Không nén lại từ một file output cũ, vì nén lần hai làm giảm chất lượng.
  - Muốn xuất lại thì dùng `mt render work/<series>/<chapter>`.
- **R8. Mỗi `<img>` có `decoding="async"` và `alt` là số trang.** Ảnh giải mã ngầm nên cuộn mượt hơn trên điện thoại.
- **R9. Ranh giới giữa các trang giữ đúng như ảnh gốc.**
  - Pipeline chèn chữ trên cả dải ảnh dài, rồi cắt lại theo mép các trang gốc.
  - HTML hiển thị các ảnh liền nhau, không có khe, nên bóng thoại nằm vắt qua mép trang vẫn liền mạch.

## 3. Trải nghiệm đọc

- **R10. Bố cục:**
  - nền tối `#111`;
  - cột ảnh rộng tối đa 800 px, nằm giữa màn hình, ảnh giãn 100% chiều rộng của cột;
  - tiêu đề ở đầu trang, dòng "Hết chương" ở cuối.
- **R11. Nhớ vị trí đang đọc.**
  - Lưu tỉ lệ đã cuộn (0 đến 1) vào `localStorage`, khóa là `mt-pos:<tiêu đề chương>`.
  - Ghi sau khi ngừng cuộn 300 ms.
  - Khi mở lại, sau sự kiện `load`, cuộn về đúng vị trí. Bỏ qua nếu vị trí dưới 1% hoặc trên 99%.
  - Nếu `localStorage` bị chặn thì bỏ qua lặng lẽ, không báo lỗi.
- **R12. Thanh tiến độ** cao 3 px, cố định ở mép trên, rộng theo tỉ lệ đã cuộn.
- **R13. Nút ▲** cố định ở góc dưới bên phải, bấm để lên đầu chương.
- **R14. Không thêm thư viện JS và không gửi gì ra mạng.** Script nằm ngay trong file, chỉ dùng API có sẵn của trình duyệt.

## 4. An toàn

- **R15. Tiêu đề được escape:**
  - trong HTML (`<title>`, `<h1>`): dùng `html.escape`;
  - trong script: dùng `json.dumps`, sau đó thay `<` bằng `\u003c`, để tiêu đề không thể đóng thẻ `</script>` sớm.

## Khi sửa `mt/export.py`

- Giữ đúng các quy tắc trên. Nếu đổi quy tắc nào thì sửa file này trước, ghi lý do và số đo.
- Chạy `.venv/Scripts/python -m pytest -q`.
- Nếu có sửa script trong trang thì kiểm tra cú pháp bằng `node --check`.
- Rebuild `dist/manhua-translator.zip` trước khi chạy trên Colab.
