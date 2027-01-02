"""Self-test for audit transport, guard, snapshot, residue and tenant helpers."""

from __future__ import annotations

import datetime as dt
import json
import os

from toon_mcp import json_to_toon

from ..client import _rewrite_public_urls, _validate_pagination
from .backend import DolibarrAdapter
from .expect import is_date_only, is_iso_datetime
from .harness import Run, Scenario, ScenarioDef, parse_snapshot_ref
from .mcp_client import AuditError, _parse_sse, decode_value
from .runner import _residue, record_tenant_status


def check_toon() -> None:
    payload = [{"id": "1", "name": "fixture"}]
    encoded = json_to_toon(payload)
    decoded = decode_value(encoded)
    assert decoded == payload, decoded


def check_sse() -> None:
    body = (
        'event: message\n'
        'data: {"jsonrpc":"2.0","id":2,"result":{"ok":true}}\n\n'
        'data: {"jsonrpc":"2.0","method":"notifications/progress"}\n\n'
    )
    messages = _parse_sse(body)
    assert len(messages) == 2
    assert messages[0]["result"]["ok"] is True


def check_pagination() -> None:
    _validate_pagination(100, 0)
    _validate_pagination(1, 5)
    for limit, page in ((0, 0), (1001, 0), (10, -1)):
        try:
            _validate_pagination(limit, page)
        except ValueError:
            pass
        else:
            raise AssertionError(f"pagination bounds not validated: {(limit, page)}")


def check_public_url_rewrite() -> None:
    internal = "http://app"
    public = "https://dolibarr.example.com"
    assert _rewrite_public_urls("http://app/api/index.php/x", internal, public) == (
        "https://dolibarr.example.com/api/index.php/x")
    assert _rewrite_public_urls("http://app", internal, public) == public
    assert _rewrite_public_urls("http://app?x=1", internal, public) == public + "?x=1"
    assert _rewrite_public_urls("http://app.evil.example/path", internal, public) == (
        "http://app.evil.example/path")
    once = _rewrite_public_urls("http://app/api", internal, public)
    assert _rewrite_public_urls(once, internal, public) == once


def check_dates() -> None:
    assert is_iso_datetime("2026-06-22T15:00:00-04:00")
    assert is_iso_datetime("2026-06-22T15:00:00Z")
    assert not is_iso_datetime("2026-06-22T15:00:00")
    assert not is_iso_datetime("2026-06-22 15:00:00")
    assert is_date_only("2026-06-22")
    assert not is_date_only("2026-06-22T15:00:00Z")
    parsed = dt.date.fromisoformat("2026-06-22")
    assert parsed.year == 2026


class _StubClient:
    def __init__(self, tools: list[dict]):
        self._tools = tools
        self.call_count = 0

    def tools(self) -> list[dict]:
        return self._tools

    def call(self, name: str, arguments: dict | None = None):
        self.call_count += 1
        from .mcp_client import ToolCall
        return ToolCall(name, arguments or {},
                        {"content": [{"type": "text", "text": "{}"}]}, 0.0)


def check_snapshot_ref_scoping() -> None:
    assert parse_snapshot_ref("thirdparties", "1") == ("thirdparty", "", "1")
    assert parse_snapshot_ref("proposal_lines", "5:1") == (
        "line", "proposal:5", "1")
    assert parse_snapshot_ref("order_lines", "5:1") == (
        "line", "order:5", "1")
    assert parse_snapshot_ref("proposal_lines", "5:1") != parse_snapshot_ref(
        "order_lines", "5:1")
    assert parse_snapshot_ref("thirdparties", "bad:key") is None


def _scenario_with_stub() -> tuple[Scenario, _StubClient, Run]:
    tools = [
        {"name": "thirdparties_update", "annotations": {"readOnlyHint": False}},
        {"name": "products_update", "annotations": {"readOnlyHint": False}},
        {"name": "proposals_update_line", "annotations": {"readOnlyHint": False}},
        {"name": "orders_update_line", "annotations": {"readOnlyHint": False}},
        {"name": "thirdparties_delete", "annotations": {"readOnlyHint": False}},
        {"name": "thirdparties_get", "annotations": {"readOnlyHint": True}},
    ]
    stub = _StubClient(tools)
    run = Run({"primary": stub}, None)
    definition = ScenarioDef("t", "t", (), lambda sc: None)
    scenario = Scenario(run, definition)
    scenario.own_ref("thirdparty", "", "1")
    scenario.own_ref("product", "", "2")
    scenario.own_ref("proposal", "", "5")
    scenario.own_ref("line", "proposal:5", "1")
    scenario.own_ref("order", "", "10")
    run.observe_shape("product", "2")
    run.observe_shape("line", "1")
    return scenario, stub, run


