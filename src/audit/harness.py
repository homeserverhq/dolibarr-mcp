"""Scenario registration, result collection, safety guards and cleanup."""

from __future__ import annotations

import json
import re
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from .mcp_client import AuditClient, AuditError, ToolCall

REGISTRY: list["ScenarioDef"] = []

MUTATING_PREFIXES = (
    "create_", "update_", "delete_", "remove_", "bulk_", "set_", "merge_",
    "reassign_", "dismiss_", "empty_", "restore_", "tag_", "untag_", "add_",
    "share_", "scan_", "run_", "upload_", "copy_", "link_", "unlink_",
    "replace_", "duplicate_", "reorder_", "export_", "hide_", "show_",
    "unshare_", "upsert_",
)
MUTATING_SUFFIXES = (
    "_create", "_update", "_delete", "_add_contact", "_delete_contact",
    "_add_representative", "_delete_representative", "_link_object",
    "_unlink_object", "_validate", "_close", "_reopen", "_refuse",
    "_approve", "_deny", "_cancel", "_settodraft", "_settopaid",
    "_settounpaid", "_setinvoiced", "_use_discount",
    "_mark_as_credit_available", "_receive", "_produce_and_consume",
    "_transfer", "_activate_line", "_create_message", "_create_line",
    "_update_line", "_create_shipment", "_create_from_proposal",
    "_create_from_order", "_add_payment", "_create_line",
)

GUARDED_KINDS = {
    "thirdparty", "contact", "product", "warehouse", "proposal", "order",
    "invoice", "supplier_order", "supplier_invoice", "supplier_proposal",
    "contract", "line", "bom", "bom_line", "mo", "project", "task",
    "timespent", "shipment", "reception", "intervention", "expense_report",
    "expense_line", "holiday", "agenda_event", "category", "mailing",
    "multi_currency", "ticket", "workstation", "object_link", "bank_account",
    "bank_line", "payment_line", "stock_movement", "product_lot", "user",
    "group", "discount", "mo_line", "doc",
}
REFERENCE_KINDS = {
    "payment_type", "expense_type", "holiday_type", "country",
    "category_type", "warehouse_type", "shipment_type", "unknown_ref",
}
TYPE_TO_KIND = {
    "propal": "proposal", "proposal": "proposal",
    "commande": "order", "order": "order",
    "facture": "invoice", "invoice": "invoice",
    "commande_fournisseur": "supplier_order",
    "supplier_order": "supplier_order",
    "facture_fournisseur": "supplier_invoice",
    "supplier_invoice": "supplier_invoice",
    "supplier_proposal": "supplier_proposal",
    "contrat": "contract", "contract": "contract",
    "product": "product", "produit": "product", "service": "product",
    "societe": "thirdparty", "thirdparty": "thirdparty",
    "customer": "thirdparty", "supplier": "thirdparty",
    "contact": "contact", "socpeople": "contact",
    "projet": "project", "project": "project",
    "task": "task", "project_task": "task",
    "ticket": "ticket", "categorie": "category", "category": "category",
}

TOOL_KIND_PREFIXES = (
    ("supplier_invoices", "supplier_invoice"),
    ("supplier_orders", "supplier_order"),
    ("supplier_proposals", "supplier_proposal"),
    ("expense_reports", "expense_report"),
    ("multi_currencies", "multi_currency"),
    ("stockmovements", "stock_movement"),
    ("agenda_events", "agenda_event"),
    ("object_links", "object_link"),
    ("productlots", "product_lot"),
    ("bankaccounts", "bank_account"),
    ("thirdparties", "thirdparty"),
    ("contacts", "contact"),
    ("products", "product"),
    ("warehouses", "warehouse"),
    ("proposals", "proposal"),
    ("orders", "order"),
    ("invoices", "invoice"),
    ("payments", "payment_line"),
    ("contracts", "contract"),
    ("boms", "bom"),
    ("mos", "mo"),
    ("projects", "project"),
    ("tasks", "task"),
    ("shipments", "shipment"),
    ("receptions", "reception"),
    ("interventions", "intervention"),
    ("holidays", "holiday"),
    ("categories", "category"),
    ("mailings", "mailing"),
    ("tickets", "ticket"),
    ("workstations", "workstation"),
    ("users", "user"),
    ("groups", "group"),
    ("documents", "doc"),
)

