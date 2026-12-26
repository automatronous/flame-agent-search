"""Local agent-search/1 HTTP adapter."""

import argparse
import asyncio
import logging
from typing import Any

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

import finder
import reader

app = FastAPI(redirect_slashes=False)
log = logging.getLogger(__name__)
TIMEOUT = 14.0


class Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    contract: str
    account: Any = None


class FindRequest(Request):
    query: str
    role: Any = None
    freshness: Any = None
    source: Any = None


class InspectRequest(Request):
    url: str
    query: str


class OpenRequest(Request):
    url: str
    slice_id: str


async def _reply(fn, args, fallback, limit=65536):
    def run():
        response = JSONResponse(fn(*args))
        if len(response.body) >= limit:
            raise ValueError("Oversize response")
        return response

    try:
        return await asyncio.wait_for(asyncio.to_thread(run), timeout=TIMEOUT)
    except Exception as exc:
        # Avoid logging account headers, URLs or upstream error bodies.
        log.warning("%s failed (%s)", fn.__name__, type(exc).__name__)
        return JSONResponse(fallback)


@app.post("/find")
async def find(req: FindRequest):
    return await _reply(finder.find_results,
                        (req.query, req.role, req.freshness, req.source, req.account),
                        {"results": []})


@app.post("/inspect")
async def inspect(req: InspectRequest):
    return await _reply(reader.inspect_url, (req.url, req.query, req.account),
                        {"outline": [], "warnings": ["Page unavailable or timed out."]})


@app.post("/open")
async def open_slice(req: OpenRequest):
    return await _reply(reader.open_slice, (req.url, req.slice_id, req.account),
                        {"slice_id": req.slice_id[:200], "content": "",
                         "warnings": ["Slice unavailable or timed out."]}, 262144)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=args.port)
