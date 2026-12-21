# Tushare 数据源规格

本文记录 `app/resource/source/tushare/` 下每个数据集的性质、取数方式和内容，供审计使用。
表中的取数参数来自各数据集类的声明，行数为 2026-12-18 一个交易日的实测值（本地 vault）。改动数据集时请同步更新本文。

## 1. 总览

| 项目 | 内容 |
|---|---|
| 提供方 | Tushare（中国第三方数据组织），`provider = tushare` |
| 时区 | 数据集内所有日期按 `Asia/Shanghai` 解释，Tushare 的日期是中国日期 |
| 写入模式 | 全部数据集 `overwrite`：同一分区重跑会替换，不会产生重复记录 |
| 数据集数量 | 28 个：20 个 `delta_*`（增量，按日期分区），8 个 `full_*`（全量快照，按 `snapshotdate` 分区） |
| 配置 | `settings/system.yaml` 的 `fnt_local` vault 下 `tushare` 数据源，密钥用 `${FORTRESS_TUSHARE_KEY}`（本地读 `settings/.env`） |
| 依赖 | 可选 extra `s_tushare`（`tushare`、`six`） |

## 2. 两类数据集

### 2.1 `delta_*`：增量，分区键 `date`

- `date` 是事实日期，不是运行日：多数是 `trade_date`，`delta_fund_dividend` 是公告日 `ann_date`，`delta_rate_lpr` 和 `delta_rate_shibor` 是它们自己的 `date`，`delta_fx_dayline` 的 `trade_date` 是 GMT 日期。所以晚到的数据或回补的数据，都会落在它所描述的那一天的分区里，重跑只覆盖那一天。
- 一次运行可能写入多个分区，也可能一个都不写（非交易日、周末、LPR 未发布的日子，Tushare 返回空，运行记为成功，0 个文件）。
- 非交易日不做特殊处理，直接请求，返回空。

### 2.2 `full_*`：全量快照，分区键 `snapshotdate`

- 每次运行抓取整张表，`snapshotdate` 是抓取当天（中国日期）。同一天重跑覆盖当天快照，不同天的快照并存。
- 没有日期窗口，不能按日期回补，回补脚本不跑这一类。

## 3. delta 的取数规则（基类 `TushareDeltaDataset`）

1. **一次调用只取一天**。Tushare 对单次查询的 `offset` 上限是 100000，窗口越长越容易超过，所以窗口 `start_date` .. `end_date` 在基类里被拆成逐日调用后合并。给定单日参数（见 `date_param`）则只调用一次。
2. **默认只取今天**（中国时间）。没有给 `start_date`、`end_date` 和日期参数时，窗口是 `today - lookback_days` .. `today`，`lookback_days` 默认 0。例外见第 4 节。
3. **日期参数名**由 `date_param` 声明，默认 `trade_date`；`fund_div` 用 `ann_date`，`shibor` 和 `shibor_lpr` 用 `date`。这些参数名已用真实 token 逐个验证。
4. **`fields` 默认是 `origin` 的全部列**，否则 Tushare 会漏掉部分列。
5. **按代码取数**（`code_list`）：沪市和深市申赎清单单日数据量接近或超过 10 万行，所以先用 `etf_basic` 列出该交易所的全部 ETF（含已退市），每个代码调用一次，窗口原样传给接口。这时窗口要保持很短，回补脚本是一天一个 run。
6. **限流**：每个数据集有 `coolant`（两次调用之间固定休眠）和默认 `jitter`（0 到 0.2 秒随机），调用失败按 `retry` 重试 3 次，间隔 30 秒。技术因子接口每分钟只有 30 次，所以休眠 2 秒。一次 run 内按天循环才会休眠，两个 run 之间不休眠，回补要自己控制节奏。
7. **空结果**：`fetch` 没有任何数据时返回无列的空表，写入层对空表直接跳过，不报错。

## 4. 例外记录

