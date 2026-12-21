**English** | [中文](README.zh-CN.md)

# Fortress

A unified console for managing and interacting with global data assets, metadata and compute.

- Manages datasets under data sources: fetching and writing parquet files into a **vault** (a data lake) together with their definitions, runs, events and health, all as plain files under a path protocol (see [Vault layout](#vault-layout)).
- Works as a library (write, compact, run in a compute such as FC, Lambda or Glue) and as a server (query and services on top of it).
- Exposes an HTTP interface through a **Node**: query datasets, submit runs, execute read-only SQL.
- Optionally fronts the Node with an **MCP Host** (for ChatGPT/Codex etc.) and a **Web Host** (browser console).

## Layout

```
app/
  cline.py          CLI entry point (the `fortress` command)
  entrypoint/       Handlers invoked by a compute (FC, Lambda, Glue): run_dataset / compact_dataset / run_datasets / compact_datasets
  protocol/         Fortress Lake Protocol: paths, runs, metadata, asset read/write/compact (self-contained)
  resource/         Resource layer: identity / vault / source(+dataset) / compute / accessory / _client
  service/          Service layer: machine / node / mcphost / webhost
  setting/          Pydantic setting models (schema of system.yaml / services.yaml)
  internal/         Infrastructure (logging, utilities, ...)
settings/           Setting files (system.yaml, services.yaml, .env; gitignored)
local/              Runtime data: .logs (service logs), vault, provision (gitignored)
deploy/             Server (systemd) and macOS menu bar deployment scripts
docs/               Design docs (auth / cluster / deploy / network / node)
```

## Setup

### 1. Environment

Requires Python 3.11 or 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
make env       # install uv if missing, create/sync .venv (Python 3.12)
source .venv/bin/activate   # or prefix commands with `uv run`
```

### 2. Install dependencies

```bash
make install   # uv sync --frozen --all-extras (uses uv.lock)
uv sync --extra dev   # or only the extras you need
```

Optional extras:

| extra | contents |
|---|---|
| `p_aws` | AWS Identity / S3 Vault / Lambda / Glue (boto3) |
| `p_aliyun` | OSS / FC / Aliyun credentials (needed for an OSS vault) |
| `s_tushare` | Tushare data source |
| `s_rba` | RBA data source |
| `s_abs` | ABS data source (no extra dependencies) |
| `node` | Run the Node (duckdb, pyarrow, starlette, uvicorn, psutil) |
| `mcphost` | Run the MCP Host (includes `node`) |
| `webhost` | Run the Web Host (includes `node`) |
| `mac` | macOS menu bar shell (rumps), see `make mac-install` |
| `dev` | Development and testing (everything above plus pytest, ruff, moto, ...) |

The old names `aws`, `aliyun`, `tushare`, `rba` and `abs` still work as aliases. The core install (polars, pydantic, pyyaml, requests, mashumaro) does not need duckdb, pyarrow or mcp.

For example, to run every service: `uv sync --extra p_aliyun --extra s_rba --extra mcphost --extra webhost`.

> Server deploy: `uv sync --frozen --extra <extras>` (no `--all-extras`/dev). Dependencies live in `pyproject.toml`; commit `uv.lock`.

### 3. Configure

The setting directory defaults to `settings/` (override with `--setting-path`). `system.yaml`, `services.yaml` and `.env` hold secrets and tokens and are gitignored, so you need to create them yourself. Secrets are written as `${NAME}` references, filled from `settings/.env` (local) or the environment (cloud).

**`settings/system.yaml`** (required): node info and the vaults.

```yaml
node: snt                    # node name

log:
  level: INFO
  timezone: Australia/Sydney
  console_format: COLORTEXT
  file_path: ./.logs/system  # omit to log to the console only

# Optional OSS identity. Omit it for a local vault.
identities:
  - name: my_aliyun
    platform: aliyun
    type: ak
    access_key_id: ${FORTRESS_ALIYUN_ACCESS_KEY_ID}
    access_key_secret: ${FORTRESS_ALIYUN_ACCESS_KEY_SECRET}
    region: cn-shanghai

# A vault is the root of one independent data lake, every path is derived from it.
# Sources are declared under the vault they write into.
vaults:
  - name: snt_local
    filesystem: local        # local, oss or s3
    path: ./local/vault
    sources:
      - name: snt_local_abs
        provider: abs        # abs / nswvg / rba / tushare
```

Notes:

- `provider: tushare` requires `key` (the Tushare token).
- For OSS, use `filesystem: oss` and provide `identity`, `bucket`, `region`, `prefix`, `in_vpc`.
- For AWS (install the `p_aws` extra), use an identity with `platform: aws` (`type: chain` for the boto3 credential chain, or `type: ak` with `access_key_id` / `secret_access_key` / optional `session_token`), then `filesystem: s3` with `identity`, `bucket`, `region`, `prefix` and optional `endpoint_url` for S3-compatible services. Computes use `platform: aws` with `runtime: lambda` or `glue`, see `app/setting/_compute.py`.
- Vault names are unique in the system, source names are unique within a vault. The top level also accepts standalone `identities` / `computes` that vaults and computes reference by name.
- Every path of a vault is derived from its root, see [Vault layout](#vault-layout).

**`settings/services.yaml`** selects services and configures authentication. This example enables all three services. Replace the hostnames, email, audiences and secrets. Generate each distinct secret with `fortress auth new`.

```yaml
access:                                   # Cloudflare Access team and people, shared by the hosts
  team_domain: <team>.cloudflareaccess.com
  users: {xingxing: you@example.com}
node:
  enabled: true
  host: 127.0.0.1
  port: 8800
  secret: <secret>                        # `fortress auth new`, the host tokens of this node are derived from it
mcphost:
  enabled: true
  port: 8801
  public_hosts: [mcp.example.com]
  audience: <AUD of its Access application>
  auth: { tokens: { codex: <secret> } }
  nodes:
    - {name: snt, endpoint: "http://127.0.0.1:8800", secret: <same secret as the node>}
webhost:
  enabled: true
  port: 8802
  public_hosts: [web.example.com]
  audience: <AUD of its own Access application>
  nodes:
    - {name: snt, endpoint: "http://127.0.0.1:8800", secret: <same secret as the node>}
```

Use a different `secret` for every node. `mcphost` and `webhost` get different tokens from it. To write the host tokens by hand instead, put `auth.tokens` on the node and `token` on `nodes[]`.

### 4. Create tokens

A token is a random secret written in `services.yaml`, the server compares it as is (see [docs/auth/auth(token).md](docs/auth/auth(token).md)).

```bash
fortress auth new     # print a random secret, put it into tokens
```

Rotate: replace the secret and restart. Revoke: remove the entry and restart. `services.yaml` holds secrets and is gitignored.

## Usage

### Start the services

```bash
fortress start --setting-path settings
```

`make up` uses the default `settings/` directory. Even a host-only deployment needs `system.yaml`. All three services default to enabled. For a node-only deployment, keep the node tokens and set these top-level entries in `services.yaml`.

```yaml
mcphost: {enabled: false}
webhost: {enabled: false}
```

The launcher waits up to 30 seconds for the local node port before starting the enabled hosts. With the local node disabled, hosts connect directly to their configured nodes. If any child exits, the others stop. Machine sampling runs inside the node process.

### Node HTTP API

Everything except `GET /health` requires `Authorization: Bearer <token>`.

```bash
: "${TOKEN:?Set TOKEN to a node.auth.tokens secret}"

curl localhost:8800/health
curl -H "Authorization: Bearer $TOKEN" localhost:8800/internal/sources
curl -H "Authorization: Bearer $TOKEN" "localhost:8800/internal/datasets?source=snt_local_abs"

# Submit a dataset run (returns 202, then poll runs/{id})
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"params": {}}' \
  localhost:8800/internal/datasets/snt_local_abs/labour_force_month/runs

# Read-only SQL query
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"sql": "SELECT 1"}' localhost:8800/internal/query
```

Main routes:

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check (no token) |
| GET | `/internal/sources[/{source}[/logs]]` | Sources and their logs |
| GET | `/internal/datasets[?source=]` | List datasets |
| GET | `/internal/datasets/{source}/{dataset}` | Dataset detail |
| GET | `.../{dataset}/assetfiles｜qualities` | Data files, quality reports (`since`/`until` supported) |
| GET | `.../{dataset}/assetfiles/page｜qualities/page?limit=[&offset=]` | One page, newest first, `{items, total}` |
| GET | `.../{dataset}/definitions` | Definition versions |
| GET/POST | `.../{dataset}/runs`, `.../runs/{id}` | List / submit runs (status `running`, `success`, `failed`) |
| GET | `/internal/machine/snapshots[?hours=]` | Machine snapshots |
| POST | `/internal/query` | SQL query |

### Run a dataset from code

Without the Node, call the handler in `entrypoint` directly (it is also the entry used when deployed to a compute such as FC, Lambda or Glue). The system setting is read from the file in the env `FORTRESS_SYSTEM_SETTING`, else from the payload key `system` (a dict), else the call fails:

```python
from app.entrypoint.run_dataset import handler

