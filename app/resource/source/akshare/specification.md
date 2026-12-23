# AKShare 中国宏观数据

安装时包含 `uv sync --extra s_akshare`，使用 AKShare 1.20.82 和 Python 3.11.5 以上版本。每个数据集在 `datasets/macro_cn_<name>.py` 中独立声明。上游函数由 `method` 指定，`origin` 列出分区字段添加前的业务字段（国家统计局数据已转成长表）。`column_annotations` 另含分区字段。沿用上游原字段、原单位和缺失值，失败或空表不提交。DAY 为采集频率，定时触发由外部调度负责。

## 分区与参数

共 74 个数据集，分两类。

| 类型 | 数据集 | 分区 | 分区含义 | 参数 | 写入 |
| --- | --- | --- | --- | --- | --- |
| 每日快照 | 除 `macro_cn_bond_cn_yield` 外的全部 | `snapshotdate` | 上海时区的采集日，不是指标观测期，也不是公布日期 | 无，传入的参数被忽略 | 每次取上游当前返回的全部历史，同日成功重跑覆盖当日，跨日保留 |
| 按观测日 | `macro_cn_bond_cn_yield` | `date` | 收益率曲线的观测日（YYYY-MM-DD） | 可选 `start_date`、`end_date` | 按观测日覆盖，窗口可重叠 |

- 上游历史起点及更新频率各异，非空不代表完整，发布时间未经校验。
- `macro_cn_bond_cn_yield` 的参数：`start_date`、`end_date` 须同时传，格式 `YYYY-MM-DD` 或 `YYYYMMDD`，优先使用 `start_date=YYYY-MM-DD` 和 `end_date=YYYY-MM-DD` 表达，含两端，起不晚于止且跨度小于 365 个自然日。不传则取上海时区最近 7 个自然日。返回空表或日期超出范围时整次失败。每个观测日一个分区，每条曲线一行，非交易日无分区。
- 房价按 70 城分组请求，任一组缺城市则整次失败。
- 国家统计局通用接口固定查询范围，1949 年起至最近完整周期。行索引保留为 indicator 或 region，时间列展开为 period、value。其他主题需另建数据集，避免覆盖不同口径。
- 其余接口直接无参调用。跨市场航运指数也归入本页目录。混合类型对象列保留为字符串。

## 数据集目录

