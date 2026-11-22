from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    environment: str
    instance_id: str


class DatabaseHealthResponse(BaseModel):
    status: str
    database: str
    detail: str | None = None
