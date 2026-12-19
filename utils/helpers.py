import re
from typing import List, Optional

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def parse_domains(domains_str: str = "", defaults: Optional[List[str]] = None) -> List[str]:
    """Tách chuỗi domain phân cách bởi dấu phẩy thành danh sách URL chuẩn hóa."""
    domains: List[str] = []
    if domains_str:
        for raw in domains_str.split(","):
            d = raw.strip().rstrip("/")
            if not d:
                continue
            if not d.startswith("http://") and not d.startswith("https://"):
                d = f"https://{d}"
            domains.append(d)
    if not domains and defaults:
        return [d.rstrip("/") for d in defaults]
    return domains


def extract_quality(title: str) -> str:
    """Trích xuất độ phân giải từ tiêu đề torrent/video."""
    t_lower = (title or "").lower()
    if "2160p" in t_lower or "4k" in t_lower:
        return "4k"
    if "1080p" in t_lower:
        return "1080p"
    if "720p" in t_lower:
        return "720p"
    if "480p" in t_lower:
        return "480p"
    if any(k in t_lower for k in ("cam", "hdcam", "telesync", "ts")):
        return "cam"
    return "720p"


def format_size(size_bytes: int) -> str:
    """Định dạng kích thước byte sang MB/GB."""
    if not size_bytes or size_bytes <= 0:
        return ""
    if size_bytes >= 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def clean_title(title: str) -> str:
    """Loại bỏ ký tự đặc biệt để tìm kiếm chính xác hơn."""
    if not title:
        return ""
    cleaned = re.sub(r"[:\-\'\,\.\!\?\_]+", " ", title)
    return " ".join(cleaned.split())


_ACCENTS_SRC = (
    "ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝàáâãèéêìíòóôõùúýĂăĐđĨĩŨũƠơƯư"
    "ẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặẸẹẺẻẼẽẾếỀềỂểỄễỆệỈỉỊị"
    "ỌọỎỏỐốỒồỔổỖỗỘộỚớỜờỞởỠỡỢợỤụỦủỨứỪừỬửỮữỰựỲỳỴỵỶỷỸỹ"
)
_ACCENTS_DST = (
    "AAAAEEEIIOOOOUUYaaaaeeeiioooouuyAaDdIiUuOoUu"
    "AaAaAaAaAaAaAaAaAaAaAaAaEeEeEeEeEeEeEeEeIiIi"
    "OoOoOoOoOoOoOoOoOoOoOoOoUuUuUuUuUuUuUuYyYyYyYy"
)
_ACCENT_TABLE = str.maketrans(_ACCENTS_SRC, _ACCENTS_DST)


def remove_accents(input_str: str) -> str:
    """Chuyển chuỗi tiếng Việt có dấu sang không dấu."""
    return (input_str or "").translate(_ACCENT_TABLE)


def to_slug(text: str) -> str:
    """Tạo slug URL từ tiêu đề tiếng Việt/Anh."""
    normalized = remove_accents((text or "").lower())
    return re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")


def clean_html(text: str) -> str:
    """Xóa các thẻ HTML khỏi văn bản."""
    if not text:
        return ""
    return re.sub(r"<[^>]+>", "", text).strip()


def extract_hash_from_magnet(magnet_uri: str) -> str:
    """Trích xuất 40 ký tự SHA-1 infoHash từ magnet URI."""
    if not magnet_uri:
        return ""
    match = re.search(r"urn:btih:([a-fA-F0-9]{40})", magnet_uri, re.IGNORECASE)
    return match.group(1).lower() if match else ""
