import httpx
import re
import xml.etree.ElementTree as ET
import urllib.parse
from typing import List, Dict, Any
from scrapers.eztv import extract_quality, format_size

def extract_hash_from_magnet(magnet_uri: str) -> str:
    """Trich xuat 40 ky tu SHA-1 infoHash tu magnet URI."""
    if not magnet_uri:
        return ""
    match = re.search(r"urn:btih:([a-fA-F0-9]{40})", magnet_uri, re.IGNORECASE)
    if match:
        return match.group(1).lower()
    return ""

async def fetch_custom_source(source: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Truy van nguon torrent tuy chinh do nguoi dung cau hinh.
    Ho tro:
    - Torznab / Newznab XML (Jackett, Prowlarr)
    - Custom JSON API
    - Generic Torrent RSS
    """
    streams = []
    name = source.get("name", "Custom")
    url_template = source.get("url", "")
    source_type = source.get("type", "torznab").lower()
    
    if not url_template:
        return streams
    
    # Thay the cac tham so trong URL template
    imdb_id = params.get("imdb_id", "")
    imdb_numeric = imdb_id.replace("tt", "")
    season = str(params.get("season", ""))
    episode = str(params.get("episode", ""))
    query = params.get("query", "")
    icon = source.get("icon", "🌐")
    
    req_url = url_template.replace("{imdb}", imdb_id)
    req_url = req_url.replace("{imdb_num}", imdb_numeric)
    req_url = req_url.replace("{season}", season)
    req_url = req_url.replace("{episode}", episode)
    req_url = req_url.replace("{query}", urllib.parse.quote(query))

    # Tu dong xu ly neu nguoi dung nhap domain Nyaa / Sukebei / Torrent RSS ma chua co query param
    if query and "{query}" not in url_template and "{imdb}" not in url_template:
        if "nyaa" in req_url or "sukebei" in req_url:
            separator = "&" if "?" in req_url else "?"
            if "page=rss" not in req_url:
                req_url = f"{req_url.rstrip('/')}{separator}page=rss&q={urllib.parse.quote(query)}"
            else:
                req_url = f"{req_url}&q={urllib.parse.quote(query)}"
        elif "api" not in req_url:
            separator = "&" if "?" in req_url else "?"
            req_url = f"{req_url}{separator}q={urllib.parse.quote(query)}"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) NuvioAddon/1.0"
    }
    
    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0, follow_redirects=True, verify=False) as client:
            res = await client.get(req_url)
            if res.status_code != 200:
                return streams
            
            # 1. Xu ly dang JSON
            if source_type == "json" or "application/json" in res.headers.get("content-type", ""):
                try:
                    data = res.json()
                    items = data if isinstance(data, list) else (
                        data.get("torrents") or data.get("results") or data.get("data") or []
                    )
                    
                    for item in items[:15]:
                        if not isinstance(item, dict):
                            continue
                        
                        info_hash = item.get("hash") or item.get("infoHash") or item.get("info_hash") or ""
                        if not info_hash and "magnet" in item:
                            info_hash = extract_hash_from_magnet(item["magnet"])
                            
                        if not info_hash:
                            continue
                            
                        title = item.get("title") or item.get("name") or "Torrent Stream"
                        seeds = int(item.get("seeds") or item.get("seeders") or 0)
                        size = str(item.get("size") or "")
                        quality = extract_quality(title)
                        
                        streams.append({
                            "name": f"[{name}] {quality.upper()}",
                            "title": f"{icon} {title}\n💾 {size} • 👤 {seeds} seeds\n⚙️ P2P Direct Torrent",
                            "infoHash": str(info_hash).lower(),
                            "seeds": seeds,
                            "quality": quality,
                            "size": size
                        })
                except Exception:
                    pass

            # 2. Xu ly dang Torznab / RSS XML
            else:
                try:
                    root = ET.fromstring(res.content)
                    items = root.findall('./channel/item')
                    
                    for item in items[:15]:
                        title_elem = item.find('title')
                        title = title_elem.text if title_elem is not None else "Torrent"
                        
                        info_hash = ""
                        seeds = 0
                        size_str = ""
                        
                        # Torznab attrs
                        for attr in item.findall('{http://torznab.com/schemas/2015/feed}attr'):
                            attr_name = attr.attrib.get('name')
                            attr_val = attr.attrib.get('value', '')
                            if attr_name == 'infohash':
                                info_hash = attr_val.lower()
                            elif attr_name == 'seeders' and attr_val.isdigit():
                                seeds = int(attr_val)
                                
                        # Ho tro Generic Torrent RSS (Nyaa, Sukebei...)
                        for child in item:
                            t_lower = child.tag.lower()
                            if t_lower.endswith('infohash') and child.text:
                                info_hash = child.text.strip().lower()
                            elif t_lower.endswith('seeders') and child.text and child.text.strip().isdigit():
                                seeds = int(child.text.strip())
                            elif t_lower.endswith('size') and child.text:
                                size_str = child.text.strip()

                        # Enclosure
                        if not info_hash:
                            enclosure = item.find('enclosure')
                            if enclosure is not None:
                                enc_url = enclosure.attrib.get('url', '')
                                enc_length = enclosure.attrib.get('length', '0')
                                if enc_length.isdigit():
                                    size_str = format_size(int(enc_length))
                                if enc_url.startswith("magnet:"):
                                    info_hash = extract_hash_from_magnet(enc_url)
                        
                        # Link / Guid Magnet
                        if not info_hash:
                            for elem in [item.find('link'), item.find('guid')]:
                                if elem is not None and elem.text and "magnet:" in elem.text:
                                    info_hash = extract_hash_from_magnet(elem.text)
                                    if info_hash:
                                        break

                        if not size_str:
                            size_elem = item.find('size')
                            if size_elem is not None and size_elem.text and size_elem.text.isdigit():
                                size_str = format_size(int(size_elem.text))
                                
                        if not info_hash:
                            continue
                            
                        quality = extract_quality(title)
                        streams.append({
                            "name": f"[{name}] {quality.upper()}",
                            "title": f"{icon} {title}\n💾 {size_str} • 👤 {seeds} seeds\n⚙️ P2P Direct Torrent",
                            "infoHash": info_hash,
                            "seeds": seeds,
                            "quality": quality,
                            "size": size_str
                        })
                except Exception:
                    pass
                    
    except Exception:
        pass
        
    return streams
