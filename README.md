---
title: Nuvio Free Torrents
emoji: 🎬
colorFrom: purple
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# ⚡ Nuvio Addon Generator

Ứng dụng web giúp bạn tự tạo và tùy biến Addon xem phim torrent P2P miễn phí 100% cho **Nuvio** và **Stremio**, tích hợp khả năng thêm nguồn torrent tùy ý và bộ lọc chất lượng thông minh.

---

## 🚀 Cách khởi động ứng dụng

### Cách 1: Click đúp chuột (Nhanh nhất)
Click đúp chuột vào file **`run.bat`** trong thư mục này.

### Cách 2: Bằng dòng lệnh (Terminal / PowerShell)
1. Mở PowerShell hoặc Command Prompt tại thư mục này.
2. Chạy lệnh:
   ```bash
   python main.py
   ```
3. Mở trình duyệt web truy cập: **`http://127.0.0.1:7000`**

---

## 🎯 Hướng dẫn sử dụng

### 1. Tùy biến cấu hình
* **Tên Addon**: Đặt tên hiển thị theo ý thích trong Nuvio.
* **Bộ lọc chất lượng**: Chọn hiển thị 4K, 1080p, 720p hoặc loại trừ bản quay rạp (CAM/TS).
* **Ngưỡng Seeder tối thiểu**: Ẩn các torrent có ít người chia sẻ để xem mượt mà hơn.
* **Sắp xếp**: Ưu tiên theo số lượng Seeder hoặc Độ phân giải cao nhất.

### 2. Quản lý nguồn Torrent
* **Nguồn mặc định**: Bật/tắt nhanh YTS (phim lẻ), EZTV (phim bộ), Nyaa (Anime).
* **Nguồn tùy chỉnh (Custom Sources)**:
  * Nhấn nút **"+ Thêm Nguồn Tùy Chỉnh"**.
  * Hỗ trợ chuẩn **Torznab XML** (từ Prowlarr, Jackett, các private/public tracker).
  * Hỗ trợ chuẩn **JSON API** trả về danh sách torrent kèm `infoHash`.
  * Các biến URL hỗ trợ:
    * `{imdb}` : IMDb ID đầy đủ (ví dụ: `tt1375666`)
    * `{imdb_num}` : IMDb ID chỉ gồm số (ví dụ: `1375666`)
    * `{season}` : Số mùa
    * `{episode}` : Số tập
    * `{query}` : Tên phim

### 3. Cài đặt vào Nuvio
1. Bấm nút **"📋 Sao chép"** tại ô link Manifest dưới cùng trang web.
2. Mở ứng dụng **Nuvio** (hoặc Stremio).
3. Vào **Cài đặt (Settings)** ➔ **Addons** ➔ **Add Addon**.
4. Dán link vừa sao chép và nhấn **Enter / Install**.

---

## 🛠️ Cấu trúc dự án

```text
├── config_parser.py     # Xử lý mã hóa / giải mã cấu hình URL-safe
├── main.py              # Server FastAPI chính (Web UI + Stream API)
├── requirements.txt     # Các thư viện phụ thuộc
├── run.bat              # Script khởi chạy 1-click trên Windows
├── scrapers/            # Các module tìm kiếm torrent
│   ├── eztv.py          # Scraper phim bộ (EZTV API)
│   ├── nyaa.py          # Scraper Anime (Nyaa RSS XML)
│   ├── yts.py           # Scraper phim lẻ (YTS API)
│   └── custom.py        # Xử lý nguồn Torznab và JSON API do người dùng nhập
├── static/              # CSS và Javascript giao diện Web
│   ├── app.js
│   └── style.css
└── templates/           # Giao diện HTML
    └── index.html
```
