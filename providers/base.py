from abc import ABC
from typing import Any, Dict, List, Optional


class BaseProvider(ABC):
    """
    Lớp cơ sở cho mọi nguồn dữ liệu (Torrent Indexer, Direct HLS, Donghua 3D...).
    Chỉ cần kế thừa lớp này trong thư mục providers/ hoặc custom_providers/
    là hệ thống tự động nhận diện vào Backend, Manifest và Web Studio.
    """

    id: str = ""
    name: str = ""
    icon: str = "🌐"
    pill_label: str = "Nguồn"
    pill_class: str = "all"  # movie | series | anime | all | hls | donghua
    description: str = ""

    types: List[str] = ["movie", "series"]
    id_prefix: str = ""  # VD: "kk:", "hh3d:", "yanhh3d:"
    default_domains: List[str] = []
    domains_label: str = "Tên miền / Mirrors (phân cách bằng dấu phẩy):"

    supports_catalog: bool = False
    supports_meta: bool = False
    supports_stream: bool = True
    supports_global_search: bool = False  # Tham gia vào ô tìm kiếm Torrent tổng hợp

    has_catalog_toggle: bool = False
    catalog_toggle_key: str = ""
    catalog_toggle_label: str = ""
    catalog_definitions: List[Dict[str, Any]] = []

    order: int = 100

    @property
    def domains_config_key(self) -> str:
        return f"{self.id}Domains"

    def get_domains_str(self, config: Dict[str, Any]) -> str:
        val = config.get(self.domains_config_key, "")
        if val:
            return str(val)
        return ", ".join(self.default_domains)

    def is_enabled(self, config: Dict[str, Any]) -> bool:
        return self.id in config.get("enabledProviders", [])

    def is_catalog_enabled(self, config: Dict[str, Any]) -> bool:
        if not self.supports_catalog or not self.is_enabled(config):
            return False
        if self.has_catalog_toggle and self.catalog_toggle_key:
            return bool(config.get(self.catalog_toggle_key, True))
        return True

    def get_catalogs(self, config: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not self.is_catalog_enabled(config):
            return []
        return list(self.catalog_definitions)

    def owns_catalog(self, catalog_id: str) -> bool:
        return any(c.get("id") == catalog_id for c in self.catalog_definitions)

    def owns_item(self, item_id: str) -> bool:
        return bool(self.id_prefix and item_id.startswith(self.id_prefix))

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        return []

    async def get_meta(
        self, item_type: str, item_id: str, config: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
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
        return []

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "icon": self.icon,
            "pillLabel": self.pill_label,
            "pillClass": self.pill_class,
            "description": self.description,
            "domainsKey": self.domains_config_key,
            "domainsLabel": self.domains_label,
            "defaultDomains": ", ".join(self.default_domains),
            "hasCatalogToggle": self.has_catalog_toggle,
            "catalogToggleKey": self.catalog_toggle_key,
            "catalogToggleLabel": self.catalog_toggle_label,
            "supportsCatalog": self.supports_catalog,
            "supportsStream": self.supports_stream,
            "order": self.order,
        }
