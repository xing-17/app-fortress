[English](README.md) | **中文**

# Fortress（伽蓝）

全球数据资产的控制面：看采集了什么、哪里失败，并直接看数据。

采集由定时计算上的引擎 [`fortress_region`](https://github.com/xing-17/app-fortress-region) 完成并写入 vault，
Fortress 只读：

- **node**，每台机器一个：目录、对 compact 数据的只读 SQL（DuckDB）、任务状态、机器和日志。
- **主节点**，配置里有 `hub` 的 node：另外提供网页和 MCP，汇总自己和其他节点。

```mermaid
flowchart LR
  U[浏览器 / ChatGPT / Claude] -->|Cloudflare Access| H[主节点<br/>网页 + MCP + node]
  H -->|node secret| N[其他节点]
  T[定时计算<br/>fortress_region] -->|写| V[(vault)]
  H -.读.-> V
  N -.读.-> V
```

## 运行

需要 Python 3.11 或 3.12 与 [uv](https://docs.astral.sh/uv/)。引擎仓库是私有的，git 需要有读权限的凭据。

```bash
make env
uv run fortress start          # 读 settings/node.yaml
uv run pytest
```

| 命令 | |
|---|---|
| `uv run fortress secret` | 生成新的 node secret |
| `make mac-install` | macOS 菜单栏 |
| `sudo make setup && sudo make restart` | Linux systemd 服务 |
| `make image` | docker 镜像，配置目录挂载到 `/opt/fortress/settings` |

端口：node 8800、MCP 8801、网页 8802。网页在本机回环地址免登录，其余入口都经过 Cloudflare Access。

文档：[概览](docs/overview.md)、[内部架构](docs/architecture.md)、[认证](docs/auth.md)、[多节点](docs/cluster.md)、
[部署](docs/deploy.md)。规划见 [plan.md](plan.md)。
