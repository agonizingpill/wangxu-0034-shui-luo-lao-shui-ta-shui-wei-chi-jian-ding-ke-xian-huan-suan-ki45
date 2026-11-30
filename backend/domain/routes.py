"""Mount hardware exchanges and independent tower read checks."""
from fastapi import APIRouter

from domain import inspection_routes, inventory_routes

router = APIRouter()
router.include_router(inventory_routes.router)
router.include_router(inspection_routes.router)
