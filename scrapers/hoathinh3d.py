import httpx
import re
import urllib.parse
from typing import List, Dict, Any, Optional
from scrapers.kkphim import search_kkphim_streams_for_imdb

DEFAULT_DOMAINS = "https://hoathinh3d.ee, https://hoathinh3d.cv, https://hoathinh3d.in"
_active_domain_cache = None

def get_candidate_domains(domains_str: str = "") -> List[str]:
    raw = domains_str or DEFAULT_DOMAINS
    candidates = []
    for d in raw.split(","):
        d = d.strip()
        if not d:
            continue
        if not d.startswith("http://") and not d.startswith("https://"):
            d = f"https://{d}"
        candidates.append(d.rstrip("/"))
    return candidates or ["https://hoathinh3d.ee"]

async def get_active_domain(domains_str: str = "") -> str:
    global _active_domain_cache
    if _active_domain_cache:
        return _active_domain_cache

    candidates = get_candidate_domains(domains_str)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    async with httpx.AsyncClient(headers=headers, timeout=3.5, follow_redirects=True, verify=False) as client:
        for dom in candidates:
            try:
                r = await client.get(f"{dom}/wp-json/wp/v2/posts?per_page=1")
                if r.status_code == 200:
                    _active_domain_cache = dom
                    return dom
            except Exception:
                continue
    return candidates[0]

async def fetch_hh3d_catalog(page: int = 1, search: str = "", domains_str: str = "") -> List[Dict[str, Any]]:
    """Lấy danh sách phim hoạt hình 3D từ HH3D (theo trang hoặc tìm kiếm)."""
    metas = []
    dom = await get_active_domain(domains_str)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    if search:
        q = urllib.parse.quote(search)
        url = f"{dom}/wp-json/wp/v2/posts?search={q}&per_page=24"
    else:
        url = f"{dom}/wp-json/wp/v2/posts?page={page}&per_page=24"

    try:
        async with httpx.AsyncClient(headers=headers, timeout=5.0, follow_redirects=True, verify=False) as client:
            res = await client.get(url)
            if res.status_code == 200:
                posts = res.json()
                for p in posts:
                    slug = p.get("slug", "")
                    title = p.get("title", {}).get("rendered", slug)
                    title = re.sub(r"<[^>]+>", "", title).strip()

                    img = ""
                    og_images = p.get("yoast_head_json", {}).get("og_image", [])
                    if og_images and isinstance(og_images, list) and og_images[0].get("url"):
                        img = og_images[0].get("url")

                    excerpt = p.get("excerpt", {}).get("rendered", "")
                    excerpt = re.sub(r"<[^>]+>", "", excerpt).strip()
                    year = p.get("date", "")[:4]

                    metas.append({
                        "id": f"hh3d:{slug}",
                        "type": "series",
                        "name": title,
                        "poster": img or "https://placehold.co/300x450/1e1b4b/38bdf8?text=HH3D",
                        "posterShape": "poster",
                        "description": excerpt or title,
                        "releaseInfo": year
                    })
    except Exception as e:
        print(f"[HH3D LOG] Lỗi khi lấy catalog HH3D: {e}")

    return metas

async def fetch_hh3d_meta(slug: str, domains_str: str = "") -> Optional[Dict[str, Any]]:
    """Lấy đầy đủ thông tin chi tiết phim và danh sách tập phim hoạt hình 3D."""
    clean_slug = slug.replace("hh3d:", "").strip()
    dom = await get_active_domain(domains_str)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0, follow_redirects=True, verify=False) as client:
            # 1. Lấy thông tin bài viết từ REST API
            r_post = await client.get(f"{dom}/wp-json/wp/v2/posts?slug={clean_slug}")
            if r_post.status_code != 200:
                return None
            posts = r_post.json()
            if not posts:
                return None
            p = posts[0]

            title = p.get("title", {}).get("rendered", clean_slug)
            title = re.sub(r"<[^>]+>", "", title).strip()

            img = ""
            og_images = p.get("yoast_head_json", {}).get("og_image", [])
            if og_images and isinstance(og_images, list) and og_images[0].get("url"):
                img = og_images[0].get("url")

            desc = p.get("excerpt", {}).get("rendered", "")
            desc = re.sub(r"<[^>]+>", "", desc).strip()
            year = p.get("date", "")[:4]

            # 2. Lấy danh sách tập từ trang chi tiết phim
            page_url = p.get("link") or f"{dom}/{clean_slug}"
            r_page = await client.get(page_url)
            ep_matches = re.findall(r'href="[^"]*?/tap-(\d+)-sv\d+\.html"', r_page.text)
            unique_eps = sorted(set(int(ep) for ep in ep_matches if ep.isdigit()))

            videos = []
            if unique_eps:
                for ep in unique_eps:
                    videos.append({
                        "id": f"hh3d:{clean_slug}:{ep}",
                        "title": f"Tập {ep:02d}",
                        "season": 1,
                        "episode": ep,
                        "released": year
                    })
            else:
                videos.append({
                    "id": f"hh3d:{clean_slug}:1",
                    "title": "Tập 01",
                    "season": 1,
                    "episode": 1,
                    "released": year
                })

            return {
                "id": f"hh3d:{clean_slug}",
                "type": "series",
                "name": title,
                "genres": ["Hoạt Hình 3D", "Donghua", "Tu Tiên", "Huyền Huyễn"],
                "poster": img or "https://placehold.co/300x450/1e1b4b/38bdf8?text=HH3D",
                "background": img or "https://placehold.co/1280x720/070a13/white?text=HH3D+Player",
                "logo": img,
                "description": desc or title,
                "releaseInfo": year,
                "videos": videos
            }
    except Exception as e:
        print(f"[HH3D LOG] Lỗi khi lấy meta cho {clean_slug}: {e}")
        return None

async def fetch_hh3d_streams_by_id(item_id: str, domains_str: str = "") -> List[Dict[str, Any]]:
    """Trích xuất luồng phát trực tiếp .m3u8 tốc độ cao cho tập phim hoạt hình 3D."""
    streams = []
    if not item_id or not item_id.startswith("hh3d:"):
        return streams

    parts = item_id.split(":")
    slug = parts[1]
    ep = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1

    # Lấy tên phim từ slug hoặc meta
    meta = await fetch_hh3d_meta(slug, domains_str)
    title = meta.get("name") if meta else slug.replace("-", " ")

    print(f"[HH3D LOG] Tìm kiếm stream HLS cho: '{title}' Tập {ep}")
    raw_streams = await search_kkphim_streams_for_imdb(title, season=1, episode=ep)
    for s in raw_streams:
        raw_name = s.get("name", "Vietsub")
        sub_type = "Thuyết Minh" if "Thuyết Minh" in raw_name else "Vietsub"
        streams.append({
            "name": f"HH3D\n{sub_type}",
            "title": f"🎬 {title} (Tập {ep:02d})\n⚡ Phát trực tiếp HLS • {sub_type} • Tốc độ cao",
            "url": s.get("url")
        })

    return streams
