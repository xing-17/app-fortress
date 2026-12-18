[English](README.md) | **中文**

# Fortress（伽蓝）

全球数据资产、元数据与算力的统一管理和交互终端。

- 管理数据源（Source）下的数据集（Dataset）：抓取数据，连同 definition、run、event、health 一起以 parquet 与 JSON 文件写入 **vault**（一个数据湖），全部由路径协议表达（见 [docs/upgrade.md](docs/upgrade.md)）。
- 既是 library（写入、compact、在 FC / Lambda / Glue 等 Compute 上运行），也是 server（在其上增加查询与服务）。
- 以 **Node** 的形式对外提供 HTTP 接口，查询数据集、提交运行、执行只读 SQL。
- 在 Node 前面可选挂 **MCP Host**（给 ChatGPT/Codex 等连接）和 **Web Host**（浏览器控制台）。

## 目录结构

```
app/
  cline.py          CLI 入口（fortress 命令）
  entrypoint/       Compute（FC、Lambda、Glue）调用的 handler：run_dataset / compact_dataset / glue_job
  protocol/         Fortress Lake Protocol：路径、run、metadata、asset 读写与 compact（自包含）
  resource/         资源层：identity / vault / source(+dataset) / compute / accessory / _client
  service/          服务层：machine / node / mcphost / webhost
  setting/          Pydantic 配置模型（system.yaml / services.yaml 的结构）
  internal/         基础设施（日志、工具等）
settings/           配置文件目录（system.yaml、services.yaml、.env，已 gitignore）
local/              运行时数据：.auth 密钥、.logs 日志、vault、provision（已 gitignore）
deploy/             服务器与 macOS 菜单栏部署脚本
docs/               设计文档（升级路线图、auth / cluster / deploy / network / node）
```

## Setup

### 1. 环境

