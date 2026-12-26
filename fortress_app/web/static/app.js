"use strict";

(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // Pages reload themselves, not while a query is being worked on
  const refresh = Number(document.body.dataset.refresh || 0);
  if (refresh > 0) {
    setInterval(() => {
      if (document.visibilityState === "visible") location.reload();
    }, refresh * 1000);
  }

  // The log opens on its newest line
  document.querySelectorAll(".term.tall").forEach((term) => {
    term.scrollTop = term.scrollHeight;
  });

  // Axis labels are placed here, the page's CSP blocks inline style attributes
  document.querySelectorAll(".yaxis [data-top]").forEach((el) => {
    el.style.top = el.dataset.top + "%";
  });
  document.querySelectorAll(".xaxis [data-left]").forEach((el) => {
    el.style.left = el.dataset.left + "%";
  });

  // ---- Machine charts: a cursor and the readings under it ----
  const machineData = $("#machine-data");
  if (machineData) {
    const data = JSON.parse(machineData.textContent);
    const nearest = (x) => {
      let lo = 0;
      let hi = data.t.length - 1;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (data.t[mid] < x) lo = mid + 1;
        else hi = mid;
      }
      return lo > 0 && x - data.t[lo - 1] < data.t[lo] - x ? lo - 1 : lo;
    };

    document.querySelectorAll(".plot").forEach((plot) => {
      const chart = data.charts[plot.dataset.chart];
      const cursor = $(".cursor", plot);
      const tip = $(".tip", plot);
      if (!chart) return;

      plot.addEventListener("mousemove", (event) => {
        const box = plot.getBoundingClientRect();
        const x = Math.min(Math.max((event.clientX - box.left) / box.width, 0), 1);
        const i = nearest(x);
        cursor.hidden = false;
        cursor.style.left = data.t[i] * 100 + "%";

        const head = document.createElement("div");
        head.className = "t";
        head.textContent = data.labels[i];
        const rows = chart.series.map((s) => {
          const row = document.createElement("div");
          row.className = s.cls;
          const v = s.values[i];
          row.textContent = `${s.label} ${v === null ? "-" : v} ${chart.unit}`;
          return row;
        });
        tip.replaceChildren(head, ...rows);
        tip.hidden = false;
        // The tip flips to the left of the cursor near the right edge
        if (data.t[i] > 0.6) {
          tip.style.left = "auto";
          tip.style.right = (1 - data.t[i]) * 100 + "%";
        } else {
          tip.style.right = "auto";
          tip.style.left = data.t[i] * 100 + "%";
        }
      });
      plot.addEventListener("mouseleave", () => {
        cursor.hidden = true;
        tip.hidden = true;
      });
    });
  }

  async function call(url, options = {}) {
    const headers = { Accept: "application/json" };
    if (options.body) headers["Content-Type"] = "application/json";
    const response = await fetch(url, { ...options, headers, credentials: "same-origin" });
    if (response.status === 401) {
      // The Access session ran out, a reload lets Access sign in again
      location.reload();
      throw new Error("signed out");
    }
    const body = await response.json().catch(() => null);
    if (!response.ok) throw new Error((body && body.message) || `HTTP ${response.status}`);
    return body;
  }

  // ---- Mirrors ----
  document.querySelectorAll(".mirror-form").forEach((mirror) => {
    const button = $("button", mirror);
    mirror.addEventListener("submit", async (event) => {
      event.preventDefault();
      button.disabled = true;
      try {
        await call(`/api/mirrors/${encodeURIComponent(mirror.dataset.vault)}`, { method: "POST" });
        location.reload();
      } catch (e) {
        $(".mirror-error", mirror).textContent = e.message;
        button.disabled = false;
      }
    });
  });

  // ---- Query ----
  const form = $("#query-form");
  if (!form) return;

  const sql = $("#sql");
  const meta = $("#query-meta");
  const error = $("#query-error");
  const out = $("#query-result");
  const run = $("#query-run");
  const more = $("#query-more");
  let page = null;
  let shown = 0;

  const fetchPage = (node, id, cursor) =>
    call(`/api/query/${encodeURIComponent(id)}?node=${encodeURIComponent(node)}&cursor=${cursor}`);

  const cell = (value) => {
    const td = document.createElement("td");
    if (value === null || value === undefined) {
      td.className = "null";
      td.textContent = "NULL";
    } else {
      td.textContent = typeof value === "object" ? JSON.stringify(value) : String(value);
    }
    return td;
  };

  const append = (result) => {
    let table = $("table", out);
    if (!table) {
      table = document.createElement("table");
      const head = table.createTHead().insertRow();
      result.columns.forEach((name, i) => {
        const th = document.createElement("th");
        th.append(name);
        const type = document.createElement("small");
        type.textContent = result.types[i] || "";
        th.append(type);
        head.append(th);
      });
      table.createTBody();
      out.replaceChildren(table);
    }
    result.rows.forEach((row) => {
      const tr = table.tBodies[0].insertRow();
      row.forEach((value) => tr.append(cell(value)));
    });
    shown += result.rows.length;
    const parts = [`${shown} / ${result.total_rows} rows`, `${Math.round(result.elapsed_ms)} ms`];
    if (result.truncated_by) parts.push(`truncated by the ${result.truncated_by} limit`);
    meta.textContent = parts.join(" · ");
    more.hidden = result.next_cursor === null;
    page = result;
  };

  const guard = async (work) => {
    run.disabled = true;
    more.disabled = true;
    error.textContent = "";
    try {
      await work();
    } catch (e) {
      meta.textContent = "";
      error.textContent = e.message;
    } finally {
      run.disabled = false;
      more.disabled = false;
    }
  };

  const submit = () =>
    guard(async () => {
      const text = sql.value.trim();
      if (!text) return;
      out.replaceChildren();
      more.hidden = true;
      shown = 0;
      meta.textContent = "Running…";
      let result = await call("/api/query", {
        method: "POST",
        body: JSON.stringify({ sql: text, node: form.dataset.node }),
      });
      while (result.state === "running") {
        await sleep(1000);
        result = await fetchPage(result.node, result.query_id, 0);
      }
      append(result);
    });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit();
  });
  sql.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      submit();
    }
  });
  more.addEventListener("click", () =>
    guard(async () => append(await fetchPage(page.node, page.query_id, page.next_cursor))),
  );
})();
