# Fortress 2 升级路线图

## 1. 定位与思想

- Fortress 是**资产管理项目**，不是重型计算项目，2-4GB 内存和 CPU 就应该能工作。
- 只负责 EL：把数据落地成 parquet，并记录来源、定义、健康、事件；不包含 dbt。
- duckdb + dbt 引擎（`apps/app-forge`）是下游，可任意对接 Fortress 协议；web、DRA session、AI 也沿用同一协议。
- 协议用路径表达：从配置推导出 vault 的全部路径，读到一个数据文件的 location 就能推导出它的 health，run_id 能推导出 run 记录。
- 不使用 store（KV 表）。metadata 全部是扁平 JSON（每个文件是只含标量对象的数组），dbt 与 Web 直接读取；除 run 记录外都不可变，run 记录只有 owner 一个写者。
- 协议代码集中在 `app/protocol/`（Fortress Lake Protocol），按「可抽出」设计，不依赖 `resource`、`app.internal`；规则稳定后再抽出给 forge 复用。
- Fortress 既是 library，也是 server：library 负责写入与协议（含 compact），server 在其上增加查询、服务与 duckdb。compute（FC、Lambda、Glue）只运行 library，只写不查询。
- 已在 `apps/app-fortress-2` 外部重构并测试，完成后已迁入 `apps/app-fortress` 替代旧版；旧版的快照保存在 `xing-17/app-fortress-zero`。

协议要回答的五个问题：

| 问题 | 概念 |
|---|---|
| 如何描述一个数据 | source -> dataset -> partition |
| 数据如何读取 | vault -> asset -> assetfiles |
| 如何表达数据状态 | definition（schema + column）+ run（状态、文件清单、event） |
| 如何表达数据质量 | health（与 assetfile 一一对应） |
| 下游如何使用 | fortress profile（`manifest.json`） |

## 2. 目录与路径协议

约定：**location 是一个文件的地址，path 是一个文件夹的地址**，都相对 vault root，用 "/" 分隔；文件夹名用复数（`health` 不可数）。

```
<root>/
  manifest.json                         # 每个 dataset 一行的扁平 JSON，由 node 刷新，只是缓存
  sources/<source>/datasets/<dataset>/
    definitions/<run_id>-<hash8>.json   # dataset 级，仅在 definition 变化时写
    origin/                             # 写入方独占，是真相
      partitions/<k=v>/.../<run_id>.parquet
      health/<k=v>/.../<run_id>.json    # 每个数据文件一个，由数据 location 推导
    compact/                            # compactor 独占，可整体删除重建，文件由 snapshot 指定
      partitions/<run_id>-<seq>.parquet # 一个文件跨多个 partition，没有 k=v 文件夹
      health/<run_id>-<seq>.json
      snapshot.json                     # 最近一次完成的 compact run 的文件清单（RunFile 行），一次原子 put 即提交
    runs/<yyyy-mm>/                     # 月份取自 run_id
      <run_id>.json                     # run 状态，可变，只有 owner 写
      <run_id>.files.json               # 本次 run 写出的文件清单
      <run_id>.events.json              # 仅当有 event 时才写
```

