"""Error-shape contracts for missing/invalid identifiers."""

from __future__ import annotations

from ..expect import require
from ..harness import Scenario, scenario
from ..mcp_client import AuditError


@scenario("errors", "invalid_ids", [])
def error_contract(sc: Scenario) -> None:
    for tool, args in (
        ("thirdparties_get", {"id": 99999999}),
        ("products_get", {"id": 99999999}),
        ("contacts_get", {"id": 99999999}),
        ("invoices_get", {"id": 99999999}),
        ("users_get", {"id": 99999999}),
        ("categories_get", {"id": 99999999}),
    ):
        sc.expect_error(f"missing id {tool}", tool, args,
                        contains=("404", "not found", "no ", "error"))
    sc.expect_error("missing required create param", "products_create", {},
                    contains=("validation", "missing", "required", "error",
                              "input should"))
    sc.expect_error("invalid datetime error context", "agenda_events_create", {
        "type_code": "AC_OTH",
        "datep": "naive",
        "label": sc.fixture("bad-date"),
    }, contains=("invalid datetime", "timezone", "format", "2026-06-22"))
    try:
        call = sc.run.client.call("nonexistent_tool", {})
        ok = call.is_error
        detail = call.error[:200]
    except AuditError as exc:
        ok = True
        detail = str(exc)[:200]
    sc.run.record("errors", "invalid_ids", "unknown tool rejected", "",
                  "PASS" if ok else "FAIL", detail)