KEY_KIND_MAP = {
    "id": None,
    "ids": None,
    "lineid": "line",
    "line_id": "line",
    "timespent_id": "timespent",
    "contactid": "contact",
    "fk_socpeople": "contact",
    "contact_id": "contact",
    "object_id": None,
    "object_ref": None,
    "discountid": "discount",
    "fk_user": "user",
    "user_id": "user",
    "fk_user_author": "user",
    "fk_user_assign": "user",
    "fk_user_valid": "user",
    "fk_validator": "user",
    "author_user_id": "user",
    "userownerid": "user",
    "socid": "thirdparty",
    "parent": "thirdparty",
    "fk_product": "product",
    "product_id": "product",
    "fk_warehouse": "warehouse",
    "warehouse_id": "warehouse",
    "warehouse": "warehouse",
    "accountid": "bank_account",
    "bankaccount_from_id": "bank_account",
    "bankaccount_to_id": "bank_account",
    "fk_source": None,
    "fk_target": None,
    "objectid": "mo_line",
    "proposalid": "proposal",
    "orderid": "order",
    "representative_id": "user",
    "fk_project": "project",
    "project_id": "project",
    "category": "category",
    "bom_id": "bom",
    "parent_id": None,
}

SNAPSHOT_RESOURCE_KINDS = {
    "thirdparties": "thirdparty",
    "contacts": "contact",
    "products": "product",
    "warehouses": "warehouse",
    "proposals": "proposal",
    "proposal_lines": "line",
    "orders": "order",
    "order_lines": "line",
    "invoices": "invoice",
    "invoice_lines": "line",
    "supplier_orders": "supplier_order",
    "supplier_invoices": "supplier_invoice",
    "supplier_proposals": "supplier_proposal",
    "contracts": "contract",
    "boms": "bom",
    "mos": "mo",
    "projects": "project",
    "tasks": "task",
    "shipments": "shipment",
    "receptions": "reception",
    "interventions": "intervention",
    "expense_reports": "expense_report",
    "holidays": "holiday",
    "agenda_events": "agenda_event",
    "categories": "category",
    "mailings": "mailing",
    "multi_currencies": "multi_currency",
    "tickets": "ticket",
    "workstations": "workstation",
    "users": "user",
    "groups": "group",
    "bankaccounts": "bank_account",
    "stockmovements": "stock_movement",
    "productlots": "product_lot",
    "object_links": "object_link",
}
SNAPSHOT_KEY_ARITY = {
    "thirdparties": 1, "contacts": 1, "products": 1, "warehouses": 1,
    "proposals": 1, "proposal_lines": 2, "orders": 1, "order_lines": 2,
    "invoices": 1, "invoice_lines": 2, "supplier_orders": 1,
    "supplier_invoices": 1, "supplier_proposals": 1, "contracts": 1,
    "boms": 1, "mos": 1, "projects": 1, "tasks": 1, "shipments": 1,
    "receptions": 1, "interventions": 1, "expense_reports": 1,
    "holidays": 1, "agenda_events": 1, "categories": 1, "mailings": 1,
    "multi_currencies": 1, "tickets": 1, "workstations": 1, "users": 1,
    "groups": 1, "bankaccounts": 1, "stockmovements": 1, "productlots": 1,
    "object_links": 1,
}


def mutating_tool_names(tools: list[dict[str, Any]]) -> set[str]:
    names: set[str] = set()
    for tool in tools:
        name = str(tool.get("name") or "")
        annotations = tool.get("annotations") or {}
        if name and annotations.get("readOnlyHint") is False:
            names.add(name)
    return names


