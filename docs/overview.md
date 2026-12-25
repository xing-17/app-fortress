# Fortress 概览

`app-fortress` 是数据资产的控制面：看采集了什么、哪里失败、是否要人处理，并直接查数据。

采集由定时计算上的引擎 [`fortress_region`](https://github.com/xing-17/app-fortress-region) 完成并写入 vault（本地目录、OSS 或 S3）。Fortress 只读 vault，不触发任务，node 停机不影响采集。

每台机器跑一个进程，角色由配置决定：

| 角色 | 配置 | 提供 |
|---|---|---|
| node | 所有机器 | 目录、只读 SQL、任务状态、机器快照、日志 |
| 主节点 | 配置里有 `hub` | 另外提供网页和 MCP，并汇总 `hub.peers` 里的其他节点 |

## 文档

| 文档 | 内容 |
|---|---|
| [architecture.md](architecture.md) | 进程内部结构、查询和任务状态如何实现 |
| [auth.md](auth.md) | 三个入口的认证方式 |
| [cluster.md](cluster.md) | 多个 node 和主节点如何协作 |
| [deploy.md](deploy.md) | 本机 Mac、AWS EC2、中国大陆阿里云 ECS 的部署和配置 |
| [cloudflare.md](cloudflare.md) | Cloudflare Tunnel 和 Access 的控制台步骤 |

## 快速开始

需要 Python 3.11 或 3.12、[uv](https://docs.astral.sh/uv/)，以及能读私有引擎仓库的 git 凭据。

```bash
make env
uv run fortress start       # 读 settings/node.yaml，或 --setting <file>
uv run pytest
```

| 命令 | 用途 |
|---|---|
| `uv run fortress secret` | 生成新的 node secret |
| `make mac-install` | macOS 菜单栏，登录时启动 |
| `sudo make setup && sudo make restart` | Linux systemd 服务 |
| `make image` | docker 镜像，配置目录挂载到 `/opt/fortress/settings` |

默认端口：node 8800、MCP 8801、网页 8802。

升级引擎：

```bash
uv lock --upgrade-package app-fortress-region && uv sync --all-extras
```

## 网页

只有主节点提供。页面文字为英文。

| 页面 | 内容 |
|---|---|
| `/` Today | 需要处理的项、任务状态、下次运行、节点健康 |
| `/data` Data | 跨节点搜索；详情含字段、质量、运行记录、SQL 查询 |
| `/nodes` Nodes | 机器曲线、node 日志；任务函数日志 |

不能在网页上手动触发任务。

## MCP

只有配置了 `hub.mcp` 的主节点提供。

| 工具 | 用途 |
|---|---|
| `list_nodes` | 节点名称、说明、region、是否可达、sources |
| `today` | 成功、失败、需要处理的项、下次运行 |
| `search_datasets` | 跨节点搜索数据集 |
| `describe_dataset` | 字段、范围、质量、示例查询 |
| `query` | 执行一条 SELECT；默认每页 100 行，用 `query_id` 和 `next_cursor` 翻页 |
| `list_runs`、`get_run` | 运行记录、错误和事件 |

## 当前限制

- 不支持跨节点 join。
- 节点掉线只记日志并列在「Today」页里，没有推送告警。
- 任务状态只支持阿里云函数计算和 AWS Glue。
