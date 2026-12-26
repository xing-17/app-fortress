# 内部架构

## 1. 一个进程

`fortress start` 读一个 YAML 配置，由 `NodeStack` 组装。node 总是启动；有 `hub` 时加网页，有 `hub.mcp` 时再加 MCP。

```mermaid
flowchart TB
    subgraph P[fortress 进程]
        H[NodeHttp<br/>/internal] --> S[NodeService]
        W[WebConsole] --> PO[Portal]
        M[McpToolbox] --> PO
        PO --> FL[Fleet]
        FL --> LP[LocalPeer] --> S
        FL --> HP[HttpPeer]
        S --> C[NodeCatalog]
        S --> Q[QueryHub] --> D[DRAPool / DRASession]
        S --> T[TaskBoard]
        S --> MM[MachineMonitor]
        S --> LG[NodeLog]
    end
    HP -->|HTTPS| R[其他 node]
    C --> V[(vault)]
    D --> V
    T --> FC[函数计算 / SLS]
```

- 三个应用是独立的 uvicorn 服务，各占一个端口。node 在主线程，另两个在后台线程。
- 启动时先绑定所有端口，任何一个被占用就直接启动失败。
- 拒绝以 root 运行。
- 网页和 MCP 只通过 `Portal` 取数，两者看到的结果一致。本机 node 由 `LocalPeer` 在进程内调用，不走 HTTP。

## 2. 代码结构

| 目录 | 内容 |
|---|---|
| `cline.py` | 命令行：`start`、`secret` |
| `service/` | `NodeService` 组装，`NodeHttp`，`NodeStack` |
| `setting/` | 配置模型，未知字段报错 |
| `auth/` | node secret、Access 断言、网页和 MCP 的拦截层 |
| `catalog/` | 从 vault 文件回答数据集、运行、质量 |
| `mount/` | 查询引擎如何读各类 vault：`_common/` 加 `local`、`oss`、`s3` |
| `dra/` | DuckDB 沙箱和会话池 |
| `query/` | 执行一次，结果落盘分页 |
| `task/` | `_common/` 加 `aliyun/`、`aws/`，cron、状态判定 |
| `peer/` | 节点连接：`_common/` 加 `local`、`http` |
| `portal/` | 多节点缓存、探活和汇总 |
| `web/`、`mcptool/` | 网页和 MCP 工具 |
| `machine/`、`log/` | 机器快照、node 日志 |

以上路径都在 `fortress_app/` 下。

## 3. 数据目录（catalog）

- source 是 vault 里 `sources/` 下的一个目录，自动发现。不同 vault 可以有同名 source，数据集用 `<vault>.<source>.<dataset>` 区分。
- 优先用引擎每次运行后写的 manifest；没有时从文件现场构建。
- source 列表和 manifest 默认缓存 60 秒（`catalog_cache_seconds`）。
- 只读，不执行任何数据集代码。

## 4. 查询

```mermaid
sequenceDiagram
    participant C as 调用者
    participant H as QueryHub
    participant P as DRAPool
    participant S as DRASession (DuckDB)
    C->>H: submit(sql)
    H->>P: 借该调用者的会话
    P->>S: 挂载 SQL 里出现的数据集
    S-->>H: 结果
    H->>H: 逐行写入 work_dir/results
    H-->>C: 第一页 + query_id
    C->>H: fetch(query_id, cursor)
    H-->>C: 下一页
```

数据集挂载成视图 `<vault>.<source>.<dataset>`，只读 compact 层，按 `compact/snapshot.json` 列出的文件读取。没有压缩过的数据集不能查询。

限制：

- 只接受一条 `SELECT`。会话只能读 vault 的 compact 目录，引擎配置在创建后锁定。
- 每个调用者一个会话。会话池满时淘汰最久未用的空闲会话，全部忙碌时返回 503。
- 不溢写磁盘，超过内存上限的查询直接报错。
- 超过 `wait_seconds` 仍在运行时返回 `state: running` 和 `query_id`，稍后再取。
- 结果只有发起人能读。进程重启后清空。

