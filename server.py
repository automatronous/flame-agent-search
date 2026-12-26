"""Local agent-search/1 HTTP adapter."""

import argparse
import asyncio
import logging
from datetime import date as Date
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

import finder
import reader

log = logging.getLogger(__name__)
TIMEOUT = 14.0
SliceID = Annotated[str, Field(min_length=1, max_length=200)]
Kind = Literal["section", "table", "chart"]


class Metadata(BaseModel):
    model_config = ConfigDict(extra="allow")


class Account(Metadata):
    username: str
    password: str = Field(repr=False)
    login_url: AnyHttpUrl
    cookie: str = Field(repr=False)


class Request(Metadata):
    contract: Literal["agent-search/1"]
    account: Account | None = None

    def credentials(self, url):
        if not self.account or not url:
            return None
        # Preserve the full account boundary even when two sessions share a
        # cookie. Only the HTTP headers below are forwarded to the origin.
        context = {"account_id": reader.account_fingerprint(self.account.model_dump(mode="json"))}
        if self.account.cookie and reader._origin(str(self.account.login_url)) == reader._origin(str(url)):
            context["headers"] = {"Cookie": self.account.cookie}
        return context


class Freshness(Metadata):
    max_age_days: int = Field(gt=0, strict=True)


class Source(Metadata):
    search_url: AnyHttpUrl


class FindRequest(Request):
    query: str
    role: str | None
    freshness: Freshness | None
    source: Source | None = None


class InspectRequest(Request):
    url: AnyHttpUrl
    query: str


class OpenRequest(Request):
    url: AnyHttpUrl
    slice_id: SliceID


class Result(BaseModel):
    url: AnyHttpUrl
    title: str
    date: Date | None
    trust: float = Field(ge=0, le=1)
    why: str = Field(max_length=300)


class FindResponse(BaseModel):
    results: list[Result] = Field(max_length=10)


class WarningItem(BaseModel):
    code: Literal["login_required", "not_found", "outdated", "injection", "partial", "other"]
    detail: str = Field(max_length=300)


class OutlineItem(BaseModel):
    slice_id: SliceID
    kind: Kind
    title: str
    tokens: int = Field(ge=0)
    preview: str | None = None


class InspectResponse(BaseModel):
    outline: list[OutlineItem] = Field(max_length=200)
    warnings: list[WarningItem]


class OpenResponse(BaseModel):
    slice_id: SliceID
    kind: Kind
    content: str
    date: Date | None
    warnings: list[WarningItem]


class Error(BaseModel):
    code: Literal["unsupported", "blocked", "not_found", "internal"]
    message: str


class ErrorResponse(BaseModel):
    error: Error


app = FastAPI(redirect_slashes=False, responses={
    status: {"model": ErrorResponse} for status in (400, 403, 404, 405, 422, 503)
})


def _error(code, message, status=200):
    payload = ErrorResponse(error=Error(code=code, message=message))
    return JSONResponse(payload.model_dump(), status_code=status)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return _error("unsupported", "Invalid agent-search/1 request.", 422)


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    code = {404: "not_found", 403: "blocked"}.get(exc.status_code, "unsupported")
    return _error(code, "Request unavailable.", exc.status_code)


@app.exception_handler(Exception)
async def internal_error(request, exc):
    log.error("Unhandled request failure (%s)", type(exc).__name__)
    return _error("internal", "Request failed.", 503)


def _warnings(notes):
    rules = (
        ("injection", ("quarantin", "inject", "suspicious")),
        ("login_required", ("login", "access restrict", "401", "403")),
        ("not_found", ("unknown slice", "404", "not found")),
        ("outdated", ("stale", "outdated")),
        ("partial", ("truncat", "render", "timed out", "unavailable", "no readable")),
    )
    result = []
    for note in notes:
        if isinstance(note, dict):
            result.append(note)
            continue
        code = next((code for code, keys in rules if any(k in note.lower() for k in keys)), "other")
        result.append({"code": code, "detail": note[:300]})
    return result


async def _reply(fn, args, model, limit=65536):
    def run():
        data = fn(*args)
        if model is not FindResponse:
            data["warnings"] = _warnings(data["warnings"])
        if model is OpenResponse and not data["content"]:
            blocked = any(w["code"] == "login_required" for w in data["warnings"])
            return _error("blocked" if blocked else "not_found", "Requested slice unavailable.")
        # FastAPI does not validate explicit JSONResponse objects. Validate and
        # serialize before enforcing the byte limit on the exact wire format.
        payload = model.model_validate(data).model_dump(mode="json")
        response = JSONResponse(payload)
        if model is InspectResponse:
            while len(response.body) >= limit and payload["outline"]:
                payload["outline"].pop()
                response = JSONResponse(payload)
        if model is OpenResponse and len(response.body) >= limit:
            payload["warnings"].append({"code": "partial", "detail": "Slice truncated."})
            # Reader already caps the original body. Reserve extra space for
            # structured warnings without splitting UTF-8 characters.
            excess = len(JSONResponse(payload).body) - limit + 1
            payload["content"] = payload["content"][:-excess]
            response = JSONResponse(payload)
        if len(response.body) >= limit:
            raise ValueError("Oversize response")
        return response

    try:
        return await asyncio.wait_for(asyncio.to_thread(run), timeout=TIMEOUT)
    except Exception as exc:
        log.warning("%s failed (%s)", model.__name__, type(exc).__name__)
        if model is FindResponse:
            return FindResponse(results=[])
        if model is InspectResponse:
            return InspectResponse(outline=[], warnings=[WarningItem(
                code="partial", detail="Page unavailable or timed out.")])
        return _error("internal", "Slice unavailable or timed out.")


@app.post("/find", response_model=FindResponse)
async def find(req: FindRequest):
    source = req.source.model_dump(mode="json") if req.source else None
    freshness = req.freshness.model_dump() if req.freshness else None
    account = req.credentials(req.source.search_url) if req.source else None
    return await _reply(finder.find_results, (req.query, req.role, freshness, source, account), FindResponse)


@app.post("/inspect", response_model=InspectResponse)
async def inspect(req: InspectRequest):
    return await _reply(reader.inspect_url, (str(req.url), req.query, req.credentials(req.url)), InspectResponse)


@app.post("/open", response_model=OpenResponse)
async def open_slice(req: OpenRequest):
    return await _reply(reader.open_slice, (str(req.url), req.slice_id, req.credentials(req.url)),
                        OpenResponse, 262144)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=args.port)
