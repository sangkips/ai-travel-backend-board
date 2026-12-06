from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from strawberry.fastapi import GraphQLRouter

from src.api.routers.auth import router as auth_router
from src.api.routers.health import router as health_router
from src.api.routers.notifications import router as notifications_router
from src.api.routers.places import router as places_router
from src.api.routers.reviews import router as reviews_router
from src.graphql.context import get_graphql_context
from src.graphql.schema import schema as graphql_schema
from src.settings import settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Connect to the task queue so requests can queue Automated Checks."""
    from src.worker import broker

    await broker.startup()
    yield
    await broker.shutdown()


app = FastAPI(
    lifespan=lifespan,
    title="SafeTrail – Travel Safety & Discovery",
    description=(
        "A role-aware travel review platform where safety is a first-class filter. "
        "Tourists, guides, and drivers leave reviews; place creators get notified."
    ),
    version="0.1.0",
)


@app.exception_handler(RequestValidationError)
async def validation_error_without_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's usual 422, minus each error's ``input``: it would echo what was sent, passwords included."""
    errors = [{key: value for key, value in error.items() if key != "input"} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


# Browsers may call the API only from the web origins in CORS_ORIGINS. Tokens travel in the
# Authorization header, not cookies, so no credentials mode.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# ── GraphQL (primary API for mobile clients) ─────────────────────────────────
graphql_app = GraphQLRouter(
    graphql_schema,
    graphql_ide="graphiql",
    context_getter=get_graphql_context,
    # Subscriptions (WebSocket) from the same web origins as CORS: browsers send no preflight for WebSockets,
    # and Strawberry refuses a page on another origin unless it is listed here.
    allowed_origins=settings.cors_origins,
)
app.include_router(graphql_app, prefix="/graphql")

# ── REST (escape hatch: auth, simple CRUD, admin tooling) ────────────────────
_V1 = "/api/v1"
app.include_router(health_router, prefix=_V1)
app.include_router(auth_router, prefix=_V1)
app.include_router(places_router, prefix=_V1)
app.include_router(reviews_router, prefix=_V1)
app.include_router(notifications_router, prefix=_V1)
