# 认证

## 1. 入口总览

一个进程最多开三个端口，认证方式各不相同：

| 入口 | 默认端口 | 谁来访问 | 凭证 |
|---|---|---|---|
| node `/internal/*` | 8800 | 主节点 | `Authorization: Bearer <node secret>` |
| MCP | 8801 | ChatGPT、Claude 等 AI 客户端 | Cloudflare Access 断言 |
| 网页 | 8802 | 浏览器 | Access 断言，或本机回环免登录 |

```mermaid
flowchart LR
    AI[AI 客户端] -->|OAuth| CF[Cloudflare Access]
    BR[浏览器] -->|邮箱验证码| CF
    CF -->|Cf-Access-Jwt-Assertion| M[MCP :8801]
    CF -->|Cf-Access-Jwt-Assertion| W[网页 :8802]
    L[本机浏览器] -->|回环，免登录| W
    P[主节点] -->|node secret + X-Fortress-Caller| N[node :8800]
```

`GET /health` 是 node 上唯一不需要认证的路由。MCP 没有静态 token 方式，本机的 AI 客户端也要走公网地址做 OAuth。

## 2. 主节点到 node：node secret

每个 node 有一个自己的 `secret`（至少 32 字符），主节点在 `hub.peers[].secret` 里保存同一个值。

```bash
uv run fortress secret
```

- node 按哈希做常数时间比较。任何失败都返回相同的 401，原因只写进日志（`request rejected: ...`）。
- `X-Fortress-Caller` 是主节点代表的用户名，决定查询会话和结果归属。不带时记为 `host`。
- 持有 secret 的一方可以声明任意用户名，所以 secret 只能放在可信的主节点上。
- node 监听非回环地址时必须配 TLS；`endpoint` 只有回环地址可以用 `http`。
- 自签证书用 `ca_file` 或 `ca_pem` 指定，设置后只信任这一张证书。

node 放在 Cloudflare Tunnel 后面时，可以在外面再加一层 Access service token：

```yaml
hub:
  peers:
    - name: snt
      endpoint: https://snt-node.fortressfront.app
      secret: ${FORTRESS_SNT_NODE_SECRET}
      headers:
        CF-Access-Client-Id: ${FORTRESS_SNT_CF_CLIENT_ID}
        CF-Access-Client-Secret: ${FORTRESS_SNT_CF_CLIENT_SECRET}
```

Access 在边缘校验 service token，node 仍然校验自己的 secret。

## 3. 人和 AI：Cloudflare Access

公网请求先在 Cloudflare 完成登录。Access 放行时在请求上加 `Cf-Access-Jwt-Assertion`，Fortress 再独立验证一次，不因为请求来自隧道就信任它。

验证条件（全部满足才放行）：

- RS256 签名匹配团队公钥（`https://<team>.cloudflareaccess.com/cdn-cgi/access/certs`，缓存 1 小时）。
- `iss` 是团队域名，`aud` 是该入口的 AUD 标签。
- 未过期（允许 10 秒时钟偏差）。
- `email` 在 `hub.access.users` 里。匹配到的键就是调用者名。

公钥拉取失败时拒绝请求。

配置：

```yaml
hub:
  access:
    team_domain: <team>.cloudflareaccess.com
    users: {alice: alice@example.com}      # 调用者名: 邮箱，邮箱不能重复
  web:
    port: 8802
    public_hosts: [fortress-web.example.com]
    audience: <网页应用的 AUD>
  mcp:
    port: 8801
    public_hosts: [fortress-mcp.example.com]
    audience: <MCP 应用的 AUD>
```

网页和 MCP 是两个 Access 应用，AUD 不同。AUD 和团队域名是公开标识，不是密钥。控制台步骤见 [cloudflare.md](cloudflare.md)。

## 4. MCP

- 只认 Access 断言。AI 客户端通过 Access 的 Managed OAuth 拿到令牌，Fortress 自己不做 OAuth 授权服务器。
- `mcp` 必须同时配置 `hub.access` 和 `mcp.audience`，否则启动失败。
- `Host` 只接受回环地址和 `public_hosts`，其他返回 421；`Origin` 不在名单里返回 403。

## 5. 网页

按顺序检查：

1. `Host` 必须是回环地址或 `public_hosts` 里的名字，否则 421。
2. 非 GET/HEAD/OPTIONS 请求带了 `Origin` 且与 `Host` 不一致时返回 403。
3. 请求带 Access 断言（并且配置了 `web.audience`）时必须验证通过，失败不会退回到回环免登录。
4. 否则只有同时满足以下条件才以 `local` 身份放行：来源是回环地址、`Host` 是回环名字、没有代理头（`cf-connecting-ip`、`cf-ray`、`x-forwarded-for`、`forwarded`）。

`cloudflared` 也从回环地址连进来，所以第 4 步要检查 `Host` 和代理头。没有配 `web.audience` 时，网页只能本机访问。

`/static/` 静态文件通过第 1、2 步即可访问。页面带 CSP、`nosniff` 等响应头，并禁止缓存。

## 6. 访问 vault 和云平台的凭据

这部分与上面的登录无关，是进程读数据用的身份。

| 场景 | 默认方式 | 需要的权限 |
|---|---|---|
| S3 vault | EC2 实例角色 | `s3:ListBucket`、`s3:GetObject` |
| OSS vault | ECS 实例 RAM 角色 | OSS 只读 |
| 任务状态（阿里云） | ECS 实例 RAM 角色 | `fc:ListAsyncTasks`，函数日志库的 SLS 读权限 |
| 任务状态（AWS） | EC2 实例角色 | `glue:GetJobRuns`，`/aws-glue/jobs/output` 的 `logs:FilterLogEvents` |

没有实例角色时，可以在 vault（或镜像的 `upstream`）里配 `identity`，见 [deploy.md](deploy.md) 第 1 节。不要授予 `fc:GetFunction` 和 `fc:ListFunctions`：函数环境变量里有数据源 token。

## 7. 密钥存放

- 配置里用 `${NAME}` 引用环境变量。配置文件同目录的 `.env` 会先加载，不覆盖已有的环境变量。
- `settings/` 不进 git 和 docker 镜像。服务器上的文件设为 `600`，属主是服务用户。
- node 日志会遮盖常见格式的凭据，但不保证覆盖所有写法。

## 8. 排错

| 现象 | 原因和处理 |
|---|---|
| 日志 `request rejected: wrong secret` | 主节点和 node 的 secret 不一致 |
| 日志 `request rejected: missing access assertion` | Access 没有挡在前面，检查应用的 Destination |
| 日志 `access assertion InvalidAudienceError` | `audience` 填错，或填了另一个应用的 |
| 日志 `access identity not allowed` | 邮箱不在 `hub.access.users` |
| 421 / 403 | `public_hosts` 缺少这个主机名，或跨源请求 |
| 节点显示 `refused the credentials` | node secret 或 Access service token 错误 |
