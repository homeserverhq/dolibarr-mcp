import datetime as dt
import json
import os
import re
from typing import Any, Optional

import httpx


def _normalize_datetime(value: str) -> str:
    """Validate ISO 8601 input with explicit offset and return UTC wire format."""
    if value is None:
        return value
    if not isinstance(value, str):
        raise ValueError(
            f"Invalid datetime: {value!r}. Must use format: 2026-06-22T15:00:00-04:00"
        )
    text = value.strip()
    if not text:
        return ""
    if not re.match(
        r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)$',
        text,
    ):
        raise ValueError(
            f"Invalid datetime: {value}. Timezone offset is required. "
            "Must use format: 2026-06-22T15:00:00-04:00"
        )
    parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    return parsed.astimezone(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def _parse_iso_date(value: str) -> str:
    """Validate an ISO 8601 calendar date (YYYY-MM-DD) and return it unchanged."""
    if value is None:
        return value
    if not isinstance(value, str):
        raise ValueError(
            f"Invalid date: {value!r}. Must use format: 2026-06-22"
        )
    text = value.strip()
    if not text:
        return ""
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', text):
        raise ValueError(
            f"Invalid date: {value}. Must use date-only format: 2026-06-22"
        )
    dt.date.fromisoformat(text)
    return text


def _to_timestamp(value: str) -> int:
    if re.match(r'^\d{4}-\d{2}-\d{2}$', value):
        parsed = dt.datetime.strptime(value, '%Y-%m-%d').replace(tzinfo=dt.timezone.utc)
        return int(parsed.timestamp())
    if re.match(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$', value):
        parsed = dt.datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return int(parsed.timestamp())
    if re.match(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[+-]\d{2}:\d{2}|Z)$', value):
        parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return int(parsed.timestamp())
    if re.match(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', value):
        parsed = dt.datetime.fromisoformat(value).replace(tzinfo=dt.timezone.utc)
        return int(parsed.timestamp())
    raise ValueError(f"Cannot convert to timestamp: {value}")


def _to_iso8601(value: Any) -> Any:
    if isinstance(value, int) and value > 1000000000:
        return dt.datetime.fromtimestamp(value, tz=dt.timezone.utc).isoformat()
    if isinstance(value, str) and re.match(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$', value):
        parsed = dt.datetime.strptime(value, '%Y-%m-%d %H:%M:%S').replace(tzinfo=dt.timezone.utc)
        return parsed.isoformat()
    return value


_DATE_KEYS = frozenset(k.lower() for k in {
    "date", "datem", "datep", "datep2", "datev", "date_start", "date_end",
    "date_debut", "date_fin", "date_contrat", "date_planned", "date_delivery",
    "delivery_date", "date_creation", "date_validation", "date_modification",
    "date_cloture", "date_limitation", "datec", "datedp", "dateo", "dates",
    "tms", "date_naissance", "date_emission", "date_limitation", "date_livraison",
    "date_commande", "date_fabrication", "sellby", "eatby", "eatby_date",
    "date_valid", "date_export", "date_import", "date_index", "date_ Maj",
    "date_cre", "date_maj", "date_created", "date_updated",
})


def _normalize_response(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: (_to_iso8601(v) if k.lower() in _DATE_KEYS else _normalize_response(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize_response(v) for v in obj]
    return obj


COMMON_FIELDS: dict[str, set[str]] = {
    "thirdparty": {"id", "ref", "name", "client", "fournisseur"},
    "product": {"id", "ref", "label", "type", "status"},
    "invoice": {"id", "ref", "socid", "total_ttc", "status"},
    "proposal": {"id", "ref", "socid", "total_ttc", "status"},
    "order": {"id", "ref", "socid", "total_ttc", "status"},
    "supplier_order": {"id", "ref", "socid", "total_ttc", "status"},
    "supplier_invoice": {"id", "ref", "socid", "total_ttc", "status"},
    "supplier_proposal": {"id", "ref", "socid", "total_ttc", "status"},
    "contract": {"id", "ref", "socid", "status"},
    "contact": {"id", "lastname", "firstname", "socid", "email"},
    "ticket": {"id", "ref", "subject", "status", "track_id"},
    "line": {"id", "product_label", "qty", "total_ttc"},
    "bom_line": {"id", "ref", "fk_product", "qty"},
    "expense_line": {"id", "qty", "total_ttc", "date", "fk_project"},
    "bank_line": {"id", "label", "amount", "dateo"},
    "payment_line": {"id", "amount", "date", "type_label", "fk_paiement"},
    "user": {"id", "login", "lastname", "firstname", "email"},
    "group": {"id", "name"},
    "category": {"id", "ref", "label", "type", "fk_parent"},
    "warehouse": {"id", "ref", "label", "status"},
    "stock_movement": {"id", "product_id", "qty", "datem"},
    "product_lot": {"id", "fk_product", "batch"},
    "outstanding": {"id", "ref", "total_ttc", "status"},
    "bank_account": {"id", "ref", "label", "type", "courant"},
    "multi_currency": {"id", "code", "name", "rate"},
    "expense_report": {"id", "ref", "total_ttc", "status", "fk_project"},
    "holiday": {"id", "fk_user", "date_debut", "date_fin", "status"},
    "project": {"id", "ref", "title", "status", "socid"},
    "task": {"id", "ref", "label", "status", "fk_project", "progress"},
    "timespent": {"id", "timespent_line_id", "fk_task", "fk_user", "date", "duration", "note"},
    "shipment": {"id", "ref", "socid", "status", "date_delivery"},
    "reception": {"id", "ref", "socid", "status", "date_reception"},
    "intervention": {"id", "ref", "socid", "status", "datec"},
    "agenda_event": {"id", "ref", "label", "datep"},
    "mailing": {"id", "title", "status", "nbemail"},
    "bom": {"id", "ref", "label", "status", "fk_product"},
    "mo": {"id", "ref", "label", "status", "fk_product", "qty"},
    "workstation": {"id", "ref", "label", "status", "type"},
    "object_link": {"id", "fk_source", "sourcetype", "fk_target", "targettype", "relationtype"},
    "doc": {"name", "relativename", "content-type", "size", "date"},
    "stock": {"id", "fk_product", "fk_warehouse", "warehouse_id", "reel", "real_stock", "stock", "qty"},
    "discount": {"id", "ref", "label", "description", "amount_ht", "amount_tva", "amount_ttc", "datec", "status"},
}

MODULEPART_MAP = {
    "societe": "societe", "thirdparty": "societe", "company": "societe",
    "user": "user",
    "adherent": "adherent", "member": "adherent",
    "propal": "propal", "proposal": "propal", "propale": "propal",
    "supplier_proposal": "supplier_proposal",
    "commande": "commande", "order": "commande",
    "commande_fournisseur": "commande_fournisseur", "supplier_order": "commande_fournisseur",
    "expedition": "expedition", "shipment": "expedition", "shipping": "expedition",
    "facture": "facture", "invoice": "facture",
    "facture_fournisseur": "facture_fournisseur", "supplier_invoice": "facture_fournisseur",
    "produit": "produit", "product": "produit", "service": "produit",
    "agenda": "agenda", "actioncomm": "agenda", "action": "agenda", "event": "agenda",
    "expensereport": "expensereport", "expense_report": "expensereport",
    "holiday": "holiday",
    "ticket": "ticket",
    "knowledgemanagement": "knowledgemanagement", "knowledge": "knowledgemanagement",
    "categorie": "categorie", "category": "categorie",
    "contrat": "contrat", "contract": "contrat",
    "ficheinter": "fichinter", "fichinter": "fichinter", "intervention": "fichinter",
    "projet": "projet", "project": "projet",
    "project_task": "project_task", "task": "project_task",
    "mrp": "mrp", "manufacturing_order": "mrp",
    "contact": "contact", "socpeople": "contact",
    "stock": "stock", "warehouse": "stock", "entrepot": "stock",
    "banque": "banque", "bank": "banque", "bankaccount": "banque",
}


def _normalize_modulepart(value: str) -> str:
    return MODULEPART_MAP.get(value.lower(), value)


def _filter_fields(data: Any, common_set: set[str]) -> Any:
    if isinstance(data, dict):
        if isinstance(data.get("data"), list):
            return {**data, "data": [_filter_fields(item, common_set) for item in data["data"]]}
        return {k: v for k, v in data.items() if k in common_set}
    if isinstance(data, list):
        return [_filter_fields(item, common_set) for item in data]
    return data


def _project(data: Any, key: str, include_all_fields: bool = False) -> Any:
    if include_all_fields:
        return data
    common = COMMON_FIELDS.get(key)
    if not common:
        return data
    return _filter_fields(data, common)


def _rewrite_public_urls(obj: Any, internal_origin: str, public_url: str) -> Any:
    if not internal_origin or not public_url or internal_origin == public_url:
        return obj
    if isinstance(obj, str):
        if obj.startswith(internal_origin):
            rest = obj[len(internal_origin):]
            if rest == "" or rest[0] in "/?#\"' \t\n\r<":
                return public_url + rest
        return obj
    if isinstance(obj, list):
        return [_rewrite_public_urls(item, internal_origin, public_url) for item in obj]
    if isinstance(obj, dict):
        return {k: _rewrite_public_urls(v, internal_origin, public_url) for k, v in obj.items()}
    return obj



def _validate_pagination(limit: int, page: int) -> None:
    if page < 0:
        raise ValueError(f"page must be >= 0, got {page}")
    if limit < 1 or limit > 1000:
        raise ValueError(f"limit must be between 1 and 1000, got {limit}")

class DolibarrClient:
    def __init__(self, base_url: Optional[str] = None):
        base = (base_url or os.getenv("DOLIBARR_BASE_URL", "")).rstrip("/")
        if not base:
            raise ValueError(
                "Dolibarr URL required. Set DOLIBARR_BASE_URL env var or pass base_url."
            )
        if not base.startswith(("http://", "https://")):
            raise ValueError(
                f"DOLIBARR_BASE_URL must be an http:// or https:// URL, got {base!r}."
            )
        self.origin = base
        public = (os.getenv("DOLIBARR_PUBLIC_URL") or base).rstrip("/")
        if not public.startswith(("http://", "https://")):
            raise ValueError(
                f"DOLIBARR_PUBLIC_URL must be an http:// or https:// URL, got {public!r}."
            )
        self.public_url = public
        self.base_url = f"{base}/api/index.php"

    def _get_headers(self, api_key: Optional[str] = None) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    async def request(self, method: str, path: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"
        headers = self._get_headers(api_key)
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.request(method, url, headers=headers, **kwargs)
        except Exception as e:
            msg = str(e)
            if "decompress" in msg or "incorrect header check" in msg:
                kwargs2 = {k: v for k, v in kwargs.items() if k != "headers"}
                kwargs2["headers"] = {**headers, "Accept-Encoding": "identity"}
                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.request(method, url, headers=kwargs2["headers"], **{k: v for k, v in kwargs.items() if k != "headers"})
            else:
                raise
        if response.status_code >= 400:
            raise Exception(response.text[:2000])
        if response.status_code == 204:
            return {}
        if response.headers.get("content-type", "").startswith("application/json"):
            data = response.json()
            if isinstance(data, int):
                data = {"id": data}
            return _rewrite_public_urls(
                _normalize_response(data), self.origin, self.public_url
            )
        return {"text": response.text}

    async def get(self, path: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        return await self.request("GET", path, api_key, **kwargs)

    async def post(self, path: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        kwargs.pop("include_all_fields", None)
        return await self.request("POST", path, api_key, **kwargs)

    async def put(self, path: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        kwargs.pop("include_all_fields", None)
        return await self.request("PUT", path, api_key, **kwargs)

    async def delete(self, path: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        return await self.request("DELETE", path, api_key, **kwargs)

    async def status_get(self, api_key: Optional[str] = None) -> Any:
        return await self.get("/status/", api_key)

    async def documents_list(self, api_key: Optional[str] = None, modulepart: str = "", id: int = 0, ref: str = "", include_all_fields: bool = False, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if modulepart:
            params["modulepart"] = _normalize_modulepart(modulepart)
        if id:
            params["id"] = id
        if ref:
            params["ref"] = ref
        if sortfield:
            params["sortfield"] = sortfield
        if sortorder != "ASC":
            params["sortorder"] = sortorder
        if limit != 100:
            params["limit"] = limit
        if page != 0:
            params["page"] = page
        return _project(await self.get("/documents/", api_key, params=params), "doc", include_all_fields)

    # ============================================================
    # Third Parties
    # ============================================================
    async def thirdparties_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, mode: str = "", category: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if mode: params["mode"] = mode
        if category: params["category"] = category
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/thirdparties/", api_key, params=params), "thirdparty", include_all_fields)

    async def thirdparties_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/thirdparties/{id}", api_key)
        return _project(data, "thirdparty", include_all_fields)

    async def thirdparties_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        data = await self.post("/thirdparties/", api_key, json=payload)
        return _project(data, "thirdparty", include_all_fields)

    async def thirdparties_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/thirdparties/{id}", api_key, json=payload), "thirdparty", include_all_fields)

    async def thirdparties_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/thirdparties/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def thirdparties_get_outstanding_proposals(self, id: int, api_key: Optional[str] = None, mode: str = "", include_all_fields: bool = False) -> Any:
        params = {"mode": mode or "all"}
        return _project(await self.get(f"/thirdparties/{id}/outstandingproposals", api_key, params=params), "invoice", include_all_fields)

    async def thirdparties_get_outstanding_orders(self, id: int, api_key: Optional[str] = None, mode: str = "", include_all_fields: bool = False) -> Any:
        params = {"mode": mode or "all"}
        return _project(await self.get(f"/thirdparties/{id}/outstandingorders", api_key, params=params), "invoice", include_all_fields)

    async def thirdparties_get_outstanding_invoices(self, id: int, api_key: Optional[str] = None, mode: str = "", include_all_fields: bool = False) -> Any:
        params = {"mode": mode or "all"}
        return _project(await self.get(f"/thirdparties/{id}/outstandinginvoices", api_key, params=params), "invoice", include_all_fields)

    async def thirdparties_get_representatives(self, id: int, api_key: Optional[str] = None, mode: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/thirdparties/{id}/representatives", api_key, params=params), "user", include_all_fields)

    async def thirdparties_add_representative(self, id: int, fk_user: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/thirdparties/{id}/representative/{fk_user}", api_key)

    async def thirdparties_delete_representative(self, id: int, representative_id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/thirdparties/{id}/representative/{representative_id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def thirdparties_get_categories(self, id: int, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        return _project(await self.get(f"/thirdparties/{id}/categories", api_key, params=params), "category", include_all_fields)

    # ============================================================
    # Contacts
    # ============================================================
    async def contacts_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", category: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if category: params["category"] = category
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/contacts/", api_key, params=params), "contact", include_all_fields)

    async def contacts_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/contacts/{id}", api_key)
        return _project(data, "contact", include_all_fields)

    async def contacts_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/contacts/", api_key, json=payload), "contact", include_all_fields)

    async def contacts_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/contacts/{id}", api_key, json=payload), "contact", include_all_fields)

    async def contacts_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/contacts/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def contacts_get_categories(self, id: int, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        return _project(await self.get(f"/contacts/{id}/categories", api_key, params=params), "category", include_all_fields)

    # ============================================================
    # Products
    # ============================================================
    async def products_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, mode: int = 0, category: int = 0, sqlfilters: str = "", variant_filter: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if mode: params["mode"] = mode
        if category: params["category"] = category
        if sqlfilters: params["sqlfilters"] = sqlfilters
        if variant_filter: params["variant_filter"] = variant_filter
        return _project(await self.get("/products/", api_key, params=params), "product", include_all_fields)

    async def products_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/products/{id}", api_key)
        return _project(data, "product", include_all_fields)

    async def products_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/products/", api_key, json=payload), "product", include_all_fields)

    async def products_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/products/{id}", api_key, json=payload), "product", include_all_fields)

    async def products_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/products/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def products_get_subproducts(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/products/{id}/subproducts", api_key, params=params), "product", include_all_fields)

    async def products_get_categories(self, id: int, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        return _project(await self.get(f"/products/{id}/categories", api_key, params=params), "category", include_all_fields)

    async def products_get_stock(self, id: int, api_key: Optional[str] = None, selected_warehouse_id: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if selected_warehouse_id: params["selected_warehouse_id"] = selected_warehouse_id
        return _project(await self.get(f"/products/{id}/stock", api_key, params=params or None), "stock", include_all_fields)

    async def products_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        return _project(await self.get(f"/products/{id}/contacts", api_key, params=params), "contact", include_all_fields)

    # ============================================================
    # Warehouses
    # ============================================================
    async def warehouses_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, category: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if category: params["category"] = category
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/warehouses/", api_key, params=params), "warehouse", include_all_fields)

    async def warehouses_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/warehouses/{id}", api_key)
        return _project(data, "warehouse", include_all_fields)

    async def warehouses_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/warehouses/", api_key, json=payload), "warehouse", include_all_fields)

    async def warehouses_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/warehouses/{id}", api_key, json=payload), "warehouse", include_all_fields)

    async def warehouses_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/warehouses/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def warehouses_list_products(self, id: int, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        return _project(await self.get(f"/warehouses/{id}/products", api_key, params=params), "product", include_all_fields)

    # ============================================================
    # Stock Movements
    # ============================================================
    async def stockmovements_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/stockmovements/", api_key, params=params), "stock_movement", include_all_fields)

    async def stockmovements_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/stockmovements/{id}", api_key)
        return _project(data, "stock_movement", include_all_fields)

    async def stockmovements_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/stockmovements/", api_key, json=payload), "stock_movement", include_all_fields)

    # ============================================================
    # Product Lots
    # ============================================================
    async def productlots_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/productlots/", api_key, params=params), "product_lot", include_all_fields)

    async def productlots_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/productlots/{id}", api_key)
        return _project(data, "product_lot", include_all_fields)

    async def productlots_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/productlots/", api_key, json=payload), "product_lot", include_all_fields)

    async def productlots_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/productlots/{id}", api_key, json=payload), "product_lot", include_all_fields)

    async def productlots_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/productlots/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Proposals
    # ============================================================
    async def proposals_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/proposals/", api_key, params=params), "proposal", include_all_fields)

    async def proposals_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/proposals/{id}", api_key)
        return _project(data, "proposal", include_all_fields)

    async def proposals_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/proposals/", api_key, json=payload), "proposal", include_all_fields)

    async def proposals_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/proposals/{id}", api_key, json=payload), "proposal", include_all_fields)

    async def proposals_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/proposals/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def proposals_get_lines(self, id: int, api_key: Optional[str] = None, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get(f"/proposals/{id}/lines", api_key, params=params), "line", include_all_fields)

    async def proposals_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/proposals/{id}/lines", api_key, json=payload), "line", include_all_fields)

    async def proposals_update_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/proposals/{id}/lines/{lineid}", api_key, json=payload), "line", include_all_fields)

    async def proposals_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/proposals/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def proposals_settodraft(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/proposals/{id}/settodraft", api_key)

    async def proposals_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/proposals/{id}/validate", api_key, params=params or None)

    async def proposals_close(self, id: int, api_key: Optional[str] = None, status: int = 0, note_private: str = "", note_public: str = "", notrigger: int = 0) -> Any:
        payload = {}
        if status: payload["status"] = status
        if note_private: payload["note_private"] = note_private
        if note_public: payload["note_public"] = note_public
        if notrigger: payload["notrigger"] = notrigger
        payload = {k: _normalize_datetime(v) if isinstance(v, str) else v for k, v in payload.items()}
        return await self.post(f"/proposals/{id}/close", api_key, json=payload or None)

    async def proposals_setinvoiced(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/proposals/{id}/setinvoiced", api_key)

    async def proposals_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        return _project(await self.get(f"/proposals/{id}/contacts", api_key, params=params or None), "contact", include_all_fields)

    async def proposals_add_contact(self, id: int, contactid: int, type: str, api_key: Optional[str] = None, source: str = "external", notrigger: int = 0) -> Any:
        payload = {"source": source}
        if notrigger: payload["notrigger"] = notrigger
        return await self.post(f"/proposals/{id}/contact/{contactid}/{type}", api_key, json=payload)

    # ============================================================
    # Orders
    # ============================================================
    async def orders_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/orders/", api_key, params=params), "order", include_all_fields)

    async def orders_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/orders/{id}", api_key)
        return _project(data, "order", include_all_fields)

    async def orders_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/orders/", api_key, json=payload), "order", include_all_fields)

    async def orders_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/orders/{id}", api_key, json=payload), "order", include_all_fields)

    async def orders_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/orders/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def orders_get_lines(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/orders/{id}/lines", api_key, params=params), "line", include_all_fields)

    async def orders_get_line(self, id: int, lineid: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/orders/{id}/lines/{lineid}", api_key)
        return _project(data, "line", include_all_fields)

    async def orders_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/orders/{id}/lines", api_key, json=payload), "line", include_all_fields)

    async def orders_update_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/orders/{id}/lines/{lineid}", api_key, json=payload), "line", include_all_fields)

    async def orders_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/orders/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def orders_settodraft(self, id: int, api_key: Optional[str] = None, idwarehouse: int = 0) -> Any:
        params = {}
        if idwarehouse: params["idwarehouse"] = idwarehouse
        return await self.post(f"/orders/{id}/settodraft", api_key, params=params or None)

    async def orders_validate(self, id: int, api_key: Optional[str] = None, idwarehouse: int = 0, notrigger: int = 0) -> Any:
        params = {}
        if idwarehouse: params["idwarehouse"] = idwarehouse
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/orders/{id}/validate", api_key, params=params or None)

    async def orders_close(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/orders/{id}/close", api_key, params=params or None)

    async def orders_reopen(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/orders/{id}/reopen", api_key)

    async def orders_setinvoiced(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/orders/{id}/setinvoiced", api_key)

    async def orders_create_from_proposal(self, proposalid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/orders/createfromproposal/{proposalid}", api_key), "order", include_all_fields)

    async def orders_get_shipments(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.get(f"/orders/{id}/shipment", api_key), "shipment", include_all_fields)

    async def orders_create_shipment(self, id: int, warehouse_id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/orders/{id}/shipment/{warehouse_id}", api_key), "order", include_all_fields)

    async def orders_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        return _project(await self.get(f"/orders/{id}/contacts", api_key, params=params), "contact", include_all_fields)

    # ============================================================
    # Invoices
    # ============================================================
    async def invoices_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", status: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if status: params["status"] = status
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/invoices/", api_key, params=params), "invoice", include_all_fields)

    async def invoices_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/invoices/{id}", api_key)
        return _project(data, "invoice", include_all_fields)

    async def invoices_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/invoices/", api_key, json=payload), "invoice", include_all_fields)

    async def invoices_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/invoices/{id}", api_key, json=payload), "invoice", include_all_fields)

    async def invoices_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/invoices/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def invoices_get_lines(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/invoices/{id}/lines", api_key, params=params), "line", include_all_fields)

    async def invoices_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/invoices/{id}/lines", api_key, json=payload), "line", include_all_fields)

    async def invoices_update_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/invoices/{id}/lines/{lineid}", api_key, json=payload), "line", include_all_fields)

    async def invoices_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/invoices/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def invoices_create_from_order(self, orderid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/invoices/createfromorder/{orderid}", api_key), "invoice", include_all_fields)

    async def invoices_settodraft(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/invoices/{id}/settodraft", api_key)

    async def invoices_validate(self, id: int, api_key: Optional[str] = None, force_number: int = 0, idwarehouse: int = 0, notrigger: int = 0) -> Any:
        params = {}
        if force_number: params["force_number"] = force_number
        if idwarehouse: params["idwarehouse"] = idwarehouse
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/invoices/{id}/validate", api_key, params=params or None)

    async def invoices_settopaid(self, id: int, api_key: Optional[str] = None, close_code: str = "", close_note: str = "") -> Any:
        params = {}
        if close_code: params["close_code"] = close_code
        if close_note: params["close_note"] = close_note
        return await self.post(f"/invoices/{id}/settopaid", api_key, params=params or None)

    async def invoices_settounpaid(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/invoices/{id}/settounpaid", api_key)

    async def invoices_get_payments(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/invoices/{id}/payments", api_key, params=params), "payment_line", include_all_fields)

    async def invoices_add_payment(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.post(f"/invoices/{id}/payments", api_key, json=payload), "payment_line", include_all_fields)

    async def invoices_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        return _project(await self.get(f"/invoices/{id}/contacts", api_key, params=params), "contact", include_all_fields)

    async def invoices_add_contact(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None) -> Any:
        return await self.post(f"/invoices/{id}/contacts", api_key, json=payload)

    async def invoices_delete_contact(self, id: int, contactid: int, type: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/invoices/{id}/contact/{contactid}/{type}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def invoices_get_discount(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.get(f"/invoices/{id}/discount", api_key), "discount", include_all_fields)

    async def invoices_use_discount(self, id: int, discountid: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/invoices/{id}/usediscount/{discountid}", api_key)

    async def invoices_mark_as_credit_available(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/invoices/{id}/markAsCreditAvailable", api_key)

    # ============================================================
    # Payments
    # ============================================================
    async def payments_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/paiements/", api_key, params=params), "payment_line", include_all_fields)

    async def payments_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/paiements/{id}", api_key)
        return _project(data, "payment_line", include_all_fields)

    async def payments_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/paiements/", api_key, json=payload), "payment_line", include_all_fields)

    async def payments_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/paiements/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Bank Accounts
    # ============================================================
    async def bankaccounts_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, category: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if category: params["category"] = category
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/bankaccounts/", api_key, params=params), "bank_account", include_all_fields)

    async def bankaccounts_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/bankaccounts/{id}", api_key)
        return _project(data, "bank_account", include_all_fields)

    async def bankaccounts_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/bankaccounts/", api_key, json=payload), "bank_account", include_all_fields)

    async def bankaccounts_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/bankaccounts/{id}", api_key, json=payload), "bank_account", include_all_fields)

    async def bankaccounts_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/bankaccounts/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def bankaccounts_transfer(self, payload: dict[str, Any], api_key: Optional[str] = None) -> Any:
        return await self.post("/bankaccounts/transfer", api_key, json=payload)

    async def bankaccounts_get_lines(self, id: int, api_key: Optional[str] = None, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get(f"/bankaccounts/{id}/lines", api_key, params=params), "bank_line", include_all_fields)

    async def bankaccounts_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        p = dict(payload)
        if "date" in p and isinstance(p["date"], str) and "T" in p["date"]:
            p["date"] = _to_timestamp(p["date"])
        return _project(await self.post(f"/bankaccounts/{id}/lines", api_key, json=p), "bank_line", include_all_fields)

    async def bankaccounts_get_line(self, line_id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.get(f"/bankaccounts/lines/{line_id}", api_key), "bank_line", include_all_fields)

    async def bankaccounts_update_line(self, id: int, line_id: int, label: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        payload = {"label": label}
        return _project(await self.put(f"/bankaccounts/{id}/lines/{line_id}", api_key, json=payload), "bank_line", include_all_fields)

    async def bankaccounts_delete_line(self, id: int, line_id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/bankaccounts/{id}/lines/{line_id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def bankaccounts_get_balance(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.get(f"/bankaccounts/{id}/balance", api_key)

    # ============================================================
    # Supplier Orders
    # ============================================================
    async def supplier_orders_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", product_ids: str = "", status: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if product_ids: params["product_ids"] = product_ids
        if status: params["status"] = status
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/supplierorders/", api_key, params=params), "supplier_order", include_all_fields)

    async def supplier_orders_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/supplierorders/{id}", api_key)
        return _project(data, "supplier_order", include_all_fields)

    async def supplier_orders_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/supplierorders/", api_key, json=payload), "supplier_order", include_all_fields)

    async def supplier_orders_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/supplierorders/{id}", api_key, json=payload), "supplier_order", include_all_fields)

    async def supplier_orders_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/supplierorders/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def supplier_orders_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/supplierorders/{id}/lines", api_key, json=payload), "line", include_all_fields)

    async def supplier_orders_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        params["source"] = "external"
        data = await self.get(f"/supplierorders/{id}/contacts", api_key, params=params)
        return _project(_filter_fields(data, COMMON_FIELDS["contact"]), "contact", include_all_fields)

    async def supplier_orders_add_contact(self, id: int, contactid: int, type: str, source: str, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/supplierorders/{id}/contact/{contactid}/{type}/{source}", api_key)

    async def supplier_orders_delete_contact(self, id: int, contactid: int, type: str, source: str, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/supplierorders/{id}/contact/{contactid}/{type}/{source}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def supplier_orders_validate(self, id: int, api_key: Optional[str] = None, idwarehouse: int = 0, notrigger: int = 0) -> Any:
        params = {}
        if idwarehouse: params["idwarehouse"] = idwarehouse
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/supplierorders/{id}/validate", api_key, params=params or None)

    async def supplier_orders_approve(self, id: int, api_key: Optional[str] = None, idwarehouse: int = 0, secondlevel: int = 0) -> Any:
        params = {}
        if idwarehouse: params["idwarehouse"] = idwarehouse
        if secondlevel: params["secondlevel"] = secondlevel
        return await self.post(f"/supplierorders/{id}/approve", api_key, params=params or None)

    async def supplier_orders_receive(self, id: int, api_key: Optional[str] = None, closeopenorder: int = 0, comment: str = "", lines: Any = None, include_all_fields: bool = False) -> Any:
        body = {}
        if closeopenorder: body["closeopenorder"] = closeopenorder
        if comment: body["comment"] = comment
        if lines is not None:
            if isinstance(lines, list):
                body["lines"] = [l.model_dump() if hasattr(l, "model_dump") else l for l in lines]
            else:
                body["lines"] = json.loads(lines) if isinstance(lines, str) else lines
        return _project(await self.post(f"/supplierorders/{id}/receive", api_key, json=body if body else None), "supplier_order", include_all_fields)

    # ============================================================
    # Supplier Invoices
    # ============================================================
    async def supplier_invoices_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", status: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if status: params["status"] = status
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/supplierinvoices/", api_key, params=params), "supplier_invoice", include_all_fields)

    async def supplier_invoices_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/supplierinvoices/{id}", api_key)
        return _project(data, "supplier_invoice", include_all_fields)

    async def supplier_invoices_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/supplierinvoices/", api_key, json=payload), "supplier_invoice", include_all_fields)

    async def supplier_invoices_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/supplierinvoices/{id}", api_key, json=payload), "supplier_invoice", include_all_fields)

    async def supplier_invoices_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/supplierinvoices/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def supplier_invoices_get_lines(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/supplierinvoices/{id}/lines", api_key, params=params), "line", include_all_fields)

    async def supplier_invoices_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/supplierinvoices/{id}/lines", api_key, json=payload), "line", include_all_fields)

    async def supplier_invoices_update_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/supplierinvoices/{id}/lines/{lineid}", api_key, json=payload), "line", include_all_fields)

    async def supplier_invoices_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/supplierinvoices/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def supplier_invoices_validate(self, id: int, api_key: Optional[str] = None, idwarehouse: int = 0, notrigger: int = 0) -> Any:
        params = {}
        if idwarehouse: params["idwarehouse"] = idwarehouse
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/supplierinvoices/{id}/validate", api_key, params=params or None)

    async def supplier_invoices_settopaid(self, id: int, api_key: Optional[str] = None, close_code: str = "", close_note: str = "") -> Any:
        params = {}
        if close_code: params["close_code"] = close_code
        if close_note: params["close_note"] = close_note
        return await self.post(f"/supplierinvoices/{id}/settopaid", api_key, params=params or None)

    async def supplier_invoices_get_payments(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/supplierinvoices/{id}/payments", api_key, params=params), "payment_line", include_all_fields)

    async def supplier_invoices_add_payment(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.post(f"/supplierinvoices/{id}/payments", api_key, json=payload), "payment_line", include_all_fields)

    # ============================================================
    # Supplier Proposals
    # ============================================================
    async def supplier_proposals_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/supplierproposals/", api_key, params=params), "supplier_proposal", include_all_fields)

    async def supplier_proposals_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/supplierproposals/{id}", api_key)
        return _project(data, "supplier_proposal", include_all_fields)

    async def supplier_proposals_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/supplierproposals/", api_key, json=payload), "supplier_proposal", include_all_fields)

    async def supplier_proposals_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/supplierproposals/{id}", api_key, json=payload), "supplier_proposal", include_all_fields)

    async def supplier_proposals_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/supplierproposals/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Contracts
    # ============================================================
    async def contracts_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/contracts/", api_key, params=params), "contract", include_all_fields)

    async def contracts_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/contracts/{id}", api_key)
        return _project(data, "contract", include_all_fields)

    async def contracts_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/contracts/", api_key, json=payload), "contract", include_all_fields)

    async def contracts_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/contracts/{id}", api_key, json=payload), "contract", include_all_fields)

    async def contracts_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/contracts/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def contracts_get_lines(self, id: int, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get(f"/contracts/{id}/lines", api_key, params=params or None), "line", include_all_fields)

    async def contracts_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/contracts/{id}/lines", api_key, json=payload), "line", include_all_fields)

    async def contracts_update_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/contracts/{id}/lines/{lineid}", api_key, json=payload), "line", include_all_fields)

    async def contracts_activate_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.put(f"/contracts/{id}/lines/{lineid}/activate", api_key, json=payload), "line", include_all_fields)

    async def contracts_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/contracts/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def contracts_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/contracts/{id}/validate", api_key, params=params or None)

    async def contracts_close(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/contracts/{id}/close", api_key, params=params or None)

    # ============================================================
    # BOMs
    # ============================================================
    async def boms_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/boms/", api_key, params=params), "bom", include_all_fields)

    async def boms_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/boms/{id}", api_key)
        return _project(data, "bom", include_all_fields)

    async def boms_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/boms/", api_key, json=payload), "bom", include_all_fields)

    async def boms_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/boms/{id}", api_key, json=payload), "bom", include_all_fields)

    async def boms_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/boms/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def boms_get_lines(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/boms/{id}/lines", api_key, params=params), "bom_line", include_all_fields)

    async def boms_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post(f"/boms/{id}/lines", api_key, json=payload), "bom_line", include_all_fields)

    async def boms_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/boms/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # MOs (Manufacturing Orders)
    # ============================================================
    async def mos_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/mos/", api_key, params=params), "mo", include_all_fields)

    async def mos_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/mos/{id}", api_key)
        return _project(data, "mo", include_all_fields)

    async def mos_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/mos/", api_key, json=payload), "mo", include_all_fields)

    async def mos_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/mos/{id}", api_key, json=payload), "mo", include_all_fields)

    async def mos_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/mos/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def mos_produce_and_consume(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None) -> Any:
        return await self.post(f"/mos/{id}/produceandconsume", api_key, json=payload)

    # ============================================================
    # Projects
    # ============================================================
    async def projects_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", category: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if category: params["category"] = category
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/projects/", api_key, params=params), "project", include_all_fields)

    async def projects_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/projects/{id}", api_key)
        return _project(data, "project", include_all_fields)

    async def projects_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/projects/", api_key, json=payload), "project", include_all_fields)

    async def projects_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/projects/{id}", api_key, json=payload), "project", include_all_fields)

    async def projects_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/projects/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def projects_get_tasks(self, id: int, api_key: Optional[str] = None, includetimespent: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if includetimespent: params["includetimespent"] = includetimespent
        return _project(await self.get(f"/projects/{id}/tasks", api_key, params=params), "task", include_all_fields)

    async def projects_get_timespent(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.get(f"/projects/{id}/timespent", api_key), "timespent", include_all_fields)

    async def projects_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/projects/{id}/validate", api_key, params=params or None)

    async def projects_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        return _project(await self.get(f"/projects/{id}/contacts", api_key, params=params), "contact", include_all_fields)

    # ============================================================
    # Tasks
    # ============================================================
    async def tasks_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/tasks/", api_key, params=params), "task", include_all_fields)

    async def tasks_get(self, id: int, api_key: Optional[str] = None, includetimespent: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if includetimespent: params["includetimespent"] = includetimespent
        data = await self.get(f"/tasks/{id}", api_key, params=params or None)
        return _project(data, "task", include_all_fields)

    async def tasks_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/tasks/", api_key, json=payload), "task", include_all_fields)

    async def tasks_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/tasks/{id}", api_key, json=payload), "task", include_all_fields)

    async def tasks_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/tasks/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def tasks_get_timespent(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.get(f"/tasks/{id}/timespent", api_key), "timespent", include_all_fields)

    async def tasks_add_timespent(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.post(f"/tasks/{id}/addtimespent", api_key, json=payload), "timespent", include_all_fields)

    async def tasks_update_timespent(self, id: int, timespent_id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/tasks/{id}/timespent/{timespent_id}", api_key, json=payload), "timespent", include_all_fields)

    async def tasks_delete_timespent(self, id: int, timespent_id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/tasks/{id}/timespent/{timespent_id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def tasks_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        return _project(await self.get(f"/tasks/{id}/contacts", api_key, params=params), "contact", include_all_fields)

    # ============================================================
    # Shipments
    # ============================================================
    async def shipments_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/shipments/", api_key, params=params), "shipment", include_all_fields)

    async def shipments_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/shipments/{id}", api_key)
        return _project(data, "shipment", include_all_fields)

    async def shipments_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/shipments/", api_key, json=payload), "shipment", include_all_fields)

    async def shipments_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/shipments/{id}", api_key, json=payload), "shipment", include_all_fields)

    async def shipments_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/shipments/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def shipments_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/shipments/{id}/validate", api_key, params=params or None)

    async def shipments_close(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/shipments/{id}/close", api_key, params=params or None)

    # ============================================================
    # Receptions
    # ============================================================
    async def receptions_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/receptions/", api_key, params=params), "reception", include_all_fields)

    async def receptions_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/receptions/{id}", api_key)
        return _project(data, "reception", include_all_fields)

    async def receptions_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/receptions/", api_key, json=payload), "reception", include_all_fields)

    async def receptions_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/receptions/{id}", api_key, json=payload), "reception", include_all_fields)

    async def receptions_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/receptions/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def receptions_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/receptions/{id}/validate", api_key, params=params or None)

    async def receptions_close(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/receptions/{id}/close", api_key, params=params or None)

    # ============================================================
    # Interventions
    # ============================================================
    async def interventions_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, thirdparty_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if thirdparty_ids: params["thirdparty_ids"] = thirdparty_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/interventions/", api_key, params=params), "intervention", include_all_fields)

    async def interventions_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/interventions/{id}", api_key)
        return _project(data, "intervention", include_all_fields)

    async def interventions_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/interventions/", api_key, json=payload), "intervention", include_all_fields)

    async def interventions_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/interventions/{id}", api_key, json=payload), "intervention", include_all_fields)

    async def interventions_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/interventions/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def interventions_get_lines(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.get(f"/interventions/{id}/lines", api_key), "line", include_all_fields)

    async def interventions_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        p = dict(payload)
        if "date" in p and isinstance(p["date"], str) and "T" in p["date"]:
            p["date"] = _normalize_datetime(p["date"])
        return _project(await self.post(f"/interventions/{id}/lines", api_key, json=p), "line", include_all_fields)

    async def interventions_update_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/interventions/{id}/lines/{lineid}", api_key, json=payload), "line", include_all_fields)

    async def interventions_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/interventions/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def interventions_settodraft(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/interventions/{id}/settodraft", api_key)

    async def interventions_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/interventions/{id}/validate", api_key, params=params or None)

    async def interventions_close(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/interventions/{id}/close", api_key, params=params or None)

    async def interventions_get_contacts(self, id: int, api_key: Optional[str] = None, type: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if type: params["type"] = type
        return _project(await self.get(f"/interventions/{id}/contacts", api_key, params=params), "contact", include_all_fields)

    # ============================================================
    # Expense Reports
    # ============================================================
    async def expense_reports_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, user_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if user_ids: params["user_ids"] = user_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/expensereports/", api_key, params=params), "expense_report", include_all_fields)

    async def expense_reports_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/expensereports/{id}", api_key)
        return _project(data, "expense_report", include_all_fields)

    async def expense_reports_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/expensereports/", api_key, json=payload), "expense_report", include_all_fields)

    async def expense_reports_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/expensereports/{id}", api_key, json=payload), "expense_report", include_all_fields)

    async def expense_reports_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/expensereports/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def expense_reports_get_lines(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/expensereports/{id}/lines", api_key, params=params), "expense_line", include_all_fields)

    async def expense_reports_create_line(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        p = dict(payload)
        if "date" in p and isinstance(p["date"], str) and "T" in p["date"]:
            p["date"] = _normalize_datetime(p["date"])
        return _project(await self.post(f"/expensereports/{id}/line", api_key, json=p), "expense_line", include_all_fields)

    async def expense_reports_update_line(self, id: int, lineid: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/expensereports/{id}/lines/{lineid}", api_key, json=payload), "expense_line", include_all_fields)

    async def expense_reports_delete_line(self, id: int, lineid: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/expensereports/{id}/lines/{lineid}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def expense_reports_settodraft(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/expensereports/{id}/settodraft", api_key)

    async def expense_reports_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/expensereports/{id}/validate", api_key, params=params or None)

    async def expense_reports_approve(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/expensereports/{id}/approve", api_key, params=params or None)

    async def expense_reports_deny(self, id: int, api_key: Optional[str] = None, details: str = "", notrigger: int = 0) -> Any:
        params = {}
        if details: params["details"] = details
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/expensereports/{id}/deny", api_key, params=params or None)

    async def expense_reports_cancel(self, id: int, api_key: Optional[str] = None, detail: str = "", notrigger: int = 0) -> Any:
        params = {}
        if detail: params["detail"] = detail
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/expensereports/{id}/cancel", api_key, params=params or None)

    # ============================================================
    # Holidays
    # ============================================================
    async def holidays_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, user_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if user_ids: params["user_ids"] = user_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/holidays/", api_key, params=params), "holiday", include_all_fields)

    async def holidays_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/holidays/{id}", api_key)
        return _project(data, "holiday", include_all_fields)

    async def holidays_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/holidays/", api_key, json=payload), "holiday", include_all_fields)

    async def holidays_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/holidays/{id}", api_key, json=payload), "holiday", include_all_fields)

    async def holidays_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/holidays/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def holidays_validate(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/holidays/{id}/validate", api_key, params=params or None)

    async def holidays_approve(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/holidays/{id}/approve", api_key, params=params or None)

    async def holidays_cancel(self, id: int, api_key: Optional[str] = None, notrigger: int = 0) -> Any:
        params = {}
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/holidays/{id}/cancel", api_key, params=params or None)

    async def holidays_refuse(self, id: int, api_key: Optional[str] = None, detail_refuse: str = "", notrigger: int = 0) -> Any:
        params = {}
        if detail_refuse: params["detail_refuse"] = detail_refuse
        if notrigger: params["notrigger"] = notrigger
        return await self.post(f"/holidays/{id}/refuse", api_key, params=params or None)

    # ============================================================
    # Agenda Events
    # ============================================================
    async def agenda_events_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, user_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if user_ids: params["user_ids"] = user_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/agendaevents/", api_key, params=params), "agenda_event", include_all_fields)

    async def agenda_events_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/agendaevents/{id}", api_key)
        return _project(data, "agenda_event", include_all_fields)

    async def agenda_events_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/agendaevents/", api_key, json=payload), "agenda_event", include_all_fields)

    async def agenda_events_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/agendaevents/{id}", api_key, json=payload), "agenda_event", include_all_fields)

    async def agenda_events_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/agendaevents/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Categories
    # ============================================================
    async def categories_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, type: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if type: params["type"] = type
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/categories/", api_key, params=params), "category", include_all_fields)

    async def categories_get(self, id: int, api_key: Optional[str] = None, include_childs: bool = False, include_all_fields: bool = False) -> Any:
        params = {}
        if include_childs: params["include_childs"] = "true"
        data = await self.get(f"/categories/{id}", api_key, params=params or None)
        return _project(data, "category", include_all_fields)

    async def categories_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/categories/", api_key, json=payload), "category", include_all_fields)

    async def categories_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/categories/{id}", api_key, json=payload), "category", include_all_fields)

    async def categories_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/categories/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def categories_get_types(self, api_key: Optional[str] = None) -> Any:
        return await self.get("/categories/types", api_key)

    async def categories_get_for_object(self, type: str, id: int, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        return _project(await self.get(f"/categories/object/{type}/{id}", api_key, params=params or None), "category", include_all_fields)

    async def categories_link_object_by_id(self, id: int, type: str, object_id: int, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/categories/{id}/objects/{type}/{object_id}", api_key)

    async def categories_link_object_by_ref(self, id: int, type: str, object_ref: str, api_key: Optional[str] = None) -> Any:
        return await self.post(f"/categories/{id}/objects/{type}/ref/{object_ref}", api_key)

    async def categories_unlink_object(self, id: int, type: str, object_id: int, api_key: Optional[str] = None) -> Any:
        await self.delete(f"/categories/{id}/objects/{type}/{object_id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Mailings
    # ============================================================
    async def mailings_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/mailings/", api_key, params=params), "mailing", include_all_fields)

    async def mailings_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/mailings/{id}", api_key)
        return _project(data, "mailing", include_all_fields)

    async def mailings_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/mailings/", api_key, json=payload), "mailing", include_all_fields)

    async def mailings_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/mailings/{id}", api_key, json=payload), "mailing", include_all_fields)

    async def mailings_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/mailings/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def mailings_validate(self, id: int, api_key: Optional[str] = None) -> Any:
        return await self.put(f"/mailings/{id}/validate", api_key)

    # ============================================================
    # Multi Currencies
    # ============================================================
    async def multi_currencies_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/multicurrencies/", api_key, params=params), "multi_currency", include_all_fields)

    async def multi_currencies_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/multicurrencies/{id}", api_key)
        return _project(data, "multi_currency", include_all_fields)

    async def multi_currencies_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/multicurrencies/", api_key, json=payload), "multi_currency", include_all_fields)

    async def multi_currencies_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/multicurrencies/{id}", api_key, json=payload), "multi_currency", include_all_fields)

    async def multi_currencies_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/multicurrencies/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def multi_currencies_get_rates(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/multicurrencies/{id}/rates", api_key, params=params), "multi_currency", include_all_fields)

    # ============================================================
    # Tickets
    # ============================================================
    async def tickets_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, socid: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if socid: params["socid"] = socid
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/tickets/", api_key, params=params), "ticket", include_all_fields)

    async def tickets_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/tickets/{id}", api_key)
        return _project(data, "ticket", include_all_fields)

    async def tickets_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/tickets/", api_key, json=payload), "ticket", include_all_fields)

    async def tickets_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/tickets/{id}", api_key, json=payload), "ticket", include_all_fields)

    async def tickets_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/tickets/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def tickets_create_message(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        return await self.post("/tickets/newMessage/", api_key, json=payload)

    async def tickets_add_contact(self, id: int, contactid: int, type: str, source: str = "external", notrigger: int = 0, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        return await self.post(f"/tickets/{id}/contact/{contactid}/{type}?source={source}&notrigger={notrigger}", api_key)

    async def tickets_delete_contact(self, id: int, contactid: int, type: str, source: str = "external", api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/tickets/{id}/contact/{contactid}/{type}?source={source}", api_key)
        return {"success": {"code": 200, "message": "Ticket contact deleted"}}

    # ============================================================
    # Workstations
    # ============================================================
    async def workstations_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/workstations/", api_key, params=params), "workstation", include_all_fields)

    async def workstations_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        data = await self.get(f"/workstations/{id}", api_key)
        return _project(data, "workstation", include_all_fields)

    async def workstations_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/workstations/", api_key, json=payload), "workstation", include_all_fields)

    async def workstations_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/workstations/{id}", api_key, json=payload), "workstation", include_all_fields)

    async def workstations_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/workstations/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Object Links
    # ============================================================
    async def object_links_get(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        return _project(await self.get(f"/objectlinks/{id}", api_key), "object_link", include_all_fields)

    async def object_links_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/objectlinks/", api_key, json=payload), "object_link", include_all_fields)

    async def object_links_get_by_values(self, api_key: Optional[str] = None, fk_source: int = 0, sourcetype: str = "", fk_target: int = 0, targettype: str = "", relationtype: str = "", include_all_fields: bool = False) -> Any:
        params = {}
        if fk_source: params["fk_source"] = fk_source
        if sourcetype: params["sourcetype"] = sourcetype
        if fk_target: params["fk_target"] = fk_target
        if targettype: params["targettype"] = targettype
        if relationtype: params["relationtype"] = relationtype
        return _project(await self.get("/objectlinks/", api_key, params=params or None), "object_link", include_all_fields)

    async def object_links_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/objectlinks/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Users
    # ============================================================
    async def users_list(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, user_ids: str = "", category: int = 0, sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if user_ids: params["user_ids"] = user_ids
        if category: params["category"] = category
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/users/", api_key, params=params), "user", include_all_fields)

    async def users_get(self, id: int, api_key: Optional[str] = None, includepermissions: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if includepermissions: params["includepermissions"] = includepermissions
        data = await self.get(f"/users/{id}", api_key, params=params or None)
        return _project(data, "user", include_all_fields)

    async def users_get_by_login(self, login: str, api_key: Optional[str] = None, includepermissions: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if includepermissions: params["includepermissions"] = includepermissions
        data = await self.get(f"/users/login/{login}", api_key, params=params or None)
        return _project(data, "user", include_all_fields)

    async def users_get_by_email(self, email: str, api_key: Optional[str] = None, includepermissions: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if includepermissions: params["includepermissions"] = includepermissions
        data = await self.get(f"/users/email/{email}", api_key, params=params or None)
        return _project(data, "user", include_all_fields)

    async def users_get_info(self, api_key: Optional[str] = None, includepermissions: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if includepermissions: params["includepermissions"] = includepermissions
        return _project(await self.get("/users/info", api_key, params=params or None), "user", include_all_fields)

    async def users_list_groups(self, api_key: Optional[str] = None, sortfield: str = "", sortorder: str = "ASC", limit: int = 100, page: int = 0, group_ids: str = "", sqlfilters: str = "", include_all_fields: bool = False) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder != "ASC": params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if group_ids: params["group_ids"] = group_ids
        if sqlfilters: params["sqlfilters"] = sqlfilters
        return _project(await self.get("/users/groups", api_key, params=params), "group", include_all_fields)

    async def users_get_group(self, group: int, api_key: Optional[str] = None, load_members: int = 0, includepermissions: int = 0, include_all_fields: bool = False) -> Any:
        params = {}
        if load_members: params["load_members"] = load_members
        if includepermissions: params["includepermissions"] = includepermissions
        data = await self.get(f"/users/groups/{group}", api_key, params=params or None)
        return _project(data, "group", include_all_fields)

    async def groups_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/users/groups", api_key, json=payload), "group", include_all_fields)

    async def groups_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/users/groups/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    async def users_get_user_groups(self, id: int, api_key: Optional[str] = None, include_all_fields: bool = False) -> Any:
        params = {}
        return _project(await self.get(f"/users/{id}/groups", api_key, params=params), "group", include_all_fields)

    async def users_create(self, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.post("/users/", api_key, json=payload), "user", include_all_fields)

    async def users_update(self, id: int, payload: dict[str, Any], api_key: Optional[str] = None, **kwargs: Any) -> Any:
        include_all_fields = kwargs.pop("include_all_fields", False)
        return _project(await self.put(f"/users/{id}", api_key, json=payload), "user", include_all_fields)

    async def users_delete(self, id: int, api_key: Optional[str] = None, **kwargs: Any) -> Any:
        await self.delete(f"/users/{id}", api_key)
        return {"success": {"code": 200, "message": "Resource deleted"}}
    # ============================================================
    # Reference Data Discovery (dictionary lookups)
    # ============================================================
    async def payment_types_list(self, api_key: Optional[str] = None, active: int = 1, sortfield: str = "code", sortorder: str = "ASC", limit: int = 100, page: int = 0) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder: params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if active: params["active"] = active
        return await self.get("/setup/dictionary/payment_types", api_key, params=params)

    async def expense_types_list(self, api_key: Optional[str] = None, active: int = 1, sortfield: str = "code", sortorder: str = "ASC", limit: int = 100, page: int = 0) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder: params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if active: params["active"] = active
        return await self.get("/setup/dictionary/expensereport_types", api_key, params=params)

    async def holiday_types_list(self, api_key: Optional[str] = None, active: int = 1, sortfield: str = "sortorder", sortorder: str = "ASC", limit: int = 100, page: int = 0) -> Any:
        _validate_pagination(limit, page)
        params = {}
        if sortfield: params["sortfield"] = sortfield
        if sortorder: params["sortorder"] = sortorder
        if limit != 100: params["limit"] = limit
        if page != 0: params["page"] = page
        if active: params["active"] = active
        return await self.get("/setup/dictionary/holiday_types", api_key, params=params)
