import urllib.parse
from typing import Dict
from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse

from .helpers import DEFAULT_USER_AGENT
from .http_client import get_http_client

router = APIRouter(prefix="/proxy", tags=["proxy"])


def build_proxy_url(base_origin: str, target_url: str, referer: str = "") -> str:
    """Tạo URL qua HLS Proxy nội bộ để trình phát TV vượt qua chặn Referer."""
    params = {"url": target_url}
    if referer:
        params["referer"] = referer
    qs = urllib.parse.urlencode(params)
    return f"{base_origin.rstrip('/')}/proxy/hls?{qs}"


@router.get("/hls")
async def proxy_hls(
    request: Request,
    url: str = Query(..., description="URL gốc (.m3u8 hoặc .ts)"),
    referer: str = Query("", description="Referer header cần giả lập"),
):
    """
    Proxy nhẹ cho luồng HLS (.m3u8 & .ts) giúp Smart TV (Android TV/Google TV)
    phát trực tiếp các nguồn có kiểm tra Referer/Origin.
    """
    headers: Dict[str, str] = {"User-Agent": DEFAULT_USER_AGENT}
    if referer:
        headers["Referer"] = referer
        parsed_ref = urllib.parse.urlparse(referer)
        if parsed_ref.scheme and parsed_ref.netloc:
            headers["Origin"] = f"{parsed_ref.scheme}://{parsed_ref.netloc}"

    range_header = request.headers.get("range")
    if range_header:
        headers["Range"] = range_header

    async with get_http_client() as client:
        res = await client.get(url, headers=headers)
        content_type = res.headers.get("content-type", "application/octet-stream")

        # Nếu là playlist .m3u8, viết lại các đường dẫn tương đối/tuyệt đối đi qua proxy
        is_m3u8 = (
            "mpegurl" in content_type.lower()
            or url.split("?")[0].lower().endswith(".m3u8")
        )
        if is_m3u8 and res.status_code == 200:
            base_origin = str(request.base_url).rstrip("/")
            lines = res.text.splitlines()
            rewritten = []
            for line in lines:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    # Xử lý URI="..." trong thẻ #EXT-X-KEY hoặc #EXT-X-MAP
                    if 'URI="' in line:
                        def _replace_uri(m):
                            raw_u = m.group(1)
                            abs_u = urllib.parse.urljoin(url, raw_u)
                            return f'URI="{build_proxy_url(base_origin, abs_u, referer)}"'
                        import re
                        line = re.sub(r'URI="([^"]+)"', _replace_uri, line)
                    rewritten.append(line)
                else:
                    abs_seg = urllib.parse.urljoin(url, stripped)
                    rewritten.append(build_proxy_url(base_origin, abs_seg, referer))

            return Response(
                content="\n".join(rewritten),
                status_code=200,
                media_type="application/vnd.apple.mpegurl",
                headers={"Access-Control-Allow-Origin": "*"},
            )

        resp_headers = {"Access-Control-Allow-Origin": "*"}
        if "content-length" in res.headers:
            resp_headers["Content-Length"] = res.headers["content-length"]
        if "content-range" in res.headers:
            resp_headers["Content-Range"] = res.headers["content-range"]

        return StreamingResponse(
            iter([res.content]),
            status_code=res.status_code,
            media_type=content_type,
            headers=resp_headers,
        )
