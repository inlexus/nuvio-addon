import sys

# Đảm bảo terminal Windows không bị lỗi Unicode font
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

import asyncio
import hashlib
import logging
import os
import re
import urllib.parse
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from config_parser import decode_config, load_saved_config, save_config_to_file
from providers.registry import registry
from scrapers.custom import fetch_custom_source
from utils.hls_proxy import router as hls_proxy_router
from utils.http_client import TTLCache, close_http_client, get_http_client, init_http_client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("nuvio.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_http_client()
    registry.discover()
    logger.info("Đã nạp %d nguồn dữ liệu vào ProviderRegistry.", len(registry.all_providers()))
    yield
    await close_http_client()


app = FastAPI(title="Nuvio Addon Studio", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(hls_proxy_router)


def get_resource_dir(sub_dir: str) -> str:
    base_dir = (
        os.path.dirname(sys.executable)
        if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.abspath(__file__))
    )
    local_path = os.path.join(base_dir, sub_dir)
    if os.path.isdir(local_path):
        return local_path
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundle_path = os.path.join(sys._MEIPASS, sub_dir)
        if os.path.isdir(bundle_path):
            return bundle_path
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), sub_dir)


static_dir = get_resource_dir("static")
templates_dir = get_resource_dir("templates")

app.mount("/static", StaticFiles(directory=static_dir), name="static")
templates = Jinja2Templates(directory=templates_dir)

# Bộ nhớ đệm có giới hạn dung lượng & TTL
torrent_meta_cache = TTLCache(max_size=1024, ttl_seconds=3600 * 6)
meta_title_cache = TTLCache(max_size=1024, ttl_seconds=3600 * 24)


def parse_magnet_or_hash(query: str) -> Optional[str]:
    """Trích xuất 40 ký tự infoHash nếu người dùng dán link magnet hoặc hash trực tiếp."""
    if not query:
        return None
    q = urllib.parse.unquote(query).strip()
    if "urn:btih:" in q:
        m = re.search(r"urn:btih:([a-fA-F0-9]{40})", q, re.IGNORECASE)
        if m:
            return m.group(1).lower()
    elif len(q) == 40 and re.match(r"^[a-fA-F0-9]{40}$", q):
        return q.lower()
    return None


async def get_meta_title(item_type: str, item_id: str) -> str:
    """Lấy tiêu đề phim/anime từ Cinemeta hoặc Kitsu (có TTL Cache 24h)."""
    cache_key = f"{item_type}:{item_id}"
    cached = meta_title_cache.get(cache_key)
    if cached is not None:
        return cached

    title = ""
    async with get_http_client() as client:
        if item_id.startswith("kitsu:"):
            kitsu_parts = item_id.split(":")
            kitsu_id = kitsu_parts[1] if len(kitsu_parts) > 1 else ""
            if kitsu_id:
                try:
                    res = await client.get(f"https://kitsu.io/api/edge/anime/{kitsu_id}", timeout=3.5)
                    if res.status_code == 200:
                        attrs = res.json().get("data", {}).get("attributes", {})
                        title = attrs.get("canonicalTitle") or attrs.get("titles", {}).get("en") or ""
                except Exception:
                    pass
        else:
            imdb_id = item_id.split(":")[0]
            meta_type = "series" if item_type in ("series", "anime") else "movie"
            try:
                res = await client.get(f"https://v3-cinemeta.strem.io/meta/{meta_type}/{imdb_id}.json", timeout=3.5)
                if res.status_code == 200:
                    title = res.json().get("meta", {}).get("name", "")
            except Exception:
                pass

    if title:
        meta_title_cache.set(cache_key, title)
    return title


