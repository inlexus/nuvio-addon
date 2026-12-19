import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import clean_html, parse_domains
from utils.http_client import TTLCache, get_http_client

logger = logging.getLogger("nuvio.motchill")

_motchill_meta_cache = TTLCache(max_size=512, ttl_seconds=300)

MOTCHILL_GENRE_MAP = {
    "Hành Động": "/the-loai/hanh-dong",
    "Cổ Trang": "/the-loai/co-trang",
    "Tình Cảm": "/the-loai/tinh-cam",
    "Hài Hước": "/the-loai/hai-huoc",
    "Kinh Dị": "/the-loai/kinh-di",
    "Viễn Tưởng": "/the-loai/vien-tuong",
    "Võ Thuật": "/the-loai/vo-thuat",
    "Hình Sự": "/the-loai/hinh-su",
    "Tâm Lý": "/the-loai/tam-ly",
    "Bí Ẩn": "/the-loai/bi-an",
    "Phiêu Lưu": "/the-loai/phieu-luu",
    "Thần Thoại": "/the-loai/than-thoai",
    "Chiến Tranh": "/the-loai/chien-tranh",
    "Lãng Mạn": "/the-loai/lang-man",
    "Học Đường": "/the-loai/hoc-duong",
    "Trung Quốc": "/quoc-gia/trung-quoc",
    "Hàn Quốc": "/quoc-gia/han-quoc",
    "Âu Mỹ": "/quoc-gia/au-my",
    "Nhật Bản": "/quoc-gia/nhat-ban",
    "Thái Lan": "/quoc-gia/thai-lan",
    "Việt Nam": "/quoc-gia/viet-nam",
}

_GENRE_OPTIONS = list(MOTCHILL_GENRE_MAP.keys())


def _build_motchill_catalogs(prefix_id: str, label: str) -> List[Dict[str, Any]]:
    return [
        {
            "type": "series",
            "id": f"{prefix_id}_phim_moi",
            "name": f"🇻🇳 {label} • Phim Mới (Lọc Thể Loại)",
            "extra": [
                {"name": "genre", "isRequired": False, "options": _GENRE_OPTIONS},
                {"name": "search", "isRequired": False},
                {"name": "skip", "isRequired": False},
            ],
        },
        {
            "type": "movie",
            "id": f"{prefix_id}_phim_le",
            "name": f"🇻🇳 {label} • Phim Lẻ",
            "extra": [
                {"name": "genre", "isRequired": False, "options": _GENRE_OPTIONS},
                {"name": "search", "isRequired": False},
                {"name": "skip", "isRequired": False},
            ],
        },
        {
            "type": "series",
            "id": f"{prefix_id}_phim_bo",
            "name": f"🇻🇳 {label} • Phim Bộ",
            "extra": [
                {"name": "genre", "isRequired": False, "options": _GENRE_OPTIONS},
                {"name": "search", "isRequired": False},
                {"name": "skip", "isRequired": False},
            ],
        },
        {
            "type": "movie",
            "id": f"{prefix_id}_chieu_rap",
            "name": f"🇻🇳 {label} • Phim Chiếu Rạp",
            "extra": [
                {"name": "search", "isRequired": False},
                {"name": "skip", "isRequired": False},
            ],
        },
        {
            "type": "series",
            "id": f"{prefix_id}_hoat_hinh",
            "name": f"🇻🇳 {label} • Hoạt Hình",
            "extra": [
                {"name": "search", "isRequired": False},
                {"name": "skip", "isRequired": False},
            ],
        },
    ]


