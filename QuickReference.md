# Quick Reference — Dolibarr MCP Server

Fast, secret-free operational notes for maintaining and sandboxing this server.

## Durable Facts

- **Backend:** Dolibarr REST API at `${DOLIBARR_BASE_URL}/api/index.php`. The MCP
  client builds the `/api/index.php` prefix internally; set `DOLIBARR_BASE_URL`
  to the Dolibarr origin (for example `http://dolibarr-app`), not to the API path.
- **Auth:** MCP callers send `Authorization: Bearer <DOLIBARR_API_KEY>`; the
  client forwards it as `Authorization: Bearer <DOLIBARR_API_KEY>` to Dolibarr.
  Mint the key with `POST /api/index.php/login` (requires
  `API_ENABLE_LOGIN_API=1` in `llx_const`) or use the user card's API key.
- **Tools:** 301 MCP tools in `src/main.py`; projection is applied post-response
  in `src/client.py` using `COMMON_FIELDS` and `_project()`.
- **Gates:** aggregate lists use `include_all_fields if ALLOW_ALL_AGGREGATE else
  False`; every mutating tool hardcodes `include_all_fields=ALLOW_ALL_AGGREGATE`
  when it projects a response and does not expose the parameter.
  `include_all_fields` docstring/schema text is exactly
  `Default False (common fields only). Set True for all fields.`
- **Dates:** ISO 8601 datetimes require an explicit offset (e.g.
  `2026-06-22T15:00:00-04:00`); naive datetimes are rejected. Date-only
  parameters accept `YYYY-MM-DD`. Backend storage uses UTC
  `YYYY-MM-DD HH:MM:SS`. The backend stack timezone is UTC; naive backend
  timestamps are normalized as UTC and returned as ISO 8601 with an explicit
  offset.
- **Public URL:** `DOLIBARR_PUBLIC_URL` defaults to `DOLIBARR_BASE_URL`; emitted
  URLs use the public origin and `status_get` reports the effective origin.
- **Dolibarr quirks:** Dolibarr `ref`/`ref_supplier` uniqueness is enforced per
  third party for supplier invoices; draft supplier invoices cannot coexist
  without unique `ref_supplier`. Supplier invoice lines use `description` and
  `pu_ht` (not `desc`/`subprice`). Category `type` is numeric on create. Repeat
  deletes generally return 404/not-found. Category links require a category of
  the matching type. Workstation and ticket endpoints require the backend
  hotfixes documented in `BackendMods.md`.
- **BackendMods.md:** contains required Dolibarr backend hotfixes for PHP 8
  Restler validation, users delete check, warehouse access check, thirdparty
  representatives, workstations CRUD, interventions getLines, supplier proposal
  update, ticket contact routes, and ticket delete `is_dir()`. Apply these to a
  disposable backend container before running the suites.

## Disposable Dev Stack

Bring up a task-scoped stack on the dind daemon (`DOCKER_HOST`) using
`mariadb:11` and `dolibarr/dolibarr:latest` (pin image digest from the pull).
Use generated secrets only in a mode-600 env file outside the repo.

```bash
# 1) Network, labelled volumes, DB and Dolibarr app
#    DOLI_ENABLE_MODULES: Api,Societe,Product,ProductBatch,Service,Fournisseur,
#    Commande,Facture,Propale,SupplierOrder,SupplierInvoice,SupplierProposal,
#    Expedition,Reception,Stock,Banque,Contrat,Bom,Mrp,Projet,Ficheinter,
#    ExpenseReport,Holiday,Agenda,Categorie,Mailing,MultiCurrency,Ticket,
#    Workstation,KnowledgeManagement
# 2) Start mariadb:11 (database dolidb, user dolibarr) and dolibarr/dolibarr:latest
#    with DOLI_DB_*, DOLI_ADMIN_LOGIN/PASSWORD, DOLI_URL_ROOT, DOLI_ENABLE_MODULES,
#    and a labelled documents volume.
# 3) Wait for /var/www/documents/install.lock, then apply the BackendMods.md
#    hotfixes to /var/www/html in the app container and chown -R www-data
#    /var/www/documents.
# 4) Enable login API and workstation + expense-report rights:
#    INSERT INTO llx_const ... API_ENABLE_LOGIN_API=1;
#    INSERT INTO llx_user_rights (entity,fk_user,fk_id) SELECT 1,1,r.id
#      FROM llx_rights_def r WHERE r.module IN ('workstation','expensereport')
#      AND NOT EXISTS (...);
# 5) Mint admin key from inside the task network:
#    POST http://<app>/api/index.php/login with admin login/password.
```

Build and run the MCP server on the task network with `DOLIBARR_BASE_URL` set to
the internal app origin and `DOLIBARR_PUBLIC_URL` to a client-facing origin.

## Build & Run Tests

```bash
docker build -t dolibarr-mcp:<task> /repos/dolibarr-mcp
docker run -d --name <mcp-container> --network <net> \
  -e DOLIBARR_BASE_URL="http://<app-container>" \
  -e DOLIBARR_PUBLIC_URL="http://public.dolibarr.local" \
  -e MCP_SERVER_PORT=8433 dolibarr-mcp:<task>

docker exec <mcp-container> env API_KEY="$API_KEY" \
  MCP_URL="http://<mcp-container>:8433/mcp" python -m src.test_runner

docker exec <mcp-container> env API_KEY="$API_KEY" \
  MCP_URL="http://<mcp-container>:8433/mcp" \
  DOLIBARR_BASE_URL="http://<app-container>" \
  DOLIBARR_PUBLIC_URL="http://public.dolibarr.local" \
  DOLI_ADMIN_LOGIN=admin DOLI_ADMIN_PASSWORD="$ADMIN_PASSWORD" \
  python -m src.audit.runner --all \
  --report /tmp/dolibarr-audit.md --json /tmp/dolibarr-audit.json

docker exec <mcp-container> python -m src.audit.runner --l0
docker exec <mcp-container> python -m src.audit.selftest

# Aggregate-gate true mode: recreate MCP with -e ALLOW_ALL_AGGREGATE=true and
# pass ALLOW_ALL_AGGREGATE=true to the audit.
# PUBLIC_URL fallback: omit DOLIBARR_PUBLIC_URL on MCP and test env.
```

## Teardown

Remove all task-labelled containers, network, volumes, images, and the
per-task env file, then verify all four label filters are empty:

```bash
docker ps -aq --filter "label=mcpdev.task=${TASK_ID}" | xargs -r docker rm -f
docker network rm "$NET" 2>/dev/null || true
docker volume ls -q --filter "label=mcpdev.task=${TASK_ID}" | xargs -r docker volume rm 2>/dev/null || true
docker images -q --filter "label=mcpdev.task=${TASK_ID}" | xargs -r docker rmi 2>/dev/null || true
rm -f "${HOME}/.mcpdev/${TASK_ID}/sandbox.env"
```

## Files

- `src/main.py` — FastMCP entry point, models, 301 tools.
- `src/client.py` — authenticated client, projection, date validation, public URL.
- `src/test_runner.py` — flat 576-test smoke runner.
- `src/audit/` — semantic audit suite (`runner`, `harness`, `backend`, contracts,
  `report`, `mcp_client`, `expect`, `selftest`).
- `BackendMods.md` — Dolibarr backend hotfix procedure.
