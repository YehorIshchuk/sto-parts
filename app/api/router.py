from fastapi import APIRouter

from app.api.routes import (
    auth,
    health,
    instance,
    parts,
    reports,
    transfers,
    users,
    warehouses,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(transfers.router)
api_router.include_router(instance.router)
api_router.include_router(warehouses.router)
api_router.include_router(parts.router)
api_router.include_router(reports.router)
