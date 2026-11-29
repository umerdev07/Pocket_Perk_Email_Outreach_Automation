import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from openpyxl import Workbook
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import create_app
from app.routers.leads import SHEET_HEADERS, SheetLeadImportPayload, import_sheet_leads

HEADERS = "Business name,Business category,Business email,Phone number,Website URL,City,Full address,Email source URL,Email verification result,Verification tool,Quality flags\n"
GOOGLE_SHEET_HEADERS = [
    "Business name", "First name", "Contact role", "Business category", "Business email",
    "Phone number", "Website URL", "Domain", "City", "Full address", "Lead source URL",
    "Email source URL", "Email verification result", "Verification tool",
    "Legal form / subscriber type", "Personalization evidence", "Quality flags",
]


def _client():
    app = create_app(auth_enabled=False)
    app.state.postgres_pool = object()
    return TestClient(app)


def test_import_normalizes_and_counts_duplicates_invalid_and_rejected():
    csv_data = HEADERS + "Cafe,coffee, TEST@EXAMPLE.CO.UK ,,,Leeds,,,,,\n" + "Cafe2,coffee,test@example.co.uk,,,Leeds,,,,,\n" + "Cafe3,coffee,broken,,,Leeds,,,,,\n" + ",coffee,x@y.co.uk,,,,,,,,\n"
    with patch("app.routers.leads.leads_postgres.existing_values", new=AsyncMock(return_value=(set(), set()))), \
         patch("app.routers.leads.leads_postgres.suppressed_emails", new=AsyncMock(return_value=set())), \
         patch("app.routers.leads.leads_postgres.auto_draft_run_summary", new=AsyncMock(return_value={"runs": [], "unmatched_categories": []})), \
         patch("app.routers.leads.leads_postgres.persist_import", new=AsyncMock(return_value="batch-123")) as persist:
        response = _client().post("/api/leads/import", files={"file": ("leads.csv", io.BytesIO(csv_data.encode()), "text/csv")})
    assert response.status_code == 200
    body = response.json()
    assert body["summary"] == {"imported": 1, "duplicate": 1, "invalid": 1, "rejected": 1, "suppressed": 0}
    assert body["preview"][0]["email"] == "test@example.co.uk"
    assert body["batch_id"] == "batch-123"
    assert persist.await_args.args[1] == "leads.csv"
    assert persist.await_args.args[3]["imported"] == 1
    assert [r["status"] for r in persist.await_args.args[2]] == ["imported", "duplicate", "invalid", "rejected"]


def test_import_preview_is_limited_to_twenty_but_counts_all_rows():
    rows = "".join(f"Cafe{i},coffee,cafe{i}@example.co.uk,,https://www.cafe{i}.co.uk,Leeds,,,,,\n" for i in range(25))
    with patch("app.routers.leads.leads_postgres.existing_values", new=AsyncMock(return_value=(set(), set()))), \
         patch("app.routers.leads.leads_postgres.suppressed_emails", new=AsyncMock(return_value=set())), \
         patch("app.routers.leads.leads_postgres.auto_draft_run_summary", new=AsyncMock(return_value={"runs": [], "unmatched_categories": []})), \
         patch("app.routers.leads.leads_postgres.persist_import", new=AsyncMock(return_value="batch-1")):
        body = _client().post("/api/leads/import", files={"file": ("leads.csv", io.BytesIO((HEADERS + rows).encode()), "text/csv")}).json()
    assert len(body["preview"]) == 20
    assert body["total_rows"] == 25
    assert body["summary"]["imported"] == 25


def _xlsx_bytes(headers=HEADERS.strip().split(","), rows=None):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows or []:
        sheet.append(row)
    result = io.BytesIO()
    workbook.save(result)
    return result.getvalue()