def id_shape_tag(value: Any) -> str:
    text = str(value).strip()
    if not text:
        return ""
    if text.isdigit():
        return "digits"
    if text.isalnum():
        if text.islower():
            return f"lower_alnum:{len(text)}"
        if text.isupper():
            return f"upper_alnum:{len(text)}"
        return f"alnum:{len(text)}"
    if re.fullmatch(r"[0-9a-fA-F-]{32,}", text):
        return f"uuid:{len(text)}"
    return ""


def parse_snapshot_ref(resource: str, key: Any) -> tuple[str, str, str] | None:
    kind = SNAPSHOT_RESOURCE_KINDS.get(resource)
    arity = SNAPSHOT_KEY_ARITY.get(resource)
    if not kind or not arity:
        return None
    parts = str(key).split(":")
    if len(parts) != arity or any(part == "" for part in parts):
        return None
    if arity == 1:
        return (kind, "", parts[0])
    parent_kind = {
        "proposal_lines": "proposal",
        "order_lines": "order",
        "invoice_lines": "invoice",
    }.get(resource, "")
    container = ":".join(parts[:-1])
    if parent_kind:
        container = f"{parent_kind}:{container}"
    return (kind, container, parts[-1])


def _parse_json_payload(value: Any) -> Any:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith(("{", "[")):
            try:
                return json.loads(stripped)
            except (ValueError, TypeError):
                return None
    return None


@dataclass
class ScenarioDef:
    domain: str
    name: str
    tools: tuple[str, ...]
    fn: Callable[["Scenario"], None]


def scenario(domain: str, name: str, tools: list[str] | tuple[str, ...]):
    def decorator(fn: Callable[["Scenario"], None]):
        REGISTRY.append(ScenarioDef(domain, name, tuple(tools), fn))
        return fn
    return decorator


@dataclass
class Result:
    domain: str
    scenario: str
    label: str
    tool: str
    status: str
    detail: str = ""
    elapsed: float = 0.0
    args: dict[str, Any] = field(default_factory=dict)


