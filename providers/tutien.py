import logging
import urllib.parse
from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import parse_domains
from utils.http_client import TTLCache, get_http_client

logger = logging.getLogger("nuvio.tutien")

IMG_CDN = "https://img.tutien.com.vn"
MOVIE_CDN = "https://movie.tutien.tv"
X3_CDN = "https://x3.tutien.tv"

_tutien_meta_cache = TTLCache(max_size=256, ttl_seconds=300)


def _format_img(path: str) -> str:
    if not path:
        return "https://placehold.co/300x450/1e1b4b/38bdf8?text=TuTienTV"
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return f"{IMG_CDN}/{path.lstrip('/')}"


def _format_m3u8(raw: str) -> str:
    if not raw:
        return ""
    s = raw.strip()
    if s.startswith("http://") or s.startswith("https://"):
        return s
    norm = s if s.startswith("/") else f"/{s}"
    origin = MOVIE_CDN if norm.startswith("/movies/") else X3_CDN
    return f"{origin}{norm}"


class TuTienProvider(BaseProvider):
    id = "tutien"
    name = "Tu Tiên TV"
    icon = "🏔️"
    pill_label = "⚡ 3D Donghua HLS Trực Tiếp (TV OK)"
    pill_class = "hls"
    description = "Kho Hoạt Hình 3D Tu Tiên phát trực tiếp HLS (.m3u8) tốc độ cao cho Tivi & Nuvio"
    types = ["series"]
    id_prefix = "tutien:"
    default_domains = ["https://api.tutien.com.vn"]
    domains_label = "API Endpoint:"

    supports_catalog = True
    supports_meta = True
    supports_stream = True
    supports_global_search = True

    has_catalog_toggle = True
    catalog_toggle_key = "enableTuTienCatalog"
    catalog_toggle_label = "Hiển thị Danh mục Tu Tiên TV trên Trang chủ Nuvio"
    catalog_definitions = [
        {
            "type": "series",
            "id": "tutien_donghua",
            "name": "🇻🇳 Tu Tiên TV (Donghua HLS Trực Tiếp)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        }
    ]
    order = 55

    def _base_api(self, config: Optional[Dict[str, Any]]) -> str:
        domains = parse_domains(self.get_domains_str(config or {}), self.default_domains)
        return domains[0] if domains else "https://api.tutien.com.vn"

    def _headers(self) -> Dict[str, str]:
        return {
            "Origin": "https://tutien.com.vn",
            "Referer": "https://tutien.com.vn/",
        }

    def _item_to_meta(self, it: Dict[str, Any]) -> Dict[str, Any]:
        slug = it.get("slug") or str(it.get("id", ""))
        thumb = it.get("thumbnailUrl1") or it.get("thumbnailUrl2") or ""
        return {
            "id": f"{self.id_prefix}{slug}",
            "type": "series",
            "name": it.get("title", slug),
            "poster": _format_img(thumb),
            "posterShape": "poster",
            "description": it.get("genre") or it.get("title", ""),
            "releaseInfo": str(it.get("year", "")),
        }

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        base_api = self._base_api(config)
        metas: List[Dict[str, Any]] = []

        try:
            async with get_http_client() as client:
                if search:
                    q = urllib.parse.quote(search.strip())
                    res = await client.get(
                        f"{base_api}/search-movies?q={q}",
                        headers=self._headers(),
                        timeout=6.0,
                    )
                    if res.status_code == 200:
                        data = res.json()
                        items = data.get("data", []) if isinstance(data, dict) else data
                        if isinstance(items, list):
                            metas = [self._item_to_meta(it) for it in items if it.get("slug")]
                    return metas

                res = await client.get(
                    f"{base_api}/movies?page={max(1, page)}&limit=24",
                    headers=self._headers(),
                    timeout=6.0,
                )
                if res.status_code == 200:
                    data = res.json()
                    items = data if isinstance(data, list) else (data.get("data") or data.get("movies") or [])
                    if isinstance(items, list):
                        metas = [self._item_to_meta(it) for it in items if it.get("slug")]
        except Exception as e:
            logger.warning("[tutien] Lỗi lấy catalog: %s", e)

        return metas

    async def _fetch_movie_detail(self, slug: str, base_api: str) -> Optional[Dict[str, Any]]:
        cache_key = f"{base_api}:{slug}"
        cached = _tutien_meta_cache.get(cache_key)
        if cached:
            return cached

        async with get_http_client() as client:
            res = await client.get(
                f"{base_api}/movie/{urllib.parse.quote(slug)}",
                headers=self._headers(),
                timeout=6.0,
            )
            if res.status_code != 200:
                return None
            payload = res.json()
            movie = payload.get("data") if isinstance(payload, dict) else None
            if not movie:
                return None
            _tutien_meta_cache.set(cache_key, movie)
            return movie

    async def get_meta(
        self, item_type: str, item_id: str, config: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        slug = item_id.replace(self.id_prefix, "").strip()
        if not slug:
            return None

        base_api = self._base_api(config)
        try:
            movie = await self._fetch_movie_detail(slug, base_api)
            if not movie:
                return None

            poster = _format_img(movie.get("thumbnailUrl1") or movie.get("thumbnailUrl2") or "")
            bg = _format_img(movie.get("thumbnailUrl2") or movie.get("thumbnailUrl1") or "")
            genres = [g.strip() for g in str(movie.get("genre", "")).split(",") if g.strip()]

            videos = []
            for idx, ep in enumerate(movie.get("episodes", [])):
                ep_num = ep.get("episodeNumber")
                if ep_num is None:
                    ep_num = idx + 1
                ep_num = int(ep_num)
                ep_title = ep.get("title") or str(ep_num)
                videos.append({
                    "id": f"{self.id_prefix}{slug}:{ep_num}",
                    "title": f"Tập {ep_title}",
                    "season": 1,
                    "episode": ep_num,
                    "released": str(movie.get("year", "")),
                })

            return {
                "id": f"{self.id_prefix}{slug}",
                "type": "series",
                "name": movie.get("title", slug),
                "genres": genres or ["Hoạt Hình 3D", "Tu Tiên"],
                "poster": poster,
                "background": bg,
                "logo": poster,
                "description": movie.get("description") or movie.get("title", ""),
                "releaseInfo": str(movie.get("year", "")),
                "videos": videos,
            }
        except Exception as e:
            logger.warning("[tutien] Lỗi lấy meta %s: %s", slug, e)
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
        target_ep = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1
        base_api = self._base_api(config)

        streams: List[Dict[str, Any]] = []
        try:
            movie = await self._fetch_movie_detail(slug, base_api)
            if not movie:
                return streams

            title = movie.get("title", slug)
            episodes = movie.get("episodes", [])
            matched_ep = None
            for ep in episodes:
                if ep.get("episodeNumber") == target_ep:
                    matched_ep = ep
                    break
            if not matched_ep and 1 <= target_ep <= len(episodes):
                matched_ep = episodes[target_ep - 1]
            if not matched_ep:
                return streams

            u2 = _format_m3u8(matched_ep.get("m3u8Url2") or "")
            u1 = _format_m3u8(matched_ep.get("m3u8Url") or "")

            if u2:
                streams.append({
                    "name": "Tu Tiên TV\n1080P Server 1",
                    "title": f"🎬 {title} (Tập {target_ep:02d})\n⚡ Phát trực tiếp HLS • Server 1 (X3 CDN) • TV & Nuvio OK",
                    "url": u2,
                })
            if u1 and u1 != u2:
                streams.append({
                    "name": "Tu Tiên TV\n1080P Server 2",
                    "title": f"🎬 {title} (Tập {target_ep:02d})\n⚡ Phát trực tiếp HLS • Server 2 (Movie CDN) • TV & Nuvio OK",
                    "url": u1,
                })
        except Exception as e:
            logger.warning("[tutien] Lỗi lấy stream %s: %s", item_id, e)

        return streams
