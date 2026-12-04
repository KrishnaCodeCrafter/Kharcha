"""Aggregates all v1 routers. Each module's router is included here as it is built."""

from fastapi import APIRouter

from app.api import health

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
