"""File management module — OWASP A04: Insecure Design + A01: Broken Access Control.

Vulnerabilities:
- Unrestricted file upload (no type/size validation)
- Path traversal in file download
- XXE in XML file processing
- SSRF via URL-based file import
"""

from datetime import datetime, timezone
from mimetypes import guess_type
import os
from pathlib import Path
import stat
import tempfile

from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Query
from fastapi.responses import FileResponse, JSONResponse
import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from server.database import StoredDocument, get_db
from server.observability.otel_setup import get_tracer
from server.observability.security_spans import security_span
from server.observability.logging_sdk import log_security_event, push_log
from server.observability import business_metrics

router = APIRouter(prefix="/api/files", tags=["File Management"])
tracer_fn = get_tracer

UPLOAD_DIR = tempfile.mkdtemp(prefix="crm_uploads_")
DOCUMENT_EXTENSIONS = {".csv", ".docx", ".json", ".pdf", ".txt", ".xlsx"}
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024


def _file_metadata(filename: str, size: int, content_type: str, created_at: datetime) -> dict:
    return {
        "filename": filename,
        "size": size,
        "type": content_type,
        "created_at": created_at.replace(tzinfo=timezone.utc).isoformat(),
    }


def _demo_file_metadata():
    with os.scandir(UPLOAD_DIR) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                yield _file_metadata(
                    entry.name,
                    info.st_size,
                    guess_type(entry.name)[0] or "application/octet-stream",
                    datetime.fromtimestamp(getattr(info, "st_birthtime", info.st_mtime), tz=timezone.utc),
                )


@router.get("")
async def list_files(request: Request, search: str = Query(default="", max_length=255)):
    """Return document metadata without reading the uploaded content."""
    async with get_db() as session:
        rows = await session.execute(select(
            StoredDocument.filename, StoredDocument.size, StoredDocument.content_type, StoredDocument.created_at,
        ))
        documents = {row.filename: _file_metadata(*row) for row in rows}

    if request.state.isolated_demo_mode and Path(UPLOAD_DIR).is_dir():
        for item in _demo_file_metadata():
            documents.setdefault(item["filename"], item)

    term = search.strip().casefold()
    files = [item for name, item in documents.items() if term in name.casefold()]
    files.sort(key=lambda item: (item["filename"].casefold(), item["filename"]))
    return {"files": files, "total": len(files)}


@router.post("", status_code=201)
async def create_file(file: UploadFile = File(...)):
    """Save a document and publish its metadata once the write completes."""
    filename = file.filename or ""
    if (
        not filename or filename.strip() != filename or filename.startswith(".")
        or "/" in filename or "\\" in filename or len(os.fsencode(filename)) > 255
        or any(ord(char) < 32 or ord(char) == 127 for char in filename)
    ):
        raise HTTPException(400, "Use a plain file name without path separators.")
    if Path(filename).suffix.lower() not in DOCUMENT_EXTENSIONS:
        raise HTTPException(415, "Choose a CSV, DOCX, JSON, PDF, TXT, or XLSX file.")
    if file.size is not None and file.size > MAX_DOCUMENT_BYTES:
        raise HTTPException(413, "Files must be 10 MiB or smaller.")

    content = await file.read(MAX_DOCUMENT_BYTES + 1)
    if len(content) > MAX_DOCUMENT_BYTES:
        raise HTTPException(413, "Files must be 10 MiB or smaller.")

    content_type = guess_type(filename)[0] or "application/octet-stream"
    created_at = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        async with get_db() as session:
            session.add(StoredDocument(
                filename=filename, size=len(content), content_type=content_type,
                created_at=created_at, content=content,
            ))
    except IntegrityError as exc:
        async with get_db() as session:
            existing = await session.scalar(select(StoredDocument.filename).where(StoredDocument.filename == filename))
        if existing is not None:
            raise HTTPException(409, "A file with this name already exists.") from exc
        raise

    business_metrics.record_file_upload(content_type=content_type)
    return _file_metadata(filename, len(content), content_type, created_at)


