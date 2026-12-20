# 在中国大陆部署

场景：数据在大陆，使用者是自己和家人，ChatGPT 和 Claude 要能通过 MCP 分析这些数据。

结论：**node 放大陆，对外入口（mcphost + Cloudflare）放海外 EC2**，两者用一条加密隧道相连。

## 1. 拓扑

```mermaid
flowchart LR
    A[ChatGPT / Claude 云端] -->|OAuth| B[Cloudflare Access]
    B -->|Tunnel| C
    subgraph EC2[海外 EC2]
        C[cloudflared] --> D[mcphost :8801]
        D -->|http 127.0.0.1:18800| T[ssh 隧道出口]
    end
    subgraph CN[大陆机器]
        N[node 127.0.0.1:8800] --> F[(数据)]
        S[ssh -R 客户端] -.->|主动出站 22| T
        S --- N
    end
```

大陆机器只做出站连接，不对公网开放任何端口，不需要域名，也不需要备案。

## 2. 为什么入口不放大陆

| 问题 | 说明 |
|---|---|
| ICP 备案 | 域名解析到大陆机器并在 80/443 提供服务，需要备案。入口放海外则不涉及 |
| 连接器回调 | ChatGPT 和 Claude 的请求从它们的境外服务器发出，直连大陆机器要跨境，延迟高且容易被干扰 |
| Cloudflare 线路 | 大陆到 Cloudflare 的出站连接不稳定，`cloudflared` 可能断线 |
| 身份提供方 | Cloudflare Access 要求入口在 Cloudflare 后面。换成别的 OIDC 提供方可以，但要自己选、自己验证，见第 9 节 |

只用"大陆机器 + 自己客户端 + 静态 token"，不接 ChatGPT 和 Claude 是可以的，见第 8 节。

## 3. 大陆机器：部署 node

```bash
# 以服务用户在项目根目录运行，先按 EC2 文档安装 uv
uv python install 3.12
uv sync --frozen --python 3.12 --extra node --extra p_aliyun  # 按需追加 --extra s_tushare 或 --extra p_aws
```

`settings/system.yaml`：同本机，`node` 名字记下来，EC2 侧要写成一致。数据在阿里云 OSS 时，identity 在这里配置，凭证只留在大陆机器上。

`settings/services.yaml`（大陆机器）：

```yaml
node:
  host: 127.0.0.1          # 保持默认，只让本机的 ssh 隧道访问
  auth:
    tokens:
      mcphost: {token: <密钥>, delegate: true}   # `fortress auth new` 生成
mcphost: {enabled: false}  # 这台机器只跑 node
webhost: {enabled: false}
```

systemd `/etc/systemd/system/fortress-node.service`：

```ini
[Unit]
Description=Fortress node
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

`system.yaml` 和 `services.yaml` 含密钥，不进仓库，用 `scp` 传并 `chmod 600`。

## 4. 连接 EC2 和大陆 node

### 方案 A：ssh 反向隧道（推荐）

不需要装额外软件，流量加密，只需要大陆机器能出站连 EC2 的 22 端口。

**EC2 上**：建一个只能做端口转发的用户。

```bash
sudo useradd -m -s /usr/sbin/nologin tunnel
sudo -u tunnel mkdir -p /home/tunnel/.ssh
```

在 `/home/tunnel/.ssh/authorized_keys` 里放大陆机器的公钥，并加上限制：

```
restrict,port-forwarding,permitlisten="127.0.0.1:18800" ssh-ed25519 AAAA... cn-node
```

EC2 安全组的 22 端口，来源加上大陆机器的公网 IP。

**大陆机器上**：生成密钥并先手动连一次，把 EC2 的主机密钥写进 `known_hosts`。

```bash
sudo -u fortress ssh-keygen -t ed25519 -f /home/fortress/.ssh/tunnel_ed25519 -N ""
sudo -u fortress ssh -i /home/fortress/.ssh/tunnel_ed25519 tunnel@<EC2 公网 IP>
```

`/etc/systemd/system/fortress-tunnel.service`：

```ini
[Unit]
Description=Reverse tunnel to EC2
After=network-online.target fortress-node.service
Wants=network-online.target

[Service]
User=fortress
ExecStart=/usr/bin/ssh -N -T -i /home/fortress/.ssh/tunnel_ed25519 \
  -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
  -R 127.0.0.1:18800:127.0.0.1:8800 tunnel@<EC2 公网 IP>
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

之后 EC2 上的 `127.0.0.1:18800` 就是大陆 node 的 8800。

### 方案 B：WireGuard

两台机器组成私网（如 EC2 `10.8.0.1`，大陆 `10.8.0.2`），大陆机器作为客户端，`PersistentKeepalive = 25`。大陆 node 的 `host` 改为 `10.8.0.2`，EC2 侧 `endpoint` 写 `http://10.8.0.2:8800`。WireGuard 是 UDP，跨境稳定性要自己测过再用。

### 方案 C：HTTPS 直连（自签证书）

不用隧道：node 自己提供 HTTPS，EC2 的 mcphost 主动连大陆机器的公网 IP。没有域名也可以，用自签证书，mcphost 只信任这一张证书。

大陆机器上生成证书（SAN 写公网 IP，再加 `127.0.0.1` 以便本机访问；有效期随意，换 IP 或到期时重做）：

```bash
openssl req -x509 -newkey rsa:2048 -nodes -days 36500 \
  -keyout node.key -out node.crt -subj "/CN=<公网 IP>" \
  -addext "subjectAltName=IP:<公网 IP>,IP:127.0.0.1"
chmod 600 node.key
```

