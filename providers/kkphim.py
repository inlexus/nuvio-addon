import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import clean_html, parse_domains
from utils.http_client import get_http_client

logger = logging.getLogger("nuvio.kkphim")

CDN_IMAGE = "https://phimimg.com"


def _format_image_url(url: str) -> str:
    if not url:
        return ""
    if url.startswith("http://") or url.startswith("https://"):
        return url
    return f"{CDN_IMAGE.rstrip('/')}/{url.lstrip('/')}"


def _score_search_item(it: dict, target_title: str, target_season: Optional[int]) -> int:
    name = (it.get("name") or "").lower().strip()
    orig = (it.get("origin_name") or "").lower().strip()
    slug = (it.get("slug") or "").lower().strip()
    title_lower = target_title.lower().strip()

    alt_names = [str(a).lower().strip() for a in it.get("alternative_names", []) if isinstance(a, str)]
    all_names = [name, orig, slug] + alt_names

    parts = re.split(r"\b(?:OVA|Movie|Phần \d+|Season \d+|Bản Điện Ảnh)\b|\:", target_title, flags=re.IGNORECASE)
    base_lower = parts[0].strip().lower() if parts else title_lower
    sub_lower = " ".join(parts[1:]).strip().lower() if len(parts) > 1 else ""

    if target_season is None:
        m_s = re.search(r"(?:phần|season|p|s)\s*(\d+)", target_title, re.IGNORECASE)
        if m_s:
            target_season = int(m_s.group(1))

    score = 0
    if any(title_lower == cand for cand in all_names) or title_lower == orig or title_lower == name:
        score += 60
    elif any(base_lower == cand for cand in all_names):
        score += 50
    elif any(title_lower in cand or cand in title_lower for cand in all_names) or title_lower in orig or title_lower in name:
        score += 35
    elif any(base_lower in cand for cand in all_names):
        score += 25

    if target_season is not None:
        s_patterns = [
            f"season {target_season}",
            f"phần {target_season}",
            f"phan {target_season}",
            f"p{target_season}",
            f"s{target_season}",
        ]
        if any(p in name or p in orig or p in slug for p in s_patterns):
            score += 40
        elif any(f"season {i}" in orig or f"phần {i}" in name for i in range(1, 20) if i != target_season):
            score -= 30

    if sub_lower and len(sub_lower) > 2:
        sub_words = [w for w in re.split(r"\s+", sub_lower) if len(w) > 1]
        if sub_words:
            matched_sub = sum(1 for w in sub_words if any(w in cand for cand in all_names))
            score += int((matched_sub / len(sub_words)) * 30)

    words = [w for w in re.split(r"\s+", title_lower) if len(w) > 1]
    if words:
        matched_words = sum(1 for w in words if any(w in candidate for candidate in all_names))
        score += int((matched_words / len(words)) * 30)

    return score


async def fetch_kkphim_streams_by_id(item_id: str, base_api: str = "https://phimapi.com") -> List[Dict[str, Any]]:
    streams: List[Dict[str, Any]] = []
    if not item_id or not item_id.startswith("kk:"):
        return streams

    parts = item_id.split(":")
    clean_slug = parts[1]
    target_ep = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None
    url = f"{base_api.rstrip('/')}/phim/{clean_slug}"

    try:
        async with get_http_client() as client:
            res = await client.get(url, timeout=6.0)
            if res.status_code != 200:
                return streams
            data = res.json()
            movie_name = data.get("movie", {}).get("name", clean_slug)
            for s in data.get("episodes", []):
                server_name = s.get("server_name", "Vietsub")
                server_data = s.get("server_data", [])
                if not server_data:
                    continue

                matched_ep = None
                if target_ep is None:
                    matched_ep = server_data[0]
                else:
                    for ep in server_data:
                        m = re.search(r"\d+", ep.get("name", ""))
                        if m and int(m.group(0)) == target_ep:
                            matched_ep = ep
                            break
                    if not matched_ep and target_ep <= len(server_data):
                        matched_ep = server_data[target_ep - 1]

                if matched_ep and matched_ep.get("link_m3u8"):
                    ep_title = matched_ep.get("name", "Full")
                    streams.append({
                        "name": f"KKPhim\n{server_name}",
                        "title": f"🎬 {movie_name} ({ep_title})\n⚡ Phát trực tiếp HLS • {server_name} • Tốc độ cao",
                        "url": matched_ep["link_m3u8"],
                    })
    except Exception as e:
        logger.warning("Lỗi lấy stream KKPhim cho %s: %s", item_id, e)

    return streams


