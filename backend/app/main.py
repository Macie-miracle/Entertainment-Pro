import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api import auth, khmer, library, platform, speech, voices
from .deps import DB

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="Vocal Expert AI",
    version="0.2.0",
    description=(
        "Text-to-speech, speech-to-text, voices and audio enhancement. Create a key under Developer API and send it as "
        "`Authorization: Bearer ve_...`. Generation runs as a job: start one, then poll `/api/v1/jobs/{id}`."
    ),
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
v1 = APIRouter(prefix="/api/v1")
for module in (auth, library, speech, voices, platform, khmer):
    v1.include_router(module.router)
app.include_router(v1)


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, e: RequestValidationError) -> JSONResponse:
    """One readable sentence, in the same shape as every other error. Never echoes the input back."""
    first = e.errors()[0]
    where = ".".join(str(p) for p in first["loc"][1:])
    message = first["msg"].removeprefix("Value error, ")
    return JSONResponse({"detail": f"{where}: {message}" if where else message}, 422)


@app.get("/api/health", tags=["Health"])
def health(db: DB) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
