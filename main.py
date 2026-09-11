import sys

# Dam bao terminal Windows khong bi loi Unicode font
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

import os
import asyncio
import re
import urllib.parse
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
import httpx
import uvicorn

from config_parser import decode_config, DEFAULT_CONFIG, load_saved_config, save_config_to_file
from scrapers.yts import fetch_yts_streams
from scrapers.eztv import fetch_eztv_streams
from scrapers.nyaa import fetch_nyaa_streams
from scrapers.tpb import fetch_tpb_streams
from scrapers.custom import fetch_custom_source
from scrapers.kkphim import (
    fetch_kkphim_catalog,
    fetch_kkphim_meta,
    fetch_kkphim_streams_by_id,
    search_kkphim_streams_for_imdb
)
from scrapers.hoathinh3d import (
    fetch_hh3d_catalog,
    fetch_hh3d_meta,
    fetch_hh3d_streams_by_id
)

app = FastAPI(title="Nuvio Addon Studio")

# Cấu hình CORS để Nuvio/Stremio có thể truy xuất không bị chặn
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_resource_dir(sub_dir: str) -> str:
    # 1. Kiểm tra thư mục bên ngoài cạnh file .exe / main.py
    base_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    local_path = os.path.join(base_dir, sub_dir)
    if os.path.isdir(local_path):
        return local_path
    # 2. Kiểm tra thư mục được giải nén bên trong PyInstaller (_MEIPASS)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundle_path = os.path.join(sys._MEIPASS, sub_dir)
        if os.path.isdir(bundle_path):
            return bundle_path
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), sub_dir)

# Mount thư mục static và templates
static_dir = get_resource_dir("static")
templates_dir = get_resource_dir("templates")

app.mount("/static", StaticFiles(directory=static_dir), name="static")
templates = Jinja2Templates(directory=templates_dir)

# Bo nho dem tam thoi cho cac torrent tim kiem truc tiep
torrent_meta_cache: Dict[str, Dict[str, Any]] = {}

def parse_magnet_or_hash(query: str) -> Optional[str]:
    """Trich xuat 40 ky tu infoHash neu nguoi dung dan link magnet hoac hash truc tiep."""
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

# Helper: Lấy tiêu đề phim/anime từ Cinemeta hoặc Kitsu
async def get_meta_title(item_type: str, item_id: str) -> str:
    if item_id.startswith("kitsu:"):
        kitsu_parts = item_id.split(":")
        kitsu_id = kitsu_parts[1] if len(kitsu_parts) > 1 else ""
        if kitsu_id:
            url = f"https://kitsu.io/api/edge/anime/{kitsu_id}"
            try:
                async with httpx.AsyncClient(timeout=3.5, headers={"User-Agent": "Mozilla/5.0"}, verify=False) as client:
                    res = await client.get(url)
                    if res.status_code == 200:
                        attrs = res.json().get("data", {}).get("attributes", {})
                        return attrs.get("canonicalTitle") or attrs.get("titles", {}).get("en") or ""
            except Exception:
                pass
        return ""

    imdb_id = item_id.split(":")[0]
    meta_type = "series" if item_type in ["series", "anime"] else "movie"
    url = f"https://v3-cinemeta.strem.io/meta/{meta_type}/{imdb_id}.json"
    try:
        async with httpx.AsyncClient(timeout=3.5, verify=False) as client:
            res = await client.get(url)
            if res.status_code == 200:
                data = res.json()
                return data.get("meta", {}).get("name", "")
    except Exception:
        pass
    return ""

def build_manifest(config: dict) -> dict:
    name = config.get("addonName") or "Nuvio Free Torrents"
    name_hash = abs(hash(name)) % 1000
    version = f"1.4.{name_hash}"

    catalogs = []
    # KKPhim Catalogs (Phim Vietsub / Thuyết minh trực tiếp tốc độ cao)
    if "kkphim" in config.get("enabledProviders", []) and config.get("enableKkphimCatalog", True):
        catalogs.extend([
            {
                "type": "movie",
                "id": "kk_phim_moi",
                "name": "🇻🇳 Phim Mới Cập Nhật (KKPhim)",
                "extra": [
                    {"name": "search", "isRequired": False},
                    {"name": "skip", "isRequired": False}
                ]
            },
            {
                "type": "movie",
                "id": "kk_phim_le",
                "name": "🇻🇳 Phim Lẻ Vietsub (KKPhim)",
                "extra": [
                    {"name": "search", "isRequired": False},
                    {"name": "skip", "isRequired": False}
                ]
            },
            {
                "type": "series",
                "id": "kk_phim_bo",
                "name": "🇻🇳 Phim Bộ Vietsub (KKPhim)",
                "extra": [
                    {"name": "search", "isRequired": False},
                    {"name": "skip", "isRequired": False}
                ]
            },
            {
                "type": "series",
                "id": "kk_hoat_hinh",
                "name": "🇻🇳 Hoạt Hình & Anime (KKPhim)",
                "extra": [
                    {"name": "search", "isRequired": False},
                    {"name": "skip", "isRequired": False}
                ]
            }
        ])

    # HoatHinh3D Catalog (HH3D - Hoạt Hình 3D Trung Quốc)
    if "hh3d" in config.get("enabledProviders", []) and config.get("enableHh3dCatalog", True):
        catalogs.append({
            "type": "series",
            "id": "hh3d_donghua",
            "name": "🇻🇳 Hoạt Hình 3D Trung Quốc (HH3D)",
            "extra": [
                {"name": "search", "isRequired": False},
                {"name": "skip", "isRequired": False}
            ]
        })

    # Torrent Search Catalogs
    catalogs.extend([
        {
            "type": "movie",
            "id": "torrent_search_movie",
            "name": f"{name} (Tìm Torrent Phim Lẻ)",
            "extra": [
                {"name": "search", "isRequired": False}
            ]
        },
        {
            "type": "series",
            "id": "torrent_search_series",
            "name": f"{name} (Tìm Torrent Phim Bộ)",
            "extra": [
                {"name": "search", "isRequired": False}
            ]
        }
    ])

    return {
        "id": "org.nuvio.custom.torrents",
        "version": version,
        "name": name,
        "description": f"Addon xem phim {name} trên Nuvio & Stremio - Hỗ trợ Torrent P2P, Vietsub KKPhim & Hoạt Hình 3D",
        "resources": ["stream", "catalog", "meta"],
        "types": ["movie", "series"],
        "idPrefixes": ["tt", "kitsu", "torrent:", "kk:", "hh3d:"],
        "catalogs": catalogs
    }

