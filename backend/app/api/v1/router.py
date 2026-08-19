from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.routes import (
    accounts,
    ai,
    analytics,
    auth,
    automations,
    events,
    google,
    inbox,
    media,
    posts,
    settings,
    workspaces,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(workspaces.router)
api_router.include_router(accounts.router)
api_router.include_router(accounts.oauth_router)
api_router.include_router(media.router)
api_router.include_router(posts.router)
api_router.include_router(analytics.router)
api_router.include_router(inbox.router)
api_router.include_router(automations.router)
api_router.include_router(ai.router)
api_router.include_router(settings.router)
api_router.include_router(events.router)
api_router.include_router(google.router)
api_router.include_router(google.oauth_router)