def check_guard() -> None:
    scenario, stub, run = _scenario_with_stub()
    assert run.is_id_like("product", "2")
    assert not run.is_id_like("product", "FOREIGN")
    # Read-only tools are not guarded.
    scenario.call("readonly foreign", "thirdparties_get",
                  {"id": "FOREIGN"})
    assert stub.call_count == 1
    refusal_cases = [
        ("products_update", {"id": "1", "label": "x"}),
        ("thirdparties_delete", {"id": "99"}),
        ("orders_update_line", {"id": "10", "lineid": "1", "desc": "x"}),
    ]
    for tool, args in refusal_cases:
        before = stub.call_count
        try:
            scenario.call("refusal", tool, args)
        except AuditError:
            pass
        else:
            raise AssertionError(f"{tool}: foreign target was not refused")
        assert stub.call_count == before, f"{tool}: underlying call was made"
    scenario._guard("proposals_update_line", {
        "id": "5", "lineid": "1", "desc": "owned",
    })
    scenario._guard("thirdparties_update", {"id": "1", "name": "owned"})


def check_link_field_metadata() -> None:
    scenario, stub, run = _scenario_with_stub()
    container = "thirdparty:1"
    count = scenario.register_link_fields_from_metadata(container, {
        "fields": [
            {"id": "field_42", "title": "Linked", "related_kind": "product"},
            {"title": "Other", "related_kind": "proposal"},
        ]
    })
    assert count == 2, count
    assert run.table_links[container]["Linked"] == ("product", "")
    assert run.table_links[container]["field_42"] == ("product", "")
    assert run.table_links[container]["Other"] == ("proposal", "")
    assert run.link_fields["field_42"] == ("product", "")
    for payload in (
        {"Linked": 1},
        {"Linked": "1"},
        {"Linked": ["1"]},
        {"field_42": 1},
        {"field_42": "1"},
        {"field_42": [{"id": "1"}]},
    ):
        before = stub.call_count
        try:
            scenario.call("refusal", "thirdparties_update", {
                "id": "1", "fields_json": json.dumps(payload),
            })
        except AuditError:
            pass
        else:
            raise AssertionError(f"link metadata payload not refused: {payload}")
        assert stub.call_count == before, payload
    # Nested object in a JSON string payload is inspected as well.
    before = stub.call_count
    try:
        scenario.call("refusal", "thirdparties_update", {
            "id": "1",
            "fields_json": json.dumps({"Other": {"id": "99"}}),
        })
    except AuditError:
        pass
    else:
        raise AssertionError("nested JSON target not refused")
    assert stub.call_count == before
    # Allowed owned related record.
    scenario._guard("thirdparties_update", {
        "id": "1", "fields_json": json.dumps({"Linked": [2]}),
    })


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload


def _tenant_adapter() -> DolibarrAdapter:
    adapter = object.__new__(DolibarrAdapter)
    adapter.origin = "http://example.invalid"
    adapter.base_url = "http://example.invalid/api/index.php"
    adapter.api_key = ""
    adapter.profile = {}
    adapter.own_user_id = ""
    adapter.snapshot_before = {}
    adapter.tenant = None
    adapter.tenant_api_key = ""
    adapter.tenant_failure = ""
    adapter.tenant_opted_out = False
    adapter.allowed_mutation_ids = []

    def fake_get(path: str, params=None, token="", allow_404=False):
        if path == "/users/info":
            return {"id": "1", "admin": "1"}
        return {}

    adapter._get = fake_get

    def fail_setup(run_id: str) -> None:
        raise AuditError("no disposable tenant credentials configured")

    adapter._setup_tenant = fail_setup
    return adapter


