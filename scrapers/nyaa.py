import httpx
import xml.etree.ElementTree as ET
import urllib.parse
from typing import List, Dict, Any
from scrapers.eztv import extract_quality

DEFAULT_NYAA_DOMAINS = [
    "https://nyaa.net",
    "https://nyaa.media",
    "https://nyaa.si",
    "https://nyaa.land"
]

async def fetch_nyaa_streams(query: str, custom_domains_str: str = "") -> List[Dict[str, Any]]:
    """
    Tim kiem Anime tren Nyaa qua chuan RSS.
    Ho tro danh sach domain mirror tuy bien tu nguoi dung (vi du: nyaa.xyz).
    """
    streams = []
    if not query:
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
        domains = DEFAULT_NYAA_DOMAINS

    encoded_query = urllib.parse.quote(query)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)"
    }

    for domain in domains:
        url = f"{domain}/?page=rss&q={encoded_query}&c=1_2&f=0"
        try:
            async with httpx.AsyncClient(headers=headers, timeout=4.5, follow_redirects=True, verify=False) as client:
                res = await client.get(url)
                if res.status_code != 200:
                    continue
                
                root = ET.fromstring(res.content)
                items = root.findall('./channel/item')
                
                for item in items[:15]:
                    title_elem = item.find('title')
                    title = title_elem.text if title_elem is not None else ""
                    
                    info_hash = ""
                    seeds = 0
                    size = ""
                    
                    for child in item:
                        tag_lower = child.tag.lower()
                        if tag_lower.endswith('infohash') and child.text:
                            info_hash = child.text.strip().lower()
                        elif tag_lower.endswith('seeders') and child.text and child.text.isdigit():
                            seeds = int(child.text)
                        elif tag_lower.endswith('size') and child.text:
                            size = child.text.strip()
                    
                    if not info_hash:
                        continue
                    
                    quality = extract_quality(title)
                    
                    streams.append({
                        "name": f"Nyaa\n{quality.upper()}",
                        "title": f"{title}\n💾 {size} | 👤 {seeds} seeds",
                        "infoHash": info_hash,
                        "seeds": seeds,
                        "quality": quality,
                        "size": size
                    })
                    
                if streams:
                    break
        except Exception:
            continue
            
    return streams
