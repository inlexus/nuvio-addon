import json
import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import clean_html, parse_domains, to_slug
from utils.http_client import TTLCache, get_http_client

logger = logging.getLogger("nuvio.hh3dceo")

_hh3dceo_meta_cache = TTLCache(max_size=256, ttl_seconds=300)


def parse_all_sources_from_html(html_text: str) -> List[str]:
    """Trích xuất danh sách link .m3u8/.mp4 từ biến JS `var all_sources = [...]` của hh3d.ceo."""
    urls: List[str] = []
    m = re.search(r"var\s+all_sources\s*=\s*(\[[^\]]*\])", html_text, re.DOTALL)
    if m:
        raw_arr = m.group(1).replace("\\/", "/")
        try:
            parsed = json.loads(raw_arr)
            if isinstance(parsed, list):
                for u in parsed:
                    if isinstance(u, str) and u.strip().startswith("http"):
                        urls.append(u.strip())
        except Exception:
            for u in re.findall(r'["\'](https?://[^"\']+)["\']', raw_arr):
                urls.append(u.strip())
    if not urls:
        for u in re.findall(r'["\'](https?://[^"\']+\.(?:m3u8|mp4)[^"\']*)["\']', html_text):
            if u not in urls:
                urls.append(u)
    return urls


def extract_wp_poster(p: Dict[str, Any], dom: str = "") -> str:
    """Trích xuất ảnh bìa (cover/poster) từ nhiều định dạng WordPress REST API khác nhau."""
    # 1. WordPress core _embedded['wp:featuredmedia'] (hoạt động khi gọi ?_embed=1)
    embedded = p.get("_embedded")
    if isinstance(embedded, dict):
        media_list = embedded.get("wp:featuredmedia")
        if isinstance(media_list, list) and media_list:
            m0 = media_list[0]
            if isinstance(m0, dict):
                sizes = m0.get("media_details", {}).get("sizes", {}) if isinstance(m0.get("media_details"), dict) else {}
                for size_key in ("medium_large", "large", "full", "medium"):
                    s_url = sizes.get(size_key, {}).get("source_url") if isinstance(sizes.get(size_key), dict) else ""
                    if s_url:
                        return s_url
                if m0.get("source_url"):
                    return m0["source_url"]

    # 2. Yoast SEO JSON
    og_images = p.get("yoast_head_json", {}).get("og_image", []) if isinstance(p.get("yoast_head_json"), dict) else []
    if og_images and isinstance(og_images, list) and isinstance(og_images[0], dict) and og_images[0].get("url"):
        return og_images[0]["url"]

    # 3. Yoast / RankMath head HTML string
    yoast_head = p.get("yoast_head") or ""
    if isinstance(yoast_head, str) and yoast_head:
        m_og = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', yoast_head, re.I)
        if m_og:
            return m_og.group(1)

    # 4. Các field phổ biến khác của theme WP
    for key in ("jetpack_featured_media_url", "featured_image_url", "featured_media_src_url", "thumbnail", "poster"):
        val = p.get(key)
        if isinstance(val, str) and val.strip():
            u = val.strip()
            return u if u.startswith("http") else (urllib.parse.urljoin(dom + "/", u) if dom else u)

    # 5. Tìm thẻ <img> đầu tiên trong content/excerpt nếu có
    for block_key in ("content", "excerpt"):
        rendered = p.get(block_key, {}).get("rendered", "") if isinstance(p.get(block_key), dict) else ""
        if rendered:
            m_img = re.search(r'<img[^>]+(?:data-src|data-lazy-src|src)=["\'](https?://[^"\']+)["\']', rendered, re.I)
            if m_img:
                return m_img.group(1)

    return ""


