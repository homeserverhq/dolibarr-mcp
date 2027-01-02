"""Owned-target guard live probes (Section 6.8 E, v2.12/v2.15)."""

from __future__ import annotations

import json
import time

from ..expect import as_dict, first_id, require
from ..harness import Scenario, scenario
from ..mcp_client import AuditError


def _expect_guard_pass(sc: Scenario, label: str, tool: str,
                       args: dict) -> None:
    try:
        sc._guard(tool, args)
    except AuditError as exc:
        sc.run.record("guard", "live_probe", label, tool, "FAIL", str(exc))
    else:
        sc.run.record("guard", "live_probe", label, tool, "PASS", "allowed")


@scenario("guard", "live_probe", [])
def guard_live_probe(sc: Scenario) -> None:
    adapter = sc.run.adapter
    before_count = None
    if adapter is not None:
        try:
            before_count = adapter.live_count("thirdparties")
        except Exception as exc:
            sc.run.record("guard", "live_probe", "live-count probe baseline",
                          "", "FAIL", str(exc))

    tp_call = sc.call("guard thirdparty", "thirdparties_create", {
        "name": sc.fixture("guard-tp"),
        "client": "yes",
        "fournisseur": "yes",
    })
    tp_id = first_id(tp_call)
    sc.own_ref("thirdparty", "", tp_id)
    sc.cleanup("thirdparties_delete", {"id": tp_id})

    prod_call = sc.call("guard product", "products_create", {
        "ref": sc.fixture("guard-prod"),
        "label": sc.fixture("guard-product"),
        "type": 0,
        "status": 1,
        "price": 1.0,
        "price_base_type": "HT",
    })
    prod_id = first_id(prod_call)
    sc.own_ref("product", "", prod_id)
    sc.cleanup("products_delete", {"id": prod_id})

    proposal_call = sc.call("guard proposal", "proposals_create", {
        "socid": int(tp_id),
        "date": time.strftime('%Y-%m-%dT%H:%M:%S+00:00'),
    })
    proposal_id = first_id(proposal_call)
    sc.own_ref("proposal", "", proposal_id)
    sc.cleanup("proposals_delete", {"id": proposal_id})
    line_call = sc.call("guard proposal line", "proposals_create_line", {
        "id": int(proposal_id),
        "desc": "guard line",
        "qty": 1,
        "subprice": 1.0,
    })
    line_id = first_id(line_call)
    sc.own_ref("line", f"proposal:{proposal_id}", line_id)

    if adapter is not None and before_count is not None:
        try:
            after_count = adapter.live_count("thirdparties")
            ok = after_count == before_count + 1
            sc.run.record(
                "guard", "live_probe", "snapshot walks live list shape", "",
                "PASS" if ok else "FAIL",
                f"before={before_count} after={after_count}",
            )
        except Exception as exc:
            sc.run.record("guard", "live_probe", "snapshot walks live list shape",
                          "", "FAIL", str(exc))

    # Owned target allowed.
    _expect_guard_pass(sc, "owned thirdparty update allowed", "thirdparties_update", {
        "id": tp_id, "phone": "555-0101",
    })
    _expect_guard_pass(sc, "owned product update allowed", "products_update", {
        "id": prod_id, "label": "owned",
    })
    # Cross-resource numeric collision: the same numeric value owned as a
    # thirdparty must not authorize a product target.
    collision = "900001"
    while any(ref == ("product", "", collision) for ref in sc.run.owned_refs):
        collision = str(int(collision) + 1)
    sc.own_ref("thirdparty", "", collision)
    sc.refuse("cross-resource numeric collision refused", "products_update", {
        "id": collision, "label": "foreign-product",
    })
    # Container scoping: a line id owned under one container must not authorize
    # the same numeric line id in another parent container.
    sc.run.observe_shape("line", line_id)
    sc.refuse("cross-container line collision refused", "orders_update_line", {
        "id": tp_id, "lineid": line_id, "desc": "foreign-line",
    })
    _expect_guard_pass(sc, "owned container line allowed", "proposals_update_line", {
        "id": proposal_id, "lineid": line_id, "desc": "owned-line",
    })
    # Link-field metadata mapping by both title and field ID, numeric scalar
    # classification for foreign IDs.
    container = f"thirdparty:{tp_id}"
    metadata = {
        "fields": [
            {
                "id": "link_42",
                "title": "Linked",
                "related_kind": "product",
                "related_container": "",
            }
        ]
    }
    count = sc.register_link_fields_from_metadata(container, metadata)
    links = sc.run.table_links.get(container, {})
    ok = (
        count == 1
        and links.get("Linked") == ("product", "")
        and links.get("link_42") == ("product", "")
    )
    sc.run.record("guard", "live_probe", "link metadata title and field ID", "",
                  "PASS" if ok else "FAIL", f"links={links}")
    foreign_product = "990099"
    while any(ref == ("product", "", foreign_product) for ref in sc.run.owned_refs):
        foreign_product = str(int(foreign_product) + 1)
    sc.refuse("link title refuses foreign numeric scalar", "thirdparties_update", {
        "id": tp_id,
        "fields_json": json.dumps({"Linked": int(foreign_product)}),
    })
    sc.refuse("link field ID refuses foreign numeric scalar", "thirdparties_update", {
        "id": tp_id,
        "fields_json": json.dumps({"link_42": int(foreign_product)}),
    })
    sc.refuse("json string foreign ID refused", "thirdparties_update", {
        "id": tp_id,
        "fields_json": json.dumps({"fk_product": str(foreign_product)}),
    })
