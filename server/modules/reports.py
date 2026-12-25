"""Isolated demo report storage, execution, and telemetry."""

import base64
import json

from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text

from server.observability.otel_setup import get_tracer
from server.observability.security_spans import security_span
from server.observability.logging_sdk import log_security_event, push_log
from server.observability import business_metrics
from server.database import get_db

router = APIRouter(prefix="/api/reports", tags=["Reports"])
tracer_fn = get_tracer

REPORT_QUERIES = {
    "select count(*) as total from customers": text("SELECT COUNT(*) AS total FROM customers"),
    "select count(*) as total from orders": text("SELECT COUNT(*) AS total FROM orders"),
    "select count(*) as total from reports": text("SELECT COUNT(*) AS total FROM reports"),
}
MAX_CONFIG_LENGTH = 65536


@router.get("")
async def list_reports(request: Request):
    """List saved reports."""
    tracer = tracer_fn()
    with tracer.start_as_current_span("reports.list"):
        async with get_db() as db:
            with tracer.start_as_current_span("db.query.reports_list"):
                result = await db.execute(text("SELECT * FROM reports ORDER BY created_at DESC"))
                rows = result.fetchall()
        return {"reports": [dict(r._mapping) for r in rows]}


@router.post("")
async def create_report(request: Request):
    """Save report metadata and display text."""
    tracer = tracer_fn()
    body = await request.json()

    with tracer.start_as_current_span("reports.create"):
        async with get_db() as db:
            with tracer.start_as_current_span("db.query.report_insert"):
                await db.execute(
                    text("INSERT INTO reports (name, report_type, query, parameters, created_by) "
                         "VALUES (:n, :t, :q, :p, :cb)"),
                    {
                        "n": body.get("name", ""),
                        "t": body.get("report_type", "custom"),
                        "q": body.get("query", ""),
                        "p": body.get("parameters", ""),
                        "cb": body.get("created_by", 1),
                    }
                )
        business_metrics.record_report_created(report_type=body.get("report_type", "custom"))
        return {"status": "created"}


@router.post("/execute")
async def execute_report(request: Request):
    """Execute a registered, read-only report query."""
    tracer = tracer_fn()
    client_ip = request.client.host if request.client else "unknown"
    body = await request.json()
    correlation_id = getattr(request.state, "correlation_id", "")

    with tracer.start_as_current_span("reports.execute"):
        query = body.get("query") if isinstance(body, dict) else None
        query_name = " ".join(query.lower().split()) if isinstance(query, str) else ""
        statement = REPORT_QUERIES.get(query_name)
        if statement is None:
            with security_span("sqli", severity="critical", source_ip=client_ip):
                log_security_event("sqli", "critical",
                    "Unregistered report query rejected", source_ip=client_ip)
            return JSONResponse(
                {"error": "Choose a registered report query", "correlation_id": correlation_id},
                status_code=400,
            )

        try:
            async with get_db() as db:
                with tracer.start_as_current_span("db.query.report_execute"):
                    result = await db.execute(statement)
                    data = [dict(row._mapping) for row in result.fetchall()]
        except Exception as e:
            push_log("ERROR", "Report query failed", **{"error.type": type(e).__name__})
            return JSONResponse(
                {"error": "Query failed", "correlation_id": correlation_id},
                status_code=500,
            )

        business_metrics.record_report_executed()
        push_log("INFO", "Registered report executed", **{"reports.query": query_name})
        return {"data": data, "row_count": len(data)}


@router.post("/import")
async def import_report_config(request: Request):
    """Import a base64-encoded JSON object."""
    tracer = tracer_fn()
    client_ip = request.client.host if request.client else "unknown"
    body = await request.json()

    with tracer.start_as_current_span("reports.import"):
        encoded_data = body.get("data") if isinstance(body, dict) else None
        try:
            if not isinstance(encoded_data, str) or len(encoded_data) > MAX_CONFIG_LENGTH:
                raise ValueError
            config = json.loads(base64.b64decode(encoded_data, validate=True))
            if not isinstance(config, dict):
                raise ValueError
        except (ValueError, RecursionError):
            with security_span("deserialization", severity="critical", source_ip=client_ip):
                log_security_event("deserialization", "critical",
                    "Invalid report configuration rejected", source_ip=client_ip)
            raise HTTPException(
                status_code=400, detail="Expected a base64-encoded JSON object"
            ) from None
        return {"status": "imported", "config": str(config)}


@router.get("/export")
async def export_report(
    request: Request,
    report_id: int = Query(description="Report ID"),
    format: str = Query(default="csv", description="Export format"),
):
    """Preview a report export."""
    tracer = tracer_fn()
    client_ip = request.client.host if request.client else "unknown"

    with tracer.start_as_current_span("reports.export") as span:
        span.set_attribute("reports.export_format", format)

        if any(c in format for c in [";", "|", "&", "`", "$", "(", ")"]):
            with security_span("command_injection", severity="critical",
                             payload=format, source_ip=client_ip):
                log_security_event("command_injection", "critical",
                    "Command injection attempt in export format",
                    source_ip=client_ip, payload=format)

        return {"report_id": report_id, "format": format, "preview": f"Report {report_id}\n"}
