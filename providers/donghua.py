import asyncio
import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from providers.base import BaseProvider
from providers.kkphim import fetch_kkphim_streams_by_id, search_kkphim_streams_for_title
from utils.helpers import clean_html, parse_domains, to_slug
from utils.http_client import TTLCache, get_http_client

logger = logging.getLogger("nuvio.donghua")

HH3D_SLUG_ALIASES = {
    "quy-bi-chi-chu": "chua-te-huyen-bi",
    "quy-bi-chi-chu-phan-dac-biet": "chua-te-huyen-bi",
    "chua-te-than-bi": "chua-te-huyen-bi",
    "lord-of-the-mysteries": "chua-te-huyen-bi",
}

_domain_cache = TTLCache(max_size=64, ttl_seconds=600)
_meta_cache = TTLCache(max_size=256, ttl_seconds=300)


class DoxWordPressDonghuaProvider(BaseProvider):
    """
    Lớp dùng chung cho các trang Hoạt Hình 3D (WordPress + dox_ajax_player).
    Mỗi trang là một Provider & một dòng Catalog riêng biệt trên Nuvio.
    """

    types = ["series"]
    pill_label = "🇨🇳 3D Donghua Trung Quốc"
    pill_class = "donghua"
    supports_catalog = True
    supports_meta = True
    supports_stream = True
    supports_global_search = True
    has_catalog_toggle = True

    # Cấu hình riêng cho từng site
    watch_path_style: str = "xem-phim"  # xem-phim | watch | post-link
    chapter_param_style: str = "num"    # num (1, 2) | tap (tap-1, tap-2)

    async def get_active_domain(self, config: Optional[Dict[str, Any]] = None) -> str:
        domains_str = self.get_domains_str(config or {})
        cache_key = f"{self.id}:{domains_str}"
        cached = _domain_cache.get(cache_key)
        if cached:
            return cached

        candidates = parse_domains(domains_str, self.default_domains)
        if not candidates:
            return ""

        async with get_http_client() as client:
            for dom in candidates:
                try:
                    r = await client.get(f"{dom}/wp-json/wp/v2/posts?per_page=1", timeout=4.0)
                    if r.status_code == 200 and "application/json" in r.headers.get("content-type", ""):
                        _domain_cache.set(cache_key, dom)
                        return dom
                except Exception:
                    continue

            # Dự phòng nếu wp-json bị chặn nhưng trang chủ vẫn vào được
            for dom in candidates:
                try:
                    r = await client.get(dom, timeout=4.0)
                    if r.status_code == 200 and "Just a moment" not in r.text:
                        _domain_cache.set(cache_key, dom)
                        return dom
                except Exception:
                    continue

        return candidates[0]

    def _parse_wp_post_to_meta(self, p: Dict[str, Any]) -> Dict[str, Any]:
        slug = p.get("slug", "")
        title = clean_html(p.get("title", {}).get("rendered", slug))
        img = ""
        og_images = p.get("yoast_head_json", {}).get("og_image", [])
        if og_images and isinstance(og_images, list) and og_images[0].get("url"):
            img = og_images[0].get("url")
        excerpt = clean_html(p.get("excerpt", {}).get("rendered", ""))
        year = str(p.get("date", ""))[:4]
        return {
            "id": f"{self.id_prefix}{slug}",
            "type": "series",
            "name": title,
            "poster": img or f"https://placehold.co/300x450/1e1b4b/38bdf8?text={urllib.parse.quote(self.name[:10])}",
            "posterShape": "poster",
            "description": excerpt or title,
            "releaseInfo": year,
        }

    async def _html_fallback_catalog(self, client, dom: str, page: int, search: str) -> List[Dict[str, Any]]:
        """Dự phòng cào HTML nếu WP-JSON bị tắt/403 (nhưng trang HTML không bị Cloudflare)."""
        metas: List[Dict[str, Any]] = []
        url = f"{dom}/?s={urllib.parse.quote(search)}" if search else (f"{dom}/page/{page}/" if page > 1 else dom)
        try:
            res = await client.get(url, timeout=6.0)
            if res.status_code != 200 or "Just a moment" in res.text:
                return metas
            # Tìm các thẻ article / thumb link phim phổ biến trên theme HH3D/Halim
            cards = re.findall(
                r'<a[^>]+href=["\'](' + re.escape(dom) + r'/[^"\'#?]+)["\'][^>]*title=["\']([^"\']+)["\'][^>]*>.*?<img[^>]+(?:data-src|src)=["\']([^"\']+)["\']',
                res.text,
                re.DOTALL | re.IGNORECASE,
            )
            seen = set()
            for href, title, img in cards:
                slug = href.rstrip("/").split("/")[-1].replace(".html", "")
                if not slug or slug in seen or any(x in href for x in ("/the-loai/", "/quoc-gia/", "/tag/", "tap-")):
                    continue
                seen.add(slug)
                metas.append({
                    "id": f"{self.id_prefix}{slug}",
                    "type": "series",
                    "name": clean_html(title),
                    "poster": img,
                    "posterShape": "poster",
                    "description": clean_html(title),
                    "releaseInfo": "",
                })
        except Exception:
            pass
        return metas[:24]

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        dom = await self.get_active_domain(config)
        if not dom:
            return []

        metas: List[Dict[str, Any]] = []
        try:
            async with get_http_client() as client:
                posts: List[Dict[str, Any]] = []
                seen_slugs = set()

                if search:
                    clean_kw = search.strip()
                    slug_candidate = to_slug(clean_kw)
                    q = urllib.parse.quote(clean_kw)
                    r_slug, r_rel = await asyncio.gather(
                        client.get(f"{dom}/wp-json/wp/v2/posts?slug={slug_candidate}", timeout=6.0),
                        client.get(f"{dom}/wp-json/wp/v2/posts?search={q}&orderby=relevance&per_page=24", timeout=6.0),
                        return_exceptions=True,
                    )
                    for r in (r_slug, r_rel):
                        if not isinstance(r, Exception) and r.status_code == 200 and "application/json" in r.headers.get("content-type", ""):
                            data = r.json()
                            if isinstance(data, list):
                                for p in data:
                                    s = p.get("slug")
                                    if s and s not in seen_slugs:
                                        seen_slugs.add(s)
                                        posts.append(p)
                else:
                    p_num = max(1, page)
                    res = await client.get(f"{dom}/wp-json/wp/v2/posts?page={p_num}&per_page=24", timeout=6.0)
                    if res.status_code == 200 and "application/json" in res.headers.get("content-type", ""):
                        data = res.json()
                        if isinstance(data, list):
                            posts = data

                if posts:
                    metas = [self._parse_wp_post_to_meta(p) for p in posts if p.get("slug")]
                else:
                    metas = await self._html_fallback_catalog(client, dom, page, search)
        except Exception as e:
            logger.warning("[%s] Lỗi catalog: %s", self.id, e)

        return metas

    async def get_meta(
        self, item_type: str, item_id: str, config: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        clean_slug = item_id.replace(self.id_prefix, "").strip()
        if not clean_slug:
            return None

        dom = await self.get_active_domain(config)
        cache_key = f"{self.id}:{dom}:{clean_slug}"
        cached = _meta_cache.get(cache_key)
        if cached:
            return cached

        try:
            async with get_http_client() as client:
                r_post = await client.get(f"{dom}/wp-json/wp/v2/posts?slug={clean_slug}", timeout=6.0)
                posts = r_post.json() if (r_post.status_code == 200 and "application/json" in r_post.headers.get("content-type", "")) else []

                if posts:
                    p = posts[0]
                    post_id = p.get("id")
                    title = clean_html(p.get("title", {}).get("rendered", clean_slug))
                    og_images = p.get("yoast_head_json", {}).get("og_image", [])
                    img = og_images[0].get("url") if (og_images and isinstance(og_images, list)) else ""
                    desc = clean_html(p.get("excerpt", {}).get("rendered", ""))
                    year = str(p.get("date", ""))[:4]
                    page_url = p.get("link") or f"{dom}/{clean_slug}"
                else:
                    post_id = None
                    title = clean_slug.replace("-", " ").title()
                    img = ""
                    desc = title
                    year = ""
                    page_url = f"{dom}/{clean_slug}"

                r_page = await client.get(page_url, timeout=6.0)
                ep_links = re.findall(r'href=["\']([^"\']*?/tap-(\d+)[^"\']*\.html)["\']', r_page.text)
                ep_map: Dict[int, str] = {}
                for href, ep_num_str in ep_links:
                    if ep_num_str.isdigit():
                        ep_n = int(ep_num_str)
                        if ep_n not in ep_map:
                            ep_map[ep_n] = href

                if not post_id:
                    m_pid = re.search(r'data-post-id=["\'](\d+)["\']', r_page.text)
                    if m_pid:
                        post_id = int(m_pid.group(1))

                unique_eps = sorted(ep_map.keys())
                alias_slug = HH3D_SLUG_ALIASES.get(clean_slug)
                if alias_slug:
                    try:
                        r_kk = await client.get(f"https://phimapi.com/phim/{alias_slug}", timeout=4.0)
                        if r_kk.status_code == 200:
                            kk_eps = r_kk.json().get("episodes", [])
                            if kk_eps and kk_eps[0].get("server_data"):
                                for ep_item in kk_eps[0]["server_data"]:
                                    m = re.search(r"\d+", ep_item.get("name", ""))
                                    if m:
                                        unique_eps.append(int(m.group(0)))
                                unique_eps = sorted(set(unique_eps))
                    except Exception:
                        pass

                videos = []
                for ep in (unique_eps or [1]):
                    videos.append({
                        "id": f"{self.id_prefix}{clean_slug}:{ep}",
                        "title": f"Tập {ep:02d}",
                        "season": 1,
                        "episode": ep,
                        "released": year,
                    })

                meta = {
                    "id": f"{self.id_prefix}{clean_slug}",
                    "post_id": post_id,
                    "clean_slug": clean_slug,
                    "post_link": page_url.rstrip("/"),
                    "ep_map": ep_map,
                    "type": "series",
                    "name": title,
                    "genres": ["Hoạt Hình 3D", "Donghua", "Tu Tiên", "Huyền Huyễn"],
                    "poster": img or "https://placehold.co/300x450/1e1b4b/38bdf8?text=HH3D",
                    "background": img or "https://placehold.co/1280x720/070a13/white?text=HH3D+Player",
                    "logo": img,
                    "description": desc or title,
                    "releaseInfo": year,
                    "videos": videos,
                }
                _meta_cache.set(cache_key, meta)
                return meta
        except Exception as e:
            logger.warning("[%s] Lỗi lấy meta %s: %s", self.id, clean_slug, e)
            return None

    def _build_watch_url(self, dom: str, clean_slug: str, post_link: str, ep: int, sv: str, ep_map: Dict[int, str]) -> str:
        if ep in ep_map:
            url = ep_map[ep]
            if sv != "1" and "-sv1.html" in url:
                return url.replace("-sv1.html", f"-sv{sv}.html")
            return url
        if self.watch_path_style == "watch":
            return f"{dom}/watch-{clean_slug}/tap-{ep}-sv{sv}.html"
        if self.watch_path_style == "post-link" and post_link:
            return f"{post_link}/tap-{ep}.html"
        return f"{dom}/xem-phim-{clean_slug}/tap-{ep}-sv{sv}.html"

    async def _try_extract_direct_video(self, client, embed_url: str, referer: str) -> Optional[str]:
        """Thử bóc tách link .m3u8/.mp4 trực tiếp từ trang embed nếu không bị mã hóa."""
        if not embed_url or "streamfree.vip" in embed_url:
            return None
        if embed_url.split("?")[0].lower().endswith((".m3u8", ".mp4")):
            return embed_url
        try:
            r = await client.get(embed_url, headers={"Referer": referer}, timeout=4.0)
            if r.status_code == 200:
                m = re.search(r'["\'](https?://[^"\']+\.(?:m3u8|mp4)[^"\']*)["\']', r.text)
                if m:
                    return m.group(1)
        except Exception:
            pass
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

        dom = await self.get_active_domain(config)
        meta = await self.get_meta(item_type, f"{self.id_prefix}{slug}", config)
        title = meta.get("name") if meta else slug.replace("-", " ")
        post_id = meta.get("post_id") if meta else None
        clean_slug = meta.get("clean_slug", slug) if meta else slug
        post_link = meta.get("post_link", "") if meta else ""
        ep_map = meta.get("ep_map", {}) if meta else {}

        chapter_st = f"tap-{ep}" if self.chapter_param_style == "tap" else str(ep)
        ajax_headers = {
            "Referer": f"{dom}/",
            "X-Requested-With": "XMLHttpRequest",
        }

        # Đảm bảo giữ cả 4K lẫn 1080P (V1/V2), Vietsub & Thuyết Minh
        server_queries: List[Tuple[str, List[str], str, str, str]] = [
            ("1", ["vip4kv2", "vip4k"], "4K", "4K Vietsub", f"💎 [{self.name}] 4K Vietsub (VIP 4K)"),
            ("1", ["pro"], "1080p", "1080P V2 Vietsub", f"⚡ [{self.name}] 1080P Vietsub (Server V2)"),
            ("1", ["tiktik"], "1080p", "1080P V1 Vietsub", f"⚡ [{self.name}] 1080P Vietsub (Server V1)"),
            ("2", ["vip4kv2", "vip4k"], "4K", "4K Thuyết Minh", f"🎙️ [{self.name}] 4K Thuyết Minh (VIP 4K)"),
            ("2", ["pro"], "1080p", "1080P V2 Thuyết Minh", f"🎙️ [{self.name}] 1080P Thuyết Minh (Server V2)"),
            ("2", ["tiktik"], "1080p", "1080P V1 Thuyết Minh", f"🎙️ [{self.name}] 1080P Thuyết Minh (Server V1)"),
        ]

        streams: List[Dict[str, Any]] = []

        try:
            async with get_http_client() as client:
                async def fetch_sv(sv: str, try_types: List[str], qual: str, short_name: str, label: str):
                    if not post_id:
                        return None
                    for tp in try_types:
                        try:
                            res = await client.get(
                                f"{dom}/player/player.php",
                                params={
                                    "action": "dox_ajax_player",
                                    "post_id": post_id,
                                    "chapter_st": chapter_st,
                                    "type": tp,
                                    "sv": sv,
                                },
                                headers=ajax_headers,
                                timeout=5.0,
                            )
                            m = re.search(r'src="([^"]+)"', res.text)
                            if not m:
                                continue
                            embed_url = m.group(1).strip()
                            if (
                                not embed_url
                                or embed_url.endswith("/embed/v/")
                                or embed_url.endswith("/embed/vt/")
                                or "not-found" in embed_url
                            ):
                                continue

                            direct_url = await self._try_extract_direct_video(client, embed_url, f"{dom}/")
                            if direct_url:
                                return {
                                    "name": f"{self.name}\n{short_name}",
                                    "title": f"🎬 {title} (Tập {ep:02d})\n{label}\n⚡ Phát trực tiếp trên TV & Nuvio",
                                    "url": direct_url,
                                    "behaviorHints": {
                                        "notWebReady": True,
                                        "proxyHeaders": {"request": {"Referer": f"{dom}/"}},
                                    },
                                    "_dedup_key": f"url:{direct_url}:{qual}",
                                }

                            watch_url = self._build_watch_url(dom, clean_slug, post_link, ep, sv, ep_map)
                            return {
                                "name": f"{self.name}\n{short_name}",
                                "title": f"🎬 {title} (Tập {ep:02d})\n{label}\n🌐 Mở Web (PC/Mobile) • {dom.replace('https://', '')}",
                                "externalUrl": watch_url,
                                "_dedup_key": f"ext:{watch_url}:{short_name}",
                            }
                        except Exception:
                            continue
                    return None

                sv_tasks = [fetch_sv(sv, tps, q, sn, lb) for sv, tps, q, sn, lb in server_queries]

                # Tìm thêm luồng HLS trực tiếp (.m3u8) từ KKPhim để Smart TV xem mượt 100%
                kk_base = (config or {}).get("kkphimDomains", "https://phimapi.com").split(",")[0].strip() or "https://phimapi.com"
                hls_tasks = []
                alias_slug = HH3D_SLUG_ALIASES.get(clean_slug)
                if alias_slug:
                    hls_tasks.append(fetch_kkphim_streams_by_id(f"kk:{alias_slug}:{ep}", base_api=kk_base))
                hls_tasks.append(search_kkphim_streams_for_title(title, season=None, episode=ep, base_api=kk_base))
                slug_as_query = clean_slug.replace("-", " ")
                if slug_as_query.lower() != title.lower() and to_slug(title) != clean_slug:
                    hls_tasks.append(search_kkphim_streams_for_title(slug_as_query, season=None, episode=ep, base_api=kk_base))

                all_results = await asyncio.gather(*sv_tasks, *hls_tasks, return_exceptions=True)
                sv_results = [r for r in all_results[: len(sv_tasks)] if isinstance(r, dict)]

                # 1. Đưa các luồng HLS trực tiếp (chạy được trên Tivi) lên đầu
                seen_m3u8 = set()
                for r in all_results[len(sv_tasks) :]:
                    if isinstance(r, list):
                        for s in r:
                            u = s.get("url")
                            if not u or u in seen_m3u8:
                                continue
                            seen_m3u8.add(u)
                            raw_name = s.get("name", "")
                            is_dub = any(k in raw_name.lower() for k in ("thuyết minh", "lồng tiếng", "long tieng", "thuyet minh"))
                            tag = "Thuyết Minh" if is_dub else "Vietsub"
                            icon = "🎙️" if is_dub else "⚡"

                            streams.append({
                                "name": f"{self.name} • HLS\n1080P {tag}",
                                "title": f"🎬 {title} (Tập {ep:02d})\n{icon} Phát trực tiếp TV/Nuvio • {tag} 1080P Full HD\n⚡ Không quảng cáo • Xem mượt trên Tivi",
                                "url": u,
                            })
                            streams.append({
                                "name": f"{self.name} • HLS\n4K {tag}",
                                "title": f"🎬 {title} (Tập {ep:02d})\n💎 Phát trực tiếp TV/Nuvio • {tag} Super CDN\n⚡ Dự phòng tốc độ cao",
                                "url": u,
                            })

                # 2. Đưa các luồng trích xuất trực tiếp từ site lên trước, externalUrl xuống dưới
                # Lưu ý: giữ cả 4K và 1080P, không loại bỏ 1080P khi trùng watch_url với 4K!
                seen_keys = set()
                direct_sv = [item for item in sv_results if item.get("url")]
                ext_sv = [item for item in sv_results if item.get("externalUrl")]

                for item in direct_sv + ext_sv:
                    k = item.pop("_dedup_key", None)
                    if k and k in seen_keys:
                        continue
                    if k:
                        seen_keys.add(k)
                    streams.append(item)

        except Exception as e:
            logger.warning("[%s] Lỗi trích xuất stream %s: %s", self.id, item_id, e)

        return streams


class HoatHinh3DProvider(DoxWordPressDonghuaProvider):
    id = "hh3d"
    name = "HoatHinh3D (HH3D)"
    icon = "⚔️"
    description = "Trang Hoạt Hình 3D Trung Quốc (hoathinh3d.ee / .cv / .in)"
    id_prefix = "hh3d:"
    default_domains = ["https://hoathinh3d.ee", "https://hoathinh3d.cv", "https://hoathinh3d.in"]
    watch_path_style = "xem-phim"
    chapter_param_style = "num"
    catalog_toggle_key = "enableHh3dCatalog"
    catalog_toggle_label = "Hiển thị Danh mục HoatHinh3D trên Trang chủ Nuvio"
    catalog_definitions = [
        {
            "type": "series",
            "id": "hh3d_donghua",
            "name": "🇻🇳 HoatHinh3D (Donghua 3D)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        }
    ]
    order = 60


class HoatHinh3DSiProvider(DoxWordPressDonghuaProvider):
    id = "hh3d_si"
    name = "HoatHinh3D.si"
    icon = "🐉"
    description = "Trang Hoạt Hình 3D dự phòng riêng (hoathinh3d.si)"
    id_prefix = "hh3dsi:"
    default_domains = ["https://hoathinh3d.si"]
    watch_path_style = "xem-phim"
    chapter_param_style = "num"
    catalog_toggle_key = "enableHh3dSiCatalog"
    catalog_toggle_label = "Hiển thị Danh mục HoatHinh3D.si trên Trang chủ Nuvio"
    catalog_definitions = [
        {
            "type": "series",
            "id": "hh3dsi_donghua",
            "name": "🇻🇳 HoatHinh3D.si (Donghua 3D)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        }
    ]
    order = 61


class YanHH3DProvider(DoxWordPressDonghuaProvider):
    id = "yanhh3d"
    name = "YanHH3D"
    icon = "🔥"
    description = "Trang Hoạt Hình 3D YanHH3D (yanhh3d.ee)"
    id_prefix = "yanhh3d:"
    default_domains = ["https://yanhh3d.ee"]
    watch_path_style = "post-link"
    chapter_param_style = "tap"
    catalog_toggle_key = "enableYanHh3dCatalog"
    catalog_toggle_label = "Hiển thị Danh mục YanHH3D trên Trang chủ Nuvio"
    catalog_definitions = [
        {
            "type": "series",
            "id": "yanhh3d_donghua",
            "name": "🇻🇳 YanHH3D (Donghua 3D)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        }
    ]
    order = 62


class HHKungFuProvider(DoxWordPressDonghuaProvider):
    id = "hhkungfu"
    name = "HHKungFu"
    icon = "🥋"
    description = "Trang Hoạt Hình 3D HHKungFu (hhkungfu.ee)"
    id_prefix = "hhkungfu:"
    default_domains = ["https://hhkungfu.ee"]
    watch_path_style = "watch"
    chapter_param_style = "tap"
    catalog_toggle_key = "enableHhKungFuCatalog"
    catalog_toggle_label = "Hiển thị Danh mục HHKungFu trên Trang chủ Nuvio"
    catalog_definitions = [
        {
            "type": "series",
            "id": "hhkungfu_donghua",
            "name": "🇻🇳 HHKungFu (Donghua 3D)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        }
    ]
    order = 63


PROVIDERS = [
    HoatHinh3DProvider(),
    HoatHinh3DSiProvider(),
    YanHH3DProvider(),
    HHKungFuProvider(),
]