class BaseMotchillProvider(BaseProvider):
    """Lớp dùng chung cho các trang theme Motchill/Motphim có link .m3u8 trực tiếp."""

    pill_label = "⚡ Phim Mới HLS Trực Tiếp (TV OK)"
    pill_class = "hls"
    description = "Phim lẻ, phim bộ, chiếu rạp, hoạt hình phát trực tiếp HLS (.m3u8) cho Tivi & Nuvio"
    types = ["movie", "series"]
    domains_label = "Tên miền / Mirrors:"

    supports_catalog = True
    supports_meta = True
    supports_stream = True
    supports_global_search = True
    has_catalog_toggle = True

    def _base_domain(self, config: Optional[Dict[str, Any]]) -> str:
        domains = parse_domains(self.get_domains_str(config or {}), self.default_domains)
        return domains[0] if domains else self.default_domains[0]

    def _catalog_path_and_type(self, catalog_id: str) -> tuple[str, str]:
        if catalog_id.endswith("_phim_le"):
            return ("/danh-sach/phim-le", "movie")
        if catalog_id.endswith("_phim_bo"):
            return ("/danh-sach/phim-bo", "series")
        if catalog_id.endswith("_chieu_rap"):
            return ("/danh-sach/phim-chieu-rap", "movie")
        if catalog_id.endswith("_hoat_hinh"):
            return ("/danh-sach/hoat-hinh", "series")
        return ("/", "series")

    def _parse_cards(self, html_text: str, dom: str, item_type: str = "series") -> List[Dict[str, Any]]:
        metas: List[Dict[str, Any]] = []
        seen = set()

        # Ưu tiên vùng danh sách phim chính để không bị lẫn với sidebar Phim Sắp Chiếu/Trending
        target_html = html_text
        idx_list = html_text.find('class="list-films')
        if idx_list != -1:
            target_html = html_text[idx_list:]

        pattern = re.compile(
            r'<a\b[^>]*href=["\']([^"\']*?/phim/([^/"\'?#]+))/?["\'][^>]*>(.*?)</a>',
            re.DOTALL | re.IGNORECASE,
        )
        for full_or_rel, slug, inner in pattern.findall(target_html):
            if not slug or slug in seen or "/tap-" in full_or_rel or "/xem-phim/" in full_or_rel:
                continue
            m_img = re.search(
                r'(?:data-original|data-lazy-src|data-src|src)=["\']([^"\']+\.(?:jpg|jpeg|png|webp|avif)[^"\']*)["\']',
                inner,
                re.I,
            )
            if not m_img:
                continue

            seen.add(slug)
            img = m_img.group(1).strip()
            if not img.startswith("http"):
                img = urllib.parse.urljoin(dom + "/", img)

            m_alt = re.search(r'(?:alt|title)=["\']([^"\']+)["\']', inner, re.I)
            title = clean_html(m_alt.group(1)) if m_alt else slug.replace("-", " ").title()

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
        sub_path, default_type = self._catalog_path_and_type(catalog_id)

        if search:
            url = f"{dom}/?s={urllib.parse.quote(search.strip())}"
        elif genre and genre in MOTCHILL_GENRE_MAP:
            g_path = MOTCHILL_GENRE_MAP[genre].rstrip("/")
            url = f"{dom}{g_path}/page/{page}/" if page > 1 else f"{dom}{g_path}"
        else:
            clean_sub = sub_path.rstrip("/")
            if page > 1:
                url = f"{dom}{clean_sub}/page/{page}/" if clean_sub else f"{dom}/page/{page}/"
            else:
                url = f"{dom}{clean_sub}" if clean_sub else f"{dom}/"

        try:
            async with get_http_client() as client:
                res = await client.get(url, timeout=8.0)
                if res.status_code == 200:
                    return self._parse_cards(res.text, dom, item_type=default_type)
        except Exception as e:
            logger.warning("[%s] Lỗi catalog %s: %s", self.id, catalog_id, e)
        return []

    async def get_meta(
        self, item_type: str, item_id: str, config: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        slug = item_id.replace(self.id_prefix, "").strip()
        if not slug:
            return None

        dom = self._base_domain(config)
        cache_key = f"{self.id}:{dom}:{slug}:{item_type}"
        cached = _motchill_meta_cache.get(cache_key)
        if cached:
            return cached

        try:
            async with get_http_client() as client:
                res = await client.get(f"{dom}/phim/{slug}/", timeout=8.0)
                if res.status_code != 200:
                    return None
                html_text = res.text

                m_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.I)
                title = clean_html(m_title.group(1)).split("|")[0].strip() if m_title else slug.replace("-", " ").title()

                m_og_img = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.I)
                img = m_og_img.group(1).strip() if m_og_img else ""
                if not img:
                    m_img2 = re.search(r'<img[^>]+class=["\'][^"\']*img-film[^"\']*["\'][^>]+src=["\']([^"\']+)["\']', html_text, re.I)
                    if m_img2:
                        img = m_img2.group(1).strip()
                if img and not img.startswith("http"):
                    img = urllib.parse.urljoin(dom + "/", img)

                m_desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.I)
                desc = clean_html(m_desc.group(1)) if m_desc else title

                ep_links = re.findall(
                    rf'href=["\']([^"\']*?/{re.escape(slug)}/tap-(\d+)[^"\']*)["\']',
                    html_text,
                    re.I,
                )
                ep_map: Dict[int, str] = {}
                for href, ep_str in ep_links:
                    if ep_str.isdigit():
                        ep_n = int(ep_str)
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
                    "poster": img or f"https://placehold.co/300x450/1e1b4b/38bdf8?text={urllib.parse.quote(self.name)}",
                    "background": img or f"https://placehold.co/1280x720/070a13/white?text={urllib.parse.quote(self.name)}",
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

                _motchill_meta_cache.set(cache_key, meta)
                return meta
        except Exception as e:
            logger.warning("[%s] Lỗi meta %s: %s", self.id, slug, e)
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

        watch_urls: List[str] = []
        if ep in ep_map:
            watch_urls.append(ep_map[ep])
        watch_urls.extend([
            f"{dom}/xem-phim/{slug}/tap-{ep:02d}-sv-0/",
            f"{dom}/xem-phim/{slug}/tap-{ep}-sv-0/",
            f"{dom}/phim/{slug}/tap-{ep:02d}-sv-0",
            f"{dom}/phim/{slug}/tap-{ep}-sv-0",
            f"{dom}/xem-phim/{slug}/tap-full-sv-0/",
            f"{dom}/phim/{slug}/tap-full-sv-0",
        ])

        streams: List[Dict[str, Any]] = []
        seen_urls = set()

        try:
            async with get_http_client() as client:
                for wurl in watch_urls:
                    res = await client.get(wurl, headers={"Referer": f"{dom}/"}, timeout=8.0)
                    if res.status_code != 200:
                        continue

                    buttons = re.findall(
                        r'<a\b[^>]*data-link=["\'](https?://[^"\']+\.m3u8[^"\']*)["\'][^>]*>',
                        res.text,
                        re.I,
                    )
                    for m3u8_url in buttons:
                        if m3u8_url in seen_urls:
                            continue
                        seen_urls.add(m3u8_url)
                        sv_num = len(streams) + 1
                        streams.append({
                            "name": f"{self.name}\n1080P Server {sv_num}",
                            "title": f"🎬 {title} (Tập {ep:02d})\n⚡ Phát trực tiếp HLS • Server {sv_num} • TV & Nuvio OK",
                            "url": m3u8_url,
                        })

                    if not streams:
                        for m3u8_url in re.findall(r'["\'](https?://[^"\']+\.m3u8[^"\']*)["\']', res.text):
                            if m3u8_url in seen_urls:
                                continue
                            seen_urls.add(m3u8_url)
                            sv_num = len(streams) + 1
                            streams.append({
                                "name": f"{self.name}\n1080P Server {sv_num}",
                                "title": f"🎬 {title} (Tập {ep:02d})\n⚡ Phát trực tiếp HLS • Server {sv_num} • TV & Nuvio OK",
                                "url": m3u8_url,
                            })

                    if streams:
                        break
        except Exception as e:
            logger.warning("[%s] Lỗi stream %s: %s", self.id, item_id, e)

        return streams


