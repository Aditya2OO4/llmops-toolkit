from fastapi import APIRouter

from shop.routers import items, orders

VERSION_PREFIX = "/v1"

router = APIRouter(prefix=VERSION_PREFIX)
router.include_router(items.router, prefix="/shop")
router.include_router(orders.router, prefix=orders.computed_prefix())
