from fastapi import APIRouter

from app.api.routes import health, instance, warehouses

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(instance.router)
api_router.include_router(warehouses.router)
