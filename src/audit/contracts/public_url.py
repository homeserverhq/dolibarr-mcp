"""Client-facing public URL contract (Section 3L)."""

from __future__ import annotations

import os

from ..expect import as_dict
from ..harness import Scenario, scenario


@scenario("public_url", "status_origin", [])
def public_url_contract(sc: Scenario) -> None:
    public_env = os.getenv("DOLIBARR_PUBLIC_URL", "").strip()
    base_env = os.getenv("DOLIBARR_BASE_URL", "").strip()
    expected = (public_env or base_env).rstrip("/")
    call = sc.call("status public origin", "status_get", {})
    data = as_dict(call)
    actual = str(data.get("public_url") or "").rstrip("/")
    ok = bool(expected) and actual == expected
    sc.run.record(
        "public_url", "status_origin", "status_get public_url origin",
        "status_get", "PASS" if ok else "FAIL",
        f"expected={expected!r} actual={actual!r}",
    )
    if public_env and base_env and public_env.rstrip("/") != base_env.rstrip("/"):
        internal = base_env.rstrip("/")
        clean = not actual.startswith(internal) and internal not in actual
        sc.run.record(
            "public_url", "status_origin", "no internal origin leaked",
            "status_get", "PASS" if clean else "FAIL",
            f"internal={internal!r} actual={actual!r}",
        )
    else:
        sc.run.record(
            "public_url", "status_origin", "fallback to DOLIBARR_BASE_URL",
            "status_get", "PASS" if ok else "FAIL",
            "DOLIBARR_PUBLIC_URL unset; base URL fallback asserted",
        )
