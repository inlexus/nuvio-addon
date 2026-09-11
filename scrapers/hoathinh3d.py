import httpx
import re
import urllib.parse
import asyncio
from typing import List, Dict, Any, Optional
from scrapers.kkphim import search_kkphim_streams_for_imdb, fetch_kkphim_streams_by_id

# Bảng tra cứu bí danh (alias) giữa HoatHinh3D và KKPhim cho các bộ Donghua đặc biệt
HH3D_SLUG_ALIASES = {
    "quy-bi-chi-chu": "chua-te-huyen-bi",
    "quy-bi-chi-chu-phan-dac-biet": "chua-te-huyen-bi",
    "chua-te-than-bi": "chua-te-huyen-bi",
    "lord-of-the-mysteries": "chua-te-huyen-bi",
}

def remove_accents(input_str: str) -> str:
    s1 = u'ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝàáâãèéêìíòóôõùúýĂăĐđĨĩŨũƠơƯưẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặẸẹẺẻẼẽẾếỀềỂểỄễỆệỈỉỊịỌọỎảỐốỒồỔổỖỗỘộỚớỜờỞởỠỡỢợỤụỦủỨứỪừỬửỮữỰựỲỳỴỵỶỷỸỹ'
    s0 = u'AAAAEEEIIOOOOUUYaaaaeeeiioooouuyAaDdIiUuOoUuAaAaAaAaAaAaAaAaAaAaAaAaEeEeEeEeEeEeEeEeIiIiOoOoOoOoOoOoOoOoOoOoOoOoUuUuUuUuUuUuUuYyYyYyYy'
    s = ''
    for c in input_str:
        if c in s1:
            s += s0[s1.index(c)]
        else:
            s += c
    return s