class Run:
    def __init__(self, clients: dict[str, AuditClient], adapter: Any,
                 domains: set[str] | None = None,
                 run_id: str | None = None):
        self.clients = clients
        self.adapter = adapter
        self.domains = domains
        self.run_id = run_id or uuid.uuid4().hex[:2]
        self._mutating_tools: set[str] | None = None
        self.results: list[Result] = []
        self.failures = 0
        self.skips = 0
        self.tools_called: set[str] = set()
        self.declared_tools: set[str] = set()
        self.skipped_tools: dict[str, str] = {}
        self.owned_refs: set[tuple[str, str, str]] = set()
        self.allowed_refs: set[tuple[str, str, str]] = set()
        self.forbidden_refs: set[tuple[str, str, str]] = set()
        self.id_shapes: dict[str, set[str]] = {}
        self.link_fields: dict[str, tuple[str, str]] = {}
        self.table_links: dict[str, dict[str, tuple[str, str]]] = {}
        self.tenant_opted_out: bool = False
        self.warnings: list[str] = []
        self.tenant: dict[str, Any] = {}
        self.snapshot_before: dict[str, Any] = {}

    @property
    def client(self) -> AuditClient:
        return self.clients["primary"]

    def is_mutating_tool(self, tool: str) -> bool:
        if self._mutating_tools is None:
            try:
                self._mutating_tools = mutating_tool_names(self.client.tools())
            except Exception:
                self._mutating_tools = set()
        return bool(
            tool in self._mutating_tools
            or tool.startswith(MUTATING_PREFIXES)
            or tool.endswith(MUTATING_SUFFIXES)
        )

    def observe_shape(self, kind: str, value: Any) -> None:
        tag = id_shape_tag(value)
        if tag:
            self.id_shapes.setdefault(kind, set()).add(tag)

    def observe_shapes(self, resource_shapes: dict[str, Any]) -> None:
        for resource, shapes in (resource_shapes or {}).items():
            kind = SNAPSHOT_RESOURCE_KINDS.get(resource, resource)
            if kind not in GUARDED_KINDS:
                continue
            for shape in shapes or []:
                if shape:
                    self.id_shapes.setdefault(kind, set()).add(str(shape))

    def _add_ref(self, target: set[tuple[str, str, str]], kind: str,
                 container: str, values: tuple[Any, ...]) -> str:
        first = ""
        for value in values:
            text = str(value).strip()
            if not text:
                continue
            if first == "":
                first = text
            target.add((kind, container, text))
            self.observe_shape(kind, text)
        return first

    def own_ref(self, kind: str, container: str, *values: Any) -> str:
        return self._add_ref(self.owned_refs, kind, container, values)

    def allow_ref(self, kind: str, container: str, *values: Any) -> None:
        self._add_ref(self.allowed_refs, kind, container, values)

    def forbid_ref(self, kind: str, container: str, *values: Any) -> None:
        self._add_ref(self.forbidden_refs, kind, container, values)

    def register_link_field(self, container: str, title: str,
                            related_kind: str, related_container: str = "",
                            field_id: str = "") -> None:
        entry = (related_kind, related_container)
        if title:
            self.table_links.setdefault(container, {})[str(title)] = entry
        if field_id:
            self.table_links.setdefault(container, {})[str(field_id)] = entry
            self.link_fields[str(field_id)] = entry

    def register_link_fields_from_metadata(
        self, container: str, fields: list[dict[str, Any]] | dict[str, Any]
    ) -> int:
        items = fields.get("fields") if isinstance(fields, dict) else fields
        count = 0
        for field_obj in items or []:
            if not isinstance(field_obj, dict):
                continue
            related_kind = str(
                field_obj.get("related_kind")
                or field_obj.get("related_type")
                or field_obj.get("related_model")
                or ""
            ).strip()
            if not related_kind:
                continue
            related_container = str(
                field_obj.get("related_container")
                or field_obj.get("container")
                or ""
            ).strip()
            title = str(field_obj.get("title") or field_obj.get("name") or "").strip()
            field_id = str(field_obj.get("id") or field_obj.get("field_id") or "").strip()
            if not (title or field_id):
                continue
            self.register_link_field(
                container, title, related_kind, related_container, field_id
            )
            count += 1
        return count

    def is_id_like(self, kind: str, value: Any) -> bool:
        text = str(value).strip()
        if not text:
            return False
        tag = id_shape_tag(text)
        if tag and tag in self.id_shapes.get(kind, set()):
            return True
        return any(
            ref[0] == kind and ref[2] == text
            for ref in (self.owned_refs | self.allowed_refs | self.forbidden_refs)
        )

    def id_like_kinds(self, value: Any) -> set[str]:
        text = str(value).strip()
        if not text:
            return set()
        tag = id_shape_tag(text)
        kinds = {
            kind for kind, shapes in self.id_shapes.items()
            if kind in GUARDED_KINDS and tag and tag in shapes
        }
        for kind, _container, rid in (
            self.owned_refs | self.allowed_refs | self.forbidden_refs
        ):
            if rid == text and kind in GUARDED_KINDS:
                kinds.add(kind)
        return kinds

    def record(self, domain: str, scenario_name: str, label: str,
               tool: str, status: str, detail: str = "", elapsed: float = 0.0,
               args: dict[str, Any] | None = None) -> None:
        self.results.append(Result(
            domain=domain, scenario=scenario_name, label=label, tool=tool,
            status=status, detail=detail, elapsed=elapsed, args=args or {},
        ))
        if status == "FAIL":
            self.failures += 1
        elif status == "SKIP":
            self.skips += 1

    def scenarios(self) -> list[ScenarioDef]:
        selected = [
            sc for sc in REGISTRY
            if self.domains is None or sc.domain in self.domains
        ]
        order: dict[str, int] = {}
        for index, sc in enumerate(REGISTRY):
            order.setdefault(sc.domain, index)
        selected.sort(key=lambda sc: (order.get(sc.domain, 0), sc.name))
        return selected

    def run(self) -> None:
        for definition in self.scenarios():
            self.declared_tools.update(definition.tools)
            scenario = Scenario(self, definition)
            try:
                with scenario:
                    definition.fn(scenario)
            except Exception as exc:
                self.record(
                    definition.domain, definition.name, "scenario aborted",
                    "", "FAIL",
                    f"{type(exc).__name__}: {exc}\n"
                    f"{traceback.format_exc(limit=4)}",
                )