handler(
    {
        "vault": "snt_local",
        "source": "snt_local_abs",
        "dataset": "labour_force_month",
        "params": {},
    }
)
# -> {"ok": True, "vault": ..., "source": ..., "dataset": ..., "run_id": ..., "status": "success", "file_count": ..., "row_count": ...}
```

`app.entrypoint.compact_dataset` takes the same payload without `params` and merges the small origin files into a few large ones (`compact/`). `app.entrypoint.run_datasets` and `app.entrypoint.compact_datasets` take `vault`, `source` and an optional `datasets` of comma separated patterns (`"psi_*, cpi_*"`, every dataset of the source when omitted, a pattern with `!` takes datasets out: `"delta_*, !delta_etf_*"`), run them one after another, and fail at the end if any dataset failed. `run_datasets` gives the optional `params` to every dataset as they are. A Glue job writes its own script that loads the vault and runs the dataset.

### Vault layout

A vault is one data lake (a local directory, or an OSS / S3 bucket plus prefix). A location is the address of a file and a path the address of a folder, both relative to the vault root and separated by `/`.

```
<root>/
  manifest.json                          # one row per dataset, refreshed by the Node, only a cache
  sources/<source>/datasets/<dataset>/
    definitions/<run_id>-<hash8>.json    # schema versions, a new one only when the schema changes
    origin/                              # what the source wrote
      partitions/<k=v>/.../<run_id>.parquet
      health/<k=v>/.../<run_id>.json     # quality of one data file
    compact/                             # small origin files merged, can be rebuilt
      partitions/<run_id>-<seq>.parquet
      health/<run_id>-<seq>.json
      snapshot.json                      # files of the newest complete compact run
    runs/date=<yyyy-mm-dd>/
      <run_id>.json                      # run record (running, success, failed)
      <run_id>.files.json                # files the run wrote
      <run_id>.events.json               # only when the run has events