@router.post("/upload")
async def upload_file(request: Request, file: UploadFile = File(...)):
    """Upload file — VULN: no type validation, no size limit, no malware scan."""
    tracer = tracer_fn()
    client_ip = request.client.host if request.client else "unknown"

    with tracer.start_as_current_span("files.upload") as span:
        span.set_attribute("files.filename", file.filename or "unknown")
        span.set_attribute("files.content_type", file.content_type or "unknown")

        # VULN: No file type restriction
        dangerous_extensions = [".exe", ".bat", ".sh", ".php", ".jsp", ".py", ".ps1"]
        if file.filename and any(file.filename.lower().endswith(ext) for ext in dangerous_extensions):
            with security_span("file_upload", severity="high",
                             payload=file.filename, source_ip=client_ip):
                log_security_event("file_upload", "high",
                    f"Dangerous file upload: {file.filename}",
                    source_ip=client_ip, payload=file.filename)

        # VULN: Saves with original filename (path traversal possible)
        filepath = os.path.join(UPLOAD_DIR, file.filename or "unnamed")
        content = await file.read()
        with open(filepath, "wb") as f:
            f.write(content)

        business_metrics.record_file_upload(content_type=file.content_type or "unknown")
        push_log("INFO", f"File uploaded: {file.filename}", **{
            "files.filename": file.filename,
            "files.size_bytes": len(content),
        })
        return {"status": "uploaded", "filename": file.filename, "size": len(content)}


@router.get("/download")
async def download_file(request: Request, path: str = Query(description="File path")):
    """Download file — VULN: path traversal."""
    tracer = tracer_fn()
    client_ip = request.client.host if request.client else "unknown"

    with tracer.start_as_current_span("files.download") as span:
        span.set_attribute("files.requested_path", path)

        # VULN: Path traversal — no sanitization of '..'
        if ".." in path or path.startswith("/"):
            with security_span("path_traversal", severity="critical",
                             payload=path, source_ip=client_ip):
                log_security_event("path_traversal", "critical",
                    f"Path traversal attempt: {path}",
                    source_ip=client_ip, payload=path)

        # VULN: Direct file access without path validation
        business_metrics.record_file_download()
        filepath = os.path.join(UPLOAD_DIR, path)
        if os.path.exists(filepath):
            return FileResponse(filepath)
        return JSONResponse({"error": "File not found", "correlation_id": getattr(request.state, "correlation_id", "")}, status_code=404)


@router.post("/parse-xml")
async def parse_xml(request: Request):
    """Parse XML data — VULN: XXE (XML External Entity)."""
    tracer = tracer_fn()
    client_ip = request.client.host if request.client else "unknown"
    body = await request.body()

    with tracer.start_as_current_span("files.parse_xml") as span:
        xml_content = body.decode("utf-8", errors="replace")

        # Detect XXE patterns
        if "<!ENTITY" in xml_content or "<!DOCTYPE" in xml_content:
            with security_span("xxe", severity="critical",
                             payload=xml_content[:500], source_ip=client_ip):
                log_security_event("xxe", "critical",
                    "XXE attempt in XML parsing",
                    source_ip=client_ip, payload=xml_content[:300])

        try:
            from lxml import etree
            # VULN: XXE — parser allows external entities
            parser = etree.XMLParser(resolve_entities=True, no_network=False)
            tree = etree.fromstring(body, parser=parser)
            result = etree.tostring(tree, pretty_print=True).decode()
            return {"status": "parsed", "result": result}
        except Exception as e:
            push_log("ERROR", "XML parsing failed", **{"error.type": type(e).__name__})
            return JSONResponse({"error": "XML parsing failed", "correlation_id": getattr(request.state, "correlation_id", "")}, status_code=400)


@router.post("/import-url")
async def import_from_url(request: Request):
    """Import file from URL — VULN: SSRF."""
    tracer = tracer_fn()
    client_ip = request.client.host if request.client else "unknown"
    body = await request.json()
    url = body.get("url", "")

    with tracer.start_as_current_span("files.import_url") as span:
        span.set_attribute("files.import_url", url)

        # Detect SSRF patterns
        internal_patterns = ["localhost", "127.0.0.1", "169.254.169.254", "10.", "192.168.", "172."]
        if any(p in url.lower() for p in internal_patterns):
            with security_span("ssrf", severity="critical",
                             payload=url, source_ip=client_ip):
                log_security_event("ssrf", "critical",
                    f"SSRF attempt targeting internal resource: {url}",
                    source_ip=client_ip, payload=url)

        # VULN: SSRF — fetches arbitrary URL without validation
        try:
            resp = httpx.get(url, timeout=10.0, follow_redirects=True)
            return {
                "status": "imported",
                "url": url,
                "status_code": resp.status_code,
                "content_length": len(resp.content),
                "headers": dict(resp.headers),  # VULN: leaks response headers
            }
        except Exception as e:
            push_log("ERROR", "Import failed", **{"error.type": type(e).__name__})
            return JSONResponse({"error": "Import failed", "correlation_id": getattr(request.state, "correlation_id", "")}, status_code=502)