def test_import_xlsx_first_sheet_uses_shared_normalization_and_save():
    data = _xlsx_bytes(rows=[["Cafe", "coffee", " TEST@EXAMPLE.CO.UK ", "", "https://www.cafe.co.uk", "Leeds", "", "", "", "", ""]])
    with patch("app.routers.leads.leads_postgres.existing_values", new=AsyncMock(return_value=(set(), set()))), \
         patch("app.routers.leads.leads_postgres.suppressed_emails", new=AsyncMock(return_value=set())), \
         patch("app.routers.leads.leads_postgres.auto_draft_run_summary", new=AsyncMock(return_value={"runs": [], "unmatched_categories": []})), \
         patch("app.routers.leads.leads_postgres.persist_import", new=AsyncMock(return_value="xlsx-batch")):
        response = _client().post("/api/leads/import", files={"file": ("leads.xlsx", io.BytesIO(data), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert response.status_code == 200
    assert response.json()["batch_id"] == "xlsx-batch"
    assert response.json()["preview"][0]["email"] == "test@example.co.uk"
    assert response.json()["preview"][0]["domain"] == "cafe.co.uk"


def test_import_google_sheet_xlsx_reads_and_preserves_all_seventeen_columns():
    row = [
        "Maple Cafe", "Ava", "Owner", "Independent café", "INFO@MAPLECAFE.CO.UK",
        "0113 555 0100", "https://www.maplecafe.co.uk/", "maplecafe.co.uk", "Leeds",
        "1 High Street, Leeds", "https://maplecafe.co.uk/about", "https://maplecafe.co.uk/contact",
        "Not checked", "Pending", "Private limited company", "Independent local café",
        "Shared inbox",
    ]
    data = _xlsx_bytes(headers=GOOGLE_SHEET_HEADERS, rows=[row])
    with patch("app.routers.leads.leads_postgres.existing_values", new=AsyncMock(return_value=(set(), set()))), \
         patch("app.routers.leads.leads_postgres.suppressed_emails", new=AsyncMock(return_value=set())), \
         patch("app.routers.leads.leads_postgres.auto_draft_run_summary", new=AsyncMock(return_value={"runs": [], "unmatched_categories": []})), \
         patch("app.routers.leads.leads_postgres.persist_import", new=AsyncMock(return_value="sheet-batch")) as persist:
        response = _client().post("/api/leads/import", files={"file": ("sheet.xlsx", io.BytesIO(data), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    assert response.status_code == 200
    imported = persist.await_args.args[2][0]
    assert imported["first_name"] == "Ava"
    assert imported["contact_role"] == "Owner"
    assert imported["domain"] == "maplecafe.co.uk"
    assert imported["lead_source_url"] == "https://maplecafe.co.uk/about"
    assert imported["verification_tool"] == "Pending"
    assert imported["legal_form_subscriber_type"] == "Private limited company"
    assert imported["personalization_evidence"] == "Independent local café"
    assert imported["quality_flags"] == "Shared inbox"


def test_import_rejects_unsupported_file_type():
    response = _client().post("/api/leads/import", files={"file": ("leads.txt", b"data", "text/plain")})
    assert response.status_code == 415
    assert response.json()["detail"] == "Upload a .csv or .xlsx file."


def test_import_empty_file_and_missing_header_have_distinct_errors():
    client = _client()
    empty = client.post("/api/leads/import", files={"file": ("empty.csv", b"", "text/csv")})
    no_header = client.post("/api/leads/import", files={"file": ("no-header.csv", b"\n", "text/csv")})
    missing = client.post("/api/leads/import", files={"file": ("missing.csv", b"Business name\nCafe\n", "text/csv")})
    assert empty.json()["detail"] == "The uploaded file is empty."
    assert no_header.json()["detail"] == "The uploaded file has no header row."
    assert "missing required columns" in missing.json()["detail"]


def _integration_request(api_key="test-integration-key"):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        settings=SimpleNamespace(lead_import_api_key=api_key),
        postgres_pool=object(),
    )))


def test_sheet_integration_endpoint_uses_import_checks_and_returns_batch_summary():
    row = {
        "Business name": "Maple Cafe", "First name": "Ava", "Contact role": "Owner",
        "Business category": "Independent café", "Business email": "INFO@MAPLECAFE.CO.UK",
        "Phone number": "", "Website URL": "https://www.maplecafe.co.uk/",
        "Domain": "maplecafe.co.uk", "City": "Leeds", "Full address": "1 High Street, Leeds",
        "Lead source URL": "https://maplecafe.co.uk/about",
        "Email source URL": "https://maplecafe.co.uk/contact",
        "Email verification result": "Not checked", "Verification tool": "",
        "Legal form / subscriber type": "Unknown", "Personalization evidence": "Local café",
        "Quality flags": "",
    }
    payload = SheetLeadImportPayload(source_run_id="daily-run-20261126", rows=[row])
    persisted = AsyncMock(return_value="sheet-batch-123")
    with patch("app.routers.leads.leads_postgres.existing_values", new=AsyncMock(return_value=(set(), set()))), \
         patch("app.routers.leads.leads_postgres.suppressed_emails", new=AsyncMock(return_value=set())), \
         patch("app.routers.leads.leads_postgres.auto_draft_run_summary", new=AsyncMock(return_value={"runs": [], "unmatched_categories": []})), \
         patch("app.routers.leads.leads_postgres.persist_import", new=persisted):
        result = asyncio.run(import_sheet_leads(payload, _integration_request(), "test-integration-key"))

    assert result["batch_id"] == "sheet-batch-123"
    assert result["source_run_id"] == "daily-run-20261126"
    assert result["summary"]["imported"] == 1
    saved_row = persisted.await_args.args[2][0]
    assert saved_row["email"] == "info@maplecafe.co.uk"
    assert saved_row["first_name"] == "Ava"
    assert saved_row["verification_result"] == "Not checked"


def test_sheet_integration_endpoint_rejects_wrong_key_and_missing_required_columns():
    payload = SheetLeadImportPayload(source_run_id="daily-run-1", rows=[{}])
    with pytest.raises(HTTPException) as wrong_key:
        asyncio.run(import_sheet_leads(payload, _integration_request(), "wrong-key"))
    assert wrong_key.value.status_code == 401

    missing_required = {header: "" for header in SHEET_HEADERS if header != "Email source URL"}
    payload = SheetLeadImportPayload(source_run_id="daily-run-2", rows=[missing_required])
    with pytest.raises(HTTPException) as missing_columns:
        asyncio.run(import_sheet_leads(payload, _integration_request(), "test-integration-key"))
    assert missing_columns.value.status_code == 400
