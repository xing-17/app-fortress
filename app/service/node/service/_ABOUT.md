# service/node/service

The **server side of a node**. It answers three kinds of questions from callers:

1. **Catalog**: what does this node hold? (sources, datasets, assetfiles, quality, definitions, runs)
2. **Query**: run one SELECT over the node's data, through the [DRA](../dra/_ABOUT.md) engine.
3. **Run**: start a run of a dataset in the background and follow its record.

Callers never read the data files; they ask the node, which owns the data and the access. Hosts normally reach it through a `NodeClient` (see [../client/_ABOUT.md](../client/_ABOUT.md)).

| File | Content |
|---|---|
| `service.py` | `NodeService`, the logic: catalog answers, dataset runs, manifest refresh, DRA session management, query |
| `mounts.py` | `dataset_mount`: how the DRA engine reads the origin tier of a dataset of a vault |
| `http.py` | `NodeHttp`, a thin Starlette mapping of `NodeService`; `create_app`, `serve` |
| `errors.py` | Node exceptions (`NodeSourceNotFoundError`, `NodeDatasetNotFoundError`, `NodeRunNotFoundError`, `NodeBusyError`, `NodeBadRequestError`, ...) |
| `tests/` | Unit tests |

## Components

```
HTTP request
    │
    ▼
BearerAuthMiddleware ──► Principal (who is calling)
    │
    ▼
NodeHttp  (routes, parameter parsing, exception ─► status code)
    │
    ▼
NodeService
    ├── catalog ──► Vault ─► BaseSource ─► BaseDataset ─► protocol files (definitions / health / runs / events)
    ├── run     ──► per-source thread pool ─► BaseDataset.run (background)
    ├── manifest ─► write_manifest(vault) at start and every `manifest_interval_seconds`
    └── query   ──► DRAPool ─► DRASession (DuckDB)
```

- **`NodeService`** has no HTTP knowledge. It can be used in-process (`LocalNodeClient`) or behind `NodeHttp`.
- **`NodeHttp`** holds no logic: it parses `since` / `until`, calls the service, and maps exceptions to status codes (`404` unknown source/dataset/run, `400` bad request or rejected/failed query, `408` query timeout, `503` all sessions busy or a run limit reached, `500` anything else with no detail in the body).
- **Auth** is done before any route except `GET /health`; the resulting `Principal` is passed to `query`.

## Catalog path (no DRA)

`NodeService(setting, vaults, machine=None, node="centre")` serves the vaults it is given. A node names a source once: two vaults that both hold a source of the same name are refused at construction, so `<source>.<dataset>` is unique on a node (the vault of a source is in its `vault` field).

`list_sources`, `get_source`, `list_datasets`, `get_dataset`, `list_assetfiles`, `list_qualities`, `list_definitions` are answered from the declared sources and the metadata files of the protocol, the DRA engine is not involved, so these never use a session and never hit the session limit.

- `list_assetfiles` lists the data files of the origin tier; `modified_at` is the start of the run that wrote the file (epoch seconds), which `since` / `until` filter on, so a window reads no file.
- `list_qualities` pairs each data file with its health file shaped as a quality report (`height`, `width`, `complete_rows`, `duplicate_rows`, per column `null_rate`, `is_all_null`, `is_constant`, `is_unique`), `quality` is `None` when the file has no health.
- `list_definitions` lists the versions of the definition of a dataset, oldest first, with `is_current`. The partitions of a version are those of the files written by runs from that version on until the next one, taken from the file names alone.

`list_runs(source, dataset, status=None, limit=None)` returns the run records of a dataset, newest first (HTTP: `GET /internal/datasets/{source}/{dataset}/runs[?status=&limit=]`). `status` must be running, success or failed and `limit` at least 1, else `400`. A record has `id`, `status`, `owner`, `mode`, `assetfile_count`, `height` (rows written), `error` (cut to 500 characters), `started_at`, `finished_at` (ISO 8601 UTC) and `duration`. The run months are found from one listing of the `runs/` folder, so an old run is found however long ago it was.

`get_dataset_run(source, dataset, id)` returns one record in the same shape plus its `events` (`partition`, `ts`, `level`, `code`, `message`) (HTTP: `GET /internal/datasets/{source}/{dataset}/runs/{id}`), `NodeRunNotFoundError` (`404`) when the dataset has no such run, a malformed id has none either.

## Manifest

On `start` and then every `setting.manifest_interval_seconds` (0: only at start) the node writes `manifest.json` at the root of every vault (`refresh_manifests()`, see `app/resource/vault/manifest.py`). It is a cache of what the paths say, one flat row per dataset, and a vault that cannot be written is logged and tried again later, it never fails the node.

## Run path (background)

`submit_dataset_run(source, dataset, params=None)` starts a run and returns its running record at once; the run itself goes on in a thread. HTTP: `POST /internal/datasets/{source}/{dataset}/runs` with body `{"params": {...}}` (or no body), answered `202`. The caller polls `get_dataset_run` until the status is `success` or `failed`.

