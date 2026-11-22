from pydantic import BaseModel


class WhoAmIResponse(BaseModel):
    instance_id: str
    hostname: str
    pid: int
    uptime_s: float
    requests_served: int
