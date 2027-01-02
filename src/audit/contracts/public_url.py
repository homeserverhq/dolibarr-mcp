"""Client-facing public URL contract (Section 3L)."""

from __future__ import annotations

import os

from ..expect import as_dict, first_id, internal_origin, public_origin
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


@scenario("public_url", "rewritten_fields", [])
def public_url_rewritten_field(sc: Scenario) -> None:
    base = internal_origin()
    expected_origin = public_origin()
    probe_path = "/public-url-probe"
    probe_url = f"{base}{probe_path}"
    expected_url = f"{expected_origin}{probe_path}"
    lookalike = f"{base}.evil.example/lookalike-probe"

    created = sc.call("public_url fixture thirdparty", "thirdparties_create", {
        "name": sc.fixture("public-url-tp"),
        "client": "yes",
        "fournisseur": "yes",
        "url": probe_url,
    })
    tp_id = first_id(created)
    sc.own_ref("thirdparty", "", tp_id)
    sc.cleanup("thirdparties_delete", {"id": tp_id})

    fetched = sc.call("public_url rewritten field get", "thirdparties_get",
                      {"id": int(tp_id), "include_all_fields": True})
    value = str(as_dict(fetched).get("url") or "")
    no_leak = (
        expected_origin.rstrip("/") == base.rstrip("/")
        or base.rstrip("/") not in value
    )
    ok = (
        bool(expected_origin)
        and value == expected_url
        and no_leak
    )
    sc.run.record(
        "public_url", "rewritten_fields",
        "emitted URL field uses configured public origin",
        "thirdparties_get", "PASS" if ok else "FAIL",
        f"expected={expected_url!r} actual={value!r} base={base!r}",
    )

    created_lookalike = sc.call("public_url lookalike thirdparty",
                                "thirdparties_create", {
        "name": sc.fixture("public-url-lookalike"),
        "client": "yes",
        "fournisseur": "yes",
        "note_private": lookalike,
    })
    lookalike_id = first_id(created_lookalike)
    sc.own_ref("thirdparty", "", lookalike_id)
    sc.cleanup("thirdparties_delete", {"id": lookalike_id})
    fetched_lookalike = sc.call("public_url lookalike get", "thirdparties_get",
                                {"id": int(lookalike_id), "include_all_fields": True})
    lookalike_value = str(as_dict(fetched_lookalike).get("note_private") or "")
    sc.run.record(
        "public_url", "rewritten_fields",
        "lookalike external URL untouched",
        "thirdparties_get",
        "PASS" if lookalike_value == lookalike else "FAIL",
        f"expected={lookalike!r} actual={lookalike_value!r}",
    )
