# 在海外 EC2 部署

目的：把 node 和 mcphost 常驻在一台海外 EC2 上，经 Cloudflare Tunnel 对公网开放，让 ChatGPT、Claude 通过 OAuth 访问，不开放应用入站端口。

Cloudflare 一侧（域名、Tunnel、Access、Managed OAuth）的原理和控制台步骤见 [network/cloudflare.md](../network/cloudflare.md)，本文只写 EC2 上要做的事和与之不同的地方。

数据在大陆时，EC2 只放 mcphost，node 留在大陆，见 [mainland.md](mainland.md)。

## 1. 拓扑

```mermaid
flowchart LR
    A[ChatGPT / Claude 云端] -->|OAuth| B[Cloudflare Access]
    B -->|Tunnel| C[cloudflared]
    subgraph EC2
        C --> D[mcphost :8801]
        D -->|服务令牌| E[node :8800]
        E --> F[(数据)]
    end
```

- `cloudflared` 主动向外连 Cloudflare，EC2 不需要公网入站端口。
- node 只监听 `127.0.0.1`，不进隧道。
- 这台 EC2 上的 node 只能读到 EC2 能访问的数据（S3、OSS 或 EC2 本地磁盘）。Mac 上的本机文件不会跟过来。

## 2. 前置

- 一个托管在 Cloudflare 的域名（不用 `www`，建议 `mcp.<域名>`）。
- 一个 AWS 账号。

## 3. 创建 EC2

| 项目 | 建议 |
|---|---|
| 系统 | Ubuntu 24.04 LTS（用 uv 安装 Python 3.11，系统自带的 3.12 不满足项目约束） |
| 规格 | `t3.small` 起，查询引擎默认 `memory_limit_mb: 1024`，内存太小会被系统杀掉 |
| 磁盘 | 按本地数据量定，只读云端数据时 20 GB 够用 |
| 安全组入站 | 只开 22，来源限定为自己的 IP。不开 80、443、8800、8801 |
| 安全组出站 | 默认全放行（`cloudflared` 要出站 443 和 7844） |

Region 选哪里都可以，选离数据源和自己近的。

## 4. 安装

```bash
sudo apt update && sudo apt install -y git curl ca-certificates
sudo useradd -r -m -d /opt/fortress -s /bin/bash fortress
sudo -iu fortress

# 把代码放到 /opt/fortress（git clone 或 rsync 都可以）
cd /opt/fortress
# 以 fortress 用户安装 uv（已有 uv 时跳过第一行）
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.11
uv sync --frozen --python 3.11 --extra mcphost --extra webhost
```

按实际配置追加 `--extra p_aliyun`、`--extra p_aws`、`--extra s_tushare` 或 `--extra s_rba`（旧名 `aliyun`、`aws`、`tushare`、`rba` 仍可用）。后续升级保持相同的 extras。只跑 MCP Host 时可省略 WebHost 依赖，并在配置中禁用 Node 和 WebHost。

也可以用仓库里的脚本代替手动安装与 systemd 配置：`sudo make setup`（可用 `EXTRAS` 指定 extras，`CLOUDFLARED_TOKEN` 同时装好隧道）、`sudo make restart`、`make status`，见 `deploy/`。下面第 6 节的单元文件即 `setup` 写入的内容（另加了 `NoNewPrivileges`、`PrivateTmp`）。

## 5. 配置文件

`system.yaml` 和 `services.yaml` 含密钥并且被 gitignore，不在仓库里，需要自己传到机器上：

```bash
# 在本机执行
scp settings/system.yaml settings/services.yaml fortress@<EC2 公网 IP>:/opt/fortress/settings/
ssh fortress@<EC2 公网 IP> 'chmod 600 /opt/fortress/settings/*.yaml'
```

不要把这两个文件提交到仓库，也不要放进 AMI 或镜像里分享。改了配置后重启服务才生效。

`system.yaml`：和本机一样，`node` 名字要与下面 `mcphost.nodes[].name` 一致。资源只留 EC2 能访问到的。

`services.yaml`：

```yaml
access:
  team_domain: <team>.cloudflareaccess.com
  users:                       # 调用者名: 邮箱，自己和家人
    xingxing: me@example.com
    family-1: family@example.com

webhost: {enabled: false}
node:
  enabled: true
  auth:
    tokens:
      # 密钥用 `fortress auth new` 生成
      mcphost: {token: &node_mcphost <密钥>, delegate: true}

mcphost:
  public_hosts: [mcp.example.com]
  audience: <Access 应用的 AUD 标签>
  nodes:
    - {name: centre, endpoint: "http://127.0.0.1:8800", token: *node_mcphost}
```

