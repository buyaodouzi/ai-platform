from fastapi import APIRouter

from app.api.v1.endpoints import auth, chat, conversations, health, users, workspaces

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
