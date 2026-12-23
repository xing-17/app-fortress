# Tushare 数据源规格

本文记录 `app/resource/source/tushare/` 下每个数据集的性质、取数方式和内容，供审计使用。
表中的取数参数来自各数据集类的声明，行数为 2026-12-18 一个交易日的实测值（本地 vault）。改动数据集时请同步更新本文。

## 1. 总览

| 项目 | 内容 |
|---|---|
| 提供方 | Tushare（中国第三方数据组织），`provider = tushare` |
| 时区 | 数据集内所有日期按 `Asia/Shanghai` 解释，Tushare 的日期是中国日期 |
| 写入模式 | 全部数据集 `overwrite`：同一分区重跑会替换，不会产生重复记录 |
| 数据集数量 | 40 个：31 个 `delta_*`（增量，按日期分区），9 个 `full_*`（全量快照，按 `snapshotdate` 分区） |
| 配置 | `settings/system.yaml` 的 `fnt_local` vault 下 `tushare` 数据源，密钥用 `${FORTRESS_TUSHARE_KEY}`（本地读 `settings/.env`） |
| 依赖 | 可选 extra `s_tushare`（`tushare`、`six`） |

## 2. 两类数据集

### 2.1 `delta_*`：增量，分区键 `date`

- `date` 是事实日期，不是运行日：多数是 `trade_date`，`delta_fund_dividend` 是公告日 `ann_date`，`delta_rate_lpr` 和 `delta_rate_shibor` 是它们自己的 `date`，`delta_fx_dayline` 的 `trade_date` 是 GMT 日期。所以晚到的数据或回补的数据，都会落在它所描述的那一天的分区里，重跑只覆盖那一天。
- 一次运行可能写入多个分区，也可能一个都不写（非交易日、周末、LPR 未发布的日子，Tushare 返回空，运行记为成功，0 个文件）。
- 非交易日不做特殊处理，直接请求，返回空。按代码取数的四个数据集例外，见第 3 节第 5 条。

### 2.2 `full_*`：全量快照，分区键 `snapshotdate`

- 每次运行抓取整张表，`snapshotdate` 是抓取当天（中国日期）。同一天重跑覆盖当天快照，不同天的快照并存。
- 没有日期窗口，不能按日期回补，回补脚本不跑这一类。

ST 变更按发布日期取数，新股将发行日映射为同一天的 start_date 和 end_date。管理层薪酬接口要求股票代码，默认从 stock_basic 取上市、退市和暂停上市代码，每批 5 个，按公告日窗口在本地过滤。接口的 end_date 指报告期，不能用作公告日上界。该数据集每次都需扫描历史，回补宜一次传完整日期范围。

## 3. delta 的取数规则（基类 `TushareDeltaDataset`）

1. **一次调用只取一天**。Tushare 对单次查询的 `offset` 上限是 100000，窗口越长越容易超过，所以窗口 `start_date` .. `end_date` 在基类里被拆成逐日调用后合并。给定单日参数（见 `date_param`）则只调用一次。
2. **默认只取今天**（中国时间）。没有给 `start_date`、`end_date` 和日期参数时，窗口是 `today - lookback_days` .. `today`，`lookback_days` 默认 0。例外见第 4 节：`delta_stock_suspend`、`delta_etf_sharesize`、`delta_index_global_main_dayline`、`delta_fx_dayline`、`delta_fund_dividend` 默认取昨天和今天。`delta_stock_ipo` 默认回看 20 天，见 4.3。
3. **日期参数名**由 `date_param` 声明，默认 `trade_date`；`fund_div` 用 `ann_date`，`shibor` 和 `shibor_lpr` 用 `date`。这些参数名已用真实 token 逐个验证。
4. **`fields` 默认是 `origin` 的全部列**，否则 Tushare 会漏掉部分列。
5. **按代码取数**（`code_list`）：沪市和深市申赎清单单日数据量接近或超过 10 万行，所以先用 `etf_basic` 列出该交易所的全部 ETF（含已退市），每个代码调用一次，窗口原样传给接口。这时窗口要保持很短，回补脚本是一天一个 run。
   - **交易日检查**：沪市和深市申赎清单（`trading_days_only = True`）以及筹码数据集（按股票代码取数），取数前先用上交所日历（`trade_cal`，`is_open=1`）查一次。窗口内没有交易日就直接返回空表，不再逐代码调用，周末和节假日因此不产生每个代码一次的调用；有交易日时，窗口收窄到第一个和最后一个交易日。指定 `ts_code` 时不查日历。日历接口失败会让 run 失败，不当作休市。`delta_stock_rewards` 按公告日分区，公告可以发在非交易日，所以不用这个检查。
