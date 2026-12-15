# Bearer 令牌（auth.py）

代码：`app/service/_common/auth.py`、`app/service/_common/http.py`。配置：`AuthSetting`、`TokenSetting`（`app/setting/service.py`）。

## 1. 核心思想：令牌就是配置里的一串随机字符

每个条目有自己的密钥（至少 32 字符），请求带来的令牌与它做常量时间比较，一致就通过。没有主密钥、没有推导、没有版本。

| 需求 | 做法 |
|---|---|
| 签发 | `fortress auth new` 生成一串随机密钥，写进 `services.yaml` 的 `tokens` 并重启 |
| 轮换 | 换掉条目的密钥，重启；旧令牌立即失效 |
| 吊销 | 删除条目，重启 |
| 过期 | 没有，需要时手动轮换 |

## 2. 数据结构

| 名称 | 作用 |
|---|---|
| `TokenSetting` | 一个条目：`name`（`^[a-z0-9][a-z0-9-]{0,31}$`）、`token`（`SecretStr`，至少 32 字符）、`description`、`delegate` |
| `AuthSetting` | `tokens`，写成列表，或写成 `名字: 密钥` / `名字: {token, description, delegate}` 的映射；条目名必须唯一。写了旧的 `masterfile` 会报错 |
| `TokenAuth` | `token(name)`、`verify(raw)` |
| `Principal` | 不可变的调用者身份：`name`、`description`、`delegate` |
| `AuthError` | 拒绝时抛出，消息永远是 `invalid token`，真实原因在 `.reason` |
| `BearerAuthMiddleware` | ASGI 中间件，见第 5 节 |

## 3. 验证过程（`TokenAuth.verify`）

1. 不是字符串或为空 → `malformed`。
2. 对请求令牌与每个条目的密钥各取 SHA-256，用 `hmac.compare_digest` 比较（摘要等长，不泄露密钥长度）；遍历全部条目，不提前返回。
3. 没有命中 → `mismatch`。
4. 通过 → `Principal(name, description, delegate)`。

`token(name)` 返回条目的密钥；未知条目抛 `ValueError("unknown token ...")`。

## 5. HTTP 中间件（`AuthMiddleware`）

`AuthMiddleware` 按顺序尝试一条认证器链（Access 断言、Bearer、网页会话），第一个找到自己凭证的决定结果，坏凭证直接拒绝、不会退回下一个。`BearerAuthMiddleware` 是 node 与 mcphost 用的链 `[Access?, Bearer]`。Bearer 一环读取 `Authorization: Bearer <令牌>`（scheme 不区分大小写），交给 `TokenAuth.verify`，通过后把 `Principal` 放入 `request.state.principal`。

- 缺少头 → `missing`；scheme 不是 bearer → `malformed`。
- `/health` 默认公开（`public_paths`）；mcphost 传空集合，全部需要认证。
- 拒绝一律返回 `401 {"error":"unauthorized"}` 与 `WWW-Authenticate: Bearer`，原因只进日志 `auth rejected`。

### 委托（`delegate`）

host 服务（mcphost、webhost）已经认证了真正的调用者，但 node 需要知道“是谁在查”，用于独立会话和审计。

- 带 `delegate: true` 的令牌可以发 `X-Fortress-Caller: <名字>`。
- 名字必须符合 `^[a-z0-9][a-z0-9-]{0,31}$`，否则 `malformed caller`。
- 结果主体是 `Principal(name="<令牌名>:<名字>")`，**不继承 `delegate`**。
- 没有 `delegate` 的令牌发这个头 → `delegation denied`。

例：mcphost 用 node 上的 `mcphost` 令牌，代表 `xingxing` 查询，node 看到的调用者是 `mcphost:xingxing`。

## 6. 令牌的两个方向

```
mcphost 用户令牌（mcphost.auth）          node 服务令牌（node.auth）
   谁在调用 mcphost                          mcphost 或 webhost 凭什么访问 node
   例：codex                                 例：mcphost（delegate: true）、webhost
```

推荐只给每个 node 一个密钥（`node.secret`），host 的令牌由它派生：node 和 host 各写同一个值（`mcphost.nodes[].secret`），不用再写 `tokens` 和 YAML 锚点。

- 派生：`HMAC-SHA256(secret, "fortress:v1:host:<服务名>")` 的十六进制，`mcphost` 与 `webhost` 各得到不同的令牌；node 自动加上这两个条目，`mcphost` 带 `delegate`。
- node.auth.tokens 里已有同名条目时以它为准；host 的 `nodes[].token` 不为空时以它为准。
- 每个 node 用不同的密钥，这样一个 node 泄露不影响另一个。换密钥会让该 node 的所有 host 令牌同时失效，重启该 node 和它的 host。
- `fortress auth new` 生成密钥，至少 32 字符。

```yaml
node:
  secret: <密钥>
mcphost:
  nodes:
    - {name: snt, endpoint: "http://127.0.0.1:8800", secret: <同一个密钥>}
```

也可以不派生，手写令牌：node 的 `mcphost` 令牌的密钥同时写在 `mcphost.nodes[].token`（`SecretStr`，repr 与导出不显示）；同一个 `services.yaml` 里用 YAML 锚点只写一次（`&node_mcphost` 与 `*node_mcphost`）。mcphost 启动时会调用一次 node 的 `list_sources` 来证明令牌有效（`/health` 不要令牌，不能证明）。

## 7. 命令与用法

```bash
fortress auth new     # 打印一串随机密钥（64 个十六进制字符），自己写进 services.yaml
```

```yaml
node:
  auth:
    tokens:
      mcphost: {token: &node_mcphost <密钥>, delegate: true}
webhost: {enabled: false}
mcphost:
  auth:
    tokens:
      codex: <密钥>
  nodes:
    - {name: snt, endpoint: "http://127.0.0.1:8800", token: *node_mcphost}
```

调用示例：

```bash
curl -H "Authorization: Bearer <codex 的密钥>" http://127.0.0.1:8801/
```

## 8. 令牌的生命周期

```
fortress auth new → 写进 tokens → 重启：active
   ├── 换密钥 + 重启 ───────────> 旧令牌 mismatch
   └── 删除条目 + 重启 ─────────> mismatch
```

## 9. 注意事项

- 令牌没有过期时间，泄露后只能换密钥并重启；对外的人和 AI 界面走 Access（OAuth），令牌只给机器和自己的客户端。
- 日志与错误信息里不会出现令牌；排错看 `AuthError.reason`（只在日志里）。
- `services.yaml` 含密钥，已被 `.gitignore` 排除，不要提交。