### 4.1 `delta_etf_sharesize` 保留 `lookback_days = 1`（2026-12-21 确认）

- **规则**：其余所有 `delta_*` 默认只取今天，唯独这个数据集默认取昨天和今天两天。
- **原因**：交易所在次日早上约 08:30 才分批发布前一交易日的份额和规模，海外 ETF 更晚。如果只取今天，运行当天永远是空的；取昨天才能拿到完整数据，之前几天晚到的行也会被后续运行重写所在日期的分区补上。
- **是否产生重复**：不会。写入是 `overwrite`，每个日期分区被后续运行整体替换，两天的窗口只是多重写昨天的分区。
- **对回补的影响**：回补脚本显式传了 `start_date` 和 `end_date`，不使用 `lookback_days`，所以回补某一天就只请求那一天。
- **如何改回只取今天**：删除 `delta_etf_sharesize.py` 里的 `lookback_days: ClassVar[int] = 1`。改回后需要自己保证在次日早上 08:30 之后再回补前一天，否则该数据集会长期缺数据。

### 4.2 `delta_etf_techfactor` 和 `delta_index_techfactor` 的限流

两个技术因子接口每分钟 30 次（5000 积分，8000 积分以上 500 次），休眠固定 2 秒。回补多天时，脚本里每一天是一个独立的 run，不会自动再休眠，这是审计时要注意的点。

## 5. delta 数据集清单

| 数据集 | 接口 | `date_param` | 取数方式 | 分页（行数 × 最大页数） | 休眠 | 列数 | 单日行数 | 内容和说明 |
|---|---|---|---|---|---|---|---|---|
| `delta_etf_adjfactor` | `fund_adj` | `trade_date` | 按天 | 2000 × 100 | 0 | 3 | 2,252 | ETF 复权因子 |
| `delta_etf_dayline` | `fund_daily` | `trade_date` | 按天 | 5000 × 100 | 0 | 11 | 2,191 | ETF 日线行情（开高低收、成交量、成交额）。接口要求 `ts_code` 或 `trade_date` 至少一个，窗口单独不行 |
| `delta_etf_limit` | `etf_limit` | `trade_date` | 按天 | 3000 × 100 | 0 | 7 | 2,256 | ETF 每日涨跌停价。当天 08:40 左右发布，之前运行取不到今天 |
| `delta_etf_sharesize` | `etf_share_size` | `trade_date` | 按天，**默认昨天加今天** | 5000 × 100 | 0 | 8 | 1,754 | ETF 份额和规模，次日 08:30 左右发布，见 4.1 |
| `delta_etf_shbasket` | `etf_sh_cons` | `trade_date` | **按 ETF 代码**（沪市，`etf_basic`） | 3000 × 300 | 0.3 | 10 | 121,246 | 沪市 ETF 申赎清单（PCF）成分明细，盘前披露。单日超过 10 万行，必须按代码取，需要 8000 积分 |
| `delta_etf_szbasket` | `etf_sz_cons` | `trade_date` | **按 ETF 代码**（深市，`etf_basic`） | 3000 × 300 | 0.3 | 11 | 84,242 | 深市 ETF 申赎清单（PCF）成分明细，现金替代列与沪市不同。单日已接近上限 |
| `delta_etf_techfactor` | `fund_factor_pro` | `trade_date` | 按天 | 8000 × 100 | 2 | 90 | 2,191 | ETF 技术因子（专业版，未复权 `_bfq`），每分钟 30 次 |
| `delta_fund_dividend` | `fund_div` | `ann_date` | 按天（按公告日） | 2000 × 100 | 0.3 | 16 | 54 | 公募基金（含 ETF）分红，`date` 是公告日，不是除息日 |
| `delta_future_dayline` | `fut_daily` | `trade_date` | 按天 | 2000 × 100 | 0 | 16 | 1,099 | 期货日线，一次返回全部交易所全部合约 |
| `delta_fx_dayline` | `fx_daily` | `trade_date` | 按天 | 1000 × 100 | 0 | 11 | 101 | 外汇日线（FXCM），含买价和卖价，另有指数、债券、利率类代码，`trade_date` 是 GMT 日期 |
| `delta_fx_midrate` | `fx_midrate` | `trade_date` | 按天 | 3000 × 100 | 0 | 3 | 25 | 人民币汇率中间价（CFETS），对 25 种货币 |
| `delta_index_global_main_dayline` | `index_global` | `trade_date` | 按天 | 4000 × 100 | 0 | 12 | 21 | 全球主要指数日线（恒生、道琼斯、标普、纳斯达克、日经等） |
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
| `full_etf_list` | `etf_basic` | 5000 × 10 | 14 | ETF 列表（含上市状态、交易所）。`delta_etf_shbasket` 和 `delta_etf_szbasket` 的代码来源接口同为 `etf_basic` |
| `full_etf_index` | `etf_index` | 5000 × 10 | 8 | ETF 跟踪的基准指数 |
| `full_index_list` | `index_basic` | 8000 × 10 | 13 | 指数列表，单次约 10,857 行 |
| `full_index_sw_2021_l1_list` | `index_classify` | 2000 × 10 | 7 | 申万 2021 一级行业列表 |
| `full_index_sw_2021_l2_list` | `index_classify` | 2000 × 10 | 7 | 申万 2021 二级行业列表，同一级，固定 `level=L2` |
| `full_index_sw_2021_l3_list` | `index_classify` | 2000 × 10 | 7 | 申万 2021 三级行业列表，同一级，固定 `level=L3` |
| `full_index_sw_member` | `index_member_all` | 2000 × 100 | 11 | 申万行业成分。接口默认只返回当前成分，剔除的成分要用 `is_new=N`，所以调用两次并合并，得到带纳入、剔除日期的完整成分 |

