import httpx
import re
import urllib.parse
from typing import List, Dict, Any
from scrapers.eztv import extract_quality, format_size

DEFAULT_TPB_DOMAINS = [
    "https://apibay.org",
    "https://thepiratebay.zone",
    "https://pirate-proxy.mov",
    "https://tpb.party",
    "https://pirateproxy.live"
]

def clean_title(title: str) -> str:
    """Loại bỏ ký tự đặc biệt, dấu hai chấm để tìm kiếm chính xác trên TPB."""
    if not title:
        return ""
    clean = re.sub(r"[:\-\'\,\.\!\?\_]+", " ", title)
    return " ".join(clean.split())

def parse_html_table(html_text: str) -> List[Dict[str, Any]]:
    """Phân tích HTML từ các trang mirror của ThePirateBay."""
    streams = []
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html_text, re.DOTALL)
    for row in rows:
        mag_match = re.search(r'href=[\"\'](magnet:\?xt=urn:btih:([a-fA-F0-9]{40})[^\'\"]*)', row)
        if not mag_match:
            continue
        info_hash = mag_match.group(2).lower()

        name_match = re.search(r'class=[\"\']detLink[\"\'][^>]*>([^<]+)</a>', row)
        if not name_match:
            name_match = re.search(r'<a href=[\"\']/description\.php\?id=\d+[\"\'][^>]*>([^<]+)</a>', row)
        name = name_match.group(1).strip() if name_match else "Torrent"

        tds = re.findall(r'<td[^>]*>(.*?)</td>', row, re.DOTALL)
        seeds = 0
        if len(tds) >= 2:
            clean_s = re.sub(r'<[^>]+>', '', tds[-2]).strip()
            if clean_s.isdigit():
                seeds = int(clean_s)

        size_match = re.search(r'Size\s+([0-9\.]+\s+[KMGTP]i?B)', row, re.IGNORECASE)
        size_str = size_match.group(1) if size_match else "N/A"
        quality = extract_quality(name)

        streams.append({
            "name": f"TPB\n{quality.upper()}",
            "title": f"{name}\n💾 {size_str} | 👤 {seeds} seeds",
            "infoHash": info_hash,
            "seeds": seeds,
            "quality": quality,
            "size": size_str
        })
    return streams

async def fetch_tpb_from_domain(client: httpx.AsyncClient, domain: str, query: str) -> List[Dict[str, Any]]:
    """Thử lấy torrent từ domain bằng cả API JSON và cào Web HTML."""
    encoded_q = urllib.parse.quote(query)
    streams = []

    # 1. Thử gọi API endpoint q.php (chuẩn của apibay.org và pirate-proxy.mov)
    api_url = f"{domain}/q.php?q={encoded_q}"
    try:
        res = await client.get(api_url)
        if res.status_code == 200:
            try:
                items = res.json()
                if isinstance(items, list) and len(items) > 0 and items[0].get("name") != "No results returned":
                    for item in items[:15]:
                        name = item.get("name", "Torrent")
                        info_hash = item.get("info_hash", "").lower()
                        if not info_hash:
                            continue
                        seeds = int(item.get("seeders", 0))
                        size_bytes = int(item.get("size", 0))
                        size_str = format_size(size_bytes)
                        quality = extract_quality(name)

                        streams.append({
                            "name": f"TPB\n{quality.upper()}",
                            "title": f"{name}\n💾 {size_str} | 👤 {seeds} seeds",
                            "infoHash": info_hash,
                            "seeds": seeds,
                            "quality": quality,
                            "size": size_str
                        })
                    if streams:
                        return streams
            except Exception:
                pass
    except Exception:
        pass

    # 2. Nếu API không có kết quả hoặc không hỗ trợ, cào qua HTML Search (dành cho mirror thepiratebay.zone, tpb.party...)
    html_url = f"{domain}/search/{encoded_q}/1/99/0"
    try:
        res = await client.get(html_url)
        if res.status_code == 200 and "magnet:?" in res.text:
            parsed = parse_html_table(res.text)
            if parsed:
                return parsed[:15]
    except Exception:
        pass

    return []

async def fetch_tpb_streams(query_or_imdb: str, custom_domains_str: str = "", season: int = None, episode: int = None, title: str = "") -> List[Dict[str, Any]]:
    """
    Tìm kiếm torrent trên ThePirateBay bằng IMDb ID hoặc Tên Phim.
    Tự động dự phòng: Nếu tìm bằng IMDb ID không có (như các phim mới Dune 2, Parasite...), 
    hệ thống sẽ tự chuyển sang tìm bằng Tên Phim chuẩn hóa.
    """
    if not query_or_imdb and not title:
        return []

    domains = []
    if custom_domains_str:
        for d in custom_domains_str.split(","):
            d = d.strip().rstrip("/")
            if d:
                if not d.startswith("http://") and not d.startswith("https://"):
                    d = f"https://{d}"
                domains.append(d)
    if not domains:
        domains = DEFAULT_TPB_DOMAINS

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    # Chuẩn bị các từ khóa tìm kiếm
    queries_to_try = []

    # Nếu là Series / TV Show
    if season is not None and episode is not None:
        base_name = clean_title(title or query_or_imdb)
        queries_to_try.append(f"{base_name} S{season:02d}E{episode:02d}")
    else:
        # Nếu là Phim Lẻ:
        # Ưu tiên 1: IMDb ID (nếu có)
        if query_or_imdb and query_or_imdb.startswith("tt"):
            queries_to_try.append(query_or_imdb)
        
        # Ưu tiên 2: Tên Phim đã chuẩn hóa (rất quan trọng khi apibay không map được IMDb ID)
        t_clean = clean_title(title or (query_or_imdb if not query_or_imdb.startswith("tt") else ""))
        if t_clean and t_clean not in queries_to_try:
            queries_to_try.append(t_clean)

    async with httpx.AsyncClient(headers=headers, timeout=5.0, follow_redirects=True, verify=False) as client:
        for q in queries_to_try:
            for domain in domains:
                streams = await fetch_tpb_from_domain(client, domain, q)
                if streams:
                    return streams

    return []