def check_tenant_fail_closed() -> None:
    saved = os.environ.get("AUDIT_TENANT")
    try:
        os.environ["AUDIT_TENANT"] = "true"
        adapter = _tenant_adapter()
        adapter.preflight("selftest", full=False)
        assert "no disposable tenant credentials" in adapter.tenant_failure
        assert adapter.tenant_opted_out is False
        run = Run({}, adapter)
        record_tenant_status(run, adapter)
        assert any(r.status == "FAIL" and "disposable tenant setup"
                   in r.label for r in run.results), run.results
        os.environ["AUDIT_TENANT"] = "false"
        opted_out = _tenant_adapter()
        opted_out.preflight("selftest", full=False)
        assert opted_out.tenant_failure == ""
        assert opted_out.tenant_opted_out is True
    finally:
        if saved is None:
            os.environ.pop("AUDIT_TENANT", None)
        else:
            os.environ["AUDIT_TENANT"] = saved


def check_tenant_admin_precheck() -> None:
    adapter = _tenant_adapter()
    calls: list[tuple[str, str]] = []

    def fake_login(login: str, password: str) -> str:
        calls.append(("login", login))
        raise AuditError("403 Access denied")

    adapter._login = fake_login
    adapter._setup_tenant = lambda run_id: DolibarrAdapter._setup_tenant(
        adapter, run_id
    )
    saved = {k: os.environ.get(k) for k in (
        "DOLIBARR_ADMIN_LOGIN", "DOLIBARR_ADMIN_PASSWORD",
        "DOLI_ADMIN_LOGIN", "DOLI_ADMIN_PASSWORD",
        "AUDIT_SECOND_USER", "AUDIT_SECOND_PASSWORD", "AUDIT_TENANT",
    )}
    try:
        os.environ["DOLIBARR_ADMIN_LOGIN"] = "admin"
        os.environ["DOLIBARR_ADMIN_PASSWORD"] = "wrong-password"
        os.environ["AUDIT_TENANT"] = "true"
        os.environ.pop("DOLI_ADMIN_LOGIN", None)
        os.environ.pop("DOLI_ADMIN_PASSWORD", None)
        os.environ.pop("AUDIT_SECOND_USER", None)
        os.environ.pop("AUDIT_SECOND_PASSWORD", None)
        adapter.preflight("selftest", full=False)
        assert "admin login failed before tenant signup" in adapter.tenant_failure
        assert adapter.tenant is None
        assert calls == [("login", "admin")], calls
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def check_residue_reporting() -> None:
    assert DolibarrAdapter._list_from([{"id": 1}]) == [{"id": 1}]
    assert DolibarrAdapter._list_from({"data": [{"id": 2}], "pagination": {}}) == [{"id": 2}]
    assert DolibarrAdapter._list_from({"items": []}) == []
    assert DolibarrAdapter._list_from({}) == []

    class _FakeAdapter:
        def residue(self, run_id: str) -> dict:
            return {
                "prefix": "MCPAudit-x-",
                "counts": {"thirdparties": 0, "stockmovements": 1},
                "examples": {"stockmovements": ["7"]},
                "errors": {"products": "backend timeout"},
                "count_diffs": {
                    "thirdparties": {"before": 1, "after": 1},
                    "stockmovements": {"before": 2, "after": 3},
                },
                "missing_pre_existing": {
                    "thirdparties": [],
                    "stockmovements": [],
                },
                "side_effects": {
                    "stockmovements": "no delete endpoint",
                    "object_links": "no global list route; reasoned SKIP",
                },
            }

    run = Run({}, None)
    _residue(run, _FakeAdapter())
    by_label = {(r.label, r.status): r for r in run.results}
    assert ("products snapshot fetch failed", "FAIL") in by_label, by_label
    assert ("thirdparties count unchanged", "PASS") in by_label, by_label
    assert ("thirdparties pre-existing records preserved", "PASS") in by_label
    assert ("stockmovements count unchanged", "SKIP") in by_label
    assert ("stockmovements fixtures removed", "SKIP") in by_label
    assert ("object_links documented side effect", "SKIP") in by_label
    assert not any(
        r.label == "object_links fixtures removed" and r.status == "PASS"
        for r in run.results
    ), run.results


def main() -> int:
    check_toon()
    check_sse()
    check_pagination()
    check_public_url_rewrite()
    check_dates()
    check_snapshot_ref_scoping()
    check_guard()
    check_link_field_metadata()
    check_tenant_fail_closed()
    check_tenant_admin_precheck()
    check_residue_reporting()
    print("audit selftest: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
