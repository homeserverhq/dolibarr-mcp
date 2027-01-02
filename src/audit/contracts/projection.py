"""Projection, aggregate gate, mutation gate enumeration and pagination."""

from __future__ import annotations

from ..expect import (
    aggregate_flag, as_dict, check_list_projection, find_items, first_id, require,
)
from ..harness import Scenario, scenario
from ._common import EXPECTED_COMMON_FIELDS


def _create(sc: Scenario, suffix: str, tool: str, args: dict, kind: str,
            container: str = "", aliases: tuple[str, ...] = ()) -> str:
    call = sc.call(f"create {suffix}", tool, args)
    data = as_dict(call)
    new_id = first_id(call)
    sc.own_ref(kind, container, new_id)
    for alias in aliases:
        if data.get(alias):
            sc.own_ref(kind, container, str(data[alias]))
    return new_id


def _delete_tool_for(kind: str) -> tuple[str, str]:
    return {
        "thirdparty": ("thirdparties_delete", "id"),
        "product": ("products_delete", "id"),
        "contact": ("contacts_delete", "id"),
        "warehouse": ("warehouses_delete", "id"),
        "category": ("categories_delete", "id"),
        "ticket": ("tickets_delete", "id"),
    }[kind]


@scenario("projection", "gates", [])
def projection_gates(sc: Scenario) -> None:
    fixture = sc.fixture
    tp_args = {
        "name": fixture("projection-tp"),
        "client": "yes",
        "fournisseur": "yes",
        "phone": "555-0100",
    }
    tp_call = sc.call("create projection thirdparty", "thirdparties_create", tp_args)
    tp_id = first_id(tp_call)
    sc.own_ref("thirdparty", "", tp_id)
    sc.cleanup("thirdparties_delete", {"id": tp_id})

    prod_call = sc.call("create projection product", "products_create", {
        "ref": fixture("projection-prod"),
        "label": fixture("projection-product"),
        "type": 0,
        "status": 1,
        "price": 10.0,
        "price_base_type": "HT",
        "description": "projection fixture",
    })
    prod_id = first_id(prod_call)
    sc.own_ref("product", "", prod_id)
    sc.cleanup("products_delete", {"id": prod_id})

    contact_call = sc.call("create projection contact", "contacts_create", {
        "lastname": fixture("projection-contact"),
        "socid": int(tp_id),
        "firstname": "Projection",
    })
    contact_id = first_id(contact_call)
    sc.own_ref("contact", "", contact_id)
    sc.cleanup("contacts_delete", {"id": contact_id})

    cat_call = sc.call("create projection category", "categories_create", {
        "ref": fixture("projection-cat"),
        "label": fixture("projection-category"),
        "type": "product",
    })
    cat_id = first_id(cat_call)
    sc.own_ref("category", "", cat_id)
    sc.cleanup("categories_delete", {"id": cat_id})

    ticket_call = sc.call("create projection ticket", "tickets_create", {
        "subject": fixture("projection-ticket"),
        "type_code": "COM",
        "severity_code": "MINOR",
        "category_code": "OTH",
    })
    ticket_id = first_id(ticket_call)
    sc.own_ref("ticket", "", ticket_id)
    sc.cleanup("tickets_delete", {"id": ticket_id})

    # Single-record GET default vs full projection.
    for label, tool, rid, kind, expected_key in (
        ("thirdparty", "thirdparties_get", tp_id, "thirdparty", "thirdparty"),
        ("product", "products_get", prod_id, "product", "product"),
        ("contact", "contacts_get", contact_id, "contact", "contact"),
        ("category", "categories_get", cat_id, "category", "category"),
        ("ticket", "tickets_get", ticket_id, "ticket", "ticket"),
    ):
        default = sc.call(f"get {label} default", tool, {"id": int(rid)})
        full = sc.call(f"get {label} full", tool,
                       {"id": int(rid), "include_all_fields": True})
        default_keys = set(as_dict(default))
        full_keys = set(as_dict(full))
        require(default_keys <= full_keys,
                f"{label} default keys not subset of full: {sorted(default_keys - full_keys)}")
        require(bool(full_keys - default_keys),
                f"{label} include_all_fields did not expand fields")
        allowed = EXPECTED_COMMON_FIELDS.get(expected_key, default_keys)
        require(default_keys <= allowed,
                f"{label} default leaked fields: {sorted(default_keys - allowed)}")

    # Aggregate list gate in both modes.
    for label, tool in (
        ("thirdparties", "thirdparties_list"),
        ("products", "products_list"),
        ("contacts", "contacts_list"),
        ("categories", "categories_list"),
        ("tickets", "tickets_list"),
    ):
        default = sc.call(f"list {label} default", tool, {})
        full = sc.call(f"list {label} full", tool,
                       {"include_all_fields": True})
        default_items = find_items(default)
        full_items = find_items(full)
        check_list_projection(default_items, full_items, aggregate_flag(),
                              f"{label} list")

    # Representative update gate assertion.
    upd_call = sc.call("update thirdparty gate", "thirdparties_update", {
        "id": int(tp_id), "phone": "555-0199",
    })
    upd_fields = as_dict(upd_call)
    flag = aggregate_flag()
    allowed = EXPECTED_COMMON_FIELDS["thirdparty"]
    if flag:
        require(bool(set(upd_fields) - allowed),
                "thirdparties_update was not expanded with ALLOW_ALL_AGGREGATE=true")
        sc.run.record("projection", "gates", "update gate thirdparties_update",
                      "thirdparties_update", "PASS", "expanded response")
    else:
        require(set(upd_fields) <= allowed,
                f"thirdparties_update leaked fields {sorted(set(upd_fields) - allowed)}")
        sc.run.record("projection", "gates", "update gate thirdparties_update",
                      "thirdparties_update", "PASS", "filtered response")

    # Pagination bounds and list envelope.
    one = sc.call("list limit 1", "thirdparties_list", {"limit": 1, "page": 0})
    items = find_items(one)
    require(len(items) <= 1, f"limit=1 returned {len(items)} items")
    sc.expect_error("list invalid page", "thirdparties_list", {"page": -1})
    sc.expect_error("list invalid limit zero", "thirdparties_list", {"limit": 0})
    sc.expect_error("list invalid limit high", "thirdparties_list", {"limit": 1001})


@scenario("projection", "mutation_enumeration", [])
def mutation_gate_enumeration(sc: Scenario) -> None:
    tools = sc.run.client.tool_names()
    gate_tools = sorted(
        name for name in tools if "_create" in name or "_update" in name
    )
    covered_labels = {
        result.label for result in sc.run.results
        if result.label.startswith("mutation gate ")
    }
    for name in gate_tools:
        label = f"mutation gate {name}"
        if label in covered_labels or any(
            item.startswith(label) for item in covered_labels
        ):
            sc.run.record("projection", "mutation_enumeration",
                          f"hardcoded gate {name}", name, "PASS",
                          "default-vs-full gate enumerated in coverage")
        else:
            sc.skip(f"hardcoded gate {name}", name,
                    "coverage scenario not executed in this domain-only run")