- `origin` 与 `compact` 是**两个独立的 asset**，读取方显式选择其一，不在读取时合并。
- 无分区的 dataset：文件直接放在 `origin/partitions/` 下。
- 文件名只有 `<run_id>.parquet`，无序号：一个 run 在一个 partition 只产生一个文件，每个 run 对同一个 partition 只调用一次 `write`（分批写不同 partition 可以多次调用）。
- health 的 location 由数据 location 推导：`partitions` 换成 `health`，扩展名换成 `.json`。没有对应数据文件的 health 视为不存在，可被 `clean` 删除。
- 名字只允许小写字母、数字、`_` 且不以 `_` 开头；分区值不能为空、含 `/`、`\`、NUL，或是 `.`、`..`。
- `Kind` 的值与文件夹名一致：`partitions`、`health`、`definitions`、`runs`。

### run_id

- `YYYYMMDDTHHMMSSZ-<8 位随机十六进制>`（UTC），字典序即时间序。
- 同一 run 可重试（redrive）：复用 run_id，覆盖写；run 记录重置为 running，上一次的 error、files、events 被覆盖。

### 保留列

每个数据文件带两列，由协议在每个 partition 写出前注入，值在整个文件内恒定。前缀 `_frts_` 整体保留，DataFrame 含任何 `_frts_` 列时写入报 ValueError。常量在 `constant/constant.py`。

| 列 | 类型 | 含义 |
|---|---|---|
| `_frts_run_datetime` | Datetime("us", "UTC") | run 的开始时间，由 run_id 解析 |
| `_frts_run_id` | String | 抓取的 run |

- 不变量：文件名主干 == 文件内 `_frts_run_id` == 所属 run 的 run_id。
- definition 与 health 只覆盖业务列，不含 `_frts_` 列和分区列。
- 下游 dbt 用 `_frts_run_datetime` 做 point-in-time 与取最新；compact 将来按（分区键、`_frts_run_datetime`、`_frts_run_id`）排序。读取侧不校验、不依赖它们。

### meta 内容与序列化

每个元数据文件都是“数组，元素是只含标量的对象”（run 记录是长度 1 的数组）。时间是定宽 ISO-8601 UTC 字符串（`2024-01-02T03:04:05.000000Z`），`json.dumps` 使用 `ensure_ascii=False`。

| 对象 | 粒度 | 行 |
|---|---|---|
| definition | dataset，仅变化时写新版本 | 每列一行，按 column name 排序，dataset 级字段（run_id、definition_hash、source、dataset、dataset_description、frequency、partitions）每行重复；`partitions` 写成 `year,month` |
| health | 与每个数据文件一一对应 | 每列一行，文件级字段（location、run_id、rows、bytes、sha256、definition_hash、complete_rows、duplicate_rows）每行重复；列级 column、dtype、null_count、unique_count |
| run 记录 | 每个 run 一个，可变 | run_id、owner、status、mode、started_at、finished_at、error、file_count、row_count |
| files | 每个 run 一个 | 每个文件一行：run_id、location、partition（`year=2024/month=12`，无分区为空串）、rows、bytes |
| events | 每个 run 一个，仅有 event 时 | 每个 event 一行：run_id、partition、ts、level、code、message |

- definition 的 hash 只覆盖列的 name、dtype（忽略顺序）、partitions、frequency；**描述、单位、dataset 描述不进 hash**，所以一个版本里的描述是创建时的快照。分区列的 dtype 一律 String。
- 版本文件名 `<run_id>-<hash8>.json`：`AssetDefinitionHistory` 一次 list 就知道全部版本，`is_current` 只比较最新版本的 `hash8`，所以 A→B→A 会写出第三个版本。同一 run_id 带另一个 schema 重试时，替换自己的旧版本。
- event 只记值得关注的事件（`all_null_columns`、`duplicate_rows`，调用方可再加），数字写进 message；调试日志仍走 log stream。

### 写入与提交顺序

一个 run 的流程：`start_run` → 取数、转换（失败则 `fail_run`，数据不动）→ `write`（同一 partition 只写一次）→ `finish_run`；任何阶段的异常都要 `fail_run` 并带上 error。

- `write(df, run, mode)` 先校验（缺分区列、保留列、没有业务列、分区值非法，都在写任何文件前报 ValueError），空 df 什么都不写，旧数据保留。
- 之后若 definition 变了先写新版本，然后对每个 partition 依次：注入保留列 → 写 health → **写数据 parquet（data 出现即视为已提交）** → 仅 overwrite：删除该 partition 里 run_id **严格小于**本 run 的数据文件及其 health（先数据后 health），绝不删除相等或更大的，所以并发的 overwrite 不会把 partition 清空。
- `mode` 是 `append` 或 `overwrite`，由 dataset 的 `write_mode` 声明，同一个值传给 `start_run` 和 `write`。overwrite 只处理 df 里出现的 partition。
- `finish_run` 写 files（没产出文件就是 `[]`）、events，最后写 run 记录为 success；`fail_run` 只写 run 记录和 events。
- 写入失败不回滚；overwrite 先写后删，失败时旧数据仍在。`Storage.put` 本身原子（`.tmp` 加 rename）。不做去重，重复由下游 dbt 处理。
- 孤儿 health（有 health 没数据）读取时忽略，由 `clean(partitions, grace)` 删除：
  - dataset 每次 run 结束后只对**本次写出的 partition** 调用 `clean(partitions=...)`；`partitions=None` 的整库扫描只给手动运维，不得在开机或启动时调用。
  - 只删 run_id 早于宽限期（`grace`，默认 1 小时）的孤儿，避免与进行中的 run 竞争。不区分归属 run，所以超过宽限期仍在进行的 run 的 health 可能被误删（数据不受影响，重试后恢复）。
- `fail_interrupted(owner, months=None)` 把该 owner 名下仍为 running 的记录标为 failed（error=`interrupted`），月份默认当月和上月，不清理残留数据文件。**它只能显式调用**，`run` 不会自动调用：调用方必须确定该 owner 此刻没有活着的 run（依赖同一 owner 只有一个进程），所以只有 node 在开机或 server 定时清理时可以调用，compute 绝不调用（FC、Lambda 并发实例没有独占的 owner，其 owner 只是 run 记录里的标签，默认 `compute`，由环境变量 `FORTRESS_OWNER` 指定）。云端 run 被超时或 OOM 杀掉后记录会停在 running，由读取方用 `list_running` 加超时（compute 的 `timeout_seconds`）判断为过期，不去改写别人的 run 记录。`list_running` 要读两个月的 run 记录，分钟级数据集很贵，不要在每次 run 里调用。

### 读取规则

- 读取就是对 `partitions/` 做一次 list，读全部 `.parquet`，不打开 health 与 definition，不依赖保留列；没有“有效文件”规则。
- 读者可能看到 overwrite 尚未删完的新旧两份，也可能看到失败 run 留下的 partition。下游约定：**overwrite 数据集取 partition 内最大的 `_frts_run_id`；append 数据集需要排除失败 run 时用 `runs/` 的状态过滤**。协议不保证读取一致性。
- run 记录用 `read_run`、`list_runs`、`list_running` 读取，health 用 `read_health(location)`。

## 3. Compact（已实现，见阶段 7 的结果）

- **只为读取效率**：把 origin 里大量小文件合并成少量大文件，不改变内容。不去重、不判断 overwrite，不读 run 记录的 `mode`，只重建 origin 当前内容。
- 不改变 origin 路径布局；definition 不 compact；compact 文件各有自己的 health，推导规则同 origin（`partitions` 换成 `health`，扩展名换成 `.json`）。首版手动触发，只做数据文件。
- 参数只有目标体积 `compact_target_mb`（dataset ClassVar，默认 128，待实测）。

合并方式（与分区方式无关）：

1. list origin 的 `partitions/`，按（分区键、`_frts_run_datetime`、`_frts_run_id`）排序，只取 location 和大小。
2. 顺序累加大小，达到目标体积就切一组。
3. 每组读取、组内排序、合并成一个 parquet；**分区列物化成文件里的真实列**，目录不带 `k=v`。
4. 各组输入是连续且互不重叠的分区键区间，靠 parquet 统计值裁剪，即 dbt 的「优化读取」。组内排序使内存有界，满足 2-4GB 预算。

运行方式：

- 独立入口 `compact(dataset)`，写入路径对 compact 一无所知。用 polars 实现，不依赖 DuckDB，可在 Glue、FC、Lambda 上运行。
- 每组输入先经 `_client` 下载到本地临时文件，处理后写本地临时文件，再经 `_client` 单次 PUT 上传（OSS 的 S3 兼容写入未验证）。
- 权限按前缀：写入方只写 `origin`，compactor 读 `origin`、写 `compact`，下游只读。

暂不做：`origin` 的 GC（开启后 compact 成为唯一真相，不能再重建）；定时触发；definition、run、events 的合并；切换时的读取一致性。

## 4. 配置驱动

- 一份 dataset 配置被写入方、compactor、manifest 生成、读取方共享。系统配置从 `vaults` 开始：每项是一个 vault（本地路径，或 bucket 加 prefix），所有路径由 vault 推导。不再区分 vault 和 store。
- **vault = 一个独立的 root = 一个独立的数据湖。** 有自己的 `manifest.json` 与全部 `sources/<source>/datasets/<dataset>/`；vault 之间不共享路径，也不互相引用。
- 配置：`vaults` 至少一项；每项有必填 `name`（`^[A-Za-z0-9_]+$`）、`filesystem`（local、oss、s3）、`identity`（名字或内嵌）、`sources`（可为空）；vault 名在系统内唯一，source 名只在所属 vault 内唯一，重名在加载时报错。系统顶层不再有 `sources`。模块 `setting/_vault.py`（`VaultSetting`）。
- source 声明在 vault 之下，只写所属 vault；dataset 的存储来自 dataset → source → vault，运行入口不需要再传 vault。同一个 provider 要写两个 vault，就在两个 vault 下各声明一次（密钥用 `${ENV}` 复用）；两个实例各有 session 与限流，按账号限流的数据源（如 Tushare）额度会互相占用。
- protocol 层天然支持多 vault：`AssetRead`、`AssetWrite` 由调用方注入 `Storage`，路径一律相对 vault root，没有模块级状态。
- 约定：
  - 同名 source、dataset 可在不同 vault 出现；`run_id` 只在 vault 内保证不重复。
  - compact、manifest、GC 都以单个 vault 为作用域，不跨 vault 合并。
  - 下游 profile 用 `read_from: origin | compact` 选 tier，用 `vault` 名字选 vault（阶段 6 落地）。
  - 不同 vault 可在不同平台、用不同 identity，权限与故障域按 vault 隔离。

## 5. 分层、依赖与数据模型

### Library 与 Server

- **library（core）：** protocol、source 与 dataset、compute、identity、`_client`、asset、system setting。依赖 polars、requests、pyyaml、pydantic、pydantic-settings，云端依赖按 extra 引入（`p_aliyun`、`p_aws`）。**不依赖 duckdb、pyarrow、mcp**，不使用 Arrow 互操作（如 `to_arrow`）。
- **server：** node、mcphost、webhost、explore（DuckDB 沙箱）、manifest 刷新、CLI `fortress up`。依赖 duckdb、pyarrow 等，放在 `node` extra。查询只发生在 server；library 的 `AssetRead` 只 list 并用 polars 读取。
- 依赖方向只能是 server 到 library。`_global` 对 `app.setting.service` 的耦合要拆成 `SystemSetting`（library，`system.yaml`）和 `ServicesSetting`（server，`services.yaml`）。
- extra 命名：`s_<name>` 是 source 依赖，`p_<name>` 是 platform 依赖；旧名字（`tushare`、`aws` 等）作为迁移期别名，迁移完成后删除。
- 守卫测试：屏蔽 duckdb、pyarrow、mcp 的环境里能 import library 的全部模块（`app/tests/test_library_boundary_unit.py`）。

### protocol 模块

```
app/protocol/              # 依赖方向自下而上：_common < constant < run、storage < metadata < asset
  _common/                 IProtocolDomain（记录基类：from_dict、clone、export）、protocol_json（扁平 JSON）
  constant/constant.py     保留列常量；Kind、Tier、WriteMode、EventLevel
  run/                     Run、RunRecord、RunStatus、RunFile
  storage/                 Storage（typing.Protocol）、ObjectInfo、LocalStorage
  metadata/                ColumnAnnotation、AssetDefinition、ColumnDefinition、PartitionHealth、ColumnQuality、PartitionEvent
  asset/                   AssetLayout、AssetLayoutParse、AssetDefinitionHistory、AssetRead、AssetWrite
  tests/                   边界与分层守卫；各子包自带 tests/
