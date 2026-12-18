"""Shared query-parameter parsing."""
from __future__ import annotations

from datetime import date as _date
from typing import Literal

from fastapi import HTTPException, Query


def parse_filters(
    start: str | None = Query(None, description="YYYY-MM-DD, inclusive"),
    end: str | None = Query(None, description="YYYY-MM-DD, inclusive"),
    stations: str | None = Query(None, description="Comma-separated station names"),
    line: str | None = Query(None, description="Western | Central | Harbour"),
) -> dict:
    def as_date(value, label):
        if value is None:
            return None
        try:
            return _date.fromisoformat(value).isoformat()
        except ValueError:
            raise HTTPException(status_code=422, detail=f"{label} must be YYYY-MM-DD")

    s, e = as_date(start, "start"), as_date(end, "end")
    if s and e and s > e:
        raise HTTPException(status_code=422, detail="start must be on or before end")
    return {
        "start": s, "end": e,
        "stations": [x for x in (stations or "").split(",") if x.strip()],
        "line": line,
    }


Granularity = Literal["daily", "weekly", "monthly"]
