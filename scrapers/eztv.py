import httpx
import re
from typing import List, Dict, Any

DEFAULT_EZTV_DOMAINS = [
    "https://eztvx.to",
    "https://eztv.re",
    "https://eztv.wf",
    "https://eztv1.unblockit.download"
]

def extract_quality(title: str) -> str:
    """Trich xuat do phan giai tu tieu de torrent."""
    t_lower = title.lower()
    if "2160p" in t_lower or "4k" in t_lower:
        return "4k"
    if "1080p" in t_lower:
        return "1080p"
    if "720p" in t_lower:
        return "720p"
    if "480p" in t_lower:
        return "480p"
    if "cam" in t_lower or "ts" in t_lower or "hdcam" in t_lower:
        return "cam"
    return "720p"

def format_size(size_bytes: int) -> str:
    """Format kich thuoc byte sang MB/GB."""
    if not size_bytes or size_bytes <= 0:
        return ""
    if size_bytes >= 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"

async def fetch_eztv_streams(imdb_id: str, season: int, episode: int, custom_domains_str: str = "") -> List[Dict[str, Any]]:
    """
    Tim kiem stream phim bo tren EZTV bang IMDb ID, Season va Episode.
    Ho tro danh sach domain tuy bien do nguoi dung cau hinh.
    """
    streams = []
    imdb_numeric = imdb_id.replace("tt", "")
    
    domains = []
    if custom_domains_str:
        for d in custom_domains_str.split(","):
            d = d.strip().rstrip("/")
            if d:
                if not d.startswith("http://") and not d.startswith("https://"):
                    d = f"https://{d}"
                domains.append(d)
    if not domains:
        domains = DEFAULT_EZTV_DOMAINS

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for domain in domains:
        url = f"{domain}/api/get-torrents?imdb_id={imdb_numeric}"
        try:
            async with httpx.AsyncClient(headers=headers, timeout=4.0, follow_redirects=True, verify=False) as client:
                res = await client.get(url)
                if res.status_code != 200:
                    continue
                
                data = res.json()
                torrents = data.get("torrents", [])
                
                for t in torrents:
                    t_season = int(t.get("season", -1))
                    t_episode = int(t.get("episode", -1))
                    
                    if t_season == season and t_episode == episode:
                        info_hash = t.get("hash", "").lower()
                        if not info_hash:
                            continue
                        
                        title = t.get("title", "") or t.get("filename", "")
                        quality = extract_quality(title)
                        seeds = int(t.get("seeds", 0))
                        size_bytes = int(t.get("size_bytes", 0))
                        size_str = format_size(size_bytes)
                        
                        streams.append({
                            "name": f"EZTV\n{quality.upper()}",
                            "title": f"{title}\n💾 {size_str} | 👤 {seeds} seeds",
                            "infoHash": info_hash,
                            "seeds": seeds,
                            "quality": quality,
                            "size": size_str
                        })
                
                if streams:
                    break
        except Exception:
            continue
            
    return streams