```

compact 在 `asset/asset_compact.py`，manifest 在 `resource/vault/manifest.py`（依赖 Vault，不属于 protocol）。文件名与类名一一对应。

- **协议完全自包含：** 不依赖 `resource`、`app.internal`，也不用 `internal/util` 里的工具（`IClock`、`IID` 等）；run_id 的生成在 `Run` 里。`Storage` 是协议内定义的小接口（list、get、put、delete），由 `asset` 实现并注入，依赖方向是 `internal -> protocol`。
- `IProtocolDomain` 只保留 `from_dict`、`clone`、`export`，抽出 protocol 时只需要 polars 和标准库。`protocol/tests/test_protocol_boundary_unit.py` 只允许 `app.protocol` 内部 import，并守住分层方向。
- 除 `asset_read`（读 parquet）、`asset_write`、compact 外，其余模块不需要 polars，可直接给 forge 复用。

### Compute

- 只写的运行时：运行 `run_dataset(s)` 与 `compact` 入口，不做查询；FC、Lambda、Glue 共用同一套入口。
- Glue 用 PySpark session 只当 Python 运行环境，只需要 library wheel 加云端 extra。`requires-python` 保持 `>=3.11,<3.12`。

### 数据模型

- **setting 用 pydantic**：`system.yaml`、`services.yaml` 是外部输入边界，由 pydantic-settings 解析校验，不手写加载器；setting 模型留在 `setting` 模块，解析后交给资源工厂方法构造 dataclass。
- **资源与记录用标准库 dataclass**（`kw_only=True`，不可变的加 `frozen=True`）：vault、asset、source、dataset、compute、identity，以及 run、health、event、definition。治理类资源的 `_authorized` 哨兵、`validate_assignment` 守卫、`model_validator` 不再需要，构造限制用工厂方法加约定。校验写在 `__post_init__`，抛 `ValueError`。资源基类 `IAbstractDomain`，协议记录基类 `IProtocolDomain`，两者互不依赖。
- **已删除 frn、tags 与 source/compute 的自定义 log**：`log` 只有 root 一份（`system.log`）；每个 source、compute 的日志由运行时 `root_stream.clone(name, subdir=..., timezone=...)` 创建，只改名字、文件夹、时区，其余沿用 root；root 没配 `file_path` 时克隆出的日志也不写文件。`setting/_derive.py` 已删除。

## 6. 对现有代码的影响

| 模块 | 处理 |
|---|---|
| `resource/store`、`resource/_global/stores.py`、`setting/_store.py` | 删除，不迁移（约 2.4k 行代码加 2.4k 行测试） |
| `resource/asset` | 保留 Vault→Asset→Assetfile 概念，实现 protocol 的 Storage，拆成 origin 与 compact 两个 asset；文件命名改为 run_id |
| `source/_common/_dataset.py` | `run` 与 metadata 相关方法内部重写；公开签名尽量不变 |
| 4 个 provider 的 `source.py`、`dataset.py` | 移除 store/database 依赖 |
| 53 个 dataset 定义 | 基本不动（无 `write`/`fetch` 覆写） |
| `internal/model` | 已重塑为 protocol 里的 `AssetDefinition`、`PartitionHealth`、`ColumnQuality`、`PartitionEvent`；`ColumnAnnotation` 已移入 `protocol/metadata`，`internal/model` 删除 |
| `compute` | 去掉 store 依赖，运行记录改写为 event 和 run 记录；新增 Glue compute |
| `service/node`、`mcphost`、`webhost` | 约 10 个文件改为读取新的 health、definition、event |
| `setting` | 已合并 vault 和 store 为 `vaults`，删除 frn、tags、source/compute 的 log；拆出 `ServicesSetting` |
| `identity`、`_client`、`accessory` | 不变，直接沿用 |

## 7. 路线图

每个阶段结束都要求测试全绿、ruff 通过，并且产出可单独验证。

| 阶段 | 内容 | 完成标准 |
|---|---|---|
| 0. 冻结协议 | 第 2~4 节定稿，命名确定后不再改动 | 本文件评审通过 |
| 1. 骨架与迁入 | **（已完成）** library 与 server 分层和守卫测试；dataclass 基类；迁入 identity、`_client`、accessory、`internal/util`、source 与 dataset 定义、compute 核心；`setting` 改为 `vaults` | 迁入测试全绿；core 在无 duckdb、pyarrow、mcp 的环境可 import |
| 2. protocol 核心 | **（已完成）** `constant`、layout（location/path 推导、run_id）、保留列、`write`（local）、`read`（origin）、存储接口 | 本地并发写与崩溃点测试通过 |
| 3. meta | **（已完成）** `AssetDefinition`、`AssetDefinitionHistory`、`PartitionHealth`、`PartitionEvent`、`RunRecord`、`RunFile`，全部扁平 JSON | 路径推导出的 meta 互相可查 |
| 4. 接线 | **（已完成）** `BaseDataset` 与 4 个 provider 改用 protocol（见下）；NSWVG 本地端到端 | 现有 dataset 测试迁移后通过 |
| 5. 云端 | **（库侧已完成，OSS 真实冒烟待做）** `ObjectStorage`（S3、OSS 共用）与 `build_storage`；moto 测试。DuckDB httpfs 读取属于 server，随阶段 6 | 真实 OSS 端到端一次通过 |
| 6. 下游消费者 | **（已完成）** `manifest.json` 刷新；node、mcphost、webhost 改读新 meta（见下）。DuckDB httpfs 读取已接上，真实 OSS 未验证 | AI 和 web 可读 definition、health、event |
| 7. compact | **（已完成）** 按第 3 节默认规则实现（见下） | 重复和并发执行幂等；compact 前后读取结果一致；崩溃点不丢数据 |
| 8. compute 与 forge | **（已完成）** Glue compute；compact 作为 compute 任务；forge 的 dbt 宏读取 `manifest.json`（见下） | dbt 在 origin 和 compact 上都能跑通一个 staging 模型 |

阶段 2~4 是关键路径；5 与 6 可并行；7 依赖 2~4，对 5、6 是弱依赖（先在本地验证）。

**进度（2026-12-18）：阶段 1~4、6~8 已完成，阶段 5 库侧已完成（全量 3250 个测试通过，ruff 通过）。剩余只有真实 OSS 冒烟（写入、httpfs 读取、compact 上传）和各阶段「未做」清单里的可选项。**

### 阶段 8 的结果

- **Glue compute**：`ComputeRuntime.GLUE`、`GlueComputeSetting`（`job_name`、`region`、`endpoint_url`、`timeout_seconds` 默认 3600、`poll_seconds` 默认 10、`identity`）、`resource/_client/glue/GlueClient`（`start_job_run`、`get_job_run`，启动不重试）、`resource/compute/glue/GlueCompute`。`submit` 只启动 job run，`external_id` 是 Glue 的 JobRunId，所以任何实例重启后都能 `refresh`；`execute` 启动后轮询直到结束，超过 `timeout_seconds` 记为失败但云端 job 仍在运行。状态映射：SUCCEEDED 完成；STOPPED 取消（`execute` 里当作失败）；FAILED、ERROR、TIMEOUT、EXPIRED 失败；其余视为进行中。Glue 没有返回值，result 只有 `job_run_id`、`state`、`execution_seconds`，做了什么看 vault 的 run 记录。
- **compact 作为 compute 任务**：`app/entrypoint/glue_job.py` 是 Glue job 的脚本，payload 以 JSON 放在 job 参数 `--payload`（其余 Glue 参数忽略），`action` 选 `run_dataset`（默认）或 `compact_dataset`，其余字段交给对应 handler；失败原样抛出使 Glue 标记 FAILED。FC、Lambda 仍各自部署 `run_dataset.handler`、`compact_dataset.handler`。
- **forge 宏**：`apps/app-forge/engine/macros/fortress/fortress_read.sql` 的 `fortress_read(source_name, dataset_name, tier='origin', manifest=none)`，manifest 取参数，其次 dbt var `fortress_manifest`，其次环境变量 `FORTRESS_MANIFEST`（本地路径或 `s3://…/manifest.json`），用 `read_json` 查出 `root`、`tiers`、`compact_run_id`，返回 `read_parquet(...)`：origin 为 `origin/partitions/**/*.parquet`（hive 分区，`hive_types_autocast = false`），compact 为 `compact/partitions/<compact_run_id>-*.parquet`；两个 tier 的分区列都是 VARCHAR，模型换 tier 不用改。数据集不在 manifest 或没有 compact 快照时编译报错。已用本地 vault（NSWVG，含 compact 快照）加一个临时 dbt 项目验证：同一个 staging 模型在 origin 与 compact 上结果和列类型一致。
- 未做：`housing_au`、`stock_cn` 仍读旧 `app-fortress` 的路径，迁移到 `fortress_read` 随这两个项目切换到新 vault 时进行；Glue 的真实运行（job 的 wheel 安装方式、临时磁盘、Python 3.11）未验证；`run_datasets` 批量入口。

