import importlib
import importlib.util
import logging
import os
import pkgutil
import sys
from typing import Dict, List, Optional

from .base import BaseProvider

logger = logging.getLogger("nuvio.registry")


class ProviderRegistry:
    """Tự động phát hiện và quản lý toàn bộ các nguồn (BaseProvider)."""

    def __init__(self) -> None:
        self._providers: Dict[str, BaseProvider] = {}
        self._discovered = False

    def register(self, provider: BaseProvider) -> None:
        if not provider.id:
            return
        self._providers[provider.id] = provider

    def discover(self, force: bool = False) -> None:
        if self._discovered and not force:
            return
        self._providers.clear()

        # 1. Quét các module tích hợp sẵn trong package providers/
        import providers as pkg

        for _, mod_name, _ in pkgutil.iter_modules(pkg.__path__):
            if mod_name in ("base", "registry", "__init__"):
                continue
            try:
                module = importlib.import_module(f"providers.{mod_name}")
                self._collect_from_module(module)
            except Exception as e:
                logger.warning("Không thể nạp provider '%s': %s", mod_name, e)

        # 2. Quét thêm thư mục custom_providers/ bên ngoài (nếu người dùng tự thả file .py vào)
        base_dir = (
            os.path.dirname(sys.executable)
            if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        ext_dir = os.path.join(base_dir, "custom_providers")
        if os.path.isdir(ext_dir):
            for fname in sorted(os.listdir(ext_dir)):
                if not fname.endswith(".py") or fname.startswith("_"):
                    continue
                fpath = os.path.join(ext_dir, fname)
                try:
                    spec = importlib.util.spec_from_file_location(f"ext_provider_{fname[:-3]}", fpath)
                    if spec and spec.loader:
                        mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(mod)
                        self._collect_from_module(mod)
                except Exception as e:
                    logger.warning("Không thể nạp custom provider '%s': %s", fname, e)

        self._discovered = True

    def _collect_from_module(self, module) -> None:
        # Cho phép module khai báo PROVIDERS = [...] hoặc tự tìm subclass BaseProvider
        explicit = getattr(module, "PROVIDERS", None)
        if isinstance(explicit, (list, tuple)):
            for p in explicit:
                if isinstance(p, BaseProvider):
                    self.register(p)
            return

        for attr_name in dir(module):
            obj = getattr(module, attr_name)
            if (
                isinstance(obj, type)
                and issubclass(obj, BaseProvider)
                and obj is not BaseProvider
                and getattr(obj, "id", "")
            ):
                self.register(obj())

    def all_providers(self) -> List[BaseProvider]:
        self.discover()
        return sorted(self._providers.values(), key=lambda p: (p.order, p.name))

    def get_provider(self, provider_id: str) -> Optional[BaseProvider]:
        self.discover()
        return self._providers.get(provider_id)

    def get_enabled_providers(self, config: Dict) -> List[BaseProvider]:
        return [p for p in self.all_providers() if p.is_enabled(config)]

    def get_provider_by_item_id(self, item_id: str) -> Optional[BaseProvider]:
        for p in self.all_providers():
            if p.owns_item(item_id):
                return p
        return None

    def get_provider_by_catalog_id(self, catalog_id: str) -> Optional[BaseProvider]:
        for p in self.all_providers():
            if p.owns_catalog(catalog_id):
                return p
        return None

    def to_api_metadata(self) -> List[Dict]:
        return [p.to_metadata() for p in self.all_providers()]


registry = ProviderRegistry()
