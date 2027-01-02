"""Datetime, date-only and duration handling contracts (Section 3I)."""

from __future__ import annotations

from ..expect import as_dict, first_id, is_iso_datetime, require
from ..harness import Scenario, scenario


@scenario("dates", "datetime_date_only", [])
def dates_contract(sc: Scenario) -> None:
    fixture = sc.fixture
    # Datetime class: accept offset and Z, reject naive and space-separated.
    accepted = sc.call("datetime offset accepted", "agenda_events_create", {
        "type_code": "AC_OTH",
        "datep": "2026-06-22T15:00:00-04:00",
        "label": fixture("datetime-offset"),
    })
    event_id = first_id(accepted)
    sc.own_ref("agenda_event", "", event_id)
    sc.cleanup("agenda_events_delete", {"id": event_id})
    fetched = sc.call("datetime returned shape", "agenda_events_get",
                      {"id": int(event_id), "include_all_fields": True})
    value = as_dict(fetched).get("datep")
    require(is_iso_datetime(value),
            f"agenda_event datep must be ISO 8601 with offset, got {value!r}")
    sc.run.record("dates", "datetime_date_only", "datetime returned ISO offset",
                  "agenda_events_get", "PASS", f"datep={value}")

    zed = sc.call("datetime Z accepted", "agenda_events_create", {
        "type_code": "AC_OTH",
        "datep": "2026-06-22T15:00:00Z",
        "label": fixture("datetime-z"),
    })
    zed_id = first_id(zed)
    sc.own_ref("agenda_event", "", zed_id)
    sc.cleanup("agenda_events_delete", {"id": zed_id})

    sc.expect_error("datetime naive rejected", "agenda_events_create", {
        "type_code": "AC_OTH",
        "datep": "2026-06-22T15:00:00",
        "label": fixture("naive"),
    }, contains=("timezone", "offset", "iso 8601", "invalid datetime"))
    sc.expect_error("datetime space-separated rejected", "agenda_events_create", {
        "type_code": "AC_OTH",
        "datep": "2026-06-22 15:00:00",
        "label": fixture("space"),
    }, contains=("timezone", "offset", "iso 8601", "invalid datetime"))

    # Date-only class on payments_create datepaye.
    tp_call = sc.call("date-only thirdparty", "thirdparties_create", {
        "name": fixture("date-tp"),
        "client": "yes",
        "fournisseur": "yes",
    })
    tp_id = first_id(tp_call)
    sc.own_ref("thirdparty", "", tp_id)
    sc.cleanup("thirdparties_delete", {"id": tp_id})

    ba_call = sc.call("date-only bankaccount", "bankaccounts_create", {
        "ref": f"MCPAudit-{sc.run.run_id}-",
        "label": fixture("date-bank"),
        "type": 0,
        "currency_code": "EUR",
        "account_number": "FR7630001007941234567890185",
        "country_id": 1,
    })
    ba_id = first_id(ba_call)
    sc.own_ref("bank_account", "", ba_id)
    sc.cleanup("bankaccounts_delete", {"id": ba_id})

    pay = sc.call("date-only accepted", "payments_create", {
        "datepaye": "2026-06-22",
        "paymentid": 2,
        "amount": 10.0,
        "accountid": int(ba_id),
        "socid": int(tp_id),
    })
    pay_data = as_dict(pay)
    pay_id = str(pay_data.get("id") or "")
    placeholder_id = str(pay_data.get("_placeholder_invoice_id") or "")
    if placeholder_id:
        sc.own_ref("invoice", "", placeholder_id)
        sc.cleanup("invoices_delete", {"id": int(float(placeholder_id))})
    if pay_id:
        sc.own_ref("payment_line", "", pay_id)
        sc.cleanup("payments_delete", {"id": int(float(pay_id))})

    sc.expect_error("date-only datetime rejected", "payments_create", {
        "datepaye": "2026-06-22T15:00:00-04:00",
        "paymentid": 2,
        "amount": 10.0,
        "accountid": int(ba_id),
        "socid": int(tp_id),
    }, contains=("date-only", "2026-06-22", "invalid date"))
    sc.expect_error("date-only Z rejected", "payments_create", {
        "datepaye": "2026-06-22Z",
        "paymentid": 2,
        "amount": 10.0,
        "accountid": int(ba_id),
        "socid": int(tp_id),
    }, contains=("date-only", "2026-06-22", "invalid date"))
    sc.expect_error("date-only epoch rejected", "payments_create", {
        "datepaye": "1798844015",
        "paymentid": 2,
        "amount": 10.0,
        "accountid": int(ba_id),
        "socid": int(tp_id),
    }, contains=("date-only", "2026-06-22", "invalid date"))

    sc.skip("duration class", "payments_create",
            "Dolibarr API exposes no ISO 8601 duration field")
