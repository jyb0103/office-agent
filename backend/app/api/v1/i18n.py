"""界面动态文本翻译接口（英文界面用）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from ..deps import ContainerDep
from ...services.ui_translation import translate_texts

router = APIRouter(tags=["i18n"])


class TranslateIn(BaseModel):
    texts: list[str] = Field(default_factory=list, max_length=120)
    target: str = "en"


class TranslateOut(BaseModel):
    trace_id: str
    translations: dict[str, str]


@router.post("/i18n/translate", response_model=TranslateOut, summary="批量翻译界面文本")
async def translate(body: TranslateIn, request: Request, container: ContainerDep) -> dict[str, Any]:
    translations = await translate_texts(container.runtime.router, body.texts, body.target)
    return {"trace_id": request.state.trace_id, "translations": translations}