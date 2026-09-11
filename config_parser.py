import json
import base64
import os
import sys

def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(get_app_dir(), "config.json")

DEFAULT_CONFIG = {
    "addonName": "Nuvio Free Torrents",
    "enabledProviders": ["yts", "eztv", "tpb", "nyaa", "kkphim", "hh3d"],
    "enableKkphimCatalog": True,
    "enableHh3dCatalog": True,
    "customSources": [],
    "qualities": ["4k", "1080p", "720p", "480p"],
    "excludeCam": True,
    "minSeeds": 1,
    "maxStreams": 12,
    "sortBy": "seeds",  # 'seeds' or 'quality'
    "ytsDomains": "https://yts.lt, https://yts.am, https://yts.bz, https://yts.mx",
    "eztvDomains": "https://eztvx.to, https://eztv.re, https://eztv.wf",
    "tpbDomains": "https://apibay.org, https://thepiratebay.zone, https://pirate-proxy.mov, https://tpb.party, https://pirateproxy.live",
    "nyaaDomains": "https://nyaa.net, https://nyaa.media, https://nyaa.si",
    "kkphimDomains": "https://phimapi.com",
    "hh3dDomains": "https://hoathinh3d.ee, https://hoathinh3d.cv, https://hoathinh3d.in"
}

def load_saved_config() -> dict:
    """Doc cau hinh da luu tu config.json, neu chua co thi tra ve DEFAULT_CONFIG."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                merged = DEFAULT_CONFIG.copy()
                merged.update(saved)
                return merged
        except Exception as e:
            print("Loi khi doc config.json:", e)
    return DEFAULT_CONFIG.copy()

def save_config_to_file(config_dict: dict) -> bool:
    """Luu cau hinh vao tap tin config.json tren may chu."""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print("Loi khi luu vao config.json:", e)
        return False

def encode_config(config_dict: dict) -> str:
    """Mã hóa cấu hình thành chuỗi URL-safe base64."""
    try:
        json_str = json.dumps(config_dict, separators=(",", ":"))
        encoded = base64.urlsafe_b64encode(json_str.encode("utf-8")).decode("utf-8")
        return encoded.rstrip("=")
    except Exception as e:
        print("Lỗi encode_config:", e)
        return ""

def decode_config(encoded_str: str) -> dict:
    """Giải mã chuỗi base64 thành dictionary cấu hình."""
    if not encoded_str:
        return load_saved_config()
    
    try:
        padding = 4 - (len(encoded_str) % 4)
        if padding != 4:
            encoded_str += "=" * padding
        
        json_bytes = base64.urlsafe_b64decode(encoded_str.encode("utf-8"))
        cfg = json.loads(json_bytes.decode("utf-8"))
        
        merged = DEFAULT_CONFIG.copy()
        merged.update(cfg)
        return merged
    except Exception as e:
        print("Lỗi decode_config, sử dụng cấu hình mặc định:", e)
        return load_saved_config()