### 阶段 7 的结果

- `protocol/asset/asset_compact.py` 的 `AssetCompact(storage, layout, target_bytes)`：`compact(run=None, grace=1h) -> list[RunFile]`。只读 origin，永不改动它。
- 步骤：list origin 的 `partitions/`，按（分区值元组、run_id）排序（一个 origin 文件只含一个 partition 的一个 run，所以文件顺序拼接就已经按（分区键、`_frts_run_datetime`、`_frts_run_id`）有序，不需要排序）；顺序累加文件大小，达到 `target_bytes` 就切一组；每组读取、拼接（`diagonal_relaxed`），分区列作为字符串真实列放在最前，`_frts_` 列保留，写成 `compact/partitions/<run_id>-<seq>.parquet`，旁边写 `compact/health/<run_id>-<seq>.json`（business 列的统计，`definition_hash` 为空，因为一个文件混着多个 definition 版本）。内存里只有一组。
- **提交与切换**：全部文件写完后原子 put `compact/snapshot.json`（`RunFile` 行）。读取方只按 snapshot 读（`AssetRead(layout 的 tier=compact)` 的 `list_files/read/read_snapshot`），不 list 文件夹，因为未完成或被取代的 run 的文件也在那里。compact tier 的 `read(partition)` 在行上过滤，因为文件不按分区切。`AssetRead.read_file(location)` 是单文件读取，分区列由 location 补回。
- **并发与崩溃**：提交前若 snapshot 属于更新的 run，则删除自己的文件并返回 `[]`；写文件失败（含 origin 文件在读取时被 overwrite 删除，`FileNotFoundError`）则删除自己的文件再抛出，重跑即可。提交后只删除 run_id 更小且早于 `grace`（默认 1 小时）的旧文件，这样读取旧 snapshot 的人不会被切断，进行中的 run 也不会被抢。崩溃在任何一次写或删之后，origin 完整，snapshot 指向完整的一份。origin 为空则什么也不写。
- 布局：`AssetLayout.compact_location(run_id, seq)`（五位序号）与 `snapshot_location()` 只有 compact tier 有；`AssetLayoutParse` 对 compact tier 只认 `<run_id>-<seq>` 的名字，且不允许分区文件夹。`AssetWrite.build_health` 改为公开静态方法，compact 共用。
- 入口：`BaseDataset.compact(grace)`、`asset_compact()`、`asset_read(tier)`，`compact_target_mb` 默认 128；`Vault.compact_dataset(source, dataset)`；`app/entrypoint/compact_dataset.py:handler(payload)`（payload 同 run_dataset，不含 params 与 run_id，返回 `run_id`、`file_count`、`row_count`）。
- manifest 新增 `compact_run_id`；有 snapshot 时 `tiers` 为 `origin,compact`。dbt 读 compact 时用 `compact/partitions/<compact_run_id>-*.parquet`。
- 未做：定时触发；compact 的 run 记录与 events（目前只有日志）；跳过 origin 没变化的重复 compact；web 与 AI 对 compact tier 的选择；`origin` 的 GC。上传只经 `Storage.put` 的一次 PUT（内存里的 bytes，每组有界），没有本地临时文件；OSS 的真实写入仍未验证。

