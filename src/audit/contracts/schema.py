"""L0 schema/metadata checks (Section 6.8 A/A9)."""

from __future__ import annotations

import re

from ..harness import Scenario, scenario

EXPECTED_TOOL_COUNT = 301
INCLUDE_DOC = "Default False (common fields only). Set True for all fields."
DATETIME_HINT = "ISO 8601 format (2026-06-22T15:00:00-04:00)."
DATE_HINT = "ISO 8601 date format (2026-06-22)."
ACCESS_LEVELS = {"basic", "primary", "advanced"}
REFERENCE_OR_HELPER_NO_INCLUDE = {
    "documents_list_types", "categories_get_types", "payment_types_list",
    "expense_types_list", "holiday_types_list", "status_get",
    "products_get_stock", "bankaccounts_get_balance", "invoices_get_discount",
    "products_get_subproducts", "categories_get_for_object",
    "thirdparties_get_outstanding_proposals", "thirdparties_get_outstanding_orders",
    "thirdparties_get_outstanding_invoices", "thirdparties_get_representatives",
    "thirdparties_get_categories", "contacts_get_categories",
    "products_get_categories", "products_get_contacts", "proposals_get_lines",
    "proposals_get_contacts", "orders_get_lines", "orders_get_contacts",
    "orders_get_shipments", "invoices_get_lines", "invoices_get_payments",
    "invoices_get_contacts", "bankaccounts_get_lines", "bankaccounts_get_line",
    "supplier_orders_get_contacts", "supplier_invoices_get_lines",
    "supplier_invoices_get_payments", "contracts_get_lines",
    "boms_get_lines", "projects_get_tasks", "projects_get_timespent",
    "projects_get_contacts", "tasks_get_timespent", "tasks_get_contacts",
    "interventions_get_lines", "interventions_get_contacts",
    "expense_reports_get_lines", "multi_currencies_get_rates",
    "users_get_info", "users_get_group", "users_get_user_groups",
    "users_list_groups", "object_links_get", "object_links_get_by_values",
    "workstations_get", "categories_get_types",
}


def schema_tool_names() -> tuple[str, ...]:
    return ()


@scenario("schema", "metadata", [])
def schema_metadata(sc: Scenario) -> None:
    tools = sc.run.client.tools()
    names: list[str] = [str(t.get("name") or "") for t in tools]

    sc.run.record("schema", "metadata", "tool count", "", "PASS" if len(tools) == EXPECTED_TOOL_COUNT else "FAIL",
                  f"live={len(tools)} expected={EXPECTED_TOOL_COUNT}")
    duplicates = sorted({n for n in names if names.count(n) > 1})
    bad_snake = sorted(n for n in names if not re.match(r"^[a-z][a-z0-9_]*$", n))
    sc.run.record("schema", "metadata", "unique snake_case names", "",
                  "PASS" if not duplicates and not bad_snake else "FAIL",
                  f"duplicates={duplicates} invalid={bad_snake}")

    missing_desc = []
    missing_param_desc = []
    nested_params = []
    bad_inc = []
    bad_annotations = []
    bad_tags = []
    bad_delete = []
    bad_create = []
    bad_update = []
    bad_list = []
    bad_hints = []
    bad_destructive = []
    bad_openworld = []
    for tool in tools:
        name = str(tool.get("name") or "")
        desc = str(tool.get("description") or "").strip()
        if not desc:
            missing_desc.append(name)
        schema = tool.get("inputSchema") or {}
        if schema.get("type") != "object" or not isinstance(schema.get("properties"), dict):
            missing_param_desc.append(f"{name}:inputSchema")
            continue
        props = schema.get("properties") or {}
        for pname, spec in props.items():
            if not isinstance(spec, dict):
                missing_param_desc.append(f"{name}.{pname}")
                continue
            if not str(spec.get("description") or "").strip():
                missing_param_desc.append(f"{name}.{pname}")
            if spec.get("type") == "object" or (
                spec.get("type") == "array"
                and isinstance(spec.get("items"), dict)
                and spec["items"].get("type") == "object"
            ):
                nested_params.append(f"{name}.{pname}")
        if "include_all_fields" in props:
            spec = props["include_all_fields"]
            if spec.get("description") != INCLUDE_DOC:
                bad_inc.append(f"{name}:{spec.get('description')!r}")
            if spec.get("type") != "boolean" or spec.get("default") is not False:
                bad_inc.append(f"{name}:type/default")
        ann = tool.get("annotations") or {}
        required_ann = ("title", "readOnlyHint", "destructiveHint",
                        "idempotentHint", "openWorldHint")
        if any(k not in ann for k in required_ann):
            bad_annotations.append(name)
        tags = (((tool.get("_meta") or {}).get("fastmcp") or {}).get("tags") or [])
        if (
            len(tags) != 2
            or "dolibarr" not in tags
            or len(set(tags) & ACCESS_LEVELS) != 1
        ):
            bad_tags.append(f"{name}:{tags}")
        if name.endswith("_delete") or "_delete_" in name:
            if ann.get("destructiveHint") is not True or ann.get("idempotentHint") is not False:
                bad_delete.append(f"{name}:{ann}")
        if name.endswith("_create") and ann.get("idempotentHint") is not False:
            bad_create.append(name)
        if name.endswith("_update"):
            if "id" not in props:
                bad_update.append(f"{name}:missing id")
        if (re.match(r"^list_|.*_list$", name)
                and name not in REFERENCE_OR_HELPER_NO_INCLUDE):
            if "limit" not in props or "page" not in props:
                bad_list.append(name)
        if ann.get("readOnlyHint") is True and ann.get("destructiveHint") is True:
            bad_destructive.append(name)
        if ann.get("openWorldHint") is True:
            bad_openworld.append(name)
        for pname, spec in props.items():
            pdesc = str(spec.get("description") or "") if isinstance(spec, dict) else ""
            if "ISO 8601" in pdesc:
                if not (pdesc.startswith(DATETIME_HINT) or pdesc.startswith(DATE_HINT)):
                    bad_hints.append(f"{name}.{pname}:{pdesc[:80]!r}")
        # Record-GET coverage: single-record get tools should expose the flag
        # unless explicitly documented as a non-record/reference helper.
        if (
            (name.endswith("_get") or "_get_by_login" in name or "_get_by_email" in name)
            and "id" in props
            and name not in REFERENCE_OR_HELPER_NO_INCLUDE
            and "include_all_fields" not in props
        ):
            bad_update.append(f"{name}:record GET missing include_all_fields")

    checks = [
        ("descriptions present", missing_desc),
        ("parameter descriptions present", missing_param_desc),
        ("include_all_fields exact schema description", bad_inc),
        ("annotations complete", bad_annotations),
        ("tags valid", bad_tags),
        ("delete destructive/non-idempotent hints", bad_delete),
        ("create idempotent false", bad_create),
        ("record GET flag / update targets", bad_update),
        ("list pagination fields", bad_list),
        ("canonical date hints", bad_hints),
        ("read-only non-destructive", bad_destructive),
        ("openWorldHint classification", bad_openworld),
    ]
    for label, failures in checks:
        sc.run.record("schema", "metadata", label, "", "PASS" if not failures else "FAIL",
                      f"{len(failures)} issue(s): {failures[:8]}")
    sc.run.record("schema", "metadata", "nested parameters discovered", "",
                  "PASS", f"{len(nested_params)} nested parameter(s): {sorted(nested_params)}")