| 数据集 | 说明 | 上游函数 | 分区 | 参数 |
| --- | --- | --- | --- | --- |
| `macro_cn_agricultural_index` | 农副指数 | `macro_china_agricultural_index` | `snapshotdate` | 无 |
| `macro_cn_agricultural_product` | 农产品批发价格总指数 | `macro_china_agricultural_product` | `snapshotdate` | 无 |
| `macro_cn_ai_cx` | AI策略指数 | `macro_china_ai_cx` | `snapshotdate` | 无 |
| `macro_cn_awpr_cx` | 新经济入职工资溢价水平 | `macro_china_awpr_cx` | `snapshotdate` | 无 |
| `macro_cn_bank_financing` | 银行理财产品发行数量 | `macro_china_bank_financing` | `snapshotdate` | 无 |
| `macro_cn_bdti_index` | 原油运输指数 | `macro_china_bdti_index` | `snapshotdate` | 无 |
| `macro_cn_bei_cx` | 基石经济指数 | `macro_china_bei_cx` | `snapshotdate` | 无 |
| `macro_cn_bond_cn_yield` | 中债国债及其他债券收益率曲线 | `bond_china_yield` | `date` | 可选 `start_date`、`end_date`，须同时传 |
| `macro_cn_bsi_index` | 超灵便型船运价指数 | `macro_china_bsi_index` | `snapshotdate` | 无 |
| `macro_cn_cci_cx` | 大宗商品指数 | `macro_china_cci_cx` | `snapshotdate` | 无 |
| `macro_cn_central_bank_balance` | 央行货币当局资产负债 | `macro_china_central_bank_balance` | `snapshotdate` | 无 |
| `macro_cn_cgpi` | 企业商品价格指数 | `macro_china_cgpi` | `snapshotdate` | 无 |
| `macro_cn_ci_cx` | 资本投入指数 | `macro_china_ci_cx` | `snapshotdate` | 无 |
| `macro_cn_commodity_price_index` | 大宗商品价格 | `macro_china_commodity_price_index` | `snapshotdate` | 无 |
| `macro_cn_construction_index` | 建材指数 | `macro_china_construction_index` | `snapshotdate` | 无 |
| `macro_cn_construction_price_index` | 建材价格指数 | `macro_china_construction_price_index` | `snapshotdate` | 无 |
| `macro_cn_consumer_confidence` | 消费者信心指数 | `macro_china_consumer_confidence` | `snapshotdate` | 无 |
| `macro_cn_consumer_goods_retail` | 社会消费品零售总额 | `macro_china_consumer_goods_retail` | `snapshotdate` | 无 |
| `macro_cn_cpi` | 居民消费价格指数 | `macro_china_cpi` | `snapshotdate` | 无 |
| `macro_cn_customs_trade` | 海关进出口增减情况 | `macro_china_customs_trade` | `snapshotdate` | 无 |
| `macro_cn_deposit` | 本外币存款 | `macro_china_deposit` | `snapshotdate` | 无 |
| `macro_cn_energy_index` | 能源指数 | `macro_china_energy_index` | `snapshotdate` | 无 |
| `macro_cn_enterprise_boom_index` | 企业景气及企业家信心指数 | `macro_china_enterprise_boom_index` | `snapshotdate` | 无 |
| `macro_cn_fdi` | 外商直接投资 | `macro_china_fdi` | `snapshotdate` | 无 |
| `macro_cn_fiscal_revenue` | 财政收入 | `macro_china_fiscal_revenue` | `snapshotdate` | 无 |
| `macro_cn_fixed_asset_investment` | 中国城镇固定资产投资 | `macro_china_fixed_asset_investment` | `snapshotdate` | 无 |
| `macro_cn_freight_index` | 航贸运价指数 | `macro_china_freight_index` | `snapshotdate` | 无 |
| `macro_cn_fx_gold_em` | 黄金与外汇储备（东方财富） | `macro_china_fx_gold_em` | `snapshotdate` | 无 |
| `macro_cn_fx_gold_sina` | 央行黄金和外汇储备 | `macro_china_fx_gold_sina` | `snapshotdate` | 无 |
| `macro_cn_fx_loan` | 外汇贷款 | `macro_china_fx_loan` | `snapshotdate` | 无 |
| `macro_cn_gdp` | 国内生产总值及三次产业增加值（季度累计） | `macro_china_gdp` | `snapshotdate` | 无 |
| `macro_cn_industrial_value_added` | 工业增加值增速 | `macro_china_industrial_value_added` | `snapshotdate` | 无 |
| `macro_cn_insurance` | 保险业经营情况 | `macro_china_insurance` | `snapshotdate` | 无 |
| `macro_cn_insurance_income` | 原保险保费收入 | `macro_china_insurance_income` | `snapshotdate` | 无 |
| `macro_cn_international_tourism_fx` | 国际旅游外汇收入构成 | `macro_china_international_tourism_fx` | `snapshotdate` | 无 |
| `macro_cn_leverage_nifd` | 中国宏观杠杆率 | `macro_china_leverage_nifd` | `snapshotdate` | 无 |
| `macro_cn_li_cx` | 劳动力投入指数 | `macro_china_li_cx` | `snapshotdate` | 无 |
| `macro_cn_lpi_index` | 物流景气指数 | `macro_china_lpi_index` | `snapshotdate` | 无 |
| `macro_cn_mobile_number` | 手机出货量 | `macro_china_mobile_number` | `snapshotdate` | 无 |
| `macro_cn_money_supply_em` | 货币供应量（东方财富） | `macro_china_money_supply_em` | `snapshotdate` | 无 |
| `macro_cn_money_supply_sina` | 货币供应量（新浪财经） | `macro_china_money_supply_sina` | `snapshotdate` | 无 |
| `macro_cn_national_tax_receipts` | 全国税收收入 | `macro_china_national_tax_receipts` | `snapshotdate` | 无 |
| `macro_cn_nbs_nation` | 国家统计局年度总人口及构成 | `macro_china_nbs_nation` | `snapshotdate` | 无（内部固定为年度数据，人口 > 总人口，1949 年起） |
| `macro_cn_nbs_region` | 国家统计局分省季度地区生产总值累计值 | `macro_china_nbs_region` | `snapshotdate` | 无（内部固定为分省季度，地区生产总值累计值（亿元），1949 年起） |
| `macro_cn_neaw_cx` | 新经济行业入职平均工资水平 | `macro_china_neaw_cx` | `snapshotdate` | 无 |
| `macro_cn_neei_cx` | 新动能指数 | `macro_china_neei_cx` | `snapshotdate` | 无 |
| `macro_cn_nei_cx` | 中国新经济指数 | `macro_china_nei_cx` | `snapshotdate` | 无 |
| `macro_cn_new_financial_credit` | 新增信贷 | `macro_china_new_financial_credit` | `snapshotdate` | 无 |
| `macro_cn_new_house_price` | 70 城新建商品住宅和二手住宅价格指数 | `macro_china_new_house_price` | `snapshotdate` | 无（内部按 70 城两两分组请求） |
| `macro_cn_passenger_load_factor` | 民航客座率及载运率 | `macro_china_passenger_load_factor` | `snapshotdate` | 无 |
| `macro_cn_pmi` | 采购经理人指数 | `macro_china_pmi` | `snapshotdate` | 无 |
| `macro_cn_pmi_composite_cx` | 综合 PMI | `macro_china_pmi_composite_cx` | `snapshotdate` | 无 |
| `macro_cn_pmi_manufacturing_cx` | 制造业 PMI | `macro_china_pmi_manufacturing_cx` | `snapshotdate` | 无 |
| `macro_cn_pmi_services_cx` | 服务业 PMI | `macro_china_pmi_services_cx` | `snapshotdate` | 无 |
| `macro_cn_postal_telecommunicational` | 邮电业务基本情况 | `macro_china_postal_telecommunicational` | `snapshotdate` | 无 |
| `macro_cn_ppi` | 工业品出厂价格指数 | `macro_china_ppi` | `snapshotdate` | 无 |
| `macro_cn_qli_cx` | 高质量因子 | `macro_china_qli_cx` | `snapshotdate` | 无 |
| `macro_cn_real_estate` | 国房景气指数 | `macro_china_real_estate` | `snapshotdate` | 无 |
| `macro_cn_reserve_requirement_ratio` | 存款准备金率 | `macro_china_reserve_requirement_ratio` | `snapshotdate` | 无 |
| `macro_cn_retail_price_index` | 商品零售价格指数 | `macro_china_retail_price_index` | `snapshotdate` | 无 |
| `macro_cn_rmb_deposit_ths` | 人民币存款余额 | `macro_china_rmb_deposit_ths` | `snapshotdate` | 无 |
| `macro_cn_rmb_loan_ths` | 新增人民币贷款 | `macro_china_rmb_loan_ths` | `snapshotdate` | 无 |
| `macro_cn_shipping_bci` | 海岬型运费指数 | `macro_shipping_bci` | `snapshotdate` | 无 |
| `macro_cn_shipping_bcti` | 成品油运输指数 | `macro_shipping_bcti` | `snapshotdate` | 无 |
| `macro_cn_shipping_bdi` | 波罗的海干散货指数 | `macro_shipping_bdi` | `snapshotdate` | 无 |
| `macro_cn_shipping_bpi` | 巴拿马型运费指数 | `macro_shipping_bpi` | `snapshotdate` | 无 |
| `macro_cn_social_financing` | 社会融资规模增量及构成 | `macro_china_social_financing` | `snapshotdate` | 无 |
| `macro_cn_society_electricity` | 全社会用电分类情况表 | `macro_china_society_electricity` | `snapshotdate` | 无 |
| `macro_cn_stock_financing_ths` | 股票筹资 | `macro_china_stock_financing_ths` | `snapshotdate` | 无 |
| `macro_cn_stock_market_cap` | 沪深股票市场月度交易统计 | `macro_china_stock_market_cap` | `snapshotdate` | 无 |
| `macro_cn_ti_cx` | 科技投入指数 | `macro_china_ti_cx` | `snapshotdate` | 无 |
| `macro_cn_urban_unemployment` | 城镇调查失业率 | `macro_china_urban_unemployment` | `snapshotdate` | 无 |
| `macro_cn_vegetable_basket` | 菜篮子产品批发价格指数 | `macro_china_vegetable_basket` | `snapshotdate` | 无 |
| `macro_cn_yw_electronic_index` | 义乌小商品指数-电子元器件 | `macro_china_yw_electronic_index` | `snapshotdate` | 无 |

## 奉天本地批量运行

在仓库根目录使用已安装依赖的 Python 执行以下代码。会写入 fnt_local。每日快照类可用通配符一次跑完。

```python
import os
from dotenv import load_dotenv
from app.entrypoint.run_datasets import handler

load_dotenv("settings/.env")
os.environ["FORTRESS_SYSTEM_SETTING"] = "settings/system.yaml"
handler({"vault": "fnt_local", "source": "akshare", "datasets": "macro_cn_*"})
```

通配符不传参时，`macro_cn_bond_cn_yield` 取最近 7 个自然日，可一并运行。回填需传日期，参数会传给所有匹配的数据集，快照类忽略参数，但仍建议单独指定该数据集，并按小于 365 天分段多次调用：

```python
from app.entrypoint.run_dataset import handler

handler(
    {
        "vault": "fnt_local",
        "source": "akshare",
        "dataset": "macro_cn_bond_cn_yield",
        "params": {"start_date": "2026-01-01", "end_date": "2026-06-30"},
    }
)
```
