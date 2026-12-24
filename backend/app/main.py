"""Serve the local workspace and a small, typed investigation API."""

import json
from functools import lru_cache
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from investigator.agent import EXAMPLES, ModelUnavailable, events
from investigator.engine import EXAMPLES as STANDARD
from investigator.engine import Engine
from investigator.generation import MODEL, ready
from investigator.planning import PERIODS, STATES, Request, Unsupported

app = FastAPI(
    title="RootScope",
    description="Investigate Olist orders and customer feedback.",
    version="2.0.0",
)
startup = Lock()


@lru_cache(maxsize=1)
def engine():
    return Engine()


def get_engine():
    try:
        with startup:
            return engine()
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(
            503, "Local data or index is missing. Run the project launcher."
        ) from error


@app.get("/health")
def health() -> dict[str, str]:
    return {"service": "RootScope", "status": "ok"}


@app.get("/api/catalog")
def catalog():
    service = get_engine()
    return {
        "periods": PERIODS,
        "states": STATES,
        "categories": service.categories,
        "examples": EXAMPLES,
        "standard": STANDARD,
        "model": MODEL,
        "reviews": len(service.search.rows),
        "orders": service.orders,
        "generation": ready(),
    }


@app.post("/api/investigate")
def investigate(request: Request):
    try:
        return get_engine().investigate(request)
    except Unsupported as error:
        raise HTTPException(422, str(error)) from error
    except ModelUnavailable as error:
        raise HTTPException(503, str(error)) from error


@app.post("/api/investigate/stream")
def stream(request: Request):
    service = get_engine()

    def lines():
        try:
            for event in events(service, request):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except (Unsupported, ModelUnavailable) as error:
            yield json.dumps({"error": str(error)}) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.post("/api/standard")
def standard(request: Request):
    if request.question not in STANDARD:
        raise HTTPException(422, "Use New investigation for custom questions.")
    try:
        return get_engine().standard(request)
    except Unsupported as error:
        raise HTTPException(422, str(error)) from error


@app.post("/api/search")
def lookup(request: Request):
    if request.category and request.category not in get_engine().categories:
        raise HTTPException(422, "Unknown product category.")
    return get_engine().lookup(request)


frontend = Path(__file__).resolve().parents[2] / "frontend"
app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
