import httpx
import re
import urllib.parse
from typing import List, Dict, Any, Optional

BASE_API = "https://phimapi.com"
CDN_IMAGE = "https://phimimg.com"

def format_image_url(url: str) -> str:
    if not url:
        return ""
    if url.startswith("http://") or url.startswith("https://"):
        return url
    return f"{CDN_IMAGE.rstrip('/')}/{url.lstrip('/')}"

def clean_html(text: str) -> str:
    if not text:
        return ""
    clean = re.sub(r"<[^>]+>", "", text)
    return clean.strip()

async def fetch_kkphim_catalog(catalog_id: str, page: int = 1, search: str = "") -> List[Dict[str, Any]]:
    """Lấy danh sách phim theo danh mục hoặc tìm kiếm để hiển thị trang chủ Nuvio."""
    metas = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0, follow_redirects=True) as client:
            if search:
                # Tìm kiếm
                q = urllib.parse.quote(search)
                url = f"{BASE_API}/v1/api/tim-kiem?keyword={q}&limit=24"
                res = await client.get(url)
                if res.status_code == 200:
                    items = res.json().get("data", {}).get("items", [])
                    for it in items:
                        itype = "series" if it.get("type") in ["series", "hoathinh", "tvshows"] else "movie"
                        metas.append({
                            "id": f"kk:{it.get('slug')}",
                            "type": itype,
                            "name": it.get("name"),
                            "poster": format_image_url(it.get("poster_url") or it.get("thumb_url")),
                            "posterShape": "poster",
                            "description": it.get("origin_name") or it.get("name") or "",
                            "releaseInfo": str(it.get("year", ""))
                        })
                return metas

            # Danh mục thường
            if catalog_id == "kk_phim_moi":
                url = f"{BASE_API}/danh-sach/phim-moi-cap-nhat?page={page}"
                res = await client.get(url)
                if res.status_code == 200:
                    items = res.json().get("items", [])
                    for it in items:
                        metas.append({
                            "id": f"kk:{it.get('slug')}",
                            "type": "movie",
                            "name": it.get("name"),
                            "poster": format_image_url(it.get("poster_url") or it.get("thumb_url")),
                            "posterShape": "poster",
                            "description": it.get("origin_name") or "",
                            "releaseInfo": str(it.get("year", ""))
                        })
            else:
                cat_map = {
                    "kk_phim_le": "phim-le",
                    "kk_phim_bo": "phim-bo",
                    "kk_hoat_hinh": "hoat-hinh"
                }
                sub_path = cat_map.get(catalog_id, "phim-le")
                itype = "series" if catalog_id in ["kk_phim_bo", "kk_hoat_hinh"] else "movie"
                url = f"{BASE_API}/v1/api/danh-sach/{sub_path}?page={page}&limit=24"
                res = await client.get(url)
                if res.status_code == 200:
                    items = res.json().get("data", {}).get("items", [])
                    for it in items:
                        metas.append({
                            "id": f"kk:{it.get('slug')}",
                            "type": itype,
                            "name": it.get("name"),
                            "poster": format_image_url(it.get("poster_url") or it.get("thumb_url")),
                            "posterShape": "poster",
                            "description": it.get("origin_name") or "",
                            "releaseInfo": str(it.get("year", ""))
                        })
    except Exception as e:
        print(f"[KKPHIM LOG] Loi khi lay catalog {catalog_id}: {e}")

    return metas

async def fetch_kkphim_meta(slug: str) -> Optional[Dict[str, Any]]:
    """Lấy đầy đủ thông tin chi tiết phim, ảnh bìa, backdrop, tóm tắt và danh sách tập cho Nuvio."""
    if not slug:
        return None

    clean_slug = slug.replace("kk:", "").strip()
    url = f"{BASE_API}/phim/{clean_slug}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0, follow_redirects=True) as client:
            res = await client.get(url)
            if res.status_code != 200:
                return None
            data = res.json()
            movie = data.get("movie", {})
            if not movie:
                return None

            itype = "series" if movie.get("type") in ["series", "hoathinh", "tvshows"] else "movie"
            genres = [c.get("name") for c in movie.get("category", []) if c.get("name")]
            cast = movie.get("actor", []) if isinstance(movie.get("actor"), list) else []
            director = movie.get("director", []) if isinstance(movie.get("director"), list) else []

            poster = format_image_url(movie.get("poster_url") or movie.get("thumb_url"))
            background = format_image_url(movie.get("thumb_url") or movie.get("poster_url"))

            meta = {
                "id": f"kk:{clean_slug}",
                "type": itype,
                "name": movie.get("name", clean_slug),
                "genres": genres,
                "poster": poster,
                "background": background,
                "logo": poster,
                "description": clean_html(movie.get("content", "")),
                "releaseInfo": str(movie.get("year", "")),
                "director": director,
                "cast": cast
            }

            # Xử lý danh sách tập phim cho Phim Bộ (Series)
            episodes_data = data.get("episodes", [])
            if itype == "series" and episodes_data:
                videos = []
                # Lấy server đầu tiên (thường là Vietsub) để lập danh sách tập
                first_server = episodes_data[0].get("server_data", [])
                for ep_idx, ep_item in enumerate(first_server):
                    ep_name = ep_item.get("name", f"Tập {ep_idx + 1}")
                    ep_num = ep_idx + 1
                    m = re.search(r"\d+", ep_name)
                    if m:
                        ep_num = int(m.group(0))

                    videos.append({
                        "id": f"kk:{clean_slug}:{ep_num}",
                        "title": ep_name,
                        "season": 1,
                        "episode": ep_num,
                        "released": str(movie.get("year", ""))
                    })
                meta["videos"] = videos

            return meta
    except Exception as e:
        print(f"[KKPHIM LOG] Loi khi lay meta cho {clean_slug}: {e}")
        return None

