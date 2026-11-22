from fastapi import APIRouter, Request

from app.core.instance import instance_info
from app.schemas.instance import WhoAmIResponse

router = APIRouter(tags=["instance"])


@router.get("/whoami", response_model=WhoAmIResponse)
async def whoami(request: Request) -> WhoAmIResponse:
    """Яка репліка обробила запит і скільки запитів вона вже обслужила."""
    return WhoAmIResponse(**instance_info(), requests_served=request.state.request_number)