```

A `run_id` looks like `20240101T000000Z-0a1b2c3d` (UTC time plus 8 hex chars), so it sorts by time. Every data file carries the reserved columns `_frts_run_id` and `_frts_run_datetime`. The code is in `app/protocol/` (`AssetLayout` derives every location).

### Available sources and datasets

| provider | example datasets |
|---|---|
| `abs` | `labour_force_month`, `price_index_cpi_quarter`, `population_erp_quarter`, ... |
| `rba` | `g1_cpi_quarter`, `f6_lending_rates_housing_month`, ... (needs the `s_rba` extra) |
| `nswvg` | `psi_week`, `psi_year` (reads files put in `local/provision/source/<source>/`) |
| `tushare` | `tradedates`, `etf_list`, `etf_index`, `etf_dayline`, `etf_adj_factor` (needs the `s_tushare` extra and a key) |

See `app/resource/source/<provider>/datasets/` for the full list.

## Development

```bash
pytest                 # runs all tests under app/
ruff format . && ruff check . --fix   # or `make lint`
make clean             # remove build artifacts and caches
```

- Unit tests live in each module's `tests/` directory, named `test_*_unit.py`.
- To add a dataset: add a class under `app/resource/source/<provider>/datasets/` that extends the provider's Dataset base and sets `name`, `partitions`, `frequency` and `write_mode` as `ClassVar`s (a guard test checks them).

## Docs

- [docs/auth/](docs/auth/): tokens and access control
- [docs/cluster/architecture.md](docs/cluster/architecture.md): cluster architecture
- [docs/network/cloudflare.md](docs/network/cloudflare.md): Cloudflare tunnel
- [docs/deploy/](docs/deploy/): EC2 and mainland node deployment
- [docs/node/architecture.md](docs/node/architecture.md): Node responsibilities and request paths (Chinese)
- `app/service/**/_ABOUT.md`: implementation notes of the services (English)

## Packaging and deployment

`make build` builds a wheel, `make bundle` creates two Linux ZIPs for FC or Lambda and `make image` builds a container image. The default target is x86_64 and Python 3.12. The bundle is the locked dependencies as a layer (`build/app-fortress-deps-<arch>.zip`, under `python/`) and the app alone (`build/app-fortress-code-<version>.zip`), so only the one that changed is uploaded again; `make bundle-deps` and `make bundle-code` make one each. Its default extras are `p_aliyun s_tushare`, include AWS explicitly and retain the sources and services you use when overriding them.

```bash
make bundle ARCH=x86_64 PYTHON_VERSION=3.12 BUNDLE_EXTRAS="p_aws s_tushare"
make image ARCH=aarch64 IMAGE_EXTRAS="p_aws s_tushare node mcphost webhost"
```

The image runs `fortress start --setting-path /opt/fortress/settings`. Mount the settings directory read-only at that path and grant the container user read access. See [EC2](docs/deploy/ec2.md), [mainland nodes](docs/deploy/mainland.md) and [node architecture](docs/node/architecture.md) (Chinese).

To run it as a service without a container:

```bash
sudo make setup      # Linux: fortress user, uv sync, systemd unit; EXTRAS="..." and CLOUDFLARED_TOKEN=... are optional
sudo make restart    # restart and fail if it does not stay up
make status          # service, ports, tunnel and public names
make logs            # journalctl -u fortress -f
make mac-install     # macOS: menu bar shell as a LaunchAgent (also mac-uninstall, mac-status)
```