# 1. Trang Web UI Cấu hình
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@app.get("/configure", response_class=HTMLResponse)
async def configure(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

# 2. API Test Kết nối Domain / Mirror ngay trên Web
@app.get("/api/test-connection")
async def test_connection(url: str):
    if not url:
        return {"status": "error", "message": "URL không được để trống"}

    domains = [d.strip() for d in url.split(",") if d.strip()]
    if not domains:
        return {"status": "error", "message": "Không tìm thấy URL hợp lệ"}

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    async def check_single(client: httpx.AsyncClient, d: str) -> dict:
        target = d.rstrip("/")
        if not target.startswith("http://") and not target.startswith("https://"):
            target = f"https://{target}"
        
        domain_name = target.split("//")[-1].split("/")[0]

        # apibay.org chan trang chu (403) nhung API /q.php hoat dong 100%
        if "apibay" in target or "pirate-proxy" in target:
            clean_target = f"{target}/q.php?q=test"
        else:
            clean_target = target.replace("{imdb}", "tt0145487").replace("{query}", "test").replace("{season}", "1").replace("{episode}", "1")
        
        start_time = asyncio.get_event_loop().time()
        try:
            res = await client.get(clean_target)
            latency = int((asyncio.get_event_loop().time() - start_time) * 1000)

            if res.status_code < 400:
                return {"domain": domain_name, "status": "ok", "message": f"{domain_name}: Tốt ({latency}ms)"}
            
            # Neu 403/404, thu kiem tra endpoint API hoac tim kiem
            fallback_target = f"{target}/q.php?q=test"
            res_api = await client.get(fallback_target)
            if res_api.status_code == 200:
                return {"domain": domain_name, "status": "ok", "message": f"{domain_name}: API Tốt ({latency}ms)"}

            return {"domain": domain_name, "status": "warn", "message": f"{domain_name}: HTTP {res.status_code}"}
        except Exception as e:
            return {"domain": domain_name, "status": "error", "message": f"{domain_name}: Lỗi kết nối ({type(e).__name__})"}

    async with httpx.AsyncClient(headers=headers, timeout=4.0, follow_redirects=True, verify=False) as client:
        results = await asyncio.gather(*(check_single(client, d) for d in domains))

    working = [r for r in results if r["status"] == "ok"]
    total = len(results)
    
    if len(working) == total:
        overall = "ok"
        msg = f"Tất cả {total}/{total} tên miền hoạt động tốt!"
    elif len(working) > 0:
        overall = "ok"
        msg = f"{len(working)}/{total} tên miền hoạt động tốt!"
    else:
        overall = "error"
        msg = f"0/{total} tên miền kết nối được."

    return {
        "status": overall,
        "working_count": len(working),
        "total_count": total,
        "message": msg,
        "details": [r["message"] for r in results]
    }

# 2.1 API Lấy & Lưu Cấu hình mặc định (Persistent Config)
@app.get("/api/get-config")
async def get_active_config():
    return load_saved_config()

@app.post("/api/save-config")
async def save_active_config(request: Request):
    try:
        data = await request.json()
        if isinstance(data, dict):
            ok = save_config_to_file(data)
            if ok:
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

# 4. Catalog Search Handler: Hỗ trợ Catalog KKPhim & Tìm kiếm Torrent trực tiếp
async def handle_catalog_request(config: dict, item_type: str, catalog_id: str, request: Request, extra_str: str = "", search_param: str = "") -> dict:
    raw_url = str(request.url) if request else ""
    
    # Kiem tra xem co phai dan magnet link hoac hash vao URL khong
    magnet_hash = parse_magnet_or_hash(raw_url)
    query = ""
    skip = 0
    
    if not magnet_hash:
        query = search_param or ""
        if extra_str:
            clean_extra = extra_str.replace(".json", "")
            if "search=" in clean_extra:
                query = clean_extra.split("search=")[-1].split("&")[0]
            if "skip=" in clean_extra:
                try:
                    skip = int(clean_extra.split("skip=")[-1].split("&")[0])
                except Exception:
                    pass
        if request and hasattr(request, "query_params"):
            if not query and "search" in request.query_params:
                query = request.query_params.get("search", "")
            if "skip" in request.query_params:
                try:
                    skip = int(request.query_params.get("skip", 0))
                except Exception:
                    pass

        query = urllib.parse.unquote(query).strip()
        magnet_hash = parse_magnet_or_hash(query)

    page = (skip // 24) + 1

    # TH0: Yeu cau Catalog KKPhim (Phim Moi Cap Nhat, Phim Le, Phim Bo, Hoat Hinh)
    if catalog_id.startswith("kk_"):
        print(f"\n[CATALOG KKPHIM] >>> Yeu cau catalog '{catalog_id}', Trang={page}, Tu khoa='{query}'")
        kk_metas = await fetch_kkphim_catalog(catalog_id, page=page, search=query)
        return {"metas": kk_metas}

    # TH0.1: Yeu cau Catalog HoatHinh3D (Donghua Trung Quoc)
    if catalog_id == "hh3d_donghua":
        hh3d_doms = config.get("hh3dDomains", "")
        print(f"\n[CATALOG HH3D] >>> Yeu cau catalog HH3D, Trang={page}, Tu khoa='{query}'")
        hh3d_metas = await fetch_hh3d_catalog(page=page, search=query, domains_str=hh3d_doms)
        return {"metas": hh3d_metas}

    # TH1: Nguoi dung dan Link Magnet hoac chuoi 40 ky tu infoHash
    if magnet_hash:
        print(f"[CATALOG SEARCH] -> Nhan dien duoc Link Magnet/Hash: {magnet_hash}")
        meta_id = f"torrent:{magnet_hash}"
        torrent_meta_cache[magnet_hash] = {
            "name": "▶️ Phát Video từ Magnet Link",
            "size": "P2P Stream",
            "seeds": 10
        }
        return {
            "metas": [
                {
                    "id": meta_id,
                    "type": item_type,
                    "name": "▶️ Phát Video từ Magnet Link",
                    "poster": "https://placehold.co/300x450/1e1b4b/38bdf8?text=PLAY+MAGNET",
                    "description": f"Hash: {magnet_hash}\nNhấn vào đây để Nuvio phát trực tiếp video từ torrent này!"
                }
            ]
        }

    if not query:
        return {"metas": []}

    print(f"\n[CATALOG SEARCH] >>> Nuvio tim kiem trong Catalog: Type={item_type}, Query='{query}'")

    # TH2: Tim kiem phim qua tu khoa tren ca KKPhim, HH3D, ThePirateBay, Nyaa, Custom Sources
    tpb_domains = config.get("tpbDomains", "")
    nyaa_domains = config.get("nyaaDomains", "")
    custom_sources = config.get("customSources", [])
    enabled_providers = config.get("enabledProviders", [])

    tasks = []
    # Tim kiem tren KKPhim neu duoc bat
    if "kkphim" in enabled_providers:
        tasks.append(fetch_kkphim_catalog("kk_search", search=query))

    # Tim kiem tren HoatHinh3D neu duoc bat
    if "hh3d" in enabled_providers:
        tasks.append(fetch_hh3d_catalog(search=query, domains_str=config.get("hh3dDomains", "")))

    tasks.append(fetch_tpb_streams(query, tpb_domains))
    tasks.append(fetch_nyaa_streams(query, nyaa_domains))

    params = {"imdb_id": "", "season": 1, "episode": 1, "query": query}
    for src in custom_sources:
        tasks.append(fetch_custom_source(src, params))

    results = await asyncio.gather(*tasks, return_exceptions=True)
    metas = []
    seen = set()

    for r in results:
        if isinstance(r, list):
            for t in r:
                # Neu la item tu KKPhim hoac HH3D
                if t.get("id", "").startswith("kk:") or t.get("id", "").startswith("hh3d:"):
                    metas.append(t)
                    continue

                h = t.get("infoHash", "").lower()
                if not h or h in seen:
                    continue
                seen.add(h)
                
                title = t.get("title", "").split("\n")[0]
                seeds = t.get("seeds", 0)
                size = t.get("size", "")
                quality = t.get("quality", "").upper()

                torrent_meta_cache[h] = {
                    "name": title,
                    "size": size,
                    "seeds": seeds,
                    "quality": quality
                }

                short_title = title[:24]
                encoded_title = urllib.parse.quote(short_title)
                poster = f"https://placehold.co/300x450/0f172a/38bdf8?text={encoded_title}"

                metas.append({
                    "id": f"torrent:{h}",
                    "type": item_type,
                    "name": title,
                    "poster": poster,
                    "description": f"💾 {size} | 👤 {seeds} seeds | [{quality}]",
                    "releaseInfo": quality
                })

    print(f"[CATALOG SEARCH] <<< Da tra ve {len(metas)} ket qua hop le cho Nuvio.")
    return {"metas": metas[:30]}

# Catalog Endpoints (Mac dinh & Co cau hinh)
@app.get("/catalog/{item_type}/{catalog_id}.json")
async def catalog_default_clean(item_type: str, catalog_id: str, request: Request, search: Optional[str] = None):
    cfg = load_saved_config()
    return await handle_catalog_request(cfg, item_type, catalog_id, request=request, search_param=search or "")

@app.get("/{config}/catalog/{item_type}/{catalog_id}.json")
async def catalog_config_clean(config: str, item_type: str, catalog_id: str, request: Request, search: Optional[str] = None):
    cfg = decode_config(config)
    return await handle_catalog_request(cfg, item_type, catalog_id, request=request, search_param=search or "")

@app.get("/catalog/{item_type}/{catalog_id}/{extra:path}")
async def catalog_default_extra(item_type: str, catalog_id: str, extra: str, request: Request, search: Optional[str] = None):
    cfg = load_saved_config()
    return await handle_catalog_request(cfg, item_type, catalog_id, request=request, extra_str=extra, search_param=search or "")

@app.get("/{config}/catalog/{item_type}/{catalog_id}/{extra:path}")
async def catalog_config_extra(config: str, item_type: str, catalog_id: str, extra: str, request: Request, search: Optional[str] = None):
    cfg = decode_config(config)
    return await handle_catalog_request(cfg, item_type, catalog_id, request=request, extra_str=extra, search_param=search or "")

# 5. Meta Endpoint: Tra ve chi tiet poster khi click vao item KKPhim hoac torrent truc tiep
@app.get("/meta/{item_type}/{item_id}.json")
@app.get("/{config}/meta/{item_type}/{item_id}.json")
async def meta_detail(item_type: str, item_id: str, config: Optional[str] = None):
    # Chi tiet phim tu KKPhim (Anh bia goc, anh nen, tom tat, danh sach tap)
    if item_id.startswith("kk:"):
        print(f"\n[META KKPHIM] >>> Lay thong tin chi tiet phim: {item_id}")
        meta = await fetch_kkphim_meta(item_id)
        if meta:
            return {"meta": meta}
        return {"meta": {}}

    # Chi tiet phim tu HoatHinh3D (Donghua Trung Quoc)
    if item_id.startswith("hh3d:"):
        cfg = decode_config(config) if config else load_saved_config()
        hh3d_doms = cfg.get("hh3dDomains", "")
        print(f"\n[META HH3D] >>> Lay thong tin chi tiet HoatHinh3D: {item_id}")
        meta = await fetch_hh3d_meta(item_id, domains_str=hh3d_doms)
        if meta:
            return {"meta": meta}
        return {"meta": {}}

    if item_id.startswith("torrent:"):
        h = item_id.replace("torrent:", "").lower()
        cached = torrent_meta_cache.get(h, {})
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
                "background": "https://placehold.co/1280x720/070a13/white?text=Nuvio+Player"
            }
        }
    return {"meta": {}}