### 阶段 6 的结果

- `app/service/` 从旧版迁入：`_common`（auth、oidc、http）、`machine`、`node`（client、dra、service）、`mcphost`、`webhost`，测试一并迁移。守卫测试保证 library 不 import `app.service`、`app.cline`。
- 配置：`setting/service.py` 的 `ServicesSetting` 去掉 tags，文件名沿用 `services.yaml`（不是 `service.yaml`）；`app/service/_common/_settings.py` 的 `ServiceSettings.load(path)` 同时加载 `system.yaml` 与 `services.yaml`，替代 `GlobalSetting`。`NodeServiceSetting` 新增 `manifest_interval_seconds`（默认 300，0 只在启动时写）。服务里的值对象（`Principal`、`MachineSnapshot`、`DRALimits`、`DRAMount`、DRA 结果）改为 frozen dataclass，`DRAMount` 的密钥是 `secret_field`。
- `Vault` 保留 `setting` 与解析后的 `identity`（`resolve_identity` 同时给 `build_storage` 用），DRA 挂载与 manifest 由它们得到位置和凭证。
- **manifest**（`resource/vault/manifest.py`，library，不依赖 duckdb）：`<root>/manifest.json`，扁平 JSON，每个 dataset 一行：`vault`、`source`、`dataset`、`root`、`write_mode`、`partitions`（`year,month`）、`frequency`、`tiers`（`origin`）、`definition_run_id`、`definition_hash8`、`last_run_id`、`last_success_at`、`last_success_rows`、`last_success_files`、`error`、`generated_at`。`root` 是查询引擎能读的位置（本地目录，或 `s3://bucket/prefix`，OSS 也用 `s3://`）。最近一次成功的 run 从 `runs/` 的一次 listing 得出月份，再由新到旧读记录，所以很久以前的 run 也找得到。一个读不出来的 dataset 仍有一行，原因在 `error`。node 启动时写一次，之后按间隔刷新，写失败只记 warning。
- **node** 改为 `NodeService(setting, vaults, machine, node)`：
  - 一个 node 里 source 名只能出现一次（跨 vault 重名在构造时报错），所以 `<source>.<dataset>` 在 node 内唯一，SQL、HTTP、MCP、web 的寻址不变，只在 source、dataset 信息里多一个 `vault`。如要在多个 vault 里放同名 source，再给寻址加 vault 一维。
  - 目录来自声明（source、dataset）加协议文件：`list_assetfiles`（数据文件，`modified_at` 是写出该文件的 run 的开始时间，`since`/`until` 只看文件名）、`list_qualities`（health 整理成质量报告）、`list_definitions`（definition 的各个版本，每个版本带写在它之下的 partition，按文件名的 run_id 归属）；`list_metadatas` 删除。
  - run 记录改为协议的 `RunRecord`：状态 `running`、`success`、`failed`，字段 `id`、`status`、`owner`、`mode`、`assetfile_count`、`height`、`error`、`started_at`、`finished_at`、`duration`；没有 params 与 width。`get_dataset_run` 另带 `events`。
  - 提交 run：先 `start_run` 写出 running 记录使 id 立即可查，线程里再 `dataset.run(run=...)`（redrive 同一个 id）。启动时对 owner 是本 node 的 dataset 调用 `fail_interrupted`，其他地方不调用。
  - DRA：每个有数据文件的 dataset 挂载 origin 的 `partitions/**/*.parquet`，scope 只到 `partitions/` 文件夹；行里带 `_frts_run_id`、`_frts_run_datetime`。
