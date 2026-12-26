# 多节点

## 1. 模型

- **node**：读本机配置的 vault，通过 `/internal/*` 回答问题。node 之间不通信。
- **主节点**：配置里有 `hub` 的 node。分别询问每个节点，合并后给网页和 MCP。

没有注册、选主或数据复制。节点清单就是主节点配置里的 `hub.peers`，主节点自己总在其中。

## 2. 现在的拓扑

| 节点 | 位置 | 角色 | vault |
|---|---|---|---|
| `fnt` | 本机 Mac（悉尼） | 主节点 | 本地目录 |
| `snt` | AWS EC2 `ap-southeast-2` | 主节点，常驻公网入口 | S3 |
| `ynt` | 阿里云 ECS `cn-shanghai` | node | OSS |

```mermaid
flowchart LR
    U[浏览器 / ChatGPT / Claude] -->|Cloudflare Access| S
    L[本机浏览器] -->|回环| F[fnt<br/>网页 + MCP + node]
    F -->|Cloudflare Tunnel<br/>service token + node secret| S[snt<br/>网页 + MCP + node]
    S -->|Cloudflare Tunnel<br/>service token + node secret| F
    S -->|HTTPS 8443<br/>自签证书 + node secret| Y[ynt<br/>node]
```

- 大陆不能主动连海外，所以跨境连接都由悉尼发起，`ynt` 只接受连接。
- `ynt` 的安全组只放行 `snt` 的出口 IP，`fnt` 不直连。
- `fnt` 访问 `snt` 时只能看到 `snt` 自己的数据。`/internal` 不转发对方的 peers，所以经由 `snt` 看不到 `ynt`。
- `snt` 经 `fnt-node` 访问 `fnt`。本机关机或断网时，`snt` 上显示 `fnt` 不可达。

## 3. 主节点配置

```yaml
hub:
  description: AU 主节点          # AI 和网页看到的本节点说明
  display_timezone: Australia/Sydney
  access:                        # 见 auth.md；不配时网页只允许回环，且没有 MCP
    team_domain: <team>.cloudflareaccess.com
    users: {alice: alice@example.com}
  web:
    port: 8802
    public_hosts: [fortress-web.example.com]
    audience: <网页应用的 AUD>
  mcp:                           # 不需要 MCP 时整段省略
    port: 8801
    public_hosts: [fortress-mcp.example.com]
    audience: <MCP 应用的 AUD>
  peers:
    - name: ynt
      description: 阿里云上海，A 股和宏观数据
      endpoint: https://<ynt 公网 IP>:8443
      secret: ${FORTRESS_YNT_NODE_SECRET}
      ca_file: /opt/fortress/settings/ynt.crt   # 或 ca_pem 直接写 PEM
      # headers: {CF-Access-Client-Id: ..., CF-Access-Client-Secret: ...}
  refresh_seconds: 60            # 节点状态刷新和探活间隔
```

- 节点名不能重复；node、网页、MCP 三个端口不能相同。
- `peers[].name` 是主节点用来指代它的名字，建议与对方配置里的 `name` 一致。
- `description` 会给 AI 看，写清楚节点在哪里、有什么数据。

## 4. 汇总与缓存

后台每 `refresh_seconds` 询问一次每个节点的状态和数据集列表，存在内存和 `work_dir/fleet/<node>.json`。重启后先用上次的缓存。

节点掉线时：

| 功能 | 表现 |
|---|---|
| `list_nodes`、`today`、搜索 | 用缓存，节点标为不可达，`today` 列为需要处理 |
| 数据集详情 | 用缓存并标记 `stale` |
| 查询、运行记录、日志、机器曲线 | 不可用 |

掉线和恢复各记一次日志。没有推送告警。

超时：连接 10 秒，单次请求 90 秒。从未访问过的节点，页面请求最多等 10 秒。

## 5. 查询如何选节点

1. 调用时指定了 `node`，就用它。
2. 只有一个节点时用这个节点。
3. 否则按 SQL 里的 `<vault>.<source>.<dataset>` 查找，恰好只有一个节点持有时自动选中。
4. 其他情况报错，要求指定 `node`。

一条 SQL 只在一个节点上执行，不支持跨节点 join。同一个数据集在多个节点上时，查看详情和运行记录也要指定 `node`。

翻页时主节点记得 `query_id` 在哪个节点（最近 1000 个）。结果本身存在执行查询的节点上。

## 6. node 接口

主节点和 node 之间只用这些接口，认证见 [auth.md](auth.md)。

| 接口 | 内容 |
|---|---|
| `GET /health` | 存活，不需要认证 |
| `GET /internal/status` | region、sources、任务状态、下次运行时间 |
| `GET /internal/datasets[?source=]` | 数据集列表 |
| `GET /internal/datasets/{vault}/{source}/{dataset}` | 字段、定义历史、范围、质量 |
| `GET .../runs[?status=&limit=]`、`GET .../runs/{run_id}` | 运行记录、事件和文件 |
| `POST /internal/query` `{"sql", "page_rows"?}` | 执行一次，返回第一页 |
| `GET /internal/query/{query_id}?cursor=&page_rows=` | 翻页；超过 40 秒的查询返回 `state: running`，稍后取 |
| `GET /internal/tasks/{function}/logs` | 函数日志（SLS）或 Glue 任务输出（CloudWatch） |
| `GET /internal/logs`、`GET /internal/machine/snapshots` | node 日志、机器快照 |

错误码：400 请求或查询错误、401 认证失败、404 不存在、408 查询超时、413 请求过大、503 查询繁忙、500 其他。

## 7. 新增一个节点

1. 在新机器按 [deploy.md](deploy.md) 部署 node，生成独立的 secret。
2. 让主节点能连到它：HTTPS 加证书，或 Cloudflare Tunnel 加 service token。
3. 在主节点的 `.env` 写入 secret，在 `hub.peers` 加一项。
4. 重启主节点，在「Nodes」页确认它可达。
