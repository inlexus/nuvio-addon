from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import parse_domains
from utils.http_client import get_http_client


class YTSProvider(BaseProvider):
    id = "yts"
    name = "YTS (YIFY)"
    icon = "🎬"
    pill_label = "Phim lẻ (Movies)"
    pill_class = "movie"
    description = "Kho phim lẻ chất lượng HD / 1080p / 4K dung lượng nhẹ"
    types = ["movie"]
    default_domains = [
        "https://yts.lt",
        "https://yts.am",
        "https://yts.bz",
        "https://yts.mx",
    ]
    order = 10

    async def get_streams(
        self,
        item_type: str,
        item_id: str,
        title_query: str = "",
        season: Optional[int] = None,
        episode: Optional[int] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        if item_type != "movie":
            return []

        cfg = config or {}
        imdb_id = item_id.split(":")[0]
        query_term = imdb_id if imdb_id.startswith("tt") else title_query
        if not query_term:
            return []

        domains = parse_domains(self.get_domains_str(cfg), self.default_domains)
        streams: List[Dict[str, Any]] = []

        async with get_http_client() as client:
            for domain in domains:
                url = f"{domain}/api/v2/list_movies.json?query_term={query_term}"
                try:
                    res = await client.get(url, timeout=4.5)
                    if res.status_code != 200:
                        continue
                    if "application/json" not in res.headers.get("content-type", ""):
                        continue

                    data = res.json()
                    movies = data.get("data", {}).get("movies", [])
                    if not movies or "torrents" not in movies[0]:
                        continue

                    movie = movies[0]
                    title = movie.get("title", "Movie")
                    year = movie.get("year", "")

                    for t in movie.get("torrents", []):
                        quality = t.get("quality", "HD")
                        t_type = t.get("type", "bluray").upper()
                        size = t.get("size", "")
                        seeds = int(t.get("seeds", 0))
                        info_hash = t.get("hash", "").lower()
                        if not info_hash:
                            continue

                        streams.append({
                            "name": f"YTS\n{quality}",
                            "title": f"{title} ({year}) [{quality}] [{t_type}]\n💾 {size} | 👤 {seeds} seeds",
                            "infoHash": info_hash,
                            "seeds": seeds,
                            "quality": quality.lower(),
                            "size": size,
                        })

                    if streams:
                        break
                except Exception:
                    continue

        return streams