- mcphost 的工具说明、web 控制台（状态徽标、轮询脚本、definition 版本页）改为新的状态词与字段；`fortress start` 用 `ServiceSettings` 并按 system 里的全部 vault 构造 node。
- 未做：真实 OSS 上的 httpfs 读取；forge 的 dbt 宏（阶段 8）；web 与 AI 对 compact tier 的选择（阶段 7 之后）。

### 阶段 5 的结果

- `resource/vault/object_storage.py`：`ObjectStorage(client, prefix)` 实现 `Storage`，S3Client 与 OSSClient 接口一致所以共用一个类；一次 `put` 就是一次 PUT（对象存储本身原子，无 `.tmp`）；list 对 `path` 加尾部 `/`，不会匹配同前缀的兄弟文件夹；地址校验与 `LocalStorage` 相同；以 `/` 结尾的占位对象不列出。
- `build_storage(setting, identity=None)`：local、s3、oss 三种；云端 SDK 在函数内才 import，本地部署不需要 boto3 与阿里云 SDK。identity 优先用传入的，其次 setting 里内嵌的，都没有则用平台默认（AWS 凭证链、Aliyun 默认）；setting 里写的是名字而没传解析后的 identity 报 ValueError，平台不匹配报 ValueError。
- 修复 `OSSClient`：HEAD 404 没有 body，SDK 把 code 报成 `BadErrorResponse` 而不是 `NoSuchKey`，原先 `get_object` 会漏出 `OperationError`，现在与 SDK 自己的 `is_object_exist` 一致，按 404 加这两种 code 处理为 `FileNotFoundError`。
- 测试：moto 上跑 `Storage` 契约（桶根、单层与多层 prefix、超过一页的 list）以及 `AssetWrite`/`AssetRead` 在 S3 上的 overwrite 端到端；OSS 只测构造，真实 OSS 端到端未验证。
- `Vault`（`resource/vault/vault.py`）：一个 vault 的 storage 加它的 sources，是运行的定位点。`Vault.load(system, name)` 用名字解析 identity、node 作 owner、从 `system.log` 克隆每个 source 的 log；`vault.run_dataset(source, dataset, params, run)`。
- 入口 `app/entrypoint/run_dataset.py:handler(payload)`：payload 是 `vault`、`source`、`dataset`、可选 `params`、`run_id`（redrive）；system 配置取自环境变量 `FORTRESS_SYSTEM_SETTING`（默认 `./system.yaml`）；进程内每个 vault 只构造一次。compute 只负责把 payload 送到这个 handler，不认识 vault、source。
- 未做：`run_datasets`（批量）入口。

