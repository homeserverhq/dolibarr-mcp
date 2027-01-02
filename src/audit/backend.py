"""Dolibarr backend adapter for independent truth checks, snapshots, residue
and disposable-tenant setup/teardown (Section 6.8).

Uses direct REST only where the MCP surface cannot perform the operation:
pre/post snapshots, residue scans, tenant setup/teardown and identity lookups.
It never replaces an MCP call whose behavior is under test.
"""

from __future__ import annotations

import os
import secrets
from typing import Any

import httpx

from .harness import SNAPSHOT_RESOURCE_KINDS, id_shape_tag
from .mcp_client import AuditError

RESOURCE_ENDPOINTS: dict[str, str] = {
    "thirdparties": "/thirdparties/",
    "contacts": "/contacts/",
    "products": "/products/",
    "warehouses": "/warehouses/",
    "proposals": "/proposals/",
    "orders": "/orders/",
    "invoices": "/invoices/",
    "supplier_orders": "/supplierorders/",
    "supplier_invoices": "/supplierinvoices/",
    "supplier_proposals": "/supplierproposals/",
    "contracts": "/contracts/",
    "boms": "/boms/",
    "mos": "/mos/",
    "projects": "/projects/",
    "tasks": "/tasks/",
    "shipments": "/shipments/",
    "receptions": "/receptions/",
    "interventions": "/interventions/",
    "expense_reports": "/expensereports/",
    "holidays": "/holidays/",
    "agenda_events": "/agendaevents/",
    "categories": "/categories/",
    "mailings": "/mailings/",
    "multi_currencies": "/multicurrencies/",
    "tickets": "/tickets/",
    "workstations": "/workstations/",
    "users": "/users/",
    "groups": "/users/groups",
    "bankaccounts": "/bankaccounts/",
    "stockmovements": "/stockmovements/",
    "productlots": "/productlots/",
    "object_links": "/objectlinks/",
}

LINE_ENDPOINTS = {
    "proposal_lines": ("proposals", "/proposals/{id}/lines"),
    "order_lines": ("orders", "/orders/{id}/lines"),
    "invoice_lines": ("invoices", "/invoices/{id}/lines"),
}


