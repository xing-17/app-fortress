# AKShare 中国宏观快照

安装时包含 `uv sync --extra s_akshare`，使用 AKShare 1.20.82 和 Python 3.11.5 以上版本。每个数据集在 `datasets/macro_cn_<name>.py` 中独立声明。上游函数由 `method` 指定，`origin` 列出快照日期添加前的业务字段（国家统计局数据已转成长表）。`column_annotations` 另含分区字段 `snapshotdate`，表示上海时区的采集日。

每日任务应遍历 akshare 下全部数据集，无需传参。每次获取上游当前返回的全部历史，沿用原字段、原单位和缺失值。按上海日期 snapshotdate 分区，同日成功重跑覆盖当日，跨日保留。失败或空表不提交。上游历史起点及更新频率各异，非空不代表完整，发布时间未经校验。DAY 为采集频率，定时触发由外部调度负责。

- 房价按 70 城分组请求，任一组缺城市则整次失败。
- 国家统计局通用接口固定查询范围，1949 年起至最近完整周期。全国为人口 > 总人口（年度），地区为各省季度地区生产总值累计值（亿元）。行索引保留为 indicator 或 region，时间列展开为 period、value。其他主题需另建数据集，避免覆盖不同口径。
- 其余接口直接无参调用。跨市场航运指数也归入本页目录。混合类型对象列保留为字符串。

## 奉天本地批量运行

在仓库根目录使用已安装依赖的 Python 执行以下代码。会写入 fnt_local。

```python
import os
from dotenv import load_dotenv
from app.entrypoint.run_datasets import handler

load_dotenv("settings/.env")
os.environ["FORTRESS_SYSTEM_SETTING"] = "settings/system.yaml"
handler({"vault": "fnt_local", "source": "akshare", "datasets": "macro_cn_*"})
```