async def search_kkphim_streams_for_title(
    title: str,
    season: Optional[int] = None,
    episode: Optional[int] = None,
    base_api: str = "https://phimapi.com",
) -> List[Dict[str, Any]]:
    if not title:
        return []

    clean_t = re.sub(r"[:\-\'\,\.\!\?\_]+", " ", title).strip()
    no_tags = re.sub(r"\b(OVA|Movie|Bản Điện Ảnh|3D|Phần Đặc Biệt)\b", " ", clean_t, flags=re.IGNORECASE)
    no_tags = re.sub(r"\s+", " ", no_tags).strip()

    parts = re.split(r"\b(?:OVA|Movie|Phần \d+|Season \d+|Bản Điện Ảnh)\b|\:", title, flags=re.IGNORECASE)
    base_title = parts[0].strip() if parts else clean_t

    target_season = season
    if target_season is None:
        m_s = re.search(r"(?:phần|season|p|s)\s*(\d+)", title, re.IGNORECASE)
        if m_s:
            target_season = int(m_s.group(1))

    queries_to_try: List[str] = []
    if no_tags and no_tags != clean_t:
        queries_to_try.append(no_tags)
    queries_to_try.append(clean_t)
    if target_season is not None and base_title:
        queries_to_try.append(f"{base_title} Season {target_season}")
        queries_to_try.append(f"{base_title} Phần {target_season}")
    if base_title and base_title != clean_t and len(base_title) > 3:
        queries_to_try.append(base_title)

    try:
        async with get_http_client() as client:
            all_items: List[dict] = []
            seen_slugs = set()
            for q_text in queries_to_try:
                q = urllib.parse.quote(q_text)
                res = await client.get(f"{base_api.rstrip('/')}/v1/api/tim-kiem?keyword={q}&limit=6", timeout=5.0)
                if res.status_code == 200:
                    found = res.json().get("data", {}).get("items", [])
                    for it in found:
                        s = it.get("slug")
                        if s and s not in seen_slugs:
                            seen_slugs.add(s)
                            all_items.append(it)
                    if len(all_items) >= 4:
                        break

            if not all_items:
                return []

            best_item = max(all_items, key=lambda it: _score_search_item(it, clean_t, target_season))
            if _score_search_item(best_item, clean_t, target_season) < 20:
                return []

            matched_slug = best_item.get("slug")
            if not matched_slug:
                return []

            item_id = f"kk:{matched_slug}:{episode}" if episode is not None else f"kk:{matched_slug}"
            return await fetch_kkphim_streams_by_id(item_id, base_api=base_api)
    except Exception as e:
        logger.warning("Lỗi tìm kiếm KKPhim cho '%s': %s", title, e)
        return []