# 6. Core Stream Handler
async def handle_stream_request(config: dict, item_type: str, item_id: str) -> dict:
    print(f"\n[ADDON LOG] >>> Nuvio dang yeu cau stream: Type = {item_type}, ID = {item_id}")
    addon_name = config.get("addonName") or "Nuvio Free Torrents"

    # TH0: Click vao phim tu KKPhim Catalog (id: kk:slug hoac kk:slug:ep)
    if item_id.startswith("kk:"):
        print(f"[ADDON LOG] <<< Phat truc tiep tu KKPhim: {item_id}")
        kk_streams = await fetch_kkphim_streams_by_id(item_id)
        for s in kk_streams:
            s["name"] = f"{addon_name}\n{s.get('name', 'KKPhim')}"
        return {"streams": kk_streams}

    # TH0.1: Click vao phim tu HoatHinh3D Catalog (id: hh3d:slug hoac hh3d:slug:ep)
    if item_id.startswith("hh3d:"):
        hh3d_doms = config.get("hh3dDomains", "")
        print(f"[ADDON LOG] <<< Phat truc tiep tu HoatHinh3D: {item_id}")
        hh3d_streams = await fetch_hh3d_streams_by_id(item_id, domains_str=hh3d_doms)
        for s in hh3d_streams:
            s["name"] = f"{addon_name}\n{s.get('name', 'HH3D')}"
        return {"streams": hh3d_streams}

    # TH1: Click vao ket qua tim kiem Torrent truc tiep tu Catalog
    if item_id.startswith("torrent:"):
        h = item_id.replace("torrent:", "").lower()
        cached = torrent_meta_cache.get(h, {})
        title = cached.get("name") or "Torrent Video"
        print(f"[ADDON LOG] <<< Phat truc tiep infoHash da luu: {h}")
        return {
            "streams": [
                {
                    "name": f"{addon_name}\n[Direct Torrent]",
                    "title": f"{title}\n👤 {cached.get('seeds', 10)} seeds",
                    "infoHash": h
                }
            ]
        }

    enabled_providers = config.get("enabledProviders", ["yts", "eztv", "tpb", "nyaa", "kkphim"])
    custom_sources = config.get("customSources", [])
    qualities = config.get("qualities", ["4k", "1080p", "720p", "480p"])
    exclude_cam = config.get("excludeCam", True)
    min_seeds = config.get("minSeeds", 1)
    max_streams = config.get("maxStreams", 12)
    sort_by = config.get("sortBy", "seeds")

    # Phân tích item_id IMDb
    parts = item_id.split(":")
    imdb_id = parts[0]
    season = 1
    episode = 1

    if len(parts) > 2 and parts[2].isdigit():
        season = int(parts[1]) if parts[1].isdigit() else 1
        episode = int(parts[2])
    elif len(parts) > 1 and parts[1].isdigit():
        episode = int(parts[1])

    # Lay tieu de de phuc vu tim kiem
    title_query = await get_meta_title(item_type, item_id)
    if title_query:
        print(f"[ADDON LOG] --- Tieu de tim kiem xac dinh: '{title_query}'")

    yts_domains = config.get("ytsDomains", "")
    eztv_domains = config.get("eztvDomains", "")
    tpb_domains = config.get("tpbDomains", "")
    nyaa_domains = config.get("nyaaDomains", "")

    tasks = []

    # 0. Nguon KKPhim (HLS Vietsub / Thuyet minh phat truc tiep)
    if "kkphim" in enabled_providers and title_query:
        tasks.append(search_kkphim_streams_for_imdb(
            title_query,
            season=season if item_type in ["series", "anime"] else None,
            episode=episode if item_type in ["series", "anime"] else None
        ))

    # 1. Nguồn YTS (Phim lẻ / Movies)
    if "yts" in enabled_providers and item_type == "movie":
        if imdb_id.startswith("tt"):
            tasks.append(fetch_yts_streams(imdb_id, yts_domains))
        elif title_query:
            tasks.append(fetch_yts_streams(title_query, yts_domains))

    # 2. Nguồn ThePirateBay (TPB) - Cực mạnh cho cả Phim lẻ & Phim bộ
    if "tpb" in enabled_providers:
        if item_type == "movie":
            search_key = imdb_id if imdb_id.startswith("tt") else title_query
            if search_key:
                tasks.append(fetch_tpb_streams(search_key, tpb_domains, title=title_query))
        elif item_type in ["series", "anime"]:
            search_key = title_query or (imdb_id if imdb_id.startswith("tt") else "")
            if search_key:
                tasks.append(fetch_tpb_streams(search_key, tpb_domains, season=season, episode=episode, title=title_query))

    # 3. Nguồn EZTV (Phim bộ / Series)
    if "eztv" in enabled_providers and item_type in ["series", "anime"] and imdb_id.startswith("tt"):
        tasks.append(fetch_eztv_streams(imdb_id, season, episode, eztv_domains))

    # 4. Nguồn Nyaa (Anime / Hoạt hình)
    if "nyaa" in enabled_providers and title_query:
        if item_type in ["series", "anime"]:
            tasks.append(fetch_nyaa_streams(f"{title_query} {episode:02d}", nyaa_domains))
            tasks.append(fetch_nyaa_streams(f"{title_query} S{season:02d}E{episode:02d}", nyaa_domains))
        else:
            tasks.append(fetch_nyaa_streams(title_query, nyaa_domains))

    # 5. Các nguồn tùy chỉnh do người dùng tự thêm
    params = {
        "imdb_id": imdb_id,
        "season": season,
        "episode": episode,
        "query": title_query or imdb_id
    }
    for source in custom_sources:
        if isinstance(source, dict) and not source.get("enabled", True):
            continue
        tasks.append(fetch_custom_source(source, params))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    direct_streams = []
    all_streams = []
    seen_hashes = set()

    for res in results:
        if isinstance(res, list):
            for stream in res:
                if stream.get("url"):
                    # Direct HLS stream tu KKPhim
                    direct_streams.append(stream)
                elif stream.get("infoHash"):
                    h = stream.get("infoHash", "").lower()
                    if not h or h in seen_hashes:
                        continue
                    seen_hashes.add(h)
                    all_streams.append(stream)

    filtered = []
    for s in all_streams:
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
        filtered.sort(
            key=lambda x: (quality_priority.get(x.get("quality", ""), 0), x.get("seeds", 0)),
            reverse=True
        )
    else:
        filtered.sort(key=lambda x: x.get("seeds", 0), reverse=True)

    final_streams = filtered[:max_streams]

    response_streams = []
    # 1. Them cac luong phat truc tiep HLS (KKPhim Vietsub) len hang dau
    for ds in direct_streams:
        raw_name = ds.get("name", "KKPhim\nVietsub")
        response_streams.append({
            "name": f"{addon_name}\n{raw_name}",
            "title": ds.get("title", "⚡ Phát trực tiếp HLS Vietsub"),
            "url": ds.get("url")
        })

    # 2. Them cac luong phat Torrent P2P
    for s in final_streams:
        raw_name = s.get("name", "Torrent")
        # Chuẩn hóa để hiển thị rõ ràng Tên Addon trên giao diện Nuvio:
        if "\n" in raw_name:
            parts = raw_name.split("\n", 1)
            provider_part = parts[0].strip("[]")
            qual_part = parts[1]
            formatted_name = f"{addon_name}\n[{provider_part}] {qual_part}"
        elif raw_name.startswith("[") and "]" in raw_name:
            formatted_name = f"{addon_name}\n{raw_name}"
        else:
            formatted_name = f"{addon_name}\n{raw_name}"

        response_streams.append({
            "name": formatted_name,
            "title": s.get("title"),
            "infoHash": s.get("infoHash")
        })

    print(f"[ADDON LOG] <<< Da tra ve {len(response_streams)} streams hop le cho Nuvio (Addon: '{addon_name}').\n")
    return {"streams": response_streams}

# Stream Endpoints (Mặc định & Có cấu hình)
@app.get("/stream/{item_type}/{item_id}.json")
async def stream_default(item_type: str, item_id: str):
    cfg = load_saved_config()
    return await handle_stream_request(cfg, item_type, item_id)

@app.get("/{config}/stream/{item_type}/{item_id}.json")
async def stream_configured(config: str, item_type: str, item_id: str):
    cfg = decode_config(config)
    return await handle_stream_request(cfg, item_type, item_id)

if __name__ == "__main__":
    import multiprocessing
    import threading
    import webbrowser
    import time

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