class Scenario:
    def __init__(self, run: Run, definition: ScenarioDef):
        self.run = run
        self.definition = definition
        safe = re.sub(r"[^A-Za-z0-9_-]+", "-",
                      f"{definition.domain}-{definition.name}")[:12]
        self.prefix = f"MCPAudit-{run.run_id}-{safe}"
        self.cleanups: list[tuple[str, dict[str, Any]]] = []
        self.cleanup_fns: list[Callable[[], Any]] = []
        self.failed = False

    def __enter__(self) -> "Scenario":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self._run_cleanups()
        return False

    def _record(self, label: str, tool: str, status: str,
                detail: str = "", elapsed: float = 0.0,
                args: dict[str, Any] | None = None) -> None:
        if status == "FAIL":
            self.failed = True
        self.run.record(
            self.definition.domain, self.definition.name, label, tool,
            status, detail, elapsed, args,
        )

    def fixture(self, suffix: str = "") -> str:
        value = f"{self.prefix}-{suffix}" if suffix else self.prefix
        return value[:200]

    def own_ref(self, kind: str, container: str, *values: Any) -> str:
        return self.run.own_ref(kind, container, *values)

    def allow_ref(self, kind: str, container: str, *values: Any) -> None:
        self.run.allow_ref(kind, container, *values)

    def forbid_ref(self, kind: str, container: str, *values: Any) -> None:
        self.run.forbid_ref(kind, container, *values)

    def register_link_field(self, container: str, title: str,
                            related_kind: str, related_container: str = "",
                            field_id: str = "") -> None:
        self.run.register_link_field(
            container, title, related_kind, related_container, field_id
        )

    def register_link_fields_from_metadata(self, container: str,
                                           fields: Any) -> int:
        return self.run.register_link_fields_from_metadata(container, fields)

    def cleanup(self, tool: str, args: dict[str, Any]) -> None:
        self.cleanups.append((tool, args))

    def cleanup_fn(self, fn: Callable[[], Any]) -> None:
        self.cleanup_fns.append(fn)

    def guarded_cleanup_call(self, tool: str, args: dict[str, Any]) -> ToolCall:
        self._guard(tool, args)
        call = self.run.client.call(tool, args)
        self.run.tools_called.add(tool)
        return call

    def _run_cleanups(self) -> None:
        for fn in reversed(self.cleanup_fns):
            try:
                fn()
            except Exception as exc:
                self._record("cleanup failed", "", "FAIL",
                             f"{type(exc).__name__}: {exc}")
        for tool, args in reversed(self.cleanups):
            try:
                try:
                    self._guard(tool, args)
                except AuditError as exc:
                    self._record(f"cleanup {tool}", tool, "FAIL",
                                 f"guard refused cleanup: {exc}", 0.0, args)
                    continue
                call = self.run.client.call(tool, args)
                self.run.tools_called.add(tool)
                if call.is_error:
                    lowered = call.error.lower()
                    benign = any(
                        needle in lowered
                        for needle in (
                            "404", "not found", "not exist", "does not exist",
                            "already deleted", "already removed", "no such",
                            "not present", "no record", "nothing found",
                        )
                    )
                    if not benign:
                        self._record(f"cleanup {tool}", tool, "FAIL",
                                     call.error, call.elapsed, args)
                else:
                    self._record(f"cleanup {tool}", tool, "PASS", "",
                                 call.elapsed, args)
            except Exception as exc:
                self._record(f"cleanup {tool}", tool, "FAIL",
                             f"{type(exc).__name__}: {exc}", 0.0, args)

    @staticmethod
    def _is_target_key(key: str) -> bool:
        if key in KEY_KIND_MAP:
            return True
        low = key.lower()
        if low in ("type", "sourcetype", "targettype", "relationtype",
                   "code", "name", "ref", "label", "login", "email",
                   "password", "note", "message", "comment", "subject",
                   "description", "date", "amount", "status", "qty"):
            return False
        return (
            key.endswith("Id") or key.endswith("_id") or
            key.endswith("Ids") or key.endswith("_ids") or
            key in ("contactid", "lineid", "discountid", "socid", "parent",
                    "accountid", "fk_user", "fk_product", "fk_warehouse",
                    "warehouse", "objectid", "object_id", "object_ref",
                    "fk_source", "fk_target", "proposalid", "orderid")
        )

    def _tool_prefix_kind(self, tool: str) -> str | None:
        for prefix, kind in TOOL_KIND_PREFIXES:
            if tool.startswith(prefix + "_"):
                return kind
        return None

    def _line_kind(self, tool: str) -> str:
        if tool.startswith("boms_"):
            return "bom_line"
        if tool.startswith("expense_reports_"):
            return "expense_line"
        if tool.startswith("bankaccounts_"):
            return "bank_line"
        if tool.startswith("tasks_"):
            return "timespent"
        return "line"

    def _parent_kind(self, tool: str) -> str | None:
        return self._tool_prefix_kind(tool)

    def _resolve_target_kind(self, key: str, tool: str, args: dict[str, Any]) -> str | None:
        if key in ("lineid", "line_id"):
            return self._line_kind(tool)
        if key in ("timespent_id",):
            return "timespent"
        if key in KEY_KIND_MAP:
            val = KEY_KIND_MAP[key]
            if val is not None:
                return val
            if key in ("id", "ids"):
                return self._parent_kind(tool)
            if key == "object_id":
                return TYPE_TO_KIND.get(str(args.get("type", "")).lower(), "unknown_ref")
            if key == "object_ref":
                return TYPE_TO_KIND.get(str(args.get("type", "")).lower(), "unknown_ref")
            if key == "fk_source":
                return TYPE_TO_KIND.get(str(args.get("sourcetype", "")).lower(), "unknown_ref")
            if key == "fk_target":
                return TYPE_TO_KIND.get(str(args.get("targettype", "")).lower(), "unknown_ref")
            if key == "parent_id":
                return "category"
            return None
        if key in ("fk_product", "product_id"):
            return "product"
        if key == "societe":
            return "thirdparty"
        return None

    @staticmethod
    def _container_for(kind: str, parent_kind: str | None, parent_id: str,
                       tool: str, args: dict[str, Any],
                       link_related: tuple[str, str] | None = None) -> str:
        if kind in ("line", "bom_line", "expense_line", "bank_line"):
            if parent_kind and parent_id:
                return f"{parent_kind}:{parent_id}"
            return ""
        if kind == "timespent":
            if parent_kind and parent_id:
                return f"{parent_kind}:{parent_id}"
            return ""
        if kind == "mo_line":
            pid = str(args.get("id", "")).strip()
            return f"mo:{pid}" if pid else ""
        if kind in ("thirdparty", "contact", "product", "warehouse",
                    "proposal", "order", "invoice", "supplier_order",
                    "supplier_invoice", "supplier_proposal", "contract",
                    "bom", "mo", "project", "task", "shipment", "reception",
                    "intervention", "expense_report", "holiday",
                    "agenda_event", "category", "mailing", "multi_currency",
                    "ticket", "workstation", "object_link", "bank_account",
                    "stock_movement", "product_lot", "user", "group",
                    "discount", "payment_line", "doc"):
            return ""
        if link_related:
            return f"{link_related[0]}:{link_related[1]}"
        return ""

    def _collect_value_targets(
        self, value: Any, targets: list[tuple[str, str, str]],
        *, kind: str, container: str,
    ) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, str):
            text = value.strip()
            if text and text not in ("0", "null", "None"):
                targets.append((kind, container, text))
        elif isinstance(value, (int, float)):
            text = str(value).strip()
            if text and text not in ("0",):
                targets.append((kind, container, text))
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                self._collect_value_targets(item, targets, kind=kind,
                                            container=container)
        elif isinstance(value, dict):
            for key, item in value.items():
                if self._is_target_key(str(key)):
                    target_kind = self._resolve_target_kind(str(key), "", {})
                    sub_container = self._container_for(
                        target_kind or kind, kind, container.split(":")[-1],
                        "", {},
                    ) if False else container
                    self._collect_value_targets(
                        item, targets, kind=target_kind or kind,
                        container=sub_container,
                    )

    def _collect_nested(
        self, value: Any, targets: list[tuple[str, str, str]],
        *, tool: str, container: str, args: dict[str, Any],
    ) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                key_text = str(key)
                if self._is_target_key(key_text):
                    if key_text in ("id", "ids") and tool.startswith("supplier_orders_"):
                        kind = self._line_kind(tool)
                    else:
                        kind = self._resolve_target_kind(key_text, tool, args)
                    if kind is None:
                        continue
                    parent_id = container.split(":")[-1] if container else str(args.get("id", ""))
                    sub_container = self._container_for(
                        kind, self._parent_kind(tool), parent_id, tool, args,
                    )
                    self._collect_value_targets(
                        item, targets, kind=kind, container=sub_container
                    )
                elif key_text.endswith("_json"):
                    self._collect_json_targets(
                        item, targets, tool=tool, container=container, args=args
                    )
                else:
                    link = self.run.table_links.get(container, {}).get(key_text)
                    if link is None:
                        link = self.run.link_fields.get(key_text)
                    if link is not None:
                        self._collect_value_targets(
                            item, targets, kind=link[0], container=link[1]
                        )
                    else:
                        self._collect_nested(
                            item, targets, tool=tool, container=container, args=args
                        )
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                self._collect_nested(
                    item, targets, tool=tool, container=container, args=args
                )

    def _collect_json_targets(self, value: Any, targets: list[tuple[str, str, str]],
                              *, tool: str, container: str,
                              args: dict[str, Any]) -> None:
        parsed = _parse_json_payload(value)
        if parsed is not None:
            self._collect_nested(parsed, targets, tool=tool,
                                 container=container, args=args)
            return
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, (int, float)):
            text = str(value)
            if text in ("0",):
                return
            for kind in sorted(self.run.id_like_kinds(text)):
                targets.append((kind, container, text))
            return
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return
            for kind in sorted(self.run.id_like_kinds(text)):
                targets.append((kind, container, text))
            return
        if isinstance(value, (list, tuple, set)):
            for item in value:
                self._collect_json_targets(item, targets, tool=tool,
                                           container=container, args=args)
            return
        if isinstance(value, dict):
            for key, item in value.items():
                key_text = str(key)
                kind = self._resolve_target_kind(key_text, tool, args)
                if kind is not None:
                    self._collect_value_targets(
                        item, targets, kind=kind, container=container
                    )
                    continue
                link = self.run.table_links.get(container, {}).get(key_text)
                if link is None:
                    link = self.run.link_fields.get(key_text)
                if link is not None:
                    link_kind, link_container = link
                    self._collect_value_targets(
                        item, targets, kind=link_kind,
                        container=link_container,
                    )
                    continue
                self._collect_json_targets(item, targets, tool=tool,
                                           container=container, args=args)

    def _collect_targets(self, tool: str, args: dict[str, Any],
                         parent_kind: str | None,
                         parent_id: str) -> list[tuple[str, str, str]]:
        targets: list[tuple[str, str, str]] = []
        parent_container = f"{parent_kind}:{parent_id}" if parent_kind and parent_id else ""
        for key, value in args.items():
            key_text = str(key)
            if key_text in ("lines", "arraytoconsume", "arraytoproduce"):
                self._collect_nested(
                    value, targets, tool=tool, container=parent_container,
                    args=args,
                )
                continue
            if key_text.endswith("_json"):
                self._collect_json_targets(
                    value, targets, tool=tool, container=parent_container,
                    args=args,
                )
                continue
            if not self._is_target_key(key_text):
                continue
            kind = self._resolve_target_kind(key_text, tool, args)
            if kind is None or kind in REFERENCE_KINDS:
                continue
            if kind not in GUARDED_KINDS:
                continue
            container = self._container_for(
                kind, parent_kind, parent_id, tool, args
            )
            self._collect_value_targets(
                value, targets, kind=kind, container=container
            )
        return targets

    def _guard(self, tool: str, args: dict[str, Any]) -> None:
        if not self.run.is_mutating_tool(tool):
            return
        parent_kind = self._parent_kind(tool)
        parent_id = str(args.get("id", "")).strip()
        for kind, container, target in self._collect_targets(
            tool, args, parent_kind, parent_id
        ):
            if not target:
                continue
            ref = (kind, container, target)
            if ref in self.run.owned_refs or ref in self.run.allowed_refs:
                continue
            raise AuditError(
                f"{tool}: refusing to mutate {kind} {target!r} in "
                f"{container!r}; it was not created by this audit run and is "
                f"not allowlisted."
            )

    def _call_client(self, account: str) -> AuditClient:
        client = self.run.clients.get(account)
        if client is None:
            raise AuditError(f"no client for account {account!r}")
        return client

    def call(self, label: str, tool: str, args: dict[str, Any] | None = None,
             required: bool = True, account: str = "primary") -> ToolCall:
        args = args or {}
        self._guard(tool, args)
        call = self._call_client(account).call(tool, args)
        self.run.tools_called.add(tool)
        if call.is_error:
            if required:
                self._record(label, tool, "FAIL", call.error, call.elapsed, args)
                raise AuditError(f"{tool}: {call.error}")
            self._record(label, tool, "FAIL", call.error, call.elapsed, args)
        else:
            self._record(label, tool, "PASS", "", call.elapsed, args)
        return call

    def call_any(self, label: str, tool: str,
                 args: dict[str, Any] | None = None,
                 account: str = "primary") -> ToolCall:
        return self.call(label, tool, args, required=False, account=account)

    def expect_error(self, label: str, tool: str,
                     args: dict[str, Any] | None = None,
                     contains: tuple[str, ...] = (
                         "404", "not found", "does not exist", "bad request",
                         "400", "403", "422", "validation", "invalid",
                         "forbidden", "must be", "error", "requires",
                         "should be", "cannot", "can't", "timezone",
                     ),
                     account: str = "primary", require_error: bool = True) -> ToolCall:
        args = args or {}
        try:
            self._guard(tool, args)
        except AuditError as exc:
            self._record(label, tool, "PASS", f"guard refused: {exc}",
                         0.0, args)
            return ToolCall(tool, args, {"isError": True,
                                         "content": [{"type": "text",
                                                      "text": str(exc)}]}, 0.0)
        call = self._call_client(account).call(tool, args)
        self.run.tools_called.add(tool)
        lowered = call.error.lower()
        needles = tuple(needle.lower() for needle in contains)
        ok = (call.is_error and any(needle in lowered for needle in needles))
        if not require_error and not call.is_error:
            ok = True
        self._record(
            label, tool, "PASS" if ok else "FAIL",
            "" if ok else (
                f"expected error containing {contains}, got "
                f"is_error={call.is_error} text={call.error[:500]}"
            ),
            call.elapsed, args,
        )
        return call

    def expect_success(self, label: str, tool: str,
                       args: dict[str, Any] | None = None,
                       account: str = "primary") -> ToolCall:
        return self.call(label, tool, args, required=True, account=account)

    def refuse(self, label: str, tool: str, args: dict[str, Any]) -> None:
        before = getattr(self._call_client("primary"), "call_count", None)
        try:
            self._guard(tool, args)
        except AuditError as exc:
            self._record(label, tool, "PASS", str(exc)[:300], 0.0, args)
            return
        self._record(label, tool, "FAIL",
                     "guard failed to refuse foreign target", 0.0, args)

    def skip(self, label: str, tool: str, reason: str,
             tool_skip: bool = False) -> None:
        if tool_skip and tool:
            self.run.skipped_tools[tool] = reason
        self._record(label, tool, "SKIP", reason)
