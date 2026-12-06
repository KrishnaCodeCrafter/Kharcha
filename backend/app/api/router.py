"""Aggregates all v1 routers. Each module's router is included here as it is built."""

from fastapi import APIRouter

from app.api import health
from app.modules.auth.router import auth_router, users_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth_router)
api_router.include_router(users_router)
