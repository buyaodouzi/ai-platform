from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    chat,
    conversations,
    documents,
    health,
    mcps,
    plugins,
    skills,
    users,
    workspaces,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(
    conversations.router, prefix="/conversations", tags=["conversations"]
)
api_router.include_router(
    workspaces.router, prefix="/workspaces", tags=["workspaces"]
)
api_router.include_router(chat.router, tags=["chat"])
api_router.include_router(
    documents.router, prefix="/documents", tags=["documents"]
)
api_router.include_router(skills.router, prefix="/skills", tags=["skills"])
api_router.include_router(mcps.router, prefix="/mcps", tags=["mcps"])
api_router.include_router(plugins.router, prefix="/plugins", tags=["plugins"])