def build_manifest(config: dict) -> dict:
    name = config.get("addonName") or "Nuvio Free Torrents"
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()
    version = f"2.0.{int(digest[:4], 16) % 1000}"

    catalogs: List[Dict[str, Any]] = []
    id_prefixes = ["tt", "kitsu", "torrent:"]

    for p in registry.get_enabled_providers(config):
        if p.id_prefix and p.id_prefix not in id_prefixes:
            id_prefixes.append(p.id_prefix)
        catalogs.extend(p.get_catalogs(config))

    catalogs.extend([
        {
            "type": "movie",
            "id": "torrent_search_movie",
            "name": f"{name} (Tìm Torrent Phim Lẻ)",
            "extra": [{"name": "search", "isRequired": False}],
        },
        {
            "type": "series",
            "id": "torrent_search_series",
            "name": f"{name} (Tìm Torrent Phim Bộ)",
            "extra": [{"name": "search", "isRequired": False}],
        },
    ])

    return {
        "id": "org.nuvio.custom.torrents",
        "version": version,
        "name": name,
        "description": f"Addon xem phim {name} trên Nuvio & Stremio - Hỗ trợ Torrent P2P, Vietsub HLS & Hoạt Hình 3D",
        "resources": ["stream", "catalog", "meta"],
        "types": ["movie", "series"],
        "idPrefixes": id_prefixes,
        "catalogs": catalogs,
    }


