import argparse
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Any, Optional
import uvicorn

app = FastAPI()

class FindRequest(BaseModel):
    contract: str
    query: str
    role: Optional[str] = None
    freshness: Optional[dict[str, Any]] = None
    source: Optional[dict[str, Any]] = None

class InspectRequest(BaseModel):
    contract: str
    url: str
    query: str

class OpenRequest(BaseModel):
    contract: str
    url: str
    slice_id: str

@app.post("/find")
def find(req: FindRequest):
    return {
        "results": [
            {
                "url": "https://example.org/ferry",
                "title": f"Result for: {req.query}",
                "date": "2026-12-26",
                "trust": 0.9,
                "why": f"Matches query (role={req.role or 'general'})."
            }
        ]
    }

@app.post("/inspect")
def inspect(req: InspectRequest):
    return {
        "outline": [
            {
                "slice_id": "s1",
                "kind": "section",
                "title": "Main section",
                "preview": "Placeholder outline slice."
            }
        ],
        "warnings": []
    }

@app.post("/open")
def open_slice(req: OpenRequest):
    return {
        "slice_id": req.slice_id,
        "content": "Placeholder content for slice.",
        "warnings": []
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=args.port)