`query` 配置和默认值：

| 字段 | 默认 | 含义 |
|---|---|---|
| `max_sessions` | 2 | 同时存在的查询会话 |
| `session_idle_seconds` | 3600 | 会话空闲多久后关闭 |
| `memory_limit_mb` | 1024 | 单个会话内存 |
| `threads` | 2 | 单个会话线程数 |
| `timeout_seconds` | 180 | 单条查询时限 |
| `max_rows` | 50000 | 结果行数上限，超出部分截断并标记 |
| `max_result_mb` | 128 | 结果大小上限，同上 |
| `wait_seconds` | 40 | 请求最多等多久 |
| `result_ttl_seconds` | 600 | 结果可翻页的时间 |
| `spool_max_mb` | 512 | 结果目录总量，超出先删最旧的 |
| `max_inflight` | 4 | 同时运行的查询数 |

单页最多 1000 行。网页每页 500 行，MCP 默认 100 行。

## 5. 任务状态

只有配置了 `tasks` 的 node 有。任务就是 `tasks.schedules` 里登记的定时任务，由部署脚本按它建的定时器写入；node 不向云平台查询有哪些定时任务。

| `provider` | 定时器 | 调用结果 | 日志 |
|---|---|---|---|
| `aliyun` | 函数计算定时触发器 | FC 异步任务列表 | SLS |
| `aws` | EventBridge Scheduler（经 Step Functions 启动 Glue 任务） | Glue 任务运行记录 | CloudWatch `/aws-glue/jobs/output` |

数据集结果来自 vault 的运行记录（`owner` 为函数名或 Glue 任务名）。Glue 的运行记录不区分启动方式，手动启动的运行也算作该定时任务的调用。

状态在读取时计算，不回写，默认缓存 60 秒。

| 状态 | 含义 |
|---|---|
| `success` | 本周期成功 |
| `no_new_data` | 成功但没有新数据 |
| `pending` | 到点了但还在宽限期内（`grace_minutes`，默认 30） |
| `running` | 运行中 |
| `missed` | 超过宽限期没有任何调用和运行记录 |
| `function_failed` | 函数或 Glue 任务失败（超时、内存、依赖） |
| `dataset_failed` | 有数据集运行失败 |
| `interrupted` | 函数已结束，运行记录仍是进行中 |
| `disabled` | 定时任务停用 |
| `unknown` | 调用成功但没有运行记录 |

`attention` 列出需要人处理的原因：连续失败达到 `failure_streak` 次（默认 3），或错误里出现 token、额度、权限、频次、手动下载等关键词。

函数计算的函数需要开启异步任务，否则查不到调用记录，只能靠运行记录判断。在控制台改了定时器而没有重新部署，页面显示的仍是登记的内容。

```yaml
tasks:
  provider: aliyun             # 默认；AWS 写 aws
  region: cn-shanghai
  account_id: "<阿里云账号 ID>"   # aliyun 必填
  in_vpc: true
  schedules:                   # 由部署脚本写入
    - name: fortress-run-tushare-premarket-datasets-timer
      function: fortress-run-tushare-premarket-datasets   # 函数名或 Glue 任务名
      cron: "0 45 0 * * *"     # AWS 写 cron(0 18 ? * FRI *)
      timezone: UTC
      source: tushare
      # vault: ynt_cn          # 写哪个 fortress vault，只有一个时不用写
      datasets: ["full_*"]     # 不写是全部
  sls_project: my-project      # 仅 aliyun，两项一起配；不配则看不到函数日志
  sls_logstore: fc-log
```

## 6. 日志、机器快照和磁盘

node 只写自己的 `work_dir`：

| 路径 | 内容 |
|---|---|
| `logs/node.log` | JSON 行日志，5 MB 轮转，保留 3 个备份；同时输出到控制台 |
| `machine.jsonl` | 机器快照，默认 60 秒一次，保留 12 小时（`machine` 配置） |
| `results/` | 查询结果，启动时清空 |
| `fleet/` | 主节点缓存的各节点状态和数据集 |
