import base64
import json
import logging
import os
import sys
from typing import Any, Dict

logger = logging.getLogger("nuvio.config")


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_FILE = os.path.join(get_app_dir(), "config.json")


def get_default_config() -> Dict[str, Any]:
    """Tạo cấu hình mặc định tự động từ ProviderRegistry."""
    from providers.registry import registry

    all_provs = registry.all_providers()
    cfg: Dict[str, Any] = {
        "addonName": "Nuvio Free Torrents",
        "enabledProviders": [p.id for p in all_provs],
        "customSources": [],
        "qualities": ["4k", "1080p", "720p", "480p"],
        "excludeCam": True,
        "minSeeds": 1,
        "maxStreams": 12,
        "sortBy": "seeds",
    }
    for p in all_provs:
        if p.default_domains:
            cfg[p.domains_config_key] = ", ".join(p.default_domains)
        if p.has_catalog_toggle and p.catalog_toggle_key:
            cfg[p.catalog_toggle_key] = True
    return cfg


def load_saved_config() -> Dict[str, Any]:
    """Đọc cấu hình đã lưu từ config.json, tự động bổ sung các provider mới nếu chưa có."""
    defaults = get_default_config()
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                merged = defaults.copy()
                merged.update(saved)
                return merged
        except Exception as e:
            logger.warning("Lỗi khi đọc config.json: %s", e)
    return defaults


def save_config_to_file(config_dict: Dict[str, Any]) -> bool:
    """Lưu cấu hình vào tập tin config.json trên máy chủ."""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error("Lỗi khi lưu config.json: %s", e)
        return False


def encode_config(config_dict: Dict[str, Any]) -> str:
    """Mã hóa cấu hình thành chuỗi URL-safe base64."""
    try:
        json_str = json.dumps(config_dict, separators=(",", ":"))
        encoded = base64.urlsafe_b64encode(json_str.encode("utf-8")).decode("utf-8")
        return encoded.rstrip("=")
    except Exception as e:
        logger.warning("Lỗi encode_config: %s", e)
        return ""


def decode_config(encoded_str: str) -> Dict[str, Any]:
    """Giải mã chuỗi base64 thành dictionary cấu hình."""
    if not encoded_str:
        return load_saved_config()

    try:
        padding = 4 - (len(encoded_str) % 4)
        if padding != 4:
            encoded_str += "=" * padding

        json_bytes = base64.urlsafe_b64decode(encoded_str.encode("utf-8"))
        cfg = json.loads(json_bytes.decode("utf-8"))

        merged = get_default_config()
        if isinstance(cfg, dict):
            merged.update(cfg)
        return merged
    except Exception as e:
        logger.warning("Lỗi decode_config, sử dụng cấu hình mặc định: %s", e)
        return load_saved_config()
