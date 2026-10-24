"""产物/素材服务：多文件上传校验、解析、产物登记、分页、软删入回收站、预览。"""

from __future__ import annotations

import html
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.config import Settings
from ..core.errors import AppError, ErrorCode
from ..core.security import (
    SUPPORTED_UPLOAD_EXTS,
    UploadLimits,
    UploadValidationError,
    safe_filename,
    validate_upload,
)
from ..core.utils import count_chars, new_id, now_iso, sha256_bytes
from ..domain.entities import Artifact
from ..domain.enums import ArtifactType
from ..domain.ports import ArtifactRepository, FileParser, FileStorage, ThreadRepository
from ..infra.parsing import ParseFailure

_PREVIEW_STYLE = (
    "font-family:-apple-system,'Microsoft YaHei',sans-serif;line-height:1.7;"
    "color:#1f2937;padding:16px;max-width:780px;"
)


@dataclass(frozen=True)
class UploadInput:
    filename: str
    content_type: str | None
    data: bytes


class ArtifactService:
    def __init__(
        self,
        artifacts: ArtifactRepository,
        threads: ThreadRepository,
        storage: FileStorage,
        parser: FileParser,
        settings: Settings,
    ):
        self.artifacts = artifacts
        self.threads = threads
        self.storage = storage
        self.parser = parser
        self.settings = settings

    # ---------- 上传 ----------
    def upload(self, thread_id: str, filename: str, data: bytes) -> dict[str, Any]:
        results = self.upload_many(
            thread_id,
            [UploadInput(filename=filename, content_type=None, data=data)],
        )
        return results[0]

    def upload_many(self, thread_id: str, uploads: list[UploadInput]) -> list[dict[str, Any]]:
        if self.threads.get(thread_id) is None:
            raise AppError(ErrorCode.NOT_FOUND, f"会话不存在：{thread_id}")
        if not uploads:
            raise AppError(ErrorCode.BAD_REQUEST, "未收到文件（字段 file 或 files）")
        if len(uploads) > 10:
            raise AppError(ErrorCode.BAD_REQUEST, "单次最多上传 10 个文件")
        results = [self._upload_one(thread_id, item) for item in uploads]
        self._touch(thread_id)
        return results

    def _upload_limits(self) -> UploadLimits:
        """解析防护阈值（压缩炸弹/超大文档），来自 Settings。"""
        return UploadLimits.from_settings(self.settings)

    def _upload_one(self, thread_id: str, item: UploadInput) -> dict[str, Any]:
        safe_name = safe_filename(item.filename or "upload.bin")
        max_bytes = self.settings.max_upload_mb * 1024 * 1024
        if len(item.data) > max_bytes:
            raise AppError(
                ErrorCode.PAYLOAD_TOO_LARGE,
                f"文件 {safe_name} 超过 {self.settings.max_upload_mb}MB 限制",
                details={"filename": safe_name},
            )
        try:
            validate_upload(safe_name, item.content_type, item.data, limits=self._upload_limits())
        except UploadValidationError as exc:
            code = (
                ErrorCode.FILE_PARSE_ERROR
                if exc.reason == "empty"
                else ErrorCode.UNSUPPORTED_FILE_TYPE
            )
            raise AppError(
                code,
                f"{safe_name}：{exc.message}；支持类型：{', '.join(sorted(SUPPORTED_UPLOAD_EXTS))}",
                details={"filename": safe_name, "reason": exc.reason},
            ) from exc
        ext = Path(safe_name).suffix.lower()
        try:
            text = self.parser.parse(item.data, ext)
        except ParseFailure as exc:
            raise AppError(
                ErrorCode.FILE_PARSE_ERROR,
                f"{safe_name}：{exc.message}；支持类型：{', '.join(sorted(SUPPORTED_UPLOAD_EXTS))}",
                details={"filename": safe_name},
            ) from exc

        stored_path, stored_ext = self.storage.save_upload(thread_id, safe_name, item.data)
        text_path = self.storage.save_text(stored_path, text)
        preview = text[:200]
        artifact = Artifact(
            id=new_id("art"),
            thread_id=thread_id,
            type=ArtifactType.UPLOAD.value,
            filename=safe_name,
            path=str(stored_path),
            size=len(item.data),
            sha256=sha256_bytes(item.data),
            content_type=item.content_type or "application/octet-stream",
            created_at=now_iso(),
            extra={
                "chars": count_chars(text),
                "parsed": True,
                "ext": stored_ext.lstrip("."),
                "text_path": str(text_path),
                "text_preview": preview,
            },
        )
        self.artifacts.add(artifact)
        return {
            "file_id": artifact.id,
            "artifact_id": artifact.id,
            "filename": artifact.filename,
            "size": artifact.size,
            "type": stored_ext.lstrip("."),
            "ext": stored_ext.lstrip("."),
            "chars": artifact.extra["chars"],
            "parsed": True,
            "text_preview": preview,
        }

    # ---------- 查询 ----------
    def list_files(self, thread_id: str) -> list[dict[str, Any]]:
        if self.threads.get(thread_id) is None:
            raise AppError(ErrorCode.NOT_FOUND, f"会话不存在：{thread_id}")
        files: list[dict[str, Any]] = []
        for artifact in self.artifacts.list(thread_id=thread_id, type=ArtifactType.UPLOAD.value):
            extra = artifact.extra or {}
            files.append(
                {
                    "file_id": artifact.id,
                    "artifact_id": artifact.id,
                    "filename": artifact.filename,
                    "size": artifact.size,
                    "type": extra.get("ext", ""),
                    "ext": extra.get("ext", ""),
                    "chars": int(extra.get("chars", 0)),
                    "parsed": bool(extra.get("parsed", False)),
                    "text_preview": extra.get("text_preview", ""),
                    "created_at": artifact.created_at,
                }
            )
        return files

    def get(self, artifact_id: str) -> Artifact:
        artifact = self.artifacts.get(artifact_id)
        if artifact is None:
            raise AppError(ErrorCode.NOT_FOUND, f"产物不存在：{artifact_id}")
        return artifact

    def metadata(self, artifact: Artifact) -> dict[str, Any]:
        extra = dict(artifact.extra or {})
        preview_path = extra.pop("preview_path", None)
        text_path = extra.pop("text_path", None)
        extra.pop("text_preview", None)
        return {
            "artifact_id": artifact.id,
            "type": artifact.type,
            "filename": artifact.filename,
            "size": artifact.size,
            "sha256": artifact.sha256,
            "content_type": artifact.content_type,
            "created_at": artifact.created_at,
            "thread_id": artifact.thread_id,
            "run_id": artifact.run_id,
            "download_url": f"/api/v1/artifacts/{artifact.id}/download",
            "preview_url": f"/api/v1/artifacts/{artifact.id}/preview",
            "extra": extra,
            "has_preview_file": bool(preview_path and self.storage.exists(str(preview_path))),
            "has_text": bool(text_path and self.storage.exists(str(text_path))),
        }

    def list_artifacts(
        self,
        thread_id: str | None = None,
        run_id: str | None = None,
        type_filter: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        if thread_id:
            self._ensure_thread(thread_id)
        page = max(1, page)
        page_size = max(1, min(page_size, 100))
        # 分页下推到 SQL：COUNT 取总数，LIMIT/OFFSET 只取当前页
        total = self.artifacts.count(thread_id=thread_id, run_id=run_id, type=type_filter)
        selected = self.artifacts.list(
            thread_id=thread_id,
            run_id=run_id,
            type=type_filter,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
        return {
            "artifacts": [self.metadata(artifact) for artifact in selected],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    # ---------- 下载 / 预览 / 删除 ----------
    def download_target(self, artifact_id: str) -> tuple[Path, str, str]:
        artifact = self.get(artifact_id)
        path = Path(artifact.path)
        if not path.exists():
            raise AppError(ErrorCode.NOT_FOUND, "产物文件不存在（可能已被删除）")
        return path, artifact.filename, artifact.content_type or "application/octet-stream"

    def preview(self, artifact_id: str) -> str:
        artifact = self.get(artifact_id)
        extra = artifact.extra or {}
        if artifact.type == ArtifactType.DOCX.value:
            preview_path = extra.get("preview_path")
            if preview_path and self.storage.exists(str(preview_path)):
                return self.storage.read_text(str(preview_path))
            return self._render_docx_preview(artifact)
        text_path = extra.get("text_path")
        if text_path and self.storage.exists(str(text_path)):
            text = self.storage.read_text(str(text_path))
        elif Path(artifact.path).exists():
            text = self.storage.read_text(artifact.path)
        else:
            raise AppError(ErrorCode.NOT_FOUND, "产物预览不可用（文件缺失）")
        return (
            f'<article style="{_PREVIEW_STYLE}">'
            f"<h1>{html.escape(artifact.filename)}</h1>"
            '<pre style="white-space:pre-wrap;word-break:break-word;">'
            f"{html.escape(text[:20000])}</pre></article>"
        )

    def _render_docx_preview(self, artifact: Artifact) -> str:
        path = Path(artifact.path)
        if not path.exists():
            raise AppError(ErrorCode.NOT_FOUND, "产物预览不可用（文件缺失）")
        try:
            from docx import Document

            document = Document(str(path))
        except Exception as exc:
            raise AppError(ErrorCode.FILE_PARSE_ERROR, f"DOCX 预览失败：{exc}") from exc
        parts = [f'<article style="{_PREVIEW_STYLE}">']
        for paragraph in document.paragraphs:
            text = (paragraph.text or "").strip()
            if not text:
                continue
            style_name = paragraph.style.name if paragraph.style is not None else ""
            style = (style_name or "").lower()
            if style.startswith("title") or style == "heading 0":
                tag = "h1"
            elif style.startswith("heading"):
                tag = "h2"
            else:
                tag = "p"
            parts.append(f"<{tag}>{html.escape(text)}</{tag}>")
        parts.append("</article>")
        return "\n".join(parts)

    def delete(self, artifact_id: str) -> dict[str, Any]:
        """软删：文件移入 data/trash/，下载/预览立即 404；原记录保留供审计。"""
        artifact = self.get(artifact_id)
        extra = artifact.extra or {}
        trashed: list[str] = []
        moved = self.storage.trash(artifact.path)
        if moved:
            trashed.append(moved)
        for key in ("text_path", "preview_path"):
            candidate = extra.get(key)
            if candidate and self.storage.exists(str(candidate)):
                moved = self.storage.trash(str(candidate))
                if moved:
                    trashed.append(moved)
        self.artifacts.soft_delete(artifact_id, now_iso())
        return {"artifact_id": artifact_id, "deleted": True, "trashed": trashed}

    def delete_many(self, artifact_ids: list[str]) -> dict[str, Any]:
        """批量软删：逐条复用 delete()，单条失败不影响其余（部分成功语义）。

        去重保序：同一 ID 重复提交只删一次，避免前端重复点击导致计数虚高。
        """
        unique_ids: list[str] = []
        seen: set[str] = set()
        for artifact_id in artifact_ids:
            key = (artifact_id or "").strip()
            if not key or key in seen:
                continue
            seen.add(key)
            unique_ids.append(key)

        trashed: list[str] = []
        failed: list[dict[str, Any]] = []
        deleted = 0
        for artifact_id in unique_ids:
            try:
                result = self.delete(artifact_id)
            except AppError as error:
                failed.append(
                    {"artifact_id": artifact_id, "deleted": False, "message": error.message}
                )
            except Exception as error:  # 单条异常不阻断整批
                failed.append({"artifact_id": artifact_id, "deleted": False, "message": str(error)})
            else:
                deleted += 1
                trashed.extend(result.get("trashed", []))
        return {
            "requested": len(unique_ids),
            "deleted": deleted,
            "failed": failed,
            "trashed": trashed,
        }

    # ---------- 内部 ----------
    def _ensure_thread(self, thread_id: str) -> None:
        if self.threads.get(thread_id) is None:
            raise AppError(ErrorCode.NOT_FOUND, f"会话不存在：{thread_id}")

    def _touch(self, thread_id: str) -> None:
        thread = self.threads.get(thread_id)
        if thread is not None:
            thread.updated_at = now_iso()
            self.threads.update(thread)