class HH3DCeoProvider(BaseProvider):
    id = "hh3d_ceo"
    name = "HH3D.ceo"
    icon = "⚡"
    pill_label = "⚡ 3D Donghua HLS Trực Tiếp (TV OK)"
    pill_class = "hls"
    description = "Trang Hoạt Hình 3D phát trực tiếp HLS (.m3u8) qua ArtPlayer cho Tivi & Nuvio"
    types = ["series"]
    id_prefix = "hh3dceo:"
    default_domains = ["https://hh3d.ceo"]
    domains_label = "Tên miền / Mirrors:"

    supports_catalog = True
    supports_meta = True
    supports_stream = True
    supports_global_search = True

    has_catalog_toggle = True
    catalog_toggle_key = "enableHh3dCeoCatalog"
    catalog_toggle_label = "Hiển thị Danh mục HH3D.ceo trên Trang chủ Nuvio"
    catalog_definitions = [
        {
            "type": "series",
            "id": "hh3dceo_donghua",
            "name": "🇻🇳 HH3D.ceo (Donghua HLS Trực Tiếp)",
            "extra": [{"name": "search", "isRequired": False}, {"name": "skip", "isRequired": False}],
        }
    ]
    order = 56

    def _base_domain(self, config: Optional[Dict[str, Any]]) -> str:
        domains = parse_domains(self.get_domains_str(config or {}), self.default_domains)
        return domains[0] if domains else "https://hh3d.ceo"

    def _parse_wp_post(self, p: Dict[str, Any], dom: str) -> Dict[str, Any]:
        slug = p.get("slug", "")
        title = clean_html(p.get("title", {}).get("rendered", slug))
        img = extract_wp_poster(p, dom)
        if img and not img.startswith("http"):
            img = urllib.parse.urljoin(dom + "/", img)
        excerpt = clean_html(p.get("excerpt", {}).get("rendered", ""))
        year = str(p.get("date", ""))[:4]
        return {
            "id": f"{self.id_prefix}{slug}",
            "type": "series",
            "name": title,
            "poster": img or "https://placehold.co/300x450/1e1b4b/38bdf8?text=HH3D.ceo",
            "posterShape": "poster",
            "description": excerpt or title,
            "releaseInfo": year,
        }

    async def _html_catalog(self, client, dom: str, page: int, search: str) -> List[Dict[str, Any]]:
        metas: List[Dict[str, Any]] = []
        url = f"{dom}/?s={urllib.parse.quote(search)}" if search else (f"{dom}/page/{page}/" if page > 1 else dom)
        try:
            res = await client.get(url, timeout=8.0)
            if res.status_code != 200:
                return metas

            # Tách từng block thẻ <a> có chứa <img> (hỗ trợ cả src, data-src, data-lazy-src, background-image)
            blocks = re.findall(r"<a\b[^>]*href=[\"']([^\"'#?]+)[\"'][^>]*>(.*?)</a>", res.text, re.DOTALL | re.I)
            seen = set()
            for href, inner in blocks:
                full_href = href if href.startswith("http") else urllib.parse.urljoin(dom + "/", href)
                if not full_href.startswith(dom):
                    continue
                if any(x in full_href for x in ("/the-loai/", "/tag/", "/category/", "/wp-", "tap-", "/page/")):
                    continue

                # Tìm ảnh trong inner HTML
                m_img = re.search(
                    r'(?:data-lazy-src|data-src|src)=["\']([^"\']+\.(?:jpg|jpeg|png|webp|avif)[^"\']*)["\']',
                    inner,
                    re.I,
                )
                if not m_img:
                    m_img = re.search(r'background-image:\s*url\(["\']?([^"\')]+)["\']?\)', inner, re.I)
                if not m_img:
                    continue

                img = m_img.group(1).strip()
                if not img.startswith("http"):
                    img = urllib.parse.urljoin(dom + "/", img)

                slug = full_href.rstrip("/").split("/")[-1].replace(".html", "")
                if not slug or slug in seen:
                    continue
                seen.add(slug)

                m_alt = re.search(r'alt=["\']([^"\']+)["\']', inner, re.I)
                title = clean_html(m_alt.group(1)) if m_alt else clean_html(inner)
                if not title:
                    title = slug.replace("-", " ").title()

                metas.append({
                    "id": f"{self.id_prefix}{slug}",
                    "type": "series",
                    "name": title,
                    "poster": img,
                    "posterShape": "poster",
                    "description": title,
                    "releaseInfo": "",
                })
        except Exception as e:
            logger.warning("[hh3d_ceo] Lỗi HTML catalog: %s", e)
        return metas[:24]

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        dom = self._base_domain(config)
        metas: List[Dict[str, Any]] = []
        try:
            async with get_http_client() as client:
                if search:
                    q = urllib.parse.quote(search.strip())
                    slug_cand = to_slug(search.strip())
                    res = await client.get(
                        f"{dom}/wp-json/wp/v2/posts?_embed=1&search={q}&per_page=24",
                        timeout=7.0,
                    )
                    if res.status_code == 200 and "application/json" in res.headers.get("content-type", ""):
                        posts = res.json()
                        if isinstance(posts, list) and posts:
                            return [self._parse_wp_post(p, dom) for p in posts if p.get("slug")]
                    res2 = await client.get(f"{dom}/wp-json/wp/v2/posts?_embed=1&slug={slug_cand}", timeout=6.0)
                    if res2.status_code == 200 and "application/json" in res2.headers.get("content-type", ""):
                        posts = res2.json()
                        if isinstance(posts, list) and posts:
                            return [self._parse_wp_post(p, dom) for p in posts if p.get("slug")]
                    return await self._html_catalog(client, dom, page, search)

                res = await client.get(
                    f"{dom}/wp-json/wp/v2/posts?_embed=1&page={max(1, page)}&per_page=24",
                    timeout=7.0,
                )
                if res.status_code == 200 and "application/json" in res.headers.get("content-type", ""):
                    posts = res.json()
                    if isinstance(posts, list) and posts:
                        return [self._parse_wp_post(p, dom) for p in posts if p.get("slug")]
                return await self._html_catalog(client, dom, page, "")
        except Exception as e:
            logger.warning("[hh3d_ceo] Lỗi catalog: %s", e)
        return metas

    async def get_meta(
        self, item_type: str, item_id: str, config: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        clean_slug = item_id.replace(self.id_prefix, "").strip()
        if not clean_slug:
            return None

        dom = self._base_domain(config)
        cache_key = f"{dom}:{clean_slug}"
        cached = _hh3dceo_meta_cache.get(cache_key)
        if cached:
            return cached

        try:
            async with get_http_client() as client:
                r_post = await client.get(f"{dom}/wp-json/wp/v2/posts?_embed=1&slug={clean_slug}", timeout=6.0)
                posts = (
                    r_post.json()
                    if (r_post.status_code == 200 and "application/json" in r_post.headers.get("content-type", ""))
                    else []
                )
                if posts:
                    p = posts[0]
                    title = clean_html(p.get("title", {}).get("rendered", clean_slug))
                    img = extract_wp_poster(p, dom)
                    desc = clean_html(p.get("excerpt", {}).get("rendered", ""))
                    year = str(p.get("date", ""))[:4]
                    page_url = p.get("link") or f"{dom}/{clean_slug}"
                else:
                    title = clean_slug.replace("-", " ").title()
                    img = ""
                    desc = title
                    year = ""
                    page_url = f"{dom}/{clean_slug}"

                r_page = await client.get(page_url, timeout=7.0)
                if not img:
                    m_og = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', r_page.text, re.I)
                    if not m_og:
                        m_og = re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', r_page.text, re.I)
                    if m_og:
                        img = m_og.group(1).strip()

                ep_links = re.findall(
                    r'href=["\']([^"\']*?(?:tap-(\d+)|episode-(\d+))[^"\']*)["\']',
                    r_page.text,
                    re.IGNORECASE,
                )
                ep_map: Dict[int, str] = {}
                for href, ep1, ep2 in ep_links:
                    num_str = ep1 or ep2
                    if num_str and num_str.isdigit():
                        ep_n = int(num_str)
                        full_href = href if href.startswith("http") else urllib.parse.urljoin(dom + "/", href)
                        if ep_n not in ep_map:
                            ep_map[ep_n] = full_href

                if not ep_map and "all_sources" in r_page.text:
                    ep_map[1] = page_url

                videos = [
                    {
                        "id": f"{self.id_prefix}{clean_slug}:{ep}",
                        "title": f"Tập {ep:02d}",
                        "season": 1,
                        "episode": ep,
                        "released": year,
                    }
                    for ep in (sorted(ep_map.keys()) or [1])
                ]

                meta = {
                    "id": f"{self.id_prefix}{clean_slug}",
                    "clean_slug": clean_slug,
                    "ep_map": ep_map,
                    "type": "series",
                    "name": title,
                    "genres": ["Hoạt Hình 3D", "Donghua"],
                    "poster": img or "https://placehold.co/300x450/1e1b4b/38bdf8?text=HH3D.ceo",
                    "background": img or "https://placehold.co/1280x720/070a13/white?text=HH3D.ceo",
                    "logo": img,
                    "description": desc or title,
                    "releaseInfo": year,
                    "videos": videos,
                }
                _hh3dceo_meta_cache.set(cache_key, meta)
                return meta
        except Exception as e:
            logger.warning("[hh3d_ceo] Lỗi meta %s: %s", clean_slug, e)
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
        else:
            watch_urls.extend([
                f"{dom}/xem-phim-{slug}-tap-{ep}/",
                f"{dom}/{slug}-tap-{ep}/",
                f"{dom}/{slug}/tap-{ep}.html",
            ])

        streams: List[Dict[str, Any]] = []
        try:
            async with get_http_client() as client:
                for wurl in watch_urls:
                    res = await client.get(wurl, headers={"Referer": f"{dom}/"}, timeout=7.0)
                    if res.status_code != 200:
                        continue
                    sources = parse_all_sources_from_html(res.text)
                    if not sources:
                        continue

                    for idx, m3u8_url in enumerate(sources):
                        sv_num = idx + 1
                        streams.append({
                            "name": f"HH3D.ceo\n1080P Server {sv_num}",
                            "title": f"🎬 {title} (Tập {ep:02d})\n⚡ Phát trực tiếp HLS • Server {sv_num} • TV & Nuvio OK",
                            "url": m3u8_url,
                        })
                    if streams:
                        break
        except Exception as e:
            logger.warning("[hh3d_ceo] Lỗi stream %s: %s", item_id, e)

        return streams
