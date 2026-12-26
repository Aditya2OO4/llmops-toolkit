from fastapi import APIRouter

router = APIRouter()
lonely = APIRouter(prefix="/lonely")


def computed_prefix():
    return "/orders"


@router.post("/")
def create_order():
    return {}


@lonely.get("/x")
def never_included():
    return {}
