"""Disposable-tenant isolation and permission-denial contracts."""

from __future__ import annotations

from ..expect import first_id
from ..harness import Scenario, scenario
from ..mcp_client import AuditError


def _tenant_call(sc: Scenario, label: str, tool: str, args: dict):
    client = sc.run.clients.get("tenant")
    if client is None:
        sc.run.record("isolation", "tenant", label, tool, "FAIL",
                      "tenant client unavailable")
        return None
    try:
        sc._guard(tool, args)
    except AuditError as exc:
        sc.run.record("isolation", "tenant", label, tool, "FAIL",
                      f"guard refused tenant call: {exc}")
        return None
    call = client.call(tool, args)
    sc.run.tools_called.add(tool)
    return call


@scenario("isolation", "tenant", [])
def isolation_contract(sc: Scenario) -> None:
    if sc.run.tenant_opted_out:
        sc.skip("tenant isolation opt-out", "thirdparties_list",
                "tenant isolation disabled by explicit operator opt-out "
                "(--no-tenant / AUDIT_TENANT=false)")
        return
    adapter = sc.run.adapter
    if adapter is None or not adapter.tenant:
        sc.run.record("isolation", "tenant", "disposable tenant available", "",
                      "FAIL", "disposable tenant was not created")
        return
    sc.run.record("isolation", "tenant", "disposable tenant available", "",
                  "PASS", "tenant user created and torn down by runner")

    tp_call = sc.call("primary isolation fixture", "thirdparties_create", {
        "name": sc.fixture("isolation-tp"),
        "client": "yes",
        "fournisseur": "yes",
    })
    tp_id = first_id(tp_call)
    sc.own_ref("thirdparty", "", tp_id)
    sc.cleanup("thirdparties_delete", {"id": tp_id})

    list_call = _tenant_call(sc, "tenant list denied or empty",
                             "thirdparties_list", {})
    if list_call is not None:
        if list_call.is_error:
            sc.run.record("isolation", "tenant", "tenant list denied",
                          "thirdparties_list", "PASS",
                          list_call.error[:200])
        else:
            text = list_call.text
            leaked = str(tp_id) in text and sc.fixture("isolation-tp") in text
            sc.run.record("isolation", "tenant", "tenant list has no primary fixture",
                          "thirdparties_list", "FAIL" if leaked else "PASS",
                          "tenant list did not expose the primary fixture")

    get_call = _tenant_call(sc, "tenant get denied", "thirdparties_get",
                            {"id": int(tp_id)})
    if get_call is not None:
        if get_call.is_error:
            sc.run.record("isolation", "tenant", "tenant get primary denied",
                          "thirdparties_get", "PASS", get_call.error[:200])
        else:
            sc.run.record("isolation", "tenant", "tenant get primary denied",
                          "thirdparties_get", "FAIL",
                          "tenant read the primary fixture")

    mut_call = _tenant_call(sc, "tenant mutation denied",
                            "thirdparties_update",
                            {"id": int(tp_id), "phone": "555-0000"})
    if mut_call is not None:
        if mut_call.is_error:
            sc.run.record("isolation", "tenant", "tenant mutation denied",
                          "thirdparties_update", "PASS", mut_call.error[:200])
        else:
            sc.run.record("isolation", "tenant", "tenant mutation denied",
                          "thirdparties_update", "FAIL",
                          "tenant mutated the primary fixture")