class MotchillProvider(BaseMotchillProvider):
    id = "motchill"
    name = "Motchill"
    icon = "🍿"
    id_prefix = "motchill:"
    default_domains = ["https://motchillxq.cc"]
    catalog_toggle_key = "enableMotchillCatalog"
    catalog_toggle_label = "Hiển thị 5 Danh mục Motchill (Phim Mới, Phim Lẻ, Phim Bộ, Chiếu Rạp, Hoạt Hình + Bộ lọc Thể loại)"
    catalog_definitions = _build_motchill_catalogs("motchill", "Motchill")
    order = 54


class MotphimProvider(BaseMotchillProvider):
    id = "motphimt"
    name = "Motphim"
    icon = "🎞️"
    id_prefix = "motphimt:"
    default_domains = ["https://motphimt.com"]
    catalog_toggle_key = "enableMotphimtCatalog"
    catalog_toggle_label = "Hiển thị 5 Danh mục Motphim (motphimt.com)"
    catalog_definitions = _build_motchill_catalogs("motphimt", "Motphim")
    order = 55


class MotchillGiProvider(BaseMotchillProvider):
    id = "motchillgi"
    name = "MotchillGi"
    icon = "🎥"
    id_prefix = "motchillgi:"
    default_domains = ["https://motchillgi.net"]
    catalog_toggle_key = "enableMotchillGiCatalog"
    catalog_toggle_label = "Hiển thị 5 Danh mục MotchillGi (motchillgi.net)"
    catalog_definitions = _build_motchill_catalogs("motchillgi", "MotchillGi")
    order = 56


PROVIDERS = [
    MotchillProvider(),
    MotphimProvider(),
    MotchillGiProvider(),
]