## 7. 已知限制

- **`delta_etf_shbasket` 和 `delta_etf_szbasket` 单日调用次数多**：一天约 1200 次以上调用（每只 ETF 一次），悉尼网络下沪市一天约 23 分钟，大陆服务器会快很多。一年回补约几十万次调用，要注意 Tushare 的分钟限流。
- **深市申赎清单单日 84,242 行**，离 offset 上限 100000 还剩约 16%，所以按代码取数；沪市单日 121,246 行已经超限。
- **没有收录的接口**：`yc_cb`（中债国债收益率曲线，`delta_rate_cbyield`）账号没有权限，数据集已于 2026-12-21 移除。
- **样本说明**：单日行数只有 2026-12-18 一天，ETF 和期权的数量逐年增长，历史每天的行数比现在少，未来会更多。

## 8. 回补

[test.py](../../../../test.py) 是本地回补脚本：

- 日期范围由脚本顶部的 `START`、`END` 决定，默认只补 2026-12-18。
- 按天循环，每天对每个 `delta_*` 数据集各跑一次，每次 run 只写一个 `date` 分区，同一天重跑会覆盖。
- 某个数据集失败时记录下来继续跑，最后汇总失败项，有失败时退出码为 1。
- 回补跑完之后，建议对小文件做一次 compact。

## 9. 变更记录

| 日期 | 变更 |
|---|---|
| 2026-12-21 | 本地 `fnt` 节点新增 `tushare` 数据源 |
| 2026-12-21 | `delta_*` 改为一次调用只取一天，默认窗口改为只取今天（`delta_etf_sharesize` 例外，见 4.1） |
| 2026-12-21 | 沪市和深市申赎清单改为按 ETF 代码取数，避免 offset 超过 100000 |
| 2026-12-21 | `delta_etf_dayline`、`delta_etf_techfactor` 修复只给窗口时接口报错的问题 |
| 2026-12-21 | 写入层对空表（无列）直接跳过，修复无数据日 `delta_rate_lpr` 等写入失败 |
| 2026-12-21 | 移除 `delta_rate_cbyield`（无接口权限） |