需要 Python 3.11与 [uv](https://docs.astral.sh/uv/)。

```bash
make env       # 缺少 uv 时自动安装，创建/同步 .venv（Python 3.11）
source .venv/bin/activate   # 或在命令前加 `uv run`
```

### 2. 安装依赖

```bash
make install   # uv sync --frozen --all-extras（按 uv.lock 安装）
uv sync --extra dev   # 或只装需要的 extra
```

按需安装 extra：

| extra | 内容 |
|---|---|
| `p_aws` | AWS Identity / S3 Vault / Lambda / Glue (boto3) |
| `p_aliyun` | OSS / FC / 阿里云凭证（使用 OSS vault 时需要） |
| `s_tushare` | Tushare 数据源 |
| `s_rba` | RBA 数据源 |
| `s_abs` | ABS 数据源（无额外依赖） |
| `node` | 运行 Node（duckdb、pyarrow、starlette、uvicorn、psutil） |
| `mcphost` | 运行 MCP Host（含 `node`） |
| `webhost` | 运行 Web Host（含 `node`） |
| `dev` | 开发与测试（以上全部，加 pytest、ruff、moto 等） |

旧名字 `aws`、`aliyun`、`tushare`、`rba`、`abs` 仍作为别名可用。核心安装（polars、pydantic、pyyaml、requests、mashumaro）不需要 duckdb、pyarrow、mcp。

例如运行完整服务：`uv sync --extra p_aliyun --extra s_rba --extra mcphost --extra webhost`。

> 服务器部署：`uv sync --frozen --extra <extras>`（不带 `--all-extras`/dev）。依赖统一写在 `pyproject.toml`，并提交 `uv.lock`。

### 3. 配置

配置目录默认为 `settings/`（可用 `--setting-path` 覆盖）。`system.yaml`、`services.yaml` 与 `.env` 含密钥/令牌，已被 `.gitignore` 排除，需要自己创建。密钥在配置里写成 `${NAME}` 引用，本地由 `settings/.env` 填充，云端由环境变量填充。

**`settings/system.yaml`**（必需）：节点基本信息与 vault。

```yaml
node: snt                    # 节点名

log:
  level: INFO
  timezone: Australia/Sydney
  console_format: COLORTEXT
  file_path: ./.logs/system  # 不写则只输出到控制台

# 可选的 OSS 凭证示例。本地 vault 可删除整个 identities 段。
identities:
  - name: my_aliyun
    platform: aliyun
    type: ak
    access_key_id: ${FORTRESS_ALIYUN_ACCESS_KEY_ID}
    access_key_secret: ${FORTRESS_ALIYUN_ACCESS_KEY_SECRET}
    region: cn-shanghai

# vault 是一个独立数据湖的根，所有路径由它推导。
# source 声明在它所写入的 vault 之下。
vaults:
  - name: snt_local
    filesystem: local        # local、oss 或 s3
    path: ./local/vault
    sources:
      - name: snt_local_abs
        provider: abs        # abs / nswvg / rba / tushare
```

要点：

- `provider: tushare` 需要 `key`（Tushare token）。
- 使用 OSS 时，vault 写 `filesystem: oss`，并提供 `identity`、`bucket`、`region`、`prefix`、`in_vpc`。
- 使用 AWS 时（需安装 `p_aws` extra），identity 写 `platform: aws`（`type: chain` 走 boto3 凭证链，或 `type: ak` 并提供 `access_key_id` / `secret_access_key` / 可选 `session_token`），vault 写 `filesystem: s3`，并提供 `identity`、`bucket`、`region`、`prefix`，兼容 S3 的服务可加 `endpoint_url`；compute 写 `platform: aws`，`runtime` 为 `lambda` 或 `glue`，字段见 `app/setting/_compute.py`。
- vault 名在系统内唯一，source 名在所属 vault 内唯一。顶层还支持 `identities` / `computes` 独立声明，供 vault 和 compute 按名称引用。
- 本地 vault 的目录：`<root>/sources/<source>/datasets/<dataset>/{origin,compact,definitions,runs}/`，详见 [docs/upgrade.md](docs/upgrade.md)。

**`settings/services.yaml`** 控制服务选择和认证。以下示例启用三个服务。替换域名、邮箱、AUD 和密钥，每个独立令牌用 `fortress auth new` 生成。

```yaml
access:                                   # Cloudflare Access 的团队与允许的人，各 host 共用
  team_domain: <team>.cloudflareaccess.com
  users: {xingxing: you@example.com}
node:
  enabled: true
  host: 127.0.0.1
  port: 8800
  secret: <密钥>                          # `fortress auth new` 生成，该 node 的 host 令牌由它派生
mcphost:
  enabled: true
  port: 8801
  public_hosts: [mcp.example.com]
  audience: <该 Access 应用的 AUD>
  auth: { tokens: { codex: <密钥> } }
  nodes:
    - {name: snt, endpoint: "http://127.0.0.1:8800", secret: <与 node 相同的密钥>}
webhost:
  enabled: true
  port: 8802
  public_hosts: [web.example.com]
  audience: <另一个 Access 应用的 AUD>
  nodes:
    - {name: snt, endpoint: "http://127.0.0.1:8800", secret: <与 node 相同的密钥>}
```

每个 node 用不同的 `secret`；`mcphost` 与 `webhost` 由它派生出各自不同的令牌。想手写 host 令牌，就在 node 写 `auth.tokens`、在 `nodes[]` 写 `token`。

### 4. 生成令牌

令牌就是 `services.yaml` 里的一串随机密钥，服务端直接比对（详见 [docs/auth/auth(token).md](docs/auth/auth(token).md)）。

```bash
fortress auth new     # 打印一串随机密钥，写进 tokens
```

轮换：换掉密钥并重启；吊销：删除条目并重启。`services.yaml` 含密钥，已被 `.gitignore` 排除。

## 使用

### 启动服务

```bash
fortress start --setting-path settings
```

`make up` 使用默认的 `settings/`。即使只跑 Host，也要提供 `system.yaml`。三个服务默认启用，省略配置块不会禁用服务。只跑 Node 时在 `services.yaml` 顶层添加以下两项，保留 Node 的令牌配置。

```yaml
mcphost: {enabled: false}
webhost: {enabled: false}
```

启动器先等待本机 Node 监听端口（最多 30 秒），再启动启用的 Host。若 Node 已禁用，Host 直接连接配置的远端节点。任一子进程退出，其余进程也会停止。Machine 在 Node 进程内采样。

### Node HTTP 接口

除 `GET /health` 外都需要 `Authorization: Bearer <token>`。

```bash
: "${TOKEN:?Set TOKEN to a node.auth.tokens secret}"

curl localhost:8800/health
curl -H "Authorization: Bearer $TOKEN" localhost:8800/internal/sources
curl -H "Authorization: Bearer $TOKEN" "localhost:8800/internal/datasets?source=snt_local_abs"

# 提交一次数据集运行（返回 202，随后轮询 runs/{id}）
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"params": {}}' \
  localhost:8800/internal/datasets/snt_local_abs/labour_force_month/runs

# 只读 SQL 查询
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"sql": "SELECT 1"}' localhost:8800/internal/query
```

主要路由：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（无需令牌） |
| GET | `/internal/sources[/{source}[/logs]]` | 数据源及日志 |
| GET | `/internal/datasets[?source=]` | 数据集列表 |
| GET | `/internal/datasets/{source}/{dataset}` | 数据集详情 |
| GET | `.../{dataset}/assetfiles｜qualities` | 数据文件、质量报告（支持 `since`/`until`） |
| GET | `.../{dataset}/definitions` | 定义的各个版本 |
| GET/POST | `.../{dataset}/runs`、`.../runs/{id}` | 查询 / 提交运行（状态 `running`、`success`、`failed`） |
| GET | `/internal/machine/snapshots[?hours=]` | 机器快照 |
| POST | `/internal/query` | SQL 查询 |

### 直接以代码运行数据集

不经过 Node，直接用 `entrypoint` 里的 handler（也是部署到 FC、Lambda、Glue 等 Compute 时使用的入口）。system 配置取自环境变量 `FORTRESS_SYSTEM_SETTING` 指向的文件（默认 `./system.yaml`）：

```python
from app.entrypoint.run_dataset import handler

handler(
    {
        "vault": "snt_local",
        "source": "snt_local_abs",
        "dataset": "labour_force_month",
        "params": {},
    }
)
# -> {"ok": True, "vault": ..., "source": ..., "dataset": ..., "run_id": ..., "status": "success", "file_count": ..., "row_count": ...}
```

`app.entrypoint.compact_dataset` 的 payload 与上面相同（不含 `params`），把 origin 里的小文件合并成少量大文件（写入 `compact/`）。`app.entrypoint.glue_job` 是 AWS Glue job 的脚本，`--payload` 的 JSON 里用 `action` 选择 `run_dataset` 或 `compact_dataset`。

### 已有数据源与数据集

| provider | 数据集示例 |
|---|---|
| `abs` | `labour_force_month`、`price_index_cpi_quarter`、`population_erp_quarter` 等 |
| `rba` | `g1_cpi_quarter`、`f6_lending_rates_housing_month` 等（需 `s_rba` extra） |
| `nswvg` | `psi_week`、`psi_year`（读取放在 `local/provision/source/<source>/` 下的文件） |
| `tushare` | `tradedates`、`etf_list`（需 `s_tushare` extra 和 key） |

完整列表见 `app/resource/source/<provider>/datasets/`。

## 开发

```bash
pytest                 # 默认测试 app/ 下所有 tests
ruff format . && ruff check . --fix   # 或 make lint
make clean             # 清理构建与缓存
```

- 单元测试放在各模块 `tests/` 下，命名 `test_*_unit.py`。
- 新增数据集：在 `app/resource/source/<provider>/datasets/` 下加一个继承该 provider Dataset 基类的类，并以 `ClassVar` 设置 `name`、`partitions`、`frequency`、`write_mode`（有守卫测试检查）。

## 文档

- [docs/summary.md](docs/summary.md)：项目定位
- [docs/upgrade.md](docs/upgrade.md)：湖协议、分层与 Fortress 2 路线图
- [docs/auth/](docs/auth/)：令牌与访问控制
- [docs/cluster/architecture.md](docs/cluster/architecture.md)：集群架构
- [docs/network/cloudflare.md](docs/network/cloudflare.md)：Cloudflare 隧道

## 打包与部署

`make build` 生成 wheel，`make bundle` 生成 Linux ZIP，`make image` 构建容器镜像。默认目标是 x86_64。AWS 依赖需要显式加入，覆盖 extras 时保留实际使用的数据源和服务。

```bash
make bundle ARCH=x86_64 BUNDLE_EXTRAS="p_aws s_tushare"
make image ARCH=aarch64 IMAGE_EXTRAS="p_aws s_tushare node mcphost webhost"
```

容器默认执行 `fortress start --setting-path /opt/fortress/settings`。运行时将配置目录只读挂载到该路径，确保容器用户能读取配置。详见 [EC2 部署](docs/deploy/ec2.md)、[大陆节点部署](docs/deploy/mainland.md) 和 [Node 架构](docs/node/architecture.md)。
