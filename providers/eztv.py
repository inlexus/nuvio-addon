from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import extract_quality, format_size, parse_domains
from utils.http_client import get_http_client


class EZTVProvider(BaseProvider):
    id = "eztv"
    name = "EZTV"
    icon = "📺"
    pill_label = "Phim truyền hình (TV Series)"
    pill_class = "series"
    description = "Chuyên phim bộ US/UK cập nhật tập mới nhanh"
    types = ["series"]
    default_domains = [
        "https://eztvx.to",
        "https://eztv.re",
        "https://eztv.wf",
        "https://eztv1.unblockit.download",
    ]
    order = 30

    async def get_streams(
        self,
        item_type: str,
        item_id: str,
        title_query: str = "",
        season: Optional[int] = None,
        episode: Optional[int] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        if item_type not in ("series", "anime"):
            return []

        imdb_id = item_id.split(":")[0]
        if not imdb_id.startswith("tt"):
            return []

        cfg = config or {}
        imdb_numeric = imdb_id.replace("tt", "")
        target_season = season if season is not None else 1
        target_episode = episode if episode is not None else 1

        domains = parse_domains(self.get_domains_str(cfg), self.default_domains)
        streams: List[Dict[str, Any]] = []

        async with get_http_client() as client:
            for domain in domains:
                url = f"{domain}/api/get-torrents?imdb_id={imdb_numeric}"
                try:
                    res = await client.get(url, timeout=4.5)
                    if res.status_code != 200:
                        continue

                    data = res.json()
                    for t in data.get("torrents", []):
                        t_season = int(t.get("season", -1))
                        t_episode = int(t.get("episode", -1))
                        if t_season == target_season and t_episode == target_episode:
                            info_hash = t.get("hash", "").lower()
                            if not info_hash:
                                continue
                            title = t.get("title", "") or t.get("filename", "")
                            quality = extract_quality(title)
                            seeds = int(t.get("seeds", 0))
                            size_str = format_size(int(t.get("size_bytes", 0)))

                            streams.append({
                                "name": f"EZTV\n{quality.upper()}",
                                "title": f"{title}\n💾 {size_str} | 👤 {seeds} seeds",
                                "infoHash": info_hash,
                                "seeds": seeds,
                                "quality": quality,
                                "size": size_str,
                            })
                    if streams:
                        break
                except Exception:
                    continue

        return streams
