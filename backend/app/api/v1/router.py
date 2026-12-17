"""v1 路由聚合。"""

from __future__ import annotations

from fastapi import APIRouter

from . import (
    account,
    approvals,
    auth,
    artifacts,
    code_runner,
    desktop,
    dictation,
    download,
    extensions,
    feedback,
    files,
    health,
    i18n,
    knowledge,
    models,
    projects,
    prompts,
    runs,
    settings,
    sites,
    skills,
    storage,
    templates,
    threads,
    update,
    usage,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(i18n.router)
api_router.include_router(auth.router)
api_router.include_router(threads.router)
api_router.include_router(files.router)
api_router.include_router(dictation.router)
api_router.include_router(runs.router)
api_router.include_router(approvals.router)
api_router.include_router(artifacts.router)
api_router.include_router(settings.router)
api_router.include_router(models.router)
api_router.include_router(templates.router)
api_router.include_router(skills.router)
api_router.include_router(sites.router)
api_router.include_router(knowledge.router)
api_router.include_router(projects.router)
api_router.include_router(storage.router)
api_router.include_router(desktop.router)
api_router.include_router(download.router)
api_router.include_router(extensions.router)
api_router.include_router(usage.router)
api_router.include_router(feedback.router)
api_router.include_router(prompts.router)
api_router.include_router(account.router)
api_router.include_router(update.router)
api_router.include_router(code_runner.router)

__all__ = ["api_router"]
