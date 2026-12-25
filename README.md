**English** | [中文](README.zh-CN.md)

# Fortress (伽蓝)

The control plane of global data assets: see what is collected, what failed, and look into the data.

Collection runs on scheduled compute with the engine [`fortress_region`](https://github.com/xing-17/app-fortress-region),
which writes the vaults. Fortress only reads them:

- **node**, on every machine: catalog, read-only SQL (DuckDB) over the compact data, task status, machine and logs.
- **primary node**, a node with a `hub` setting: also the web console and MCP, over itself and its peer nodes.

```mermaid
flowchart LR
  U[Browser / ChatGPT / Claude] -->|Cloudflare Access| H[primary node<br/>web + MCP + node]
  H -->|node secret| N[other nodes]
  T[Scheduled compute<br/>fortress_region] -->|writes| V[(vaults)]
  H -.reads.-> V
  N -.reads.-> V
```

## Run

Python 3.11 or 3.12 and [uv](https://docs.astral.sh/uv/). The engine repository is private, git needs credentials
that can read it.

```bash
make env
uv run fortress start          # reads settings/node.yaml
uv run pytest
```

| Command | |
|---|---|
| `uv run fortress secret` | a new node secret |
| `make mac-install` | menu bar app on this Mac |
| `sudo make setup && sudo make restart` | systemd service on Linux |
| `make image` | docker image, mount the settings at `/opt/fortress/settings` |

Ports: node 8800, MCP 8801, web 8802. The web console on loopback needs no login, everything else goes through
Cloudflare Access.

Documentation (Chinese): [overview](docs/overview.md), [architecture](docs/architecture.md),
[authentication](docs/auth.md), [cluster](docs/cluster.md), [deployment](docs/deploy.md).
Plan: [plan.md](plan.md).
