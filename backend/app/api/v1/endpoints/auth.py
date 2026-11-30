from fastapi import APIRouter, HTTPException, status

from app.api.deps import DbSession
from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.crud import user as user_crud
from app.schemas.auth import LoginRequest, RegisterRequest, Token
from app.schemas.user import UserOut

router = APIRouter()


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
)
async def register(payload: RegisterRequest, db: DbSession) -> UserOut:
    if await user_crud.get_by_username(db, payload.username):
        raise HTTPException(status_code=400, detail="用户名已存在")
    if await user_crud.get_by_email(db, payload.email):
        raise HTTPException(status_code=400, detail="邮箱已被注册")

    user = await user_crud.create(
        db,
        obj_in={
            "email": payload.email,
            "username": payload.username,
            "hashed_password": hash_password(payload.password),
        },
    )
    return user


@router.post("/login", response_model=Token)
async def login(payload: LoginRequest, db: DbSession) -> Token:
    user = await user_crud.get_by_username(db, payload.username)
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="用户已被禁用")

    return Token(access_token=create_access_token(user.id))