6. **限流**：每个数据集有 `coolant`（两次调用之间固定休眠）和默认 `jitter`（0 到 0.2 秒随机），调用失败按 `retry` 重试 3 次，间隔 30 秒。技术因子接口每分钟只有 30 次，所以休眠 2 秒。一次 run 内按天循环才会休眠，两个 run 之间不休眠，回补要自己控制节奏。声明了 `rate_per_minute` 的数据集（申赎清单、筹码和管理层薪酬）改用限速器：一次 run 内所有线程的每一次 API 调用（含分页和 `etf_basic`）共用一个限速器，不再用 `coolant` 和 `jitter`。
7. **并发**：`max_workers` 默认 1（串行）。两个申赎清单设为 4 个线程，按 ETF 代码并发取数，限速 400 次/分钟（10000 积分以上是 500 次/分钟）。筹码成本与胜率按股票代码使用 4 个线程，共享 240 次/分钟，按[特色数据频次](https://tushare.pro/document/1?doc_id=290)的 300 次/分钟预留 20% 余量。线程只在 `fetch` 内部，结果按代码顺序合并，`transform` 和写入仍是一次；任何一个代码最终失败，整个 run 失败，不写入。
8. **运行日志**：基类 `run` 会记录调用参数、开始和结束时间（中国时间）、耗时、成功或失败（失败带异常）。
7. **空结果**：`fetch` 没有任何数据时返回无列的空表，写入层对空表直接跳过，不报错。

## 4. 例外记录

### 4.0 `lookback_days = 1` 的四个数据集（2026-12-21 确认）

停复牌数据在 09:25 和 20:30 均查询昨天和今天，次日补齐 21:28 的晚间更新。下面四个默认取昨天和今天，由次日 08:45（北京时间）的盘前任务补齐前一天的数据。原因是它们在当天晚上 20:30 取不到完整数据：

| 数据集 | 当天晚上 20:30 的情况 | 次日盘前能否补齐 |
|---|---|---|
| `delta_etf_sharesize` | 交易所次日 08:30 左右才发布上一交易日的数据，海外 ETF 更晚，当天取到的是空 | 能（海外 ETF 可能仍有晚到的行，见 4.1） |
| `delta_index_global_main_dayline` | 美股指数收盘在北京时间次日 05:00 左右，当天没有美股数据；恒生、日经当天就有 | 能 |
| `delta_fx_dayline` | `trade_date` 是 GMT 日期，GMT 当天到北京时间次日 08:00 才结束，晚上取到的是不完整的日线 | 能（08:45 时昨天的 GMT 日已结束） |
| `delta_fund_dividend` | 按公告日分区，20:30 之后发布的公告会漏掉 | 能（次日重写昨天的分区） |

- **调度**：这四个数据集在 `ynt-cloud` 的 `fortress/module.yml` 里放进了盘前任务 `fortress-run-tushare-premarket-datasets`（08:45 北京时间，UTC 00:45）。盘后任务 `fortress-run-tushare-postmarket-datasets`（20:30 北京时间，UTC 12:30）对后三个仍然会跑，当天已有的数据（如恒生、日经、当天上午的公告）先落地，次日盘前再整体重写；`delta_etf_sharesize` 不在盘后任务里。
- **是否产生重复**：不会，写入是 `overwrite`，两天的窗口只是多重写昨天的分区。
- **对回补的影响**：回补脚本显式传了 `start_date` 和 `end_date`，不使用 `lookback_days`，所以回补某一天只请求那一天。
- **漏跑的风险**：如果盘前任务某天没跑，当天晚上取到的不完整数据（FX 日线、美股指数、晚到的分红公告）会一直留着，需要手动回补那一天。
- **给 `delta_fund_dividend` 传 `ts_code`、`ex_date` 等过滤参数而不传 `ann_date` 时**，会按默认窗口（昨天和今天）各调用一次。

### 4.1 `delta_etf_sharesize` 保留 `lookback_days = 1`

- **规则**：默认取昨天和今天两天（`lookback_days = 1`），这一类数据集的完整列表见 4.0。
- **原因**：交易所在次日早上约 08:30 才分批发布前一交易日的份额和规模，海外 ETF 更晚。如果只取今天，运行当天永远是空的；取昨天才能拿到完整数据，之前几天晚到的行也会被后续运行重写所在日期的分区补上。
- **是否产生重复**：不会。写入是 `overwrite`，每个日期分区被后续运行整体替换，两天的窗口只是多重写昨天的分区。
- **对回补的影响**：回补脚本显式传了 `start_date` 和 `end_date`，不使用 `lookback_days`，所以回补某一天就只请求那一天。
- **如何改回只取今天**：删除 `delta_etf_sharesize.py` 里的 `lookback_days: ClassVar[int] = 1`。改回后需要自己保证在次日早上 08:30 之后再回补前一天，否则该数据集会长期缺数据。

### 4.2 `delta_etf_techfactor` 和 `delta_index_techfactor` 的限流

两个技术因子接口每分钟 30 次（5000 积分，8000 积分以上 500 次），休眠固定 2 秒。回补多天时，脚本里每一天是一个独立的 run，不会自动再休眠，这是审计时要注意的点。

### 4.3 `delta_stock_ipo` 的 `lookback_days = 20`（2026-12-23 实测）

- **原因**：`new_share` 按发行日 `ipo_date` 分区。发行日当天写入的行里，`issue_date`（上市日）是空，`ballot`（中签率）是占位的 0.00，要在之后几天才补上。2026-12-23 实测：`ipo_date` 为 1216 的行 `issue_date` 仍为空（5 个交易日后）、`ballot` 已为 0.02；1222 和 1223 的 `ballot` 都是 0.00。
- **为什么是 20**：近期 7 只新股从发行日到上市日是 9 到 13 个自然日，20 天覆盖 13 天并留有余量。实测只能看出当前哪些列是空的，看不出 `issue_date` 在上市前几天才有值，所以宁大勿小。窗口外的行不会再更新。
- **成本**：窗口 21 天就是每个 run 21 次 `new_share` 小调用，没有休眠限速。
- **是否产生重复或误删**：不会。写入是 `overwrite`；窗口内没有新股的日子返回空表，写入层跳过，不会清掉已有分区。
- **调度**：只在盘后任务（`delta_*` 通配）里跑，不需要进盘前任务。
- **对回补的影响**：回补脚本显式传了 `start_date` 和 `end_date`，不使用 `lookback_days`。回补的历史日期数据已经完整。
- **注意**：`new_share` 也会返回未来发行日的行，价格、市盈率、募集资金都是 0 占位，这些行落在它们自己的发行日分区，当天及之后的 run 会重写。

## 5. delta 数据集清单

| 数据集 | 接口 | `date_param` | 取数方式 | 分页（行数 × 最大页数） | 休眠 | 列数 | 单日行数 | 内容和说明 |
|---|---|---|---|---|---|---|---|---|
| `delta_etf_adjfactor` | `fund_adj` | `trade_date` | 按天 | 2000 × 100 | 0 | 3 | 2,252 | ETF 复权因子 |
| `delta_etf_dayline` | `fund_daily` | `trade_date` | 按天 | 5000 × 100 | 0 | 11 | 2,191 | ETF 日线行情（开高低收、成交量、成交额）。接口要求 `ts_code` 或 `trade_date` 至少一个，窗口单独不行 |
| `delta_stock_st_change` | `st` | `pub_date` | 按天 | 1000 × 100 | 0 | 7 | 未实测 | ST风险警示变更 |
| `delta_stock_ipo` | `new_share` | `ipo_date` | 按天 | 2000 × 100 | 0 | 12 | 未实测 | 新股发行 |
| `delta_stock_rewards` | `stk_rewards` | `ann_date` | 按代码分批，公告日过滤 | 1000 × 100 | 100 次/分钟 | 7 | 未实测 | 管理层薪酬和持股 |
| `delta_stock_chips` | `cyq_perf` | `trade_date` | 按股票 | 6000 × 100 | 240 次/分钟，4 线程 | 11 | 未实测 | A股筹码成本与胜率，2018-02-01 起。按上市区间筛选 L、D、P 股票，每只股票一次查询整个窗口，回补宜合并日期以节省每日额度 |
| `delta_stock_dayline` | `daily` | `trade_date` | 按天 | 6000 × 100 | 0 | 13 | 未实测 | 未复权日线，停牌期间无数据 |
| `delta_stock_limit` | `stk_limit` | `trade_date` | 按天 | 5800 × 100 | 0 | 7 | 未实测 | 全市场涨跌停价，保留 A/B 股和基金 |
| `delta_stock_suspend` | `suspend_d` | `trade_date` | 按天 | 5000 × 100 | 0 | 4 | 未实测 | 每日停复牌及日内停牌时段 |
| `delta_stock_adjfactor` | `adj_factor` | `trade_date` | 按天 | 5000 × 100 | 0 | 3 | 未实测 | 股票复权因子 |
| `delta_stock_basicindicator` | `daily_basic` | `trade_date` | 按天 | 6000 × 100 | 0 | 19 | 未实测 | 股票每日基本面指标 |
| `delta_stock_st` | `stock_st` | `trade_date` | 按天 | 1000 × 100 | 0 | 5 | 未实测 | 每日 ST 股票列表，历史从 2000-01-01 起 |
| `delta_etf_limit` | `etf_limit` | `trade_date` | 按天 | 3000 × 100 | 0 | 7 | 2,256 | ETF 每日涨跌停价。当天 08:40 左右发布，之前运行取不到今天 |
| `delta_etf_sharesize` | `etf_share_size` | `trade_date` | 按天，**默认昨天加今天** | 5000 × 100 | 0 | 8 | 1,754 | ETF 份额和规模，次日 08:30 左右发布，见 4.0 和 4.1 |
| `delta_etf_shbasket` | `etf_sh_cons` | `trade_date` | **按 ETF 代码**（沪市，`etf_basic`） | 3000 × 300 | 限速 400/分钟，4 线程 | 10 | 121,246 | 沪市 ETF 申赎清单（PCF）成分明细，盘前披露。单日超过 10 万行，必须按代码取，需要 8000 积分 |
| `delta_etf_szbasket` | `etf_sz_cons` | `trade_date` | **按 ETF 代码**（深市，`etf_basic`） | 3000 × 300 | 限速 400/分钟，4 线程 | 11 | 84,242 | 深市 ETF 申赎清单（PCF）成分明细，现金替代列与沪市不同。单日已接近上限 |
| `delta_etf_techfactor` | `fund_factor_pro` | `trade_date` | 按天 | 8000 × 100 | 2 | 90 | 2,191 | ETF 技术因子（专业版，未复权 `_bfq`），每分钟 30 次 |
| `delta_fund_dividend` | `fund_div` | `ann_date` | 按天（按公告日），**默认昨天加今天** | 2000 × 100 | 0.3 | 16 | 54 | 公募基金（含 ETF）分红，`date` 是公告日，不是除息日，见 4.0 |
| `delta_future_dayline` | `fut_daily` | `trade_date` | 按天 | 2000 × 100 | 0 | 16 | 1,099 | 期货日线，一次返回全部交易所全部合约 |
| `delta_fx_dayline` | `fx_daily` | `trade_date` | 按天，**默认昨天加今天** | 1000 × 100 | 0 | 11 | 101 | 外汇日线（FXCM），含买价和卖价，另有指数、债券、利率类代码，`trade_date` 是 GMT 日期，见 4.0 |
| `delta_fx_midrate` | `fx_midrate` | `trade_date` | 按天 | 3000 × 100 | 0 | 3 | 25 | 人民币汇率中间价（CFETS），对 25 种货币 |
| `delta_index_global_main_dayline` | `index_global` | `trade_date` | 按天，**默认昨天加今天** | 4000 × 100 | 0 | 12 | 21 | 全球主要指数日线（恒生、道琼斯、标普、纳斯达克、日经等），美股次日凌晨才收盘，见 4.0 |
| `delta_index_main_dayline` | `index_dailybasic` | `trade_date` | 按天 | 3000 × 10 | 0.3 | 12 | 38 | 主要指数每日指标（市值、换手、市盈率、市净率），文档列 9 个指数，实际返回约 38 个 |
| `delta_index_sw_dayline` | `sw_daily` | `trade_date` | 按天 | 4000 × 100 | 0 | 15 | 439 | 申万行业指数日线（2021 版） |
| `delta_index_techfactor` | `idx_factor_pro` | `trade_date` | 按天 | 8000 × 100 | 2 | 89 | 3,157 | 指数技术因子（专业版，未复权），覆盖市场、申万、中信指数 |
| `delta_market_dailyinfo` | `daily_info` | `trade_date` | 按天 | 4000 × 100 | 0 | 14 | 11 | 沪深交易所按板块的每日交易统计，深交所的 `tr` 为空 |
| `delta_option_dayline` | `opt_daily` | `trade_date` | 按天 | 15000 × 100 | 0 | 13 | 26,920 | 期权日线，全部交易所，其中商品期权最多，合约条款在 `opt_basic`，不在这里 |
| `delta_option_factor` | `opt_factor` | `trade_date` | 按天 | 6000 × 100 | 0 | 11 | 1,432 | 沪深交易所期权风险指标（希腊字母），不含隐含波动率，需要 6000 积分，数据从 2025-02 开始 |
| `delta_rate_lpr` | `shibor_lpr` | `date` | 按天 | 4000 × 100 | 0 | 3 | 0 到 2 | 贷款市场报价利率（1 年期、5 年期以上），每月 20 日 09:00 发布，其余日子为空，`1y`、`5y` 重命名为 `lpr_1y`、`lpr_5y` |
| `delta_rate_shibor` | `shibor` | `date` | 按天 | 2000 × 100 | 0 | 9 | 1 | Shibor 利率（隔夜到 1 年），每个交易日 11:00 左右发布，列名重命名为 `rate_on`、`rate_1w` 等 |

## 6. full 数据集清单

| 数据集 | 接口 | 分页 | 列数 | 内容和说明 |
|---|---|---|---|---|
| `full_tradedates` | `trade_cal` | 5000 × 10 | 4 | 交易日历（交易所、日历日期、是否交易日、上一个交易日） |
| `full_stock_list` | `stock_basic` | 6000 × 10 | 17 | 股票基础信息，默认分别查询 L、D、P、G（Tushare 不支持 `UN`），支持指定 list_status |
| `full_etf_list` | `etf_basic` | 5000 × 10 | 14 | ETF 列表（含上市状态、交易所）。`delta_etf_shbasket` 和 `delta_etf_szbasket` 的代码来源接口同为 `etf_basic` |
| `full_etf_index` | `etf_index` | 5000 × 10 | 8 | ETF 跟踪的基准指数 |
| `full_index_list` | `index_basic` | 8000 × 10 | 13 | 指数列表，单次约 10,857 行 |
| `full_index_sw_2021_l1_list` | `index_classify` | 2000 × 10 | 7 | 申万 2021 一级行业列表 |
| `full_index_sw_2021_l2_list` | `index_classify` | 2000 × 10 | 7 | 申万 2021 二级行业列表，同一级，固定 `level=L2` |
| `full_index_sw_2021_l3_list` | `index_classify` | 2000 × 10 | 7 | 申万 2021 三级行业列表，同一级，固定 `level=L3` |
| `full_index_sw_member` | `index_member_all` | 2000 × 100 | 11 | 申万行业成分。接口默认只返回当前成分，剔除的成分要用 `is_new=N`，所以调用两次并合并，得到带纳入、剔除日期的完整成分 |

## 7. 数据可得时间与调度（2026-12-21 核实）

以下时间是北京时间。"文档"是 Tushare 接口文档，"代码"是本目录数据集的说明，"未验证"是文档没写时间、按常识的判断，还没有实测。

| 数据集 | 数据可得时间 | 依据 | 在哪个任务里取 |
|---|---|---|---|
| `delta_stock_chips` | 每日约 18:00 至 19:00 | [文档](https://tushare.pro/document/2?doc_id=293) | 盘后 20:30 |
| `delta_stock_dayline` | 15:00–16:00 | [文档](https://tushare.pro/document/2?doc_id=27) | 盘后 20:30 |
| `delta_stock_limit` | 交易日约 09:00 | [文档](https://tushare.pro/document/2?doc_id=183) | 盘前 09:25 |
| `delta_stock_suspend` | 每天更新 10 次，最后一次 21:28，入库稍晚 | [文档](https://tushare.pro/document/2?doc_id=214) | 盘前 09:25 和盘后 20:30，默认昨天加今天 |
| `delta_stock_adjfactor` | 09:15–09:20 | [文档](https://tushare.pro/document/2?doc_id=28) | 盘前 09:25 |
| `delta_stock_basicindicator` | 15:00–17:00 | [文档](https://tushare.pro/document/2?doc_id=32) | 盘后 20:30 |
| `delta_stock_st` | 每天上午 09:20 更新 | [文档](https://tushare.pro/document/2?doc_id=397) | 盘前 09:25 取当天 |
| `delta_etf_limit` | 当天 08:40 | 代码 | 盘前 |
| `delta_etf_shbasket`、`delta_etf_szbasket` | 当天盘前披露 | 代码 | 盘前 |
| `delta_etf_adjfactor` | 文档没写，08:45 能不能取到当天要实测 | 未验证 | 盘前和盘后各取一次，默认只取当天，见下 |
| `delta_etf_sharesize` | 次日 08:30 左右 | 文档 | 盘前，默认昨天加今天 |
| `delta_index_global_main_dayline` | 恒生、日经当天；美股次日 05:00 左右 | 常识 | 盘前（昨天加今天），盘后也跑 |
| `delta_fx_dayline` | GMT 日结束后，即次日 08:00 | 代码 | 盘前（昨天加今天），盘后也跑 |
| `delta_fund_dividend` | 公告日当天陆续发布，晚间也有 | 常识 | 盘前（昨天加今天），盘后也跑 |
| `delta_index_sw_dayline` | 当天 18:30 | 文档 | 盘后 |
| `delta_rate_shibor` | 当天 11:00 左右 | 代码 | 盘后 |
| `delta_rate_lpr` | 每月 20 日 09:00，遇节假日顺延 | 代码 | 盘后 |
| `delta_etf_dayline`、`delta_etf_techfactor`、`delta_index_techfactor`、`delta_future_dayline`、`delta_option_dayline`、`delta_option_factor`、`delta_index_main_dayline`、`delta_market_dailyinfo`、`delta_fx_midrate` | 当天收盘后，具体时间文档没写 | 未验证 | 盘后 |

- `delta_etf_adjfactor` 盘前和盘后各取一次，默认只取当天（`lookback_days = 0`）。文档没写它几点发布，所以两次都跑：08:45 取到就先落地，取不到是空表，写入层跳过，不报错；20:30 再取一次，同一天的分区被整体覆盖，不会重复。实测出它的发布时间后，可以只保留其中一个。
- 三个 Tushare FC 任务在 `app-ynt-cloud` 的 `platforms/ynt-cloud/modules/fortress/module.yml`：盘前 08:45（UTC 00:45）、盘前 ST、股票复权因子、涨跌停价和停复牌 09:25（UTC 01:25）和盘后 20:30（UTC 12:30），cron 按 UTC 写。
- 盘后任务 20:30 能取到的当天数据，以收盘后行情为主；上表"未验证"的时间要等一个交易日实测，记下每个数据集第一次能取到当天数据的时间。

### 7.1 本地回补一天的耗时（2026-12-21 实测和推算）

- 一天全量（20 个 `delta_*`）约 45 分钟，大头是沪市和深市申赎清单：沪市 1236 个代码、每个约 1.16 秒，约 24 分钟；深市按同样速度约 15 到 20 分钟（代码数没查到，是估计）；其余数据集合计不到 2 分钟。
- 回补多天时每多一天约 45 分钟，补 5 天以上就要考虑分段跑。
- 回补进程没有断点续跑，中断后只能从头跑，运行记录里会留下状态是 `running` 的记录。2026-12-21 14:15 一次本地回补停在 `delta_etf_shbasket` 的 800/1236 个代码，进程已不存在。

## 8. 已知限制

- **`delta_etf_shbasket` 和 `delta_etf_szbasket` 单日调用次数多**：一天约 1200 次以上调用（每只 ETF 一次），悉尼网络下沪市一天约 23 分钟，大陆服务器会快很多。一年回补约几十万次调用，要注意 Tushare 的分钟限流。
- **深市申赎清单单日 84,242 行**，离 offset 上限 100000 还剩约 16%，所以按代码取数；沪市单日 121,246 行已经超限。
- **没有收录的接口**：`yc_cb`（中债国债收益率曲线，`delta_rate_cbyield`）账号没有权限，数据集已于 2026-12-21 移除。
- **样本说明**：单日行数只有 2026-12-18 一天，ETF 和期权的数量逐年增长，历史每天的行数比现在少，未来会更多。

## 9. 回补

[test.py](../../../../test.py) 是本地回补脚本：

- 日期范围由脚本顶部的 `START`、`END` 决定，默认只补 2026-12-18。
- 按天循环，每天对每个 `delta_*` 数据集各跑一次，每次 run 只写一个 `date` 分区，同一天重跑会覆盖。
- 某个数据集失败时记录下来继续跑，最后汇总失败项，有失败时退出码为 1。
- 回补跑完之后，建议对小文件做一次 compact。

## 10. 变更记录

| 日期 | 变更 |
|---|---|
| 2026-12-21 | 本地 `fnt` 节点新增 `tushare` 数据源 |
| 2026-12-21 | `delta_*` 改为一次调用只取一天，默认窗口改为只取今天（`delta_etf_sharesize` 例外，见 4.1） |
| 2026-12-21 | 沪市和深市申赎清单改为按 ETF 代码取数，避免 offset 超过 100000 |
| 2026-12-21 | `delta_etf_dayline`、`delta_etf_techfactor` 修复只给窗口时接口报错的问题 |
| 2026-12-21 | 写入层对空表（无列）直接跳过，修复无数据日 `delta_rate_lpr` 等写入失败 |
| 2026-12-21 | 移除 `delta_rate_cbyield`（无接口权限） |
| 2026-12-21 | `delta_index_global_main_dayline`、`delta_fx_dayline`、`delta_fund_dividend` 改为默认取昨天和今天，并加入盘前任务，见 4.0 |
| 2026-12-21 | 新增第 7 节，记录各数据集的可得时间和调度 |
| 2026-12-21 | `delta_etf_adjfactor` 盘前盘后各取一次（发布时间未验证） |
| 2026-12-23 | 两个申赎清单改为 4 线程并发、限速 400 次/分钟；基类 `run` 记录参数、起止时间、耗时和结果 |
