import logging
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List

from utils.helpers import extract_hash_from_magnet, extract_quality, format_size
from utils.http_client import get_http_client

logger = logging.getLogger("nuvio.custom")


def _get_nested(obj: Any, path: str) -> Any:
    """Truy xuất giá trị lồng nhau theo đường dẫn dấu chấm, VD: data.items."""
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _build_candidate_urls(url_template: str, params: Dict[str, Any]) -> List[str]:
    imdb_id = params.get("imdb_id", "")
    imdb_numeric = imdb_id.replace("tt", "")
    season = str(params.get("season", ""))
    episode = str(params.get("episode", ""))
    query = params.get("query", "")

    urls: List[str] = []
    for raw in url_template.split(","):
        tpl = raw.strip()
        if not tpl:
            continue
        req_url = (
            tpl.replace("{imdb}", imdb_id)
            .replace("{imdb_num}", imdb_numeric)
            .replace("{season}", season)
            .replace("{episode}", episode)
            .replace("{query}", urllib.parse.quote(query))
        )

        if query and "{query}" not in tpl and "{imdb}" not in tpl:
            if "nyaa" in req_url or "sukebei" in req_url:
                sep = "&" if "?" in req_url else "?"
                if "page=rss" not in req_url:
                    req_url = f"{req_url.rstrip('/')}{sep}page=rss&q={urllib.parse.quote(query)}"
                else:
                    req_url = f"{req_url}&q={urllib.parse.quote(query)}"
            elif "api" not in req_url:
                sep = "&" if "?" in req_url else "?"
                req_url = f"{req_url}{sep}q={urllib.parse.quote(query)}"
        urls.append(req_url)
    return urls


async def fetch_custom_source(source: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Truy vấn nguồn tùy chỉnh do người dùng cấu hình.
    Hỗ trợ:
    - Đa mirror phân cách bằng dấu phẩy (tự động failover)
    - Torznab / Newznab XML (Jackett, Prowlarr)
    - Generic Torrent RSS
    - Custom JSON API (hỗ trợ cả Torrent infoHash lẫn Direct Stream URL HLS/MP4 + Field Mapping)
    - Custom HTTP Headers (Referer, Authorization...)
    """
    streams: List[Dict[str, Any]] = []
    name = source.get("name", "Custom")
    url_template = source.get("url", "")
    source_type = source.get("type", "torznab").lower()
    icon = source.get("icon", "🌐")
    mapping = source.get("mapping") if isinstance(source.get("mapping"), dict) else {}

    if not url_template:
        return streams

    headers: Dict[str, str] = {}
    if isinstance(source.get("headers"), dict):
        headers.update({str(k): str(v) for k, v in source["headers"].items()})

    candidate_urls = _build_candidate_urls(url_template, params)
    if not candidate_urls:
        return streams

    async with get_http_client() as client:
        for req_url in candidate_urls:
            try:
                res = await client.get(req_url, headers=headers or None, timeout=6.0)
                if res.status_code != 200:
                    continue

                is_json = source_type == "json" or "application/json" in res.headers.get("content-type", "")
                if is_json:
                    data = res.json()
                    items_path = mapping.get("items_path", "")
                    if items_path:
                        items = _get_nested(data, items_path) or []
                    elif isinstance(data, list):
                        items = data
                    else:
                        items = data.get("torrents") or data.get("results") or data.get("data") or data.get("items") or []

                    for item in items[:20]:
                        if not isinstance(item, dict):
                            continue

                        title_field = mapping.get("title_field", "")
                        url_field = mapping.get("url_field", "")
                        hash_field = mapping.get("hash_field", "")
                        seeds_field = mapping.get("seeds_field", "")
                        size_field = mapping.get("size_field", "")

                        title = (
                            (_get_nested(item, title_field) if title_field else None)
                            or item.get("title")
                            or item.get("name")
                            or "Stream"
                        )
                        direct_url = (
                            (_get_nested(item, url_field) if url_field else None)
                            or item.get("url")
                            or item.get("link_m3u8")
                            or item.get("stream_url")
                            or ""
                        )
                        info_hash = (
                            (_get_nested(item, hash_field) if hash_field else None)
                            or item.get("hash")
                            or item.get("infoHash")
                            or item.get("info_hash")
                            or ""
                        )
                        if not info_hash and "magnet" in item:
                            info_hash = extract_hash_from_magnet(str(item["magnet"]))

                        quality = extract_quality(str(title))
                        if direct_url and str(direct_url).startswith("http"):
                            streams.append({
                                "name": f"{name}\n{quality.upper()}",
                                "title": f"{icon} {title}\n⚡ Direct Stream",
                                "url": str(direct_url),
                                "quality": quality,
                            })
                            continue

                        if not info_hash:
                            continue

                        raw_seeds = (_get_nested(item, seeds_field) if seeds_field else None) or item.get("seeds") or item.get("seeders") or 0
                        seeds = int(raw_seeds) if str(raw_seeds).isdigit() else 0
                        size = str((_get_nested(item, size_field) if size_field else None) or item.get("size") or "")

                        streams.append({
                            "name": f"[{name}] {quality.upper()}",
                            "title": f"{icon} {title}\n💾 {size} • 👤 {seeds} seeds\n⚙️ P2P Direct Torrent",
                            "infoHash": str(info_hash).lower(),
                            "seeds": seeds,
                            "quality": quality,
                            "size": size,
                        })

                    if streams:
                        return streams
                else:
                    root = ET.fromstring(res.content)
                    for item in root.findall("./channel/item")[:20]:
                        title_elem = item.find("title")
                        title = title_elem.text if title_elem is not None and title_elem.text else "Torrent"
                        info_hash = ""
                        seeds = 0
                        size_str = ""

                        for attr in item.findall("{http://torznab.com/schemas/2015/feed}attr"):
                            attr_name = attr.attrib.get("name")
                            attr_val = attr.attrib.get("value", "")
                            if attr_name == "infohash":
                                info_hash = attr_val.lower()
                            elif attr_name == "seeders" and attr_val.isdigit():
                                seeds = int(attr_val)

                        for child in item:
                            t_lower = child.tag.lower()
                            if t_lower.endswith("infohash") and child.text:
                                info_hash = child.text.strip().lower()
                            elif t_lower.endswith("seeders") and child.text and child.text.strip().isdigit():
                                seeds = int(child.text.strip())
                            elif t_lower.endswith("size") and child.text:
                                size_str = child.text.strip()

                        if not info_hash:
                            enclosure = item.find("enclosure")
                            if enclosure is not None:
                                enc_url = enclosure.attrib.get("url", "")
                                enc_length = enclosure.attrib.get("length", "0")
                                if enc_length.isdigit():
                                    size_str = format_size(int(enc_length))
                                if enc_url.startswith("magnet:"):
                                    info_hash = extract_hash_from_magnet(enc_url)

                        if not info_hash:
                            for elem in (item.find("link"), item.find("guid")):
                                if elem is not None and elem.text and "magnet:" in elem.text:
                                    info_hash = extract_hash_from_magnet(elem.text)
                                    if info_hash:
                                        break

                        if not size_str:
                            size_elem = item.find("size")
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
                            "size": size_str,
                        })

                    if streams:
                        return streams
            except Exception as e:
                logger.debug("Custom source '%s' mirror lỗi (%s): %s", name, req_url, e)
                continue

    return streams