### 阶段 4 的结果

- `BaseDataset.run(params=None, run=None) -> RunRecord`：`start_run` → `_execute` → `finish_run`，异常则 `fail_run` 并原样抛出，结束后只对本次写出的 partition 调用 `clean`，`clean` 失败只记 warning。传入 `run` 即 redrive。`fail_interrupted(months=None)` 是 dataset 上显式调用的方法，`run` 不会调用它。
- `_execute(writer, run, params)` 默认是 `fetch` → `transform` → 一次 `write`；NSWVG 重写成逐个 provision item 取数、转换、写入（每个 item 一个 partition，内存里只有一个 item），所有 item 试完后有失败才让 run 失败，错误里列出失败的 key，成功 item 的数据保留；`mode` 为 `delta`（默认，只处理还没有 partition 的 item）或 `full`。
- `write_mode` 是 dataset 的 ClassVar，四个 provider 都是 `OVERWRITE`（快照按日期 partition，同一天重跑替换）；守卫测试检查每个 dataset 都声明了它，且名字与分区键符合 layout 规则。
- dataset 新增可选字段 `storage`、`source`、`owner`，由 `BaseSource.dataset()` 注入；没有它们的 dataset 仍可 `fetch`/`transform`，`run` 会报错。`BaseSource.dataset(name)` 每个名字只构造一次并缓存。
- `BaseSource` 新增 `storage`、`owner`（默认 source 名），`from_setting(setting, log_stream=None, storage=None, owner=None)` 与 `SourceFactory.load` 同步。`owner` 应传 `SystemSetting.node`。
- `app/resource/vault/build_storage(vault_setting)` 由 vault 配置得到 `Storage`，目前只有 local，其余抛 `NotImplementedError`（阶段 5）。
- 日志到 event：`RunEvents`（`logging.Handler`，只收创建它的线程里 WARNING 及以上的记录，所以同一 source 并发运行的 dataset 不会串）；metadata 里的 `code`、`partition` 填入 event，否则 code 为 `log_warning`、`log_error`，对象是整个 run。run 的失败本身是记录的 `error`，不再重复成 event。
- 由谁 clone root log：**调用方**（entrypoint、node）。`BaseSource.from_setting` 只接收已经 clone 好的 `log_stream`，不接收 root。
- compute 如何定位运行目标（已定，阶段 5）：compute 不属于 vault，也不认识它；payload 带 `(vault, source, dataset)`，入口在运行侧用 system 配置构造 `Vault` 再运行。`compact` 入口沿用同一个形状。