class KKPhimProvider(BaseProvider):
    id = "kkphim"
    name = "KKPhim (Vietsub & Thuyết Minh)"
    icon = "🇻🇳"
    pill_label = "⚡ Phát trực tiếp HLS (Không cần Torrent)"
    pill_class = "hls"
    description = "Phim Mới, Phim Lẻ, Phim Bộ, Hoạt Hình phát trực tiếp HLS tốc độ cao"
    types = ["movie", "series"]
    id_prefix = "kk:"
    default_domains = ["https://phimapi.com"]
    domains_label = "API Endpoint:"

    supports_catalog = True
    supports_meta = True
    supports_stream = True
    supports_global_search = True

    has_catalog_toggle = True
    catalog_toggle_key = "enableKkphimCatalog"
    catalog_toggle_label = "Hiển thị 4 Danh mục KKPhim trên Trang chủ Nuvio (Phim Mới, Phim Lẻ, Phim Bộ, Hoạt Hình)"
    catalog_definitions = [
        {
            "type": "movie",
            "id": "kk_phim_moi",
            "name": "🇻🇳 Phim Mới Cập Nhật (KKPhim)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
        {
            "type": "movie",
            "id": "kk_phim_le",
            "name": "🇻🇳 Phim Lẻ Vietsub (KKPhim)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
        {
            "type": "series",
            "id": "kk_phim_bo",
            "name": "🇻🇳 Phim Bộ Vietsub (KKPhim)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
        {
            "type": "series",
            "id": "kk_hoat_hinh",
            "name": "🇻🇳 Hoạt Hình & Anime (KKPhim)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        },
    ]
    order = 50

    def _base_api(self, config: Optional[Dict[str, Any]]) -> str:
        domains = parse_domains(self.get_domains_str(config or {}), self.default_domains)
        return domains[0] if domains else "https://phimapi.com"

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        base_api = self._base_api(config)
        metas: List[Dict[str, Any]] = []

        try:
            async with get_http_client() as client:
                if search:
                    q = urllib.parse.quote(search)
                    res = await client.get(f"{base_api}/v1/api/tim-kiem?keyword={q}&limit=24", timeout=6.0)
                    if res.status_code == 200:
                        for it in res.json().get("data", {}).get("items", []):
                            itype = "series" if it.get("type") in ["series", "hoathinh", "tvshows"] else "movie"
                            alts = [a for a in it.get("alternative_names", []) if isinstance(a, str)]
                            desc = it.get("origin_name") or ""
                            for a in alts:
                                if any(w in a.lower() for w in search.lower().split() if len(w) > 1):
                                    desc = f"{desc} • {a}".strip(" •")
                                    break
                            metas.append({
                                "id": f"kk:{it.get('slug')}",
                                "type": itype,
                                "name": it.get("name"),
                                "poster": _format_image_url(it.get("poster_url") or it.get("thumb_url")),
                                "posterShape": "poster",
                                "description": desc or it.get("name") or "",
                                "releaseInfo": str(it.get("year", "")),
                            })
                    return metas

                if catalog_id == "kk_phim_moi":
                    res = await client.get(f"{base_api}/danh-sach/phim-moi-cap-nhat?page={page}", timeout=6.0)
                    if res.status_code == 200:
                        for it in res.json().get("items", []):
                            metas.append({
                                "id": f"kk:{it.get('slug')}",
                                "type": "movie",
                                "name": it.get("name"),
                                "poster": _format_image_url(it.get("poster_url") or it.get("thumb_url")),
                                "posterShape": "poster",
                                "description": it.get("origin_name") or "",
                                "releaseInfo": str(it.get("year", "")),
                            })
                else:
                    cat_map = {
                        "kk_phim_le": "phim-le",
                        "kk_phim_bo": "phim-bo",
                        "kk_hoat_hinh": "hoat-hinh",
                    }
                    sub_path = cat_map.get(catalog_id, "phim-le")
                    itype = "series" if catalog_id in ["kk_phim_bo", "kk_hoat_hinh"] else "movie"
                    res = await client.get(f"{base_api}/v1/api/danh-sach/{sub_path}?page={page}&limit=24", timeout=6.0)
                    if res.status_code == 200:
                        for it in res.json().get("data", {}).get("items", []):
                            metas.append({
                                "id": f"kk:{it.get('slug')}",
                                "type": itype,
                                "name": it.get("name"),
                                "poster": _format_image_url(it.get("poster_url") or it.get("thumb_url")),
                                "posterShape": "poster",
                                "description": it.get("origin_name") or "",
                                "releaseInfo": str(it.get("year", "")),
                            })
        except Exception as e:
            logger.warning("Lỗi lấy catalog KKPhim %s: %s", catalog_id, e)

        return metas

    async def get_meta(
        self, item_type: str, item_id: str, config: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        clean_slug = item_id.replace("kk:", "").strip()
        if not clean_slug:
            return None
        base_api = self._base_api(config)

        try:
            async with get_http_client() as client:
                res = await client.get(f"{base_api}/phim/{clean_slug}", timeout=6.0)
                if res.status_code != 200:
                    return None
                data = res.json()
                movie = data.get("movie", {})
                if not movie:
                    return None

                itype = "series" if movie.get("type") in ["series", "hoathinh", "tvshows"] else "movie"
                poster = _format_image_url(movie.get("poster_url") or movie.get("thumb_url"))
                background = _format_image_url(movie.get("thumb_url") or movie.get("poster_url"))

                meta: Dict[str, Any] = {
                    "id": f"kk:{clean_slug}",
                    "type": itype,
                    "name": movie.get("name", clean_slug),
                    "genres": [c.get("name") for c in movie.get("category", []) if c.get("name")],
                    "poster": poster,
                    "background": background,
                    "logo": poster,
                    "description": clean_html(movie.get("content", "")),
                    "releaseInfo": str(movie.get("year", "")),
                    "director": movie.get("director", []) if isinstance(movie.get("director"), list) else [],
                    "cast": movie.get("actor", []) if isinstance(movie.get("actor"), list) else [],
                }

                episodes_data = data.get("episodes", [])
                if itype == "series" and episodes_data:
                    videos = []
                    first_server = episodes_data[0].get("server_data", [])
                    for ep_idx, ep_item in enumerate(first_server):
                        ep_name = ep_item.get("name", f"Tập {ep_idx + 1}")
                        m = re.search(r"\d+", ep_name)
                        ep_num = int(m.group(0)) if m else ep_idx + 1
                        videos.append({
                            "id": f"kk:{clean_slug}:{ep_num}",
                            "title": ep_name,
                            "season": 1,
                            "episode": ep_num,
                            "released": str(movie.get("year", "")),
                        })
                    meta["videos"] = videos

                return meta
        except Exception as e:
            logger.warning("Lỗi lấy meta KKPhim %s: %s", clean_slug, e)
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
        base_api = self._base_api(config)
        if item_id.startswith("kk:"):
            return await fetch_kkphim_streams_by_id(item_id, base_api=base_api)
        if title_query:
            return await search_kkphim_streams_for_title(
                title_query,
                season=season if item_type in ("series", "anime") else None,
                episode=episode if item_type in ("series", "anime") else None,
                base_api=base_api,
            )
        return []