| Step | What |
|---|---|
| 1. Check | `params` must be an object, source and dataset must exist, else `NodeBadRequestError` (`400`) / not found (`404`). |
| 2. Reserve | Under one lock: the same dataset is never run twice at once, a source runs at most `source.max_threads` datasets, the node at most `setting.max_threads` sources. Over any limit: `NodeBusyError` (`503`), nothing is queued and no record is written. |
| 3. Record | A new `Run` is created and `asset_write().start_run(run, owner, mode)` writes the running record before the thread starts, so the returned id is pollable immediately. The run starts it again, a redrive of the same id replaces the record. |
| 4. Execute | One `ThreadPoolExecutor` per source (`max_workers=source.max_threads`) runs `dataset.run(params, run)`. A failure outside the run steps marks the record failed (`_fail_quietly`). The slot is released when the thread ends. |

On `start` the node fails the running records of its own name that an earlier process left behind (`dataset.fail_interrupted()`, matched by owner, so keep the node name stable; only the datasets whose owner is the node). Nothing else calls it: a compute never does. On `stop` it waits for the runs in flight; a submit after that is refused because the node is not running.

## Machine path

`list_machine_snapshots(hours=None)` answers from the `MachineService` the node owns (it starts and stops with the node). That service samples cpu, memory, swap, disk, network and the node process every `interval_seconds` (60) and keeps `retention_hours` (12) of snapshots in memory, both in `MachineServiceSetting`. `hours=None` returns everything kept, otherwise the last `hours`; the HTTP route is `GET /internal/machine/snapshots[?hours=]`.

## Query path (with DRA)

`NodeService` is the only owner of DRA on the node. It supplies what DRA needs and leaves the rest to DRA.

| Step | Who | What |
|---|---|---|
| 1. Mounts | `NodeService._mounts` | Every dataset becomes a `DRAMount` named `<source>.<dataset>` (from `dataset_mount(vault, dataset)`): the files of all partitions of the origin tier, the scope is the `partitions/` folder alone. Rows also carry `_frts_run_id` and `_frts_run_datetime`. No file is listed here; a dataset without files fails with `cannot mount` when a statement names it. |
| 2. Pool | `NodeService.__init__` | Builds `DRAPool` with `_build_session` as factory, `setting.dra.max_sessions`, `max_session_idle_seconds`, and `_log_session_closed` as `on_close`. |
| 3. Session build | `NodeService._build_session` | `setting.dra` is validated into `DRALimits`; a `DRASession(mounts, limits)` is created. The set of datasets is fixed at this point, their views are created later, on first use. |
| 4. Lease | `NodeService.query` | `pool.lease(caller.name)`: one session per principal, built on first use outside the pool lock. Over capacity, the least recently used idle session is evicted once the new one is built; if all are busy, `DRABusyError`. |
| 5. Credential refresh | `NodeService._refresh_session` | Inside the lease, if the session holds secrets and `refresh_interval_seconds` has passed, mounts are re-resolved and `session.refresh(mounts)` replaces the credentials without a rebuild. Any non-DRA failure becomes `DRARefreshError` carrying only the exception type, never the secret. |
| 6. Execute | `DRASession.query` | `DRAGuard` checks one SELECT, the locked DuckDB runs it under `DRALimits` (timeout, rows, size, memory). Returns `DRADataResult`, possibly `truncated`. |
| 7. Log | `NodeService.query` | `DRAError` is logged as a warning (error type only) and re-raised; success is logged with `rows` and `elapsed_ms`. SQL is cut to 500 characters in the log. |

Other lifecycle links to the pool:

- `health()` merges `pool.stats()` (`sessions`, `busy_sessions`) into the service health.
- `reset_sessions()` calls `pool.reset()`: idle sessions closed, busy ones retired. `_stop` calls it, and it can be used after data or setting changes so the next query builds a new session with fresh mounts.

### Error flow

`DRARejectedError`, `DRAQueryError`, `DRAQueryTimeoutError` and `DRABusyError` pass through `NodeService` unchanged and `NodeHttp` maps them to `400`, `400`, `408`, `503`. Other `DRAError` subclasses (e.g. `DRARefreshError`) and unexpected exceptions become `500`; the body carries no detail and `NodeHttp` logs them.

`POST /internal/query` reads the body (max 1 MB, `413` above), requires `{"sql": "..."}`, and runs `NodeService.query` in the thread pool because DuckDB blocks.

## Constraints

- **The service must be running.** Every public method calls `_require_running`; otherwise `RuntimeError`.
- **Mounts are fixed per session.** A new dataset or assetfile appears only after `reset_sessions()` or session eviction.
- **A submit never blocks and never queues.** It returns the running record or is refused with `NodeBusyError`; the caller decides whether to retry.
- **A run is not cancellable** from the node API; `stop` waits for it.
- **Isolation is per principal**, not per request: concurrent calls from the same caller share one session.
- **Do not bypass the pool.** Never create a `DRASession` outside `NodeService`; identity, pooling, refresh and logging live here.
- **Keep the client timeout above `dra.timeout_seconds`**, so a slow query gets a `408` instead of a client-side cut.
- **No secrets in logs or errors.**

## Usage

```python
from app.service.node.service.http import serve

# Starts the service, serves over HTTP, stops the service on exit
serve(service, auth)
```

In tests or in-process, call `NodeService` directly:

```python
service.start()
service.list_datasets("market")
res = service.query(principal, "SELECT count(*) FROM market.daily_prices")
run = service.submit_dataset_run("market", "daily_prices", {"date": "2024-01-01"})
service.get_dataset_run("market", "daily_prices", run["id"])  # status: running, then success or failed
service.stop()
```

`market.daily_prices` is illustrative; use the names returned by `list_datasets()`.