### 阶段 4 的原始清单（已完成，保留作记录）

- dataset 的 `extract` 已改名为 `fetch`；一次 `run` 对应协议里的一个 run：`start_run` → `fetch`/`transform` → `write` → `finish_run`，异常则 `fail_run`，结束后只对本次写出的 partition 调用 `clean(partitions=...)`。
- dataset 用 `write_mode` 声明 append 或 overwrite；`fail_interrupted` 后来改为显式调用（见第 2 节）。
- dataset 的 `Storage` 取自所属 source 的 vault。
- 把 log 记录（WARNING 及以上、带 run 信息）转成 `PartitionEvent` 的适配器，由 `start_run`、`finish_run`、`fail_run` 的 `events` 参数传入（协议不依赖 `LogStream`）。
- NSWVG 的 `run`（delta、full 两种模式）重写，现在只留 `discover(mode, existing)`。
- 由谁 clone root log：调用方（entrypoint、node），还是 `from_setting` 接收 root 后自己 clone。现在 `BaseSource`、`BaseCompute` 只接收调用方传入的 `log_stream`，不传就用不写文件的默认流。
- compute 如何定位运行目标：compute 不属于 vault，运行 `run_dataset` 与 `compact` 用 `(vault, source, dataset)` 定位；入口签名与配置里 compute 如何选择 vault，一起定。

### 阶段 1 的取舍（仍有效）

- `BaseDataset` 只剩 `fetch` 与 `transform`；`write`、`run`、metadata、run 记录都在阶段 4 由 `AssetWrite` 接上（已完成）。
- `BaseSource.dataset()` 由基类实现，provider 通过 `_dataset_kwargs(klass)` 提供字段；`from_setting(setting, log_stream=None)`。
- `BaseCompute` 的 run 只在内存里（无 `lookup`、`list_runs`），`from_setting(setting, identity=None, log_stream=None)`，setting 里写成名字的 identity 由调用方解析后传入。
- source 无 `timezone`，数据一律 UTC；`log.timezone` 只用于展示，写错会在构造 `LogStream` 时报错；`log.file_path` 默认 `None`（云端只走 console）；`file_max_items` 默认 10000。
- `secret_field()` 声明的字段不进 repr，`export` 里打码；identity 的 secret 是普通 `str`。名字以 `_` 开头且 `init=False` 的字段是私有状态，不进 `export`。
- 未迁入：`_global`、asset、store（随 protocol 重写）、`app/entrypoint`。

## 8. 风险与未决事项

- AWS 已验证可用；真实 OSS 环境至今未端到端验证，阶段 5 的主要不确定性在此；OSS 的 S3 兼容 vhost 写入未验证，所以 compact 上传走 `_client`。
- 路径中的 `..` 绕过（P0 发现 s3 的 `..` 会被 DuckDB 规范化）：sandbox 读取继续用最小权限 RAM/IAM 策略加路径守卫。
- 同一 run 对同一 partition 调用两次 `write` 会直接覆盖（与重试无法区分），所以每个 run 对同一 partition 只调用一次 `write`；一次取数装不进内存的 dataset（如 NSWVG 的逐文件处理）按 partition 分批 `write`，各批 partition 不重叠。
- definition 的 dtype 由 df 推导，全空列是 `Null`，上游类型波动会产生很多版本，必要时在 dataset 层明确类型。
- Glue 版本的 Python 必须是 3.11，还需确认 library 的安装方式（wheel 或 `--additional-python-modules`）和临时磁盘大小（compact 按组下载，需容纳一个目标体积）。
- setting 继续依赖 pydantic，library 无法零 pydantic；资源与记录层不依赖它，避免渗入协议。
- 测试迁移（基线 3457 个）几乎占整体工作量的一半；asset、dataset、service 的测试需要逐个对照改写，store 的测试随模块丢弃。
