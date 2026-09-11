import httpx
from typing import List, Dict, Any

DEFAULT_YTS_DOMAINS = [
    "https://yts.lt",
    "https://yts.am",
    "https://yts.bz",
    "https://yts.mx"
]

async def fetch_yts_streams(query_term: str, custom_domains_str: str = "") -> List[Dict[str, Any]]:
    """
    Tim kiem stream phim le tren YTS bang IMDb ID hoac tieu de.
    Ho tro danh sach domain mirror tuy bien tu nguoi dung.
    """
    streams = []
    if not query_term:
        return streams

    # Phan tach danh sach domain neu nguoi dung nhap vao
    domains = []
    if custom_domains_str:
        for d in custom_domains_str.split(","):
            d = d.strip().rstrip("/")
            if d:
                if not d.startswith("http://") and not d.startswith("https://"):
                    d = f"https://{d}"
                domains.append(d)
                
    if not domains:
        domains = DEFAULT_YTS_DOMAINS

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for domain in domains:
        url = f"{domain}/api/v2/list_movies.json?query_term={query_term}"
        try:
            async with httpx.AsyncClient(headers=headers, timeout=4.0, follow_redirects=True, verify=False) as client:
                res = await client.get(url)
                if res.status_code != 200:
                    continue
                
                content_type = res.headers.get("content-type", "")
                if "application/json" not in content_type:
                    continue

                data = res.json()
                movies = data.get("data", {}).get("movies", [])
                if not movies or "torrents" not in movies[0]:
                    continue
                
                movie = movies[0]
                title = movie.get("title", "Movie")
                year = movie.get("year", "")
                
                for t in movie.get("torrents", []):
                    quality = t.get("quality", "HD")
                    t_type = t.get("type", "bluray").upper()
                    size = t.get("size", "")
                    seeds = int(t.get("seeds", 0))
                    info_hash = t.get("hash", "").lower()
                    
                    if not info_hash:
                        continue
                    
                    streams.append({
                        "name": f"YTS\n{quality}",
                        "title": f"{title} ({year}) [{quality}] [{t_type}]\n💾 {size} | 👤 {seeds} seeds",
                        "infoHash": info_hash,
                        "seeds": seeds,
                        "quality": quality.lower(),
                        "size": size
                    })
                
                if streams:
                    break
        except Exception:
            continue
            
    return streams
