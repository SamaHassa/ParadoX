
from fastapi import APIRouter

from app.api.v1.endpoints import health, decisions, graph, alerts

api_router = APIRouter()

api_router.include_router(
    health.router,
    tags=["Health"]
)

api_router.include_router(
    decisions.router,
    prefix="/decisions",
    tags=["Decisions"]
)

api_router.include_router(
    graph.router,
    prefix="/graph",
    tags=["Dependency Graph"]
)

api_router.include_router(
    alerts.router,
    prefix="/alerts",
    tags=["Shortage Alerts"]
)
