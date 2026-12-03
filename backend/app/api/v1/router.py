from fastapi import APIRouter

from app.api.v1.endpoints import health, decisions, graph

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