# 1. Trang Web UI Cấu hình
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/configure", response_class=HTMLResponse)
async def configure(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


# 2. API Danh sách Provider tự động phát hiện cho Web Studio
@app.get("/api/providers")
async def get_providers_api():
    return {"providers": registry.to_api_metadata()}


# 2.1 API Test Kết nối Domain / Mirror
@app.get("/api/test-connection")
async def test_connection(url: str):
    if not url:
        return {"status": "error", "message": "URL không được để trống"}

    domains = [d.strip() for d in url.split(",") if d.strip()]
    if not domains:
        return {"status": "error", "message": "Không tìm thấy URL hợp lệ"}

    async def check_single(client, d: str) -> dict:
        target = d.rstrip("/")
        if not target.startswith("http://") and not target.startswith("https://"):
            target = f"https://{target}"

        domain_name = target.split("//")[-1].split("/")[0]
        if "apibay" in target or "pirate-proxy" in target:
            clean_target = f"{target}/q.php?q=test"
        else:
            clean_target = (
                target.replace("{imdb}", "tt0145487")
                .replace("{query}", "test")
                .replace("{season}", "1")
                .replace("{episode}", "1")
            )

        start_time = asyncio.get_event_loop().time()
        try:
            res = await client.get(clean_target, timeout=4.5)
            latency = int((asyncio.get_event_loop().time() - start_time) * 1000)

            if res.status_code < 400:
                return {"domain": domain_name, "status": "ok", "message": f"{domain_name}: Tốt ({latency}ms)"}

            res_api = await client.get(f"{target}/q.php?q=test", timeout=4.0)
            if res_api.status_code == 200:
                return {"domain": domain_name, "status": "ok", "message": f"{domain_name}: API Tốt ({latency}ms)"}

            return {"domain": domain_name, "status": "warn", "message": f"{domain_name}: HTTP {res.status_code}"}
        except Exception as e:
            return {"domain": domain_name, "status": "error", "message": f"{domain_name}: Lỗi ({type(e).__name__})"}

    async with get_http_client() as client:
        results = await asyncio.gather(*(check_single(client, d) for d in domains))

    working = [r for r in results if r["status"] == "ok"]
    total = len(results)
    overall = "ok" if working else "error"
    msg = (
        f"Tất cả {total}/{total} tên miền hoạt động tốt!"
        if len(working) == total
        else (f"{len(working)}/{total} tên miền hoạt động tốt!" if working else f"0/{total} tên miền kết nối được.")
    )

    return {
        "status": overall,
        "working_count": len(working),
        "total_count": total,
        "message": msg,
        "details": [r["message"] for r in results],
    }


# 2.2 API Test Tìm Kiếm Thật cho Custom Source
@app.post("/api/test-custom-source")
async def test_custom_source_api(request: Request):
    try:
        body = await request.json()
        source = body.get("source", {})
        query = (body.get("query") or "Dune").strip()
        params = {"imdb_id": "tt1160419", "season": 1, "episode": 1, "query": query}
        results = await fetch_custom_source(source, params)
        sample_titles = [r.get("title", "").split("\n")[0] for r in results[:3]]
        return {
            "status": "ok" if results else "warn",
            "count": len(results),
            "message": f"Tìm thấy {len(results)} luồng cho '{query}'" if results else f"Không tìm thấy kết quả cho '{query}'",
            "samples": sample_titles,
        }
    except Exception as e:
        return {"status": "error", "count": 0, "message": f"Lỗi kiểm tra: {e}"}


# 2.3 API Lấy & Lưu Cấu hình mặc định
@app.get("/api/get-config")
async def get_active_config():
    return load_saved_config()


@app.post("/api/save-config")
async def save_active_config(request: Request):
    try:
        data = await request.json()
        if isinstance(data, dict):
            if save_config_to_file(data):
                return {"status": "ok", "message": "Đã lưu cấu hình thành công vào máy chủ!"}
        return {"status": "error", "message": "Dữ liệu cấu hình không hợp lệ"}
    except Exception as e:
        return {"status": "error", "message": f"Lỗi: {e}"}


# 3. Manifest Endpoints
@app.get("/manifest.json")
async def manifest_default():
    cfg = load_saved_config()
    res = JSONResponse(content=build_manifest(cfg))
    res.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    res.headers["Pragma"] = "no-cache"
    res.headers["Expires"] = "0"
    return res


@app.get("/{config}/manifest.json")
async def manifest_configured(config: str):
    cfg = decode_config(config)
    res = JSONResponse(content=build_manifest(cfg))
    res.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return res


# 4. Catalog Search Handler
async def handle_catalog_request(
    config: dict,
    item_type: str,
    catalog_id: str,
    request: Request,
    extra_str: str = "",
    search_param: str = "",
) -> dict:
    raw_url = str(request.url) if request else ""
    magnet_hash = parse_magnet_or_hash(raw_url)
    query = ""
    genre = ""
    skip = 0

    if not magnet_hash:
        query = search_param or ""
        if extra_str:
            clean_extra = extra_str.replace(".json", "")
            if "search=" in clean_extra:
                query = clean_extra.split("search=")[-1].split("&")[0]
            if "genre=" in clean_extra:
                genre = clean_extra.split("genre=")[-1].split("&")[0]
            if "skip=" in clean_extra:
                try:
                    skip = int(clean_extra.split("skip=")[-1].split("&")[0])
                except Exception:
                    pass
        if request and hasattr(request, "query_params"):
            if not query and "search" in request.query_params:
                query = request.query_params.get("search", "")
            if not genre and "genre" in request.query_params:
                genre = request.query_params.get("genre", "")
            if "skip" in request.query_params:
                try:
                    skip = int(request.query_params.get("skip", 0))
                except Exception:
                    pass

        query = urllib.parse.unquote(query).strip()
        genre = urllib.parse.unquote(genre).strip()
        magnet_hash = parse_magnet_or_hash(query)

    page = (skip // 24) + 1

    # Kiểm tra xem catalog_id có thuộc về 1 Provider cụ thể nào không
    owner_provider = registry.get_provider_by_catalog_id(catalog_id)
    if owner_provider:
        logger.info("[CATALOG %s] >>> id='%s', Trang=%d, Tu khoa='%s', The loai='%s'", owner_provider.id, catalog_id, page, query, genre)
        try:
            items = await owner_provider.get_catalog(catalog_id, page=page, search=query, config=config, genre=genre)
        except TypeError:
            items = await owner_provider.get_catalog(catalog_id, page=page, search=query, config=config)
        return {"metas": items}

    # Dán Magnet/InfoHash trực tiếp
    if magnet_hash:
        torrent_meta_cache.set(magnet_hash, {"name": "▶️ Phát Video từ Magnet Link", "size": "P2P Stream", "seeds": 10})
        return {
            "metas": [
                {
                    "id": f"torrent:{magnet_hash}",
                    "type": item_type,
                    "name": "▶️ Phát Video từ Magnet Link",
                    "poster": "https://placehold.co/300x450/1e1b4b/38bdf8?text=PLAY+MAGNET",
                    "description": f"Hash: {magnet_hash}\nNhấn vào đây để Nuvio phát trực tiếp video từ torrent này!",
                }
            ]
        }

    if not query:
        return {"metas": []}

    logger.info("[CATALOG SEARCH] >>> Type=%s, Query='%s'", item_type, query)
    tasks = []
    for p in registry.get_enabled_providers(config):
        if p.supports_global_search:
            tasks.append(p.get_catalog(catalog_id, page=page, search=query, config=config))

    params = {"imdb_id": "", "season": 1, "episode": 1, "query": query}
    for src in config.get("customSources", []):
        if isinstance(src, dict) and src.get("enabled", True):
            tasks.append(fetch_custom_source(src, params))

    results = await asyncio.gather(*tasks, return_exceptions=True)
    metas: List[Dict[str, Any]] = []
    seen_hashes = set()

    for r in results:
        if not isinstance(r, list):
            continue
        for t in r:
            if t.get("id") and registry.get_provider_by_item_id(t["id"]):
                metas.append(t)
                continue

            h = t.get("infoHash", "").lower()
            if not h or h in seen_hashes:
                continue
            seen_hashes.add(h)

            title = t.get("title", "").split("\n")[0]
            seeds = t.get("seeds", 0)
            size = t.get("size", "")
            quality = t.get("quality", "").upper()

            torrent_meta_cache.set(h, {"name": title, "size": size, "seeds": seeds, "quality": quality})
            encoded_title = urllib.parse.quote(title[:24])
            metas.append({
                "id": f"torrent:{h}",
                "type": item_type,
                "name": title,
                "poster": f"https://placehold.co/300x450/0f172a/38bdf8?text={encoded_title}",
                "description": f"💾 {size} | 👤 {seeds} seeds | [{quality}]",
                "releaseInfo": quality,
            })

    return {"metas": metas[:40]}


@app.get("/catalog/{item_type}/{catalog_id}.json")
async def catalog_default_clean(item_type: str, catalog_id: str, request: Request, search: Optional[str] = None):
    return await handle_catalog_request(load_saved_config(), item_type, catalog_id, request=request, search_param=search or "")


@app.get("/{config}/catalog/{item_type}/{catalog_id}.json")
async def catalog_config_clean(config: str, item_type: str, catalog_id: str, request: Request, search: Optional[str] = None):
    return await handle_catalog_request(decode_config(config), item_type, catalog_id, request=request, search_param=search or "")


@app.get("/catalog/{item_type}/{catalog_id}/{extra:path}")
async def catalog_default_extra(item_type: str, catalog_id: str, extra: str, request: Request, search: Optional[str] = None):
    return await handle_catalog_request(load_saved_config(), item_type, catalog_id, request=request, extra_str=extra, search_param=search or "")


@app.get("/{config}/catalog/{item_type}/{catalog_id}/{extra:path}")
async def catalog_config_extra(config: str, item_type: str, catalog_id: str, extra: str, request: Request, search: Optional[str] = None):
    return await handle_catalog_request(decode_config(config), item_type, catalog_id, request=request, extra_str=extra, search_param=search or "")


# 5. Meta Endpoint
@app.get("/meta/{item_type}/{item_id}.json")
@app.get("/{config}/meta/{item_type}/{item_id}.json")
async def meta_detail(item_type: str, item_id: str, config: Optional[str] = None):
    cfg = decode_config(config) if config else load_saved_config()
    owner_provider = registry.get_provider_by_item_id(item_id)
    if owner_provider and owner_provider.supports_meta:
        meta = await owner_provider.get_meta(item_type, item_id, config=cfg)
        return {"meta": meta or {}}

    if item_id.startswith("torrent:"):
        h = item_id.replace("torrent:", "").lower()
        cached = torrent_meta_cache.get(h) or {}
        title = cached.get("name") or "Torrent Video"
        size = cached.get("size", "")
        seeds = cached.get("seeds", "")
        return {
            "meta": {
                "id": item_id,
                "type": item_type,
                "name": title,
                "poster": f"https://placehold.co/300x450/0f172a/38bdf8?text={urllib.parse.quote(title[:20])}",
                "description": f"Phát video trực tiếp từ torrent.\n💾 Dung lượng: {size} | 👤 Seeders: {seeds}",
                "background": "https://placehold.co/1280x720/070a13/white?text=Nuvio+Player",
            }
        }
    return {"meta": {}}


# 6. Core Stream Handler
async def handle_stream_request(config: dict, item_type: str, item_id: str) -> dict:
    logger.info("[STREAM] >>> Type=%s, ID=%s", item_type, item_id)
    addon_name = config.get("addonName") or "Nuvio Free Torrents"

    # Nếu item_id thuộc về một provider có prefix riêng (kk:, hh3d:, hh3dsi:, yanhh3d:, hhkungfu:...)
    owner_provider = registry.get_provider_by_item_id(item_id)
    if owner_provider:
        prov_streams = await owner_provider.get_streams(item_type, item_id, config=config)
        formatted = []
        for s in prov_streams:
            item = dict(s)
            item["name"] = f"{addon_name}\n{s.get('name', owner_provider.name)}"
            formatted.append(item)
        return {"streams": formatted}

    # Nếu click vào torrent tìm kiếm trực tiếp từ Catalog
    if item_id.startswith("torrent:"):
        h = item_id.replace("torrent:", "").lower()
        cached = torrent_meta_cache.get(h) or {}
        title = cached.get("name") or "Torrent Video"
        return {
            "streams": [
                {
                    "name": f"{addon_name}\n[Direct Torrent]",
                    "title": f"{title}\n👤 {cached.get('seeds', 10)} seeds",
                    "infoHash": h,
                }
            ]
        }

    # Tìm kiếm theo IMDb / Kitsu qua tất cả các provider đang bật
    qualities = config.get("qualities", ["4k", "1080p", "720p", "480p"])
    exclude_cam = config.get("excludeCam", True)
    min_seeds = config.get("minSeeds", 1)
    max_streams = config.get("maxStreams", 12)
    sort_by = config.get("sortBy", "seeds")

    parts = item_id.split(":")
    imdb_id = parts[0]
    season = 1
    episode = 1
    if len(parts) > 2 and parts[2].isdigit():
        season = int(parts[1]) if parts[1].isdigit() else 1
        episode = int(parts[2])
    elif len(parts) > 1 and parts[1].isdigit():
        episode = int(parts[1])

    title_query = await get_meta_title(item_type, item_id)
    tasks = []
    for p in registry.get_enabled_providers(config):
        if p.supports_stream and not p.id_prefix:
            tasks.append(
                p.get_streams(item_type, item_id, title_query=title_query, season=season, episode=episode, config=config)
            )
        elif p.supports_stream and p.id == "kkphim" and title_query:
            tasks.append(
                p.get_streams(item_type, item_id, title_query=title_query, season=season, episode=episode, config=config)
            )

    params = {"imdb_id": imdb_id, "season": season, "episode": episode, "query": title_query or imdb_id}
    for source in config.get("customSources", []):
        if isinstance(source, dict) and source.get("enabled", True):
            tasks.append(fetch_custom_source(source, params))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    direct_streams: List[Dict[str, Any]] = []
    all_torrents: List[Dict[str, Any]] = []
    seen_hashes = set()

    for res in results:
        if not isinstance(res, list):
            continue
        for stream in res:
            if stream.get("url"):
                direct_streams.append(stream)
            elif stream.get("infoHash"):
                h = stream["infoHash"].lower()
                if h and h not in seen_hashes:
                    seen_hashes.add(h)
                    all_torrents.append(stream)

    filtered = []
    for s in all_torrents:
        q = s.get("quality", "").lower()
        seeds = s.get("seeds", 0)
        if exclude_cam and q == "cam":
            continue
        if qualities and q not in qualities:
            continue
        if seeds < min_seeds:
            continue
        filtered.append(s)

    quality_priority = {"4k": 4, "1080p": 3, "720p": 2, "480p": 1, "cam": 0}
    if sort_by == "quality":
        filtered.sort(key=lambda x: (quality_priority.get(x.get("quality", ""), 0), x.get("seeds", 0)), reverse=True)
    else:
        filtered.sort(key=lambda x: x.get("seeds", 0), reverse=True)

    response_streams: List[Dict[str, Any]] = []
    for ds in direct_streams:
        item = dict(ds)
        item["name"] = f"{addon_name}\n{ds.get('name', 'HLS')}"
        response_streams.append(item)

    for s in filtered[:max_streams]:
        raw_name = s.get("name", "Torrent")
        if "\n" in raw_name:
            p_part, q_part = raw_name.split("\n", 1)
            formatted_name = f"{addon_name}\n[{p_part.strip('[]')}] {q_part}"
        else:
            formatted_name = f"{addon_name}\n{raw_name}"

        response_streams.append({
            "name": formatted_name,
            "title": s.get("title"),
            "infoHash": s.get("infoHash"),
        })

    logger.info("[STREAM] <<< Trả về %d streams cho '%s'.", len(response_streams), addon_name)
    return {"streams": response_streams}


@app.get("/stream/{item_type}/{item_id}.json")
async def stream_default(item_type: str, item_id: str):
    return await handle_stream_request(load_saved_config(), item_type, item_id)


@app.get("/{config}/stream/{item_type}/{item_id}.json")
async def stream_configured(config: str, item_type: str, item_id: str):
    return await handle_stream_request(decode_config(config), item_type, item_id)


if __name__ == "__main__":
    import multiprocessing
    import threading
    import time
    import webbrowser

    multiprocessing.freeze_support()

    port = int(os.environ.get("PORT", 7860 if os.environ.get("SPACE_ID") else 7000))
    is_cloud = bool(os.environ.get("SPACE_ID") or os.environ.get("PORT"))

    print("=" * 65)
    print(" >>> NUVIO ADDON STUDIO - MÁY CHỦ ADDON TORRENT CHO NUVIO <<<")
    print("=" * 65)
    print(f" [✓] Cổng dịch vụ đang chạy: {port}")
    print(f" [✓] Trang quản trị (Studio) : http://127.0.0.1:{port}")
    print(f" [✓] Link cài đặt Addon Nuvio : http://127.0.0.1:{port}/manifest.json")
    if not is_cloud:
        print(" [✓] Đang tự động mở trình duyệt...")
        print(" [!] Gợi ý: Giữ cửa sổ này mở khi xem phim. Nhấn Ctrl+C để tắt.")
    print("=" * 65)

    if not is_cloud:
        def open_browser():
            time.sleep(1.2)
            try:
                webbrowser.open(f"http://127.0.0.1:{port}")
            except Exception:
                pass

        threading.Thread(target=open_browser, daemon=True).start()

    try:
        if getattr(sys, "frozen", False) or is_cloud:
            uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
        else:
            uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
    except Exception as e:
        err_msg = str(e)
        if "10048" in err_msg or "address already in use" in err_msg.lower():
            print("\n[!] LỖI: Cổng 7000 đang được sử dụng bởi một ứng dụng khác!")
            print("[!] Vui lòng tắt cửa sổ console hoặc server cũ đang chạy trước và mở lại.\n")
        else:
            print(f"\n[!] Lỗi khi chạy máy chủ: {e}\n")
        input("Nhấn phím Enter để đóng cửa sổ...")