大陆机器 `services.yaml`：

```yaml
node:
  host: 0.0.0.0
  port: 8443               # 避开 80/443/8080
  tls_certfile: /opt/fortress/settings/node.crt
  tls_keyfile: /opt/fortress/settings/node.key
  secret: <密钥>
```

EC2 侧 `services.yaml`：`node.crt` 是公钥，可以直接写进配置（`ca_pem`），也可以放成文件（`ca_file`），二选一。

```yaml
mcphost:
  nodes:
    - name: ynt
      endpoint: https://<公网 IP>:8443
      secret: <密钥>
      ca_pem: |
        -----BEGIN CERTIFICATE-----
        ...
        -----END CERTIFICATE-----
```

安全组只对 EC2 的 IP 开放 8443。证书不匹配（被替换、IP 对不上）时连接会直接失败，不会降级。`ca_file` / `ca_pem` 要求 `endpoint` 是 `https://`。

### 不推荐

- 大陆 node 开公网端口，EC2 用明文 HTTP 访问：令牌在跨境链路上不加密。
- 在大陆机器上装 `cloudflared`：线路不稳定。

## 5. EC2 上：只跑 mcphost

EC2 的部署步骤同 [ec2.md](ec2.md)，区别：没有本地 node，`services.yaml` 里写 `node: {enabled: false}` 和 `webhost: {enabled: false}`，`nodes` 指向隧道出口。

`services.yaml`（EC2）：

```yaml
node: {enabled: false}
webhost: {enabled: false}
access:
  team_domain: <team>.cloudflareaccess.com
  users:
    xingxing: me@example.com
    family-1: family@example.com

mcphost:
  public_hosts: [mcp.example.com]
  audience: <Access 应用的 AUD 标签>
  nodes:
    - name: cn                              # 与大陆 system.yaml 的 node 一致
      endpoint: "http://127.0.0.1:18800"
      token: <与大陆 node 的 mcphost 条目同一个密钥>
```

两台机器是两个文件，YAML 锚点用不了，同一个密钥要在两处各写一次。

即使只启用 MCP Host，也要提供 `settings/system.yaml`，可只写 `node: gateway`。服务选择来自 `services.yaml`，省略服务块会沿用启用状态。systemd 的 `[Service]` 中使用以下设置。

```ini
ExecStart=/opt/fortress/.venv/bin/fortress start --setting-path /opt/fortress/settings
Restart=always
RestartSec=10
```

mcphost 启动时至少要有一个节点在线（会用令牌调用一次 node），隧道没通会启动失败，所以用 `Restart=always` 让它重试。EC2 上同时还有本地数据时，需重新启用本地 Node，配置令牌，并在 `mcphost.nodes` 里登记它，见 [cluster/architecture.md](../cluster/architecture.md) 第 5.3.1 节。

Cloudflare 一侧的步骤（Tunnel、Access、Managed OAuth）与 [ec2.md](ec2.md) 的第 7 节相同。

## 6. 验证

```bash
# 大陆机器
systemctl status fortress-node fortress-tunnel
curl -s http://127.0.0.1:8800/health

# EC2：隧道出口通了
curl -s http://127.0.0.1:18800/health
systemctl status fortress cloudflared

# 任意机器：Cloudflare 返回 401 和 OAuth 发现信息
curl -i https://mcp.example.com/
```

最后在 ChatGPT 或 Claude 里添加连接器，让它调用 `list_nodes`，应看到 `cn` 的 `reachable: true`，再做一次查询。

## 7. 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| EC2 的 `curl 127.0.0.1:18800` 不通 | 隧道断了，或 `permitlisten` 与 `-R` 的地址不一致 | 看 `journalctl -u fortress-tunnel`，核对两处都是 `127.0.0.1:18800` |
| 隧道反复重连 | 大陆到 EC2 的 22 端口被干扰 | 换 EC2 的 sshd 端口，或改用方案 B |
| mcphost 启动失败 | 启动时隧道还没通 | 先确认第 6 节的 18800 通了，`Restart=always` 会自动重试 |
| `list_nodes` 里 `cn` 为 `reachable: false` | 隧道断了，或 node 没起 | 同上 |
| node rejected the token | 两台机器的密钥不一致 | 改成同一个值，重启 |

## 8. 数据出境与范围

- 查询结果会经海外 EC2，再到 ChatGPT 或 Claude 的服务器。需要限制范围时，在大陆 node 的 `system.yaml` 里只登记允许分析的数据源，单次返回行数用 `node.dra.max_rows` 限制。
- 不接 ChatGPT 和 Claude，只在自己的电脑上用 Claude Code、Codex 或网页控制台时，可以不要海外入口：这些客户端用静态 token 直连 mcphost，网页控制台不带 Access 时只允许本机访问。

## 9. 全部放在大陆：代码支持，但没有验证过

mcphost 已能从 `Authorization: Bearer` 读 JWT，并在配置 `mcphost.resource` 后提供 OAuth 资源元数据，所以入口可以不经过 Cloudflare：备案域名，Nginx 做 HTTPS，一个大陆能访问的 OIDC 提供方（如自建 Keycloak）。配置和对提供方的要求见 [auth/access(oauth).md](../auth/access(oauth).md) 第 10 节。

这条路线没有对着真实的提供方和连接器验证过，而且 ChatGPT 和 Claude 的服务器要从境外访问你的大陆入口和提供方，延迟和被干扰的问题依旧存在，所以仍推荐前面的"海外入口 + 大陆节点"。Claude 也可以不走 OAuth：连接器认证方式选 API key，把静态 token 作为 `Authorization: Bearer` 发出。