- `public_hosts` 不配会返回 421 或 403。
- `audience` 在 Access 应用概览页，是公开标识，不是密钥。
- 同一个文件内用 YAML 锚点（`&` 和 `*`）让 node 和 mcphost 共用一个密钥，写一次即可。
- 用网页控制台时，把上面的 `webhost` 块改为 `enabled: true`，配置 `webhost.nodes`、`node.auth.tokens.webhost`、 `webhost.public_hosts`、`webhost.audience`，见 [auth/module.md](../auth/module.md)。网页控制台要另一个主机名（如 `web.example.com` -> `http://127.0.0.1:8802`）和另一个 Access 应用，AUD 与 mcphost 不同。

## 6. 用 systemd 常驻

`/etc/systemd/system/fortress.service`：

```ini
[Unit]
Description=Fortress (node + mcphost)
After=network-online.target
Wants=network-online.target

[Service]
User=fortress
WorkingDirectory=/opt/fortress
ExecStart=/opt/fortress/.venv/bin/fortress start --setting-path /opt/fortress/settings
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`WorkingDirectory` 不能省，日志和本地 vault 的相对路径以它为基准。

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now fortress
journalctl -u fortress -f
```

`fortress start` 先等待 Node 端口就绪，再启动 Host。任一子进程退出会带停其余进程。启动器只汇总正退出码，子进程因信号退出时可能返回 0，因此常驻示例使用 `Restart=always`。

## 7. 安装 cloudflared

1. 在 Cloudflare 控制台创建 Tunnel（Networks -> Tunnels -> Cloudflared），选 Linux，按页面给出的命令安装并执行 `sudo cloudflared service install <TOKEN>`。
2. Public Hostname：`mcp.example.com` -> `http://127.0.0.1:8801`（接 mcphost，不是 node）。
3. 按 [cloudflare.md](../network/cloudflare.md) 的步骤 3 到 5 建 Access 应用、Policy 和 Managed OAuth。Destination 不填 Path，保护整个主机名（cloudflare.md 里的 `/mcp` 是旧写法）。Policy 的 Include 只填具体邮箱（自己和家人），不要用域名通配。

Allowed redirect URIs：

| 客户端 | 回调地址 |
|---|---|
| ChatGPT | `https://chatgpt.com/connector_platform_oauth_redirect`、`https://chatgpt.com/connector/oauth/*` |
| Claude | `https://claude.ai/api/mcp/auth_callback`（Anthropic 文档里的地址，未做端到端验证） |

TOKEN 等同密码，不要写进仓库或文档。泄露后在控制台刷新并重装。

如果这条隧道之前在 Mac 上跑过，先停掉 Mac 上的 `cloudflared`，两台机器同时跑同一条隧道，请求会被随机分配。

## 8. 验证

```bash
# EC2 上：服务都起来了
systemctl status fortress cloudflared
curl -s http://127.0.0.1:8800/health

# 任意机器：应由 Cloudflare 返回 401，并带 OAuth 发现信息
curl -i https://mcp.example.com/

# 从上一步 WWW-Authenticate 中复制 resource_metadata 地址，检查 authorization_servers
curl -s "${METADATA_URL:?Set METADATA_URL from the challenge}"
```

不要配置 `mcphost.resource`：它是不用 Cloudflare 时 mcphost 自己提供发现文档用的，这里由 Cloudflare 提供。

然后在 ChatGPT 或 Claude 里添加自定义 MCP 连接器，URL 填 `https://mcp.example.com/`（mcphost 只在根路径 `/` 提供 MCP，没有 `/mcp`），用邮箱验证码登录，让它列出数据集并做一次查询。`journalctl -u fortress` 里应有 `tool start` 和 `tool ok`，调用者名是 `access.users` 里的名字。

## 9. 升级

```bash
sudo -iu fortress
export PATH="$HOME/.local/bin:$PATH"
# 追加与首次安装相同的平台和数据源 extras
cd /opt/fortress && git pull --ff-only && uv sync --frozen --python 3.11 --extra mcphost --extra webhost
exit
sudo systemctl restart fortress
```

## 10. 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| 连接器报 "Some app settings were rejected" | Allowed redirect URIs 没有该客户端的回调 | 补上回调地址 |
| OAuth 成功但工具列表失败 | mcphost 没配 `access` 或没重启 | 检查 `audience`、`access`，重启 |
| 421 / 403 | `public_hosts` 没写这个主机名 | 补上并重启 |
| mcphost 启动报 "node rejected the token" | 两处密钥不一致 | 用同一个锚点 |
| `curl https://mcp.example.com/` 返回的是 mcphost 自己的 `{"error":"unauthorized"}` | Access 没挡在前面 | 检查 Access 应用的 Destination 是否是整个主机名 |
| 进程被杀，日志里没有报错 | 内存不足 | 换大一点的规格或调低 `dra.memory_limit_mb` |

更多见 [cloudflare.md](../network/cloudflare.md) 的排错一节。