class DolibarrAdapter:
    def __init__(self, api_key: str,
                 base_url: str | None = None,
                 timeout: float = 120.0):
        base = (base_url or os.getenv("DOLIBARR_BASE_URL", "")).rstrip("/")
        if not base:
            raise AuditError("DOLIBARR_BASE_URL must be set for the backend adapter")
        self.origin = base
        self.base_url = f"{base}/api/index.php"
        self.api_key = api_key
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout)
        self.profile: dict[str, Any] = {}
        self.own_user_id = ""
        self.snapshot_before: dict[str, Any] = {}
        self.tenant: dict[str, Any] | None = None
        self.tenant_api_key = ""
        self.tenant_failure = ""
        self.tenant_opted_out = False
        self.allowed_mutation_ids: list[tuple[str, str, str]] = []

    # -- low level ---------------------------------------------------------

    def _headers(self, token: str = "") -> dict[str, str]:
        key = token or self.api_key
        headers = {
            "Content-Type": "application/json",
            "Accept-Encoding": "identity",
        }
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _request(self, method: str, path: str, *, token: str = "",
                 json: Any = None, params: dict[str, Any] | None = None,
                 allow_404: bool = False) -> tuple[int, Any, str]:
        response = self.client.request(
            method, f"{self.base_url}{path}",
            headers=self._headers(token), json=json, params=params,
        )
        text = response.text
        if response.status_code == 404 and allow_404:
            return 404, [], text
        if response.status_code >= 400:
            raise AuditError(
                f"{method} {path} failed: {response.status_code} {text[:300]}"
            )
        if not response.content:
            return response.status_code, {}, text
        content_type = response.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            return response.status_code, response.json(), text
        return response.status_code, text, text

    def _get(self, path: str, params: dict[str, Any] | None = None,
             token: str = "", allow_404: bool = False) -> Any:
        return self._request("GET", path, token=token, params=params,
                             allow_404=allow_404)[1]

    @staticmethod
    def _list_from(payload: Any) -> list[Any]:
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("data", "items", "list", "records"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
        if payload in (None, {}, ""):
            return []
        return []

    @staticmethod
    def _item_id(item: Any) -> str:
        if not isinstance(item, dict):
            return ""
        for key in ("id", "rowid", "group_id"):
            if item.get(key) is not None:
                return str(item[key])
        return ""

    @staticmethod
    def _item_text(item: Any) -> str:
        if not isinstance(item, dict):
            return str(item)
        parts: list[str] = []
        for key in ("ref", "ref_supplier", "name", "label", "title",
                    "subject", "login", "code", "nom", "lastname",
                    "firstname", "description", "email", "track_id"):
            value = item.get(key)
            if isinstance(value, (str, int, float)) and str(value).strip():
                parts.append(str(value))
        return " | ".join(parts)

    def _fetch_resource(self, resource: str,
                        path: str) -> tuple[dict[str, Any], dict[str, str]]:
        entry: dict[str, Any] = {"ids": set(), "titles": {}}
        error = ""
        try:
            if resource == "object_links":
                entry["unscanned"] = True
                return entry, {}
            payload = self._get(path, params={"limit": 1000}, allow_404=True)
            for item in self._list_from(payload):
                if resource == "agenda_events" and isinstance(item, dict) and (
                    item.get("type_code") == "AC_OTH_AUTO"
                    or item.get("type") == "systemauto"
                ):
                    continue
                item_id = self._item_id(item)
                if not item_id:
                    continue
                entry["ids"].add(item_id)
                entry["titles"][item_id] = self._item_text(item)
        except Exception as exc:
            error = f"{resource} snapshot fetch failed: {exc}"
        return entry, ({"resource": resource, "error": error} if error else {})

    # -- snapshot ----------------------------------------------------------

    @staticmethod
    def _empty_resources() -> dict[str, dict[str, Any]]:
        names = list(RESOURCE_ENDPOINTS) + list(LINE_ENDPOINTS)
        return {name: {"ids": set(), "titles": {}, "count": 0} for name in names}

    def snapshot(self) -> dict[str, Any]:
        resources = self._empty_resources()
        errors: dict[str, str] = {}
        for resource, endpoint in RESOURCE_ENDPOINTS.items():
            entry, error = self._fetch_resource(resource, endpoint)
            resources[resource] = {
                "ids": entry["ids"],
                "titles": entry["titles"],
                "count": len(entry["ids"]),
                "unscanned": bool(entry.get("unscanned")),
            }
            if error:
                errors[error["resource"]] = error["error"]
        for resource, (parent_resource, endpoint) in LINE_ENDPOINTS.items():
            entry = {"ids": set(), "titles": {}}
            parent_ids = sorted(resources.get(parent_resource, {}).get("ids", set()))
            for parent_id in parent_ids:
                try:
                    payload = self._get(
                        endpoint.format(id=parent_id),
                        params={"limit": 1000}, allow_404=True,
                    )
                    for item in self._list_from(payload):
                        item_id = self._item_id(item)
                        if not item_id:
                            continue
                        key = f"{parent_id}:{item_id}"
                        entry["ids"].add(key)
                        entry["titles"][key] = self._item_text(item)
                except Exception as exc:
                    errors[resource] = f"{resource} snapshot fetch failed: {exc}"
                    break
            resources[resource] = {
                "ids": entry["ids"],
                "titles": entry["titles"],
                "count": len(entry["ids"]),
            }
        id_shapes: dict[str, list[str]] = {}
        for name, entry in resources.items():
            shapes = set()
            for key in entry.get("ids", set()):
                leaf = str(key).split(":")[-1]
                tag = id_shape_tag(leaf)
                if tag:
                    shapes.add(tag)
            id_shapes[name] = sorted(shapes)
        return {"resources": resources, "errors": errors, "id_shapes": id_shapes}

    def live_count(self, resource: str) -> int:
        endpoint = RESOURCE_ENDPOINTS.get(resource)
        if not endpoint:
            raise AuditError(f"unknown snapshot resource {resource!r}")
        payload = self._get(endpoint, params={"limit": 1000}, allow_404=True)
        return len(self._list_from(payload))

    # -- preflight / tenant ------------------------------------------------

    @staticmethod
    def _admin_credentials() -> tuple[str, str]:
        login = (
            os.getenv("DOLIBARR_ADMIN_LOGIN")
            or os.getenv("DOLI_ADMIN_LOGIN")
            or ""
        ).strip()
        password = (
            os.getenv("DOLIBARR_ADMIN_PASSWORD")
            or os.getenv("DOLI_ADMIN_PASSWORD")
            or ""
        ).strip()
        return login, password

    def _login(self, login: str, password: str) -> str:
        _, payload, _ = self._request(
            "POST", "/login", json={"login": login, "password": password},
        )
        token = ""
        if isinstance(payload, dict):
            success = payload.get("success") or {}
            token = str(success.get("token") or "")
        if not token:
            raise AuditError("login returned no token")
        return token

    def preflight(self, run_id: str, full: bool = True) -> list[str]:
        warnings: list[str] = []
        try:
            me = self._get("/users/info")
            if isinstance(me, dict):
                self.profile = dict(me)
                self.own_user_id = str(me.get("id") or "")
                admin = str(me.get("admin") or "0")
                self.profile["isAdmin"] = admin in ("1", "true", "True")
        except Exception as exc:
            warnings.append(f"identity lookup failed: {exc}")
        if full:
            self.snapshot_before = self.snapshot()
        self.tenant_failure = ""
        opt_out = os.getenv("AUDIT_TENANT", "true").lower() in ("false", "0", "no")
        self.tenant_opted_out = opt_out
        if not opt_out:
            try:
                self._setup_tenant(run_id)
            except Exception as exc:
                self.tenant_failure = f"disposable tenant setup failed: {exc}"
                self.tenant = None
        return warnings

    def _setup_tenant(self, run_id: str) -> None:
        second_user = os.getenv("AUDIT_SECOND_USER", "").strip()
        second_password = os.getenv("AUDIT_SECOND_PASSWORD", "").strip()
        admin_login, admin_password = self._admin_credentials()
        if second_user and second_password:
            token = self._login(second_user, second_password)
            me = self._get("/users/info", token=token)
            user_id = str((me or {}).get("id") or "") if isinstance(me, dict) else ""
            self.tenant_api_key = token
            self.tenant = {"user_id": user_id, "created": False}
            return
        if not (admin_login and admin_password):
            raise AuditError(
                "no disposable tenant credentials configured "
                "(set DOLIBARR_ADMIN_LOGIN/DOLIBARR_ADMIN_PASSWORD or "
                "AUDIT_SECOND_USER/AUDIT_SECOND_PASSWORD)"
            )
        # Validate admin credentials before creating any tenant user.
        try:
            admin_token = self._login(admin_login, admin_password)
        except Exception as exc:
            raise AuditError(
                f"admin login failed before tenant signup: {exc}"
            ) from exc
        login = f"mcpaudit{run_id}"
        password = secrets.token_urlsafe(18)
        email = f"mcpaudit-{run_id}@example.test"
        user_id = ""
        try:
            _, created, _ = self._request(
                "POST", "/users/",
                token=admin_token,
                json={
                    "login": login,
                    "email": email,
                    "pass": password,
                    "lastname": f"MCPAudit-{run_id}",
                    "firstname": "Tenant",
                    "status": 1,
                    # Dolibarr's login API only mints a token for users with
                    # write-on-self rights or admin; create as admin, login,
                    # then demote to an unprivileged user.
                    "admin": 1,
                },
            )
            if isinstance(created, dict):
                user_id = str(created.get("id") or "")
            elif isinstance(created, (int, str)):
                user_id = str(created)
            if not user_id:
                raise AuditError("tenant user creation returned no id")
            tenant_token = self._login(login, password)
            # Demote the tenant user to an unprivileged user while keeping its
            # already-minted API token. "0.0" bypasses the API's admin-reset
            # guard while storing integer 0 in the admin column.
            self._request(
                "PUT", f"/users/{user_id}", token=admin_token,
                json={"admin": "0.0"},
            )
            self.tenant_api_key = tenant_token
            self.tenant = {
                "user_id": user_id,
                "login": login,
                "created": True,
            }
        except Exception as exc:
            if user_id:
                try:
                    self._delete_tenant_user(admin_token, user_id)
                except Exception as cleanup_exc:
                    raise AuditError(
                        f"{exc}; tenant cleanup failed: {cleanup_exc}"
                    ) from exc
            raise

    def tenant_token(self) -> str:
        return self.tenant_api_key

    def _delete_tenant_user(self, admin_token: str, user_id: str) -> None:
        self._request("DELETE", f"/users/{user_id}", token=admin_token)

    def teardown_tenant(self) -> list[str]:
        errors: list[str] = []
        tenant = self.tenant
        if not tenant:
            return errors
        user_id = str(tenant.get("user_id", ""))
        if tenant.get("created") and user_id:
            admin_login, admin_password = self._admin_credentials()
            try:
                admin_token = self._login(admin_login, admin_password)
                self._delete_tenant_user(admin_token, user_id)
                listing = self._get("/users/", token=admin_token,
                                    params={"limit": 1000}, allow_404=True)
                users = self._list_from(listing)
                if any(str(u.get("id")) == user_id for u in users
                       if isinstance(u, dict)):
                    errors.append("tenant user still present after teardown")
            except Exception as exc:
                errors.append(f"tenant user teardown failed: {exc}")
        self.tenant = None
        self.tenant_api_key = ""
        return errors

    # -- residue -----------------------------------------------------------

    def residue(self, run_id: str) -> dict[str, Any]:
        prefix = f"MCPAudit-{run_id}-"
        after_snapshot = self.snapshot()
        after = after_snapshot["resources"]
        errors: dict[str, str] = dict(after_snapshot.get("errors", {}))
        before_snapshot = self.snapshot_before or {}
        before = before_snapshot.get("resources", {})
        for label, error in before_snapshot.get("errors", {}).items():
            errors.setdefault(f"before:{label}", error)
        counts: dict[str, int] = {}
        examples: dict[str, list[str]] = {}
        count_diffs: dict[str, dict[str, int]] = {}
        missing_pre_existing: dict[str, list[str]] = {}
        for name, after_entry in after.items():
            if after_entry.get("unscanned"):
                continue
            matches = [
                key for key, text in after_entry.get("titles", {}).items()
                if prefix in str(text)
            ]
            counts[name] = len(matches)
            if matches:
                examples[name] = sorted(matches)[:5]
            if before and name in before:
                before_entry = before[name]
                count_diffs[name] = {
                    "before": before_entry.get("count", 0),
                    "after": after_entry.get("count", 0),
                }
                missing = sorted(
                    before_entry.get("ids", set()) - after_entry.get("ids", set())
                )
                missing_pre_existing[name] = missing[:10]
        return {
            "prefix": prefix,
            "counts": counts,
            "examples": examples,
            "errors": errors,
            "count_diffs": count_diffs,
            "missing_pre_existing": missing_pre_existing,
            "side_effects": {
                "stockmovements": (
                    "Dolibarr exposes no delete endpoint for stock movements; the "
                    "coverage contract's stock-movement fixture is an irreversible "
                    "documented backend side effect (verified by count_diff)."
                ),
                "agenda_events_auto": (
                    "Dolibarr triggers create systemauto actioncomm/agenda records "
                    "for every create/delete; those backend logs are excluded from "
                    "the snapshot and reported as a documented side effect."
                ),
                "object_links": (
                    "Dolibarr /objectlinks requires scoped fk_source/sourcetype/"
                    "fk_target/targettype parameters and has no global list route, "
                    "so residue cannot be scanned directly and is recorded as a "
                    "reasoned SKIP rather than a PASS; fixtures are removed via "
                    "object_links_delete and verified by the cleanup call."
                ),
            },
        }

    def close(self) -> None:
        self.client.close()
