import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import clean_html, parse_domains
from utils.http_client import TTLCache, get_http_client

logger = logging.getLogger("nuvio.rophim")

_rophim_meta_cache = TTLCache(max_size=256, ttl_seconds=300)

_ROPHIM_CATALOGS = {
    "rophim_moi": ("/rophim/", "series"),
    "rophim_le": ("/phim-le-moi/", "movie"),
    "rophim_bo": ("/phim-bo-moi/", "series"),
    "rophim_hoat_hinh": ("/hoat-hinh/", "series"),
}


class RoPhimProvider(BaseProvider):
    id = "rophim"
    name = "RoPhim"
    icon = "🎬"
    pill_label = "⚡ Phim Mới HLS 4K/1080P (TV OK)"
    pill_class = "hls"
    description = "Phim lẻ, phim bộ, hoạt hình Vietsub/Thuyết Minh phát trực tiếp HLS (.m3u8) cho Tivi & Nuvio"
    types = ["movie", "series"]
    id_prefix = "rophim:"
    default_domains = ["https://rophim1.in"]
    domains_label = "Tên miền / Mirrors:"

    supports_catalog = True
    supports_meta = True
    supports_stream = True
    supports_global_search = True

    has_catalog_toggle = True
    catalog_toggle_key = "enableRoPhimCatalog"
    catalog_toggle_label = "Hiển thị 4 Danh mục RoPhim (Phim Mới, Phim Lẻ, Phim Bộ, Hoạt Hình)"
    catalog_definitions = [
        {
            "type": "series",
            "id": "rophim_moi",
            "name": "🇻🇳 RoPhim • Phim Mới Cập Nhật",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
        {
            "type": "movie",
            "id": "rophim_le",
            "name": "🇻🇳 RoPhim • Phim Lẻ",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
        {
            "type": "series",
            "id": "rophim_bo",
            "name": "🇻🇳 RoPhim • Phim Bộ",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
        {
            "type": "series",
            "id": "rophim_hoat_hinh",
            "name": "🇻🇳 RoPhim • Hoạt Hình",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
    ]
    order = 53

    def _base_domain(self, config: Optional[Dict[str, Any]]) -> str:
        domains = parse_domains(self.get_domains_str(config or {}), self.default_domains)
        return domains[0] if domains else "https://rophim1.in"

    def _parse_cards(self, html_text: str, dom: str, item_type: str) -> List[Dict[str, Any]]:
        metas: List[Dict[str, Any]] = []
        seen = set()

        # Tìm các block <a href="/phim-xxx.html"> có ảnh poster
        pattern = re.compile(
            r'<a\b[^>]*href=["\']([^"\']*?/([^/"\'?#]+\.html))["\'][^>]*>(.*?)</a>',
            re.DOTALL | re.IGNORECASE,
        )
        for full_or_rel, file_part, inner in pattern.findall(html_text):
            if file_part.startswith("xem-") or file_part in seen:
                continue
            m_img = re.search(
                r'(?:data-lazy-src|data-src|src)=["\']([^"\']+)["\']',
                inner,
                re.I,
            )
            if not m_img:
                continue

            img = m_img.group(1).strip()
            if img.startswith("data:"):
                continue
            if not img.startswith("http"):
                img = urllib.parse.urljoin(dom + "/", img)

            seen.add(file_part)
            slug = file_part[:-5]  # bỏ .html
            m_alt = re.search(r'(?:alt|title)=["\']([^"\']+)["\']', inner, re.I)
            title = clean_html(m_alt.group(1)) if m_alt else clean_html(inner)
            if not title:
                title = slug.replace("-", " ").title()

            metas.append({
                "id": f"{self.id_prefix}{slug}",
                "type": item_type,
                "name": title,
                "poster": img,
                "posterShape": "poster",
                "description": title,
                "releaseInfo": "",
            })
            if len(metas) >= 24:
                break

        return metas

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        dom = self._base_domain(config)
        sub_path, default_type = _ROPHIM_CATALOGS.get(catalog_id, ("/rophim/", "series"))

        if search:
            url = f"{dom}/?s={urllib.parse.quote(search.strip())}"
        else:
            url = f"{dom}{sub_path}" if page <= 1 else f"{dom}{sub_path}page/{page}/"

        try:
            async with get_http_client() as client:
                res = await client.get(url, timeout=8.0)
                if res.status_code == 200:
                    return self._parse_cards(res.text, dom, default_type)
        except Exception as e:
            logger.warning("[rophim] Lỗi catalog %s: %s", catalog_id, e)
        return []

    async def get_meta(
        self, item_type: str, item_id: str, config: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        slug = item_id.replace(self.id_prefix, "").strip()
        if not slug:
            return None

        dom = self._base_domain(config)
        cache_key = f"{dom}:{slug}:{item_type}"
        cached = _rophim_meta_cache.get(cache_key)
        if cached:
            return cached

        try:
            async with get_http_client() as client:
                res = await client.get(f"{dom}/{slug}.html", timeout=8.0)
                if res.status_code != 200:
                    return None
                html_text = res.text

                m_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.I)
                title = clean_html(m_title.group(1)).split("|")[0].split("- RoPhim")[0].strip() if m_title else slug.replace("-", " ").title()

                m_og_img = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.I)
                img = m_og_img.group(1).strip() if m_og_img else ""
                if img and not img.startswith("http"):
                    img = urllib.parse.urljoin(dom + "/", img)

                m_desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.I)
                desc = clean_html(m_desc.group(1)) if m_desc else title

                # Tìm link xem tập: /xem-slug-id-tap-full.html hoặc /xem-slug-id-tap-1.html
                ep_links = re.findall(
                    r'href=["\']([^"\']*?/xem-[^"\']+?-tap-(full|\d+)\.html[^"\']*)["\']',
                    html_text,
                    re.I,
                )
                ep_map: Dict[int, str] = {}
                for href, ep_tok in ep_links:
                    ep_n = 1 if ep_tok.lower() == "full" else int(ep_tok)
                    full_href = href if href.startswith("http") else urllib.parse.urljoin(dom + "/", href)
                    if ep_n not in ep_map:
                        ep_map[ep_n] = full_href

                resolved_type = "movie" if (item_type == "movie" and len(ep_map) <= 1) else "series"

                meta: Dict[str, Any] = {
                    "id": f"{self.id_prefix}{slug}",
                    "ep_map": ep_map,
                    "type": resolved_type,
                    "name": title,
                    "genres": ["Vietsub", "Thuyết Minh"],
                    "poster": img or "https://placehold.co/300x450/1e1b4b/38bdf8?text=RoPhim",
                    "background": img or "https://placehold.co/1280x720/070a13/white?text=RoPhim",
                    "logo": img,
                    "description": desc,
                }
                if resolved_type == "series":
                    meta["videos"] = [
                        {
                            "id": f"{self.id_prefix}{slug}:{ep}",
                            "title": f"Tập {ep:02d}",
                            "season": 1,
                            "episode": ep,
                        }
                        for ep in (sorted(ep_map.keys()) or [1])
                    ]

                _rophim_meta_cache.set(cache_key, meta)
                return meta
        except Exception as e:
            logger.warning("[rophim] Lỗi meta %s: %s", slug, e)
            return None

    async def get_streams(
        self,
        item_type: str,
        item_id: str,
        title_query: str = "",
        season: Optional[int] = None,
        episode: Optional[int] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        if not item_id.startswith(self.id_prefix):
            return []

        parts = item_id.split(":")
        slug = parts[1]
        ep = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1

        dom = self._base_domain(config)
        meta = await self.get_meta(item_type, f"{self.id_prefix}{slug}", config)
        title = meta.get("name") if meta else slug.replace("-", " ")
        ep_map = meta.get("ep_map", {}) if meta else {}

        watch_url = ep_map.get(ep) or ep_map.get(1)
        if not watch_url:
            return []

        streams: List[Dict[str, Any]] = []
        seen_urls = set()

        try:
            async with get_http_client() as client:
                # Lấy các server nếu có (Vietsub / Thuyết Minh)
                res = await client.get(watch_url, headers={"Referer": f"{dom}/"}, timeout=8.0)
                if res.status_code != 200:
                    return streams

                for m3u8_url in re.findall(r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', res.text):
                    if "player.phimapi.com" in m3u8_url:
                        continue
                    if m3u8_url in seen_urls:
                        continue
                    seen_urls.add(m3u8_url)
                    sv_num = len(streams) + 1
                    streams.append({
                        "name": f"RoPhim\n1080P Server {sv_num}",
                        "title": f"🎬 {title} (Tập {ep:02d})\n⚡ Phát trực tiếp HLS • Server {sv_num} • TV & Nuvio OK",
                        "url": m3u8_url,
                    })
        except Exception as e:
            logger.warning("[rophim] Lỗi stream %s: %s", item_id, e)

        return streams