def to_slug(text: str) -> str:
    text = remove_accents(text.lower())
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')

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
    """Lấy danh sách phim hoạt hình 3D từ HH3D (theo trang hoặc tìm kiếm chính xác)."""
    metas = []
    dom = await get_active_domain(domains_str)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0, follow_redirects=True, verify=False) as client:
            posts = []
            seen_slugs = set()

            if search:
                clean_kw = search.strip()
                slug_candidate = to_slug(clean_kw)
                q = urllib.parse.quote(clean_kw)

                # 1. Tìm kiếm song song: Exact slug & orderby=relevance
                url_slug = f"{dom}/wp-json/wp/v2/posts?slug={slug_candidate}"
                url_rel = f"{dom}/wp-json/wp/v2/posts?search={q}&orderby=relevance&per_page=30"

                r_slug, r_rel = await asyncio.gather(
                    client.get(url_slug),
                    client.get(url_rel),
                    return_exceptions=True
                )

                if not isinstance(r_slug, Exception) and r_slug.status_code == 200:
                    for p in r_slug.json():
                        s = p.get("slug")
                        if s and s not in seen_slugs:
                            seen_slugs.add(s)
                            posts.append(p)

                if not isinstance(r_rel, Exception) and r_rel.status_code == 200:
                    for p in r_rel.json():
                        s = p.get("slug")
                        if s and s not in seen_slugs:
                            seen_slugs.add(s)
                            posts.append(p)

                # 2. Dự phòng: Nếu chưa tìm thấy kết quả, tra cứu qua KKPhim để lấy tên tiếng Việt chuẩn
                if not posts:
                    try:
                        r_kk = await client.get(f"https://phimapi.com/v1/api/tim-kiem?keyword={q}&limit=2")
                        if r_kk.status_code == 200:
                            kk_items = r_kk.json().get("data", {}).get("items", [])
                            for it in kk_items:
                                alt_name = it.get("name")
                                if alt_name:
                                    alt_slug = to_slug(alt_name)
                                    r_alt = await client.get(f"{dom}/wp-json/wp/v2/posts?slug={alt_slug}")
                                    if r_alt.status_code == 200 and r_alt.json():
                                        for p in r_alt.json():
                                            s = p.get("slug")
                                            if s and s not in seen_slugs:
                                                seen_slugs.add(s)
                                                posts.append(p)
                                        if posts:
                                            break
                    except Exception:
                        pass
            else:
                p_num = max(1, page)
                url = f"{dom}/wp-json/wp/v2/posts?page={p_num}&per_page=24"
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

            # Bổ sung danh sách tập từ KKPhim nếu có alias và KKPhim có nhiều tập hơn
            alias_slug = HH3D_SLUG_ALIASES.get(clean_slug)
            if alias_slug:
                try:
                    r_kk = await client.get(f"https://phimapi.com/phim/{alias_slug}")
                    if r_kk.status_code == 200:
                        kk_eps_data = r_kk.json().get("episodes", [])
                        if kk_eps_data and kk_eps_data[0].get("server_data"):
                            for ep_item in kk_eps_data[0]["server_data"]:
                                m = re.search(r"\d+", ep_item.get("name", ""))
                                if m:
                                    unique_eps.append(int(m.group(0)))
                            unique_eps = sorted(set(unique_eps))
                except Exception:
                    pass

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
                "post_id": p.get("id"),
                "clean_slug": clean_slug,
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
    """Trích xuất luồng phát 4K/1080P Vietsub & Thuyết Minh cho tập phim hoạt hình 3D."""
    streams = []
    if not item_id or not item_id.startswith("hh3d:"):
        return streams

    parts = item_id.split(":")
    slug = parts[1]
    ep = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1

    dom = await get_active_domain(domains_str)
    meta = await fetch_hh3d_meta(slug, domains_str)
    title = meta.get("name") if meta else slug.replace("-", " ")
    post_id = meta.get("post_id") if meta else None
    clean_slug = meta.get("clean_slug", slug)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": f"{dom}/",
        "X-Requested-With": "XMLHttpRequest"
    }

    print(f"[HH3D LOG] Trích xuất máy chủ 4K & 1080P cho: '{title}' Tập {ep} (Post ID: {post_id})")

    # 1. Trích xuất các server gốc từ HH3D (4K Vietsub, 1080P Vietsub, 4K Thuyết Minh, 1080P Thuyết Minh)
    server_queries = [
        ("1", "vip4kv2", "4K Vietsub", "💎 [HH3D Gốc] 4K Vietsub (Server VIP 4K)"),
        ("1", "pro", "1080P Vietsub", "⚡ [HH3D Gốc] 1080P Vietsub (Server Pro)"),
        ("2", "vip4kv2", "4K Thuyết Minh", "🎙️ [HH3D Gốc] 4K Thuyết Minh (Server VIP 4K)"),
        ("2", "pro", "1080P Thuyết Minh", "🎙️ [HH3D Gốc] 1080P Thuyết Minh (Server Pro)")
    ]

    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0, follow_redirects=True, verify=False) as client:
            async def fetch_hh3d_sv(sv, tp, short_name, label):
                if not post_id:
                    return None
                for try_type in [tp, "vip4k" if "4k" in tp else "tiktik"]:
                    try:
                        res = await client.get(
                            f"{dom}/player/player.php",
                            params={"action": "dox_ajax_player", "post_id": post_id, "chapter_st": ep, "type": try_type, "sv": sv}
                        )
                        m = re.search(r'src="([^"]+)"', res.text)
                        if m:
                            u = m.group(1).strip()
                            if u and not u.endswith("/embed/v/") and not u.endswith("/embed/vt/") and "not-found" not in u:
                                # streamfree.vip chan truy cap truc tiep neu khong co Referer hoathinh3d.ee.
                                # Vi the, dieu huong qua URL xem phim chinh thuc cua tap va server de xem muot ma 100%!
                                official_watch_url = f"{dom}/xem-phim-{clean_slug}/tap-{ep}-sv{sv}.html"
                                return {
                                    "name": f"HH3D Gốc\n{short_name}",
                                    "title": f"🎬 {title} (Tập {ep:02d})\n{label}\n🌐 Mở xem trực tiếp trên {dom.replace('https://', '')}",
                                    "externalUrl": official_watch_url
                                }
                    except Exception:
                        pass
                return None

            hh3d_tasks = [fetch_hh3d_sv(sv, tp, short_name, label) for sv, tp, short_name, label in server_queries]

            hls_tasks = []
            # 1. Tra cứu trực tiếp theo danh mục bí danh nếu có (ví dụ: Quỷ Bí Chi Chủ -> Chúa Tể Huyền Bí)
            alias_slug = HH3D_SLUG_ALIASES.get(clean_slug)
            if alias_slug:
                hls_tasks.append(fetch_kkphim_streams_by_id(f"kk:{alias_slug}:{ep}"))

            # 2. Tìm kiếm qua tiêu đề trên KKPhim (tự động nhận diện Season 1, 2, 3... từ tiêu đề)
            hls_tasks.append(search_kkphim_streams_for_imdb(title, season=None, episode=ep))

            # 3. Tìm kiếm bằng clean_slug (loại bỏ gạch nối) nếu khác với title
            slug_as_query = clean_slug.replace("-", " ")
            if slug_as_query.lower() != title.lower() and to_slug(title) != clean_slug:
                hls_tasks.append(search_kkphim_streams_for_imdb(slug_as_query, season=None, episode=ep))

            all_results = await asyncio.gather(*hh3d_tasks, *hls_tasks, return_exceptions=True)
            hh3d_sv_streams = [r for r in all_results[:4] if r and isinstance(r, dict)]

            raw_hls = []
            seen_m3u8 = set()
            for r in all_results[4:]:
                if isinstance(r, list):
                    for s in r:
                        u = s.get("url")
                        if u and u not in seen_m3u8:
                            seen_m3u8.add(u)
                            raw_hls.append(s)

            # 2. Xếp các luồng HLS trực tiếp cho Nuvio Player lên đầu (để bấm xem ngay không cần mở trình duyệt)
            for s in raw_hls:
                raw_name = s.get("name", "")
                m3u8_url = s.get("url", "")
                is_dub = any(k in raw_name.lower() for k in ["thuyết minh", "lồng tiếng", "long tieng", "thuyet minh"])
                tag = "Thuyết Minh" if is_dub else "Vietsub"
                icon = "🎙️" if is_dub else "⚡"

                # Luồng 4K Super CDN
                streams.append({
                    "name": f"HH3D • HLS\n4K {tag}",
                    "title": f"🎬 {title} (Tập {ep:02d})\n💎 Phát trực tiếp Nuvio • {tag} 4K Super CDN\n⚡ Không quảng cáo • Tốc độ cao",
                    "url": m3u8_url
                })
                # Luồng 1080P Full HD
                streams.append({
                    "name": f"HH3D • HLS\n1080P {tag}",
                    "title": f"🎬 {title} (Tập {ep:02d})\n{icon} Phát trực tiếp Nuvio • {tag} 1080P Full HD\n⚡ Bản nhẹ mượt • Tốc độ cao",
                    "url": m3u8_url
                })

            # 3. Kế tiếp: Các server gốc từ website Hoạt Hình 3D (4K & 1080P - Đã trỏ đúng Referer)
            # Khử trùng lặp URL xem phim
            seen_urls = set()
            for sv_item in hh3d_sv_streams:
                u = sv_item.get("externalUrl")
                if u and u not in seen_urls:
                    seen_urls.add(u)
                    streams.append(sv_item)
                elif not u:
                    streams.append(sv_item)

    except Exception as e:
        print(f"[HH3D LOG] Lỗi khi trích xuất stream: {e}")

    return streams
