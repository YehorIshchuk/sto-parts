from fastapi import APIRouter

from app.api.routes import health

api_router = APIRouter()
api_router.include_router(health.router)

# Наступні етапи:
# api_router.include_router(warehouses.router)
# api_router.include_router(parts.router)
# api_router.include_router(stock.router)
# api_router.include_router(transfers.router)
