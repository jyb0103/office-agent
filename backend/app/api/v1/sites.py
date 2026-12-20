"""站点图标代理：前端按域名取 favicon，由后端代抓并缓存。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from ...services.site_icons import get_icon

router = APIRouter(tags=["sites"])


@router.get("/sites/icon")
def site_icon(host: str = Query(..., min_length=3, max_length=253)) -> Response:
    """返回某站点的图标字节；抓不到就 404，前端据此回退字母徽标。

    刻意不做重定向、不暴露原始抓取地址：请求只在本机接口上发生，
    不会把用户的 IP 交给每一条检索结果的站点。
    """
    found = get_icon(host)
    if found is None:
        raise HTTPException(
            status_code=404,
            detail="这个站点没有可用图标",
            # 让浏览器也记住「没有」，同一站点在明细里出现多次时不必反复问。
            headers={"Cache-Control": "public, max-age=3600"},
        )
    body, content_type = found
    return Response(
        content=body,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )
