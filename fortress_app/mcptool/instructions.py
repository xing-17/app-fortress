"""Words the AI reads about the MCP server and its tools."""

from __future__ import annotations

INSTRUCTIONS: str = """\
Read-only access to the data of one or more Fortress nodes.

Datasets are "<vault>.<source>.<dataset>" and are SQL tables under that exact name. Vaults are separate
copies or stores, the same source can be in several: pick one by its vault.
Start with `today` to see what failed or needs a person, `search_datasets` to find data,
`describe_dataset` before writing SQL, then `query`. `list_runs` and `get_run` explain how a dataset
was collected and why a run failed. A query runs on ONE node, datasets of different nodes can not be
joined: query each and combine the answers yourself.
`query` is for looking at data, not bulk extraction: filter on partition keys and LIMIT.
"""

TOOLS: dict[str, str] = {
    "list_nodes": """\
List every node with its description, region, whether it answers and its sources. A node that does not
answer keeps what was last known (`updated_at`), queries to it fail until it is back.
""",
    "today": """\
What needs a person (`attention`), how the current cycle of each scheduled task went (`tasks.failed`,
`tasks.succeeded`, `tasks.other`), when tasks run next and which nodes answer. `stale` rows come from
the last answer of a node that is away.
""",
    "search_datasets": """\
Search datasets across nodes. `pattern` is keywords that must all be in the name or description, or a
wildcard such as "tushare.delta_*", empty lists all. Optional `source` and `node`. At most `limit`
(default 30, max 100) are returned, `total` says how many matched.
""",
    "describe_dataset": """\
Columns with meaning and unit, rows, partition range, last successful run, quality and an example query
of "<vault>.<source>.<dataset>". Partition keys are VARCHAR columns, CAST them for numbers or dates. Pass `node`
only when the dataset is on several nodes.
""",
    "query": """\
Run one read-only SELECT (DuckDB dialect) over the datasets of one node, or page on with the `query_id`
and `next_cursor` of an earlier answer. `page_rows` defaults to 100, max 1000. A slow query answers
`state: running`, call again with its `query_id` to get the result. `node` is found from the dataset
names, pass it when they are on several nodes. `truncated_by` set means rows were cut: aggregate or
filter more. Results are kept for a few minutes.
""",
    "list_runs": """\
Run records of "<vault>.<source>.<dataset>", newest first: status (running, success, failed), owner, mode,
times, rows, files and error. `status` filters, `limit` defaults to 20 (max 100).
""",
    "get_run": """\
One run record by `run_id`, with the events the run recorded and the files it wrote.
""",
}