async def fetch_kkphim_streams_by_id(item_id: str) -> List[Dict[str, Any]]:
    """Trích xuất link phát trực tiếp .m3u8 HLS cho phim lẻ hoặc tập phim bộ từ KKPhim."""
    streams = []
    if not item_id or not item_id.startswith("kk:"):
        return streams

    parts = item_id.split(":")
    clean_slug = parts[1]
    target_ep = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None

    url = f"{BASE_API}/phim/{clean_slug}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0, follow_redirects=True) as client:
            res = await client.get(url)
            if res.status_code != 200:
                return streams
            data = res.json()
            movie_name = data.get("movie", {}).get("name", clean_slug)
            episodes = data.get("episodes", [])

            for s in episodes:
                server_name = s.get("server_name", "Vietsub")
                server_data = s.get("server_data", [])
                if not server_data:
                    continue

                matched_ep = None
                if target_ep is None:
                    # Phim lẻ -> lấy tập đầu tiên
                    matched_ep = server_data[0]
                else:
                    # Phim bộ -> khớp theo số tập
                    for ep in server_data:
                        m = re.search(r"\d+", ep.get("name", ""))
                        if m and int(m.group(0)) == target_ep:
                            matched_ep = ep
                            break
                    if not matched_ep and target_ep <= len(server_data):
                        matched_ep = server_data[target_ep - 1]

                if matched_ep and matched_ep.get("link_m3u8"):
                    ep_title = matched_ep.get("name", "Full")
                    m3u8_url = matched_ep.get("link_m3u8")
                    streams.append({
                        "name": f"KKPhim\n{server_name}",
                        "title": f"🎬 {movie_name} ({ep_title})\n⚡ Phát trực tiếp HLS • {server_name} • Tốc độ cao",
                        "url": m3u8_url
                    })
    except Exception as e:
        print(f"[KKPHIM LOG] Loi khi lay stream cho {item_id}: {e}")

    return streams

def _score_search_item(it: dict, target_title: str, target_season: Optional[int]) -> int:
    name = (it.get("name") or "").lower()
    orig = (it.get("origin_name") or "").lower()
    slug = (it.get("slug") or "").lower()
    title_lower = target_title.lower()

    score = 0
    if target_season is not None:
        s_patterns = [f"season {target_season}", f"phần {target_season}", f"phan {target_season}", f"p{target_season}", f"s{target_season}"]
        if any(p in name or p in orig for p in s_patterns):
            score += 60
        elif any(f"season {i}" in orig or f"phần {i}" in name for i in range(1, 20)):
            score -= 40

    words = [w for w in re.split(r"\s+", title_lower) if len(w) > 1]
    if words:
        matched_words = sum(1 for w in words if w in orig or w in name or w in slug)
        score += int((matched_words / len(words)) * 40)

    if title_lower == orig.strip() or title_lower == name.strip():
        score += 30
    elif title_lower in orig or title_lower in name:
        score += 15

    return score

async def search_kkphim_streams_for_imdb(title: str, season: int = None, episode: int = None) -> List[Dict[str, Any]]:
    """Tìm kiếm phim trên KKPhim theo tiêu đề để bổ sung luồng phát Vietsub trực tiếp cho phim IMDb."""
    streams = []
    if not title:
        return streams

    clean_title = re.sub(r"[:\-\'\,\.\!\?\_]+", " ", title).strip()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        queries_to_try = []
        if season is not None:
            queries_to_try.append(f"{clean_title} Season {season}")
        queries_to_try.append(clean_title)

        async with httpx.AsyncClient(headers=headers, timeout=5.0, follow_redirects=True) as client:
            all_items = []
            for q_text in queries_to_try:
                q = urllib.parse.quote(q_text)
                search_url = f"{BASE_API}/v1/api/tim-kiem?keyword={q}&limit=6"
                res = await client.get(search_url)
                if res.status_code == 200:
                    found = res.json().get("data", {}).get("items", [])
                    if found:
                        all_items.extend(found)
                        if season is not None and "Season" in q_text:
                            break

            if not all_items:
                return streams

            # Chọn item có điểm khớp cao nhất
            best_item = None
            best_score = -1
            for it in all_items:
                sc = _score_search_item(it, clean_title, season)
                if sc > best_score:
                    best_score = sc
                    best_item = it

            if not best_item or best_score < 20:
                return streams

            matched_slug = best_item.get("slug")
            if not matched_slug:
                return streams

            print(f"[KKPHIM LOG] Khớp phim KKPhim '{best_item.get('name')}' ({matched_slug}) với điểm {best_score}")

            # Lấy stream của item này
            item_id = f"kk:{matched_slug}:{episode}" if (season is not None and episode is not None) else f"kk:{matched_slug}"
            return await fetch_kkphim_streams_by_id(item_id)
    except Exception as e:
        print(f"[KKPHIM LOG] Loi tim kiem KKPhim cho IMDb ({title}): {e}")

    return streams
