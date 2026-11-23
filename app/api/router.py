from fastapi import APIRouter

from app.api.routes import health, instance, parts, reports, warehouses

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(instance.router)
api_router.include_router(warehouses.router)
api_router.include_router(parts.router)
api_router.include_router(reports.router)
