# Node 的职责与调用路径

一个 Node 管理一组数据源。它对外提供目录、质量报告、运行记录、机器快照和只读 SQL 查询，也能在后台运行数据集。节点名取自 `system.yaml` 的 `node`，应与各 Host 的 `nodes[].name` 一致。

## 进程和配置

`fortress start --setting-path settings` 先读取 `system.yaml` 和服务配置。Node、MCPHost、WebHost 默认启用。单独部署 Node 时，保留 `node.auth.tokens`，并在 `services.yaml` 顶层显式关闭两个 Host。Machine 由 Node 进程创建，无需单独启动。

```yaml
node:
  enabled: true
  host: 127.0.0.1
  port: 8800
  auth:
    tokens:
      mcphost: {token: <替换为独立随机密钥>, delegate: true}
      webhost: <替换为另一串独立随机密钥>
mcphost: {enabled: false}
webhost: {enabled: false}
```

用 `fortress auth new` 分别生成密钥。只保留实际使用的令牌，给每个 Host 配置对应的 `nodes[].token`。远端 Host 访问回环地址时需要隧道，见[大陆节点部署](../deploy/mainland.md)。

## 一次请求如何执行

| 请求 | 执行路径 | 返回结果 |
|---|---|---|
| 目录与质量 | NodeService 解析 Source 和 Dataset，读取资源定义及元数据 | 数据集、文件、分区、字段和质量记录 |
| SQL 查询 | 为调用者取得 DRA 会话，由 `dataset_mount` 把各数据集 origin 层的 parquet 文件挂载成视图，DuckDB 在本节点执行 | 列、类型、行及截断信息 |
| 提交运行 | 先预留执行名额并创建运行记录，再提交到数据源的线程池 | HTTP 202 和运行记录，可按 ID 轮询 |
| 机器快照 | MachineService 周期采样，Node 返回保留窗口内的记录 | 本节点的资源使用历史 |

SQL 使用 `<source>.<dataset>` 命名。一条 SQL 只能访问一个 Node 的挂载。数据文件可以位于本地、OSS 或 S3。目录（source、dataset、definition、health、run）来自配置与 vault 里的协议文件，查询数据文件与读取目录走不同路径。

## 接入和故障定位

1. 在节点机器上请求 `curl -fsS http://127.0.0.1:8800/health`。此接口公开，只能证明 HTTP 服务有响应。
2. 用节点令牌访问 `GET /internal/datasets`，检查目录及身份验证。Host 通过 HttpNodeClient 调用同一接口，进程内测试也可使用 LocalNodeClient。
3. 通过 MCP 的 `list_nodes` 查看节点可达性，再选一个数据集运行 `get_schema` 和有行数限制的查询。查询结果中检查 `truncated`。
4. 对比日志时注意，MCPHost 可以委托调用者身份，WebHost 使用非委托服务令牌。控制台用户共享节点会话，个人操作从 WebHost 日志追踪。

实现细节见 [NodeService](../../app/service/node/service/_ABOUT.md)、[NodeClient](../../app/service/node/client/_ABOUT.md)、[DRA](../../app/service/node/dra/_ABOUT.md) 和[集群架构](../cluster/architecture.md)。
