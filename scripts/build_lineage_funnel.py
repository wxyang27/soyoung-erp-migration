# -*- coding: utf-8 -*-
"""Build an interactive table-level lineage funnel HTML for ERP migration review."""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import time
import shutil
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
LOCAL_QUERY = SCRIPT_DIR / "query_lineage.py"
REPO_QUERY_DIR = Path(__file__).resolve().parents[1] / "skills" / "erp-migration-analysis" / "scripts"
for query_path in [SCRIPT_DIR, REPO_QUERY_DIR]:
    if (query_path / "query_lineage.py").exists():
        sys.path.insert(0, str(query_path))
        break

import query_lineage as q  # noqa: E402
from alibabacloud_dataworks_public20200518 import models  # noqa: E402
from alibabacloud_dataworks_public20200518.client import Client  # noqa: E402
from alibabacloud_tea_openapi.models import Config  # noqa: E402


DOC_URL = "https://soyoung.feishu.cn/wiki/Eh5Mwt3woiRchGk4GzLcvH3OnkA"
CORE_TABLE = "soyoung_dw.dwd_ord_order_qy_execution_record_cost_all_d"
DEFAULT_ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = Path(
    sys.argv[1]
    if len(sys.argv) > 1
    else DEFAULT_ROOT / "output" / "soyoung_dw_erp_lineage_funnel.html"
)

LAYER_ORDER = ["ods", "dim", "dwd", "dws", "dm", "other"]
LAYER_LABEL = {
    "ods": "ODS 源数据层",
    "dim": "DIM 维度层",
    "dwd": "DWD 明细层",
    "dws": "DWS 汇总层",
    "dm": "DM 应用层",
    "other": "外部/推送/分析",
}

TABLE_RE = re.compile(r"(?:soyoung_dw|soyoung_analysis)(?:\.[a-zA-Z0-9_]+){1,3}")


def run_lark_fetch() -> str:
    lark_cli = shutil.which("lark-cli") or r"C:\Users\Soyoung\AppData\Roaming\npm\lark-cli.ps1"
    if lark_cli.lower().endswith(".ps1"):
        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            lark_cli,
        ]
    else:
        cmd = [lark_cli]
    cmd.extend([
        "docs",
        "+fetch",
        "--api-version",
        "v2",
        "--doc",
        DOC_URL,
        "--doc-format",
        "markdown",
        "--as",
        "user",
        "--format",
        "json",
    ])
    raw = subprocess.check_output(cmd, text=True, encoding="utf-8", errors="replace")
    payload = json.loads(raw)
    return payload["data"]["document"]["content"]


def normalize_table(raw: str) -> str:
    return raw.strip().strip("`").strip()


def short_name(full_name: str) -> str:
    parts = full_name.split(".")
    return parts[-1]


def layer_of(table: str) -> str:
    name = short_name(table)
    if name.startswith("ods_"):
        return "ods"
    if name.startswith("dim_"):
        return "dim"
    if name.startswith("dwd_"):
        return "dwd"
    if name.startswith("dws_"):
        return "dws"
    if name.startswith("dm_"):
        return "dm"
    if ".dm_" in table or ".holo_dm_" in table or ".public.public.dm_" in table:
        return "dm"
    return "other"


def clean_comment(line: str, table: str) -> str:
    text = line.replace("**", "").replace("`", "")
    text = text.split(table, 1)[-1]
    text = text.lstrip(" ：:")
    return text.strip()


def add_node(nodes: dict, table: str, *, comment: str = "", bold: bool = False, source: str = "doc") -> None:
    if table not in nodes:
        nodes[table] = {
            "id": table,
            "table": table,
            "short": short_name(table),
            "layer": layer_of(table),
            "comment": comment,
            "bold": False,
            "core": table == CORE_TABLE,
            "sources": [],
        }
    if comment and not nodes[table]["comment"]:
        nodes[table]["comment"] = comment
    nodes[table]["bold"] = nodes[table]["bold"] or bold
    if source not in nodes[table]["sources"]:
        nodes[table]["sources"].append(source)


def add_edge(edges: dict, src: str, dst: str, source: str) -> None:
    if src == dst:
        return
    key = (src, dst)
    if key not in edges:
        edges[key] = {"source": src, "target": dst, "sources": []}
    if source not in edges[key]["sources"]:
        edges[key]["sources"].append(source)


def parse_doc_graph(content: str) -> tuple[dict, dict, set]:
    nodes: dict = {}
    edges: dict = {}
    bold_tables: set[str] = set()
    stack: list[tuple[int, str]] = []

    for line in content.splitlines():
        match = TABLE_RE.search(line)
        if not match:
            continue
        table = normalize_table(match.group(0))
        indent = len(line) - len(line.lstrip(" "))
        bold = "**" in line
        if bold:
            bold_tables.add(table)
        add_node(nodes, table, comment=clean_comment(line, table), bold=bold, source="doc")

        while stack and stack[-1][0] >= indent:
            stack.pop()
        if stack:
            add_edge(edges, stack[-1][1], table, "doc")
        stack.append((indent, table))

    return nodes, edges, bold_tables


def dataworks_client() -> Client:
    return Client(
        Config(
            access_key_id=q.ACCESS_ID,
            access_key_secret=q.SECRET_KEY,
            endpoint="dataworks.cn-beijing.aliyuncs.com",
        )
    )


def table_guid(table: str) -> str:
    name = short_name(table)
    return f"odps.{q.PROJECT}.{name}"


def fetch_lineage(client: Client, table: str, direction: str) -> list[str]:
    tables: list[str] = []
    next_primary_key = None
    while True:
        request = models.GetMetaTableLineageRequest(
            table_guid=table_guid(table),
            direction=direction,
            page_size=100,
            next_primary_key=next_primary_key,
        )
        try:
            response = client.get_meta_table_lineage(request)
        except Exception as exc:
            if "Throttling.User" not in str(exc):
                raise
            time.sleep(2.5)
            response = client.get_meta_table_lineage(request)
        data = response.body.data if response.body else None
        if data and data.data_entity_list:
            for entity in data.data_entity_list:
                name = getattr(entity, "table_name", None)
                if name and name not in tables:
                    tables.append(name)
        next_primary_key = getattr(data, "next_primary_key", None) if data else None
        if not next_primary_key:
            break
    return tables


def resolve_full_name(name: str, known_by_short: dict[str, str]) -> str:
    if "." in name:
        return name
    return known_by_short.get(name, f"soyoung_dw.{name}")


def enrich_with_dataworks(nodes: dict, edges: dict, bold_tables: set[str]) -> dict:
    client = dataworks_client()
    known_by_short = {short_name(t): t for t in nodes}

    focus = [CORE_TABLE]
    focus.extend(
        [
            "soyoung_dw.dwd_qy_sc_product_entry_exit_detail_all_d",
            "soyoung_dw.dwd_qy_ware_stock_detail_info_all_d",
            "soyoung_dw.dim_qy_sc_warehouse_product_info_all_d",
            "soyoung_dw.dws_opt_qy_gross_margin_stats_all_d",
            "soyoung_dw.dm_opt_qy_sku_operation_finance_stats_d",
            "soyoung_dw.dm_qy_item_system_sku_product_stats_all_d",
        ]
    )

    # Around the core table, pull two hops upstream and downstream. This gives the funnel
    # enough context without hammering DataWorks.
    queue = deque([(CORE_TABLE, "up", 0), (CORE_TABLE, "down", 0)])
    seen_queries: set[tuple[str, str]] = set()
    max_depth = 1

    for table in focus:
        queue.append((table, "down", 0))

    errors: list[str] = []
    while queue:
        table, direction, depth = queue.popleft()
        key = (short_name(table), direction)
        if key in seen_queries or depth > max_depth:
            continue
        seen_queries.add(key)
        try:
            related = fetch_lineage(client, table, direction)
        except Exception as exc:  # Keep partial graph useful.
            errors.append(f"{table} {direction}: {exc}")
            continue
        time.sleep(0.8)

        add_node(nodes, table, source="dataworks")
        known_by_short[short_name(table)] = table
        for rel in related:
            full = resolve_full_name(rel, known_by_short)
            add_node(nodes, full, source="dataworks")
            known_by_short[short_name(full)] = full
            if direction == "up":
                add_edge(edges, full, table, "dataworks")
            else:
                add_edge(edges, table, full, "dataworks")
            if depth < max_depth and layer_of(full) in {"ods", "dim", "dwd", "dws", "dm"}:
                queue.append((full, direction, depth + 1))

    return {"query_count": len(seen_queries), "errors": errors[:20]}


def graph_json(nodes: dict, edges: dict, meta: dict) -> str:
    layer_counts = defaultdict(int)
    for node in nodes.values():
        layer_counts[node["layer"]] += 1
    payload = {
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "docUrl": DOC_URL,
        "coreTable": CORE_TABLE,
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
        "layers": LAYER_ORDER,
        "layerLabels": LAYER_LABEL,
        "layerCounts": dict(layer_counts),
        "meta": meta,
    }
    return json.dumps(payload, ensure_ascii=False)


def build_html(data_json: str) -> str:
    safe_data_json = data_json.replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>soyoung_dw ERP 迁移表级血缘漏斗图</title>
  <style>
    :root {{
      --bg: #f7f8fb;
      --panel: #ffffff;
      --ink: #17202a;
      --muted: #687385;
      --line: #d9e1ec;
      --core: #ef4444;
      --bold: #2563eb;
      --ods: #e8f4ff;
      --dim: #eef8f1;
      --dwd: #fff4df;
      --dws: #f1edff;
      --dm: #ffeef5;
      --other: #eef1f5;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--bg); color: var(--ink); font: 14px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
    header {{ height: 72px; display: flex; align-items: center; justify-content: space-between; padding: 0 24px; background: #121820; color: #fff; }}
    header h1 {{ margin: 0; font-size: 20px; letter-spacing: 0; }}
    header .meta {{ color: #b9c4d3; font-size: 12px; text-align: right; }}
    .layout {{ display: grid; grid-template-columns: 1fr 380px; gap: 16px; padding: 16px; height: calc(100vh - 72px); min-height: 760px; }}
    .main, .side {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; min-height: 0; }}
    .main {{ display: grid; grid-template-rows: auto 1fr; overflow: hidden; }}
    .toolbar {{ display: flex; align-items: center; gap: 10px; padding: 12px; border-bottom: 1px solid var(--line); flex-wrap: wrap; }}
    .toolbar input {{ width: 320px; max-width: 40vw; height: 34px; border: 1px solid var(--line); border-radius: 6px; padding: 0 10px; }}
    .toolbar button, .toolbar select {{ height: 34px; border: 1px solid var(--line); background: #fff; border-radius: 6px; padding: 0 10px; color: var(--ink); }}
    .legend {{ margin-left: auto; display: flex; gap: 10px; color: var(--muted); font-size: 12px; flex-wrap: wrap; }}
    .dot {{ width: 9px; height: 9px; display: inline-block; border-radius: 99px; margin-right: 4px; }}
    .canvas-wrap {{ position: relative; overflow: auto; padding: 18px; }}
    .graph {{ position: relative; min-width: 1160px; padding: 4px 0 80px; }}
    svg.edges {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }}
    .layer {{ position: relative; display: grid; grid-template-columns: 168px 1fr; gap: 14px; min-height: 118px; padding: 12px 0; border-bottom: 1px dashed #dfe6ef; }}
    .layer:last-child {{ border-bottom: 0; }}
    .layer-title {{ position: sticky; left: 0; z-index: 5; align-self: start; background: #fff; border: 1px solid var(--line); border-left: 5px solid #94a3b8; border-radius: 8px; padding: 10px; }}
    .layer-title b {{ display: block; font-size: 15px; }}
    .layer-title span {{ color: var(--muted); font-size: 12px; }}
    .layer-title em {{ display: block; margin-top: 8px; color: #475569; font-style: normal; font-size: 12px; }}
    .nodes {{ display: flex; align-items: flex-start; align-content: flex-start; gap: 10px; flex-wrap: wrap; }}
    .node {{ width: 245px; min-height: 70px; border: 1px solid var(--line); border-radius: 8px; padding: 9px 10px; background: #fff; cursor: pointer; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04); transition: 120ms ease; position: relative; }}
    .node:hover {{ transform: translateY(-1px); box-shadow: 0 8px 18px rgba(15, 23, 42, 0.10); }}
    .node.selected {{ outline: 3px solid rgba(37, 99, 235, 0.22); border-color: var(--bold); }}
    .node.core {{ border-color: var(--core); box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.16); }}
    .node.bold {{ border-left: 5px solid var(--bold); }}
    .node.dimmed {{ opacity: .22; }}
    .node.connected {{ opacity: 1; }}
    .node .name {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-weight: 700; font-size: 12px; word-break: break-word; }}
    .node .desc {{ margin-top: 6px; color: var(--muted); font-size: 12px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
    .tags {{ margin-top: 7px; display: flex; gap: 5px; flex-wrap: wrap; }}
    .tag {{ font-size: 11px; color: #475569; background: #eef2f7; border-radius: 999px; padding: 1px 6px; }}
    .tag.core-tag {{ color: #991b1b; background: #fee2e2; }}
    .tag.bold-tag {{ color: #1e40af; background: #dbeafe; }}
    .side {{ padding: 16px; overflow: auto; }}
    .side h2 {{ margin: 0 0 6px; font-size: 18px; }}
    .side .sub {{ color: var(--muted); word-break: break-all; }}
    .stat-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 14px 0; }}
    .stat {{ background: #f8fafc; border: 1px solid var(--line); border-radius: 8px; padding: 9px; }}
    .stat b {{ display: block; font-size: 18px; }}
    .section {{ margin-top: 16px; }}
    .section h3 {{ margin: 0 0 8px; font-size: 14px; }}
    .list {{ display: grid; gap: 6px; }}
    .item {{ padding: 8px; border: 1px solid var(--line); border-radius: 6px; background: #fbfcfe; word-break: break-all; cursor: pointer; }}
    .item:hover {{ border-color: #93c5fd; }}
    .empty {{ color: var(--muted); }}
    .ods .layer-title {{ border-left-color: #0ea5e9; }} .ods .node {{ background: var(--ods); }}
    .dim .layer-title {{ border-left-color: #22c55e; }} .dim .node {{ background: var(--dim); }}
    .dwd .layer-title {{ border-left-color: #f59e0b; }} .dwd .node {{ background: var(--dwd); }}
    .dws .layer-title {{ border-left-color: #8b5cf6; }} .dws .node {{ background: var(--dws); }}
    .dm .layer-title {{ border-left-color: #ec4899; }} .dm .node {{ background: var(--dm); }}
    .other .node {{ background: var(--other); }}
    @media (max-width: 980px) {{
      .layout {{ grid-template-columns: 1fr; height: auto; }}
      .side {{ min-height: 420px; }}
      header {{ height: auto; align-items: flex-start; gap: 8px; padding: 14px; flex-direction: column; }}
      .toolbar input {{ max-width: none; width: 100%; }}
      .legend {{ margin-left: 0; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>soyoung_dw ERP 迁移表级血缘漏斗图</h1>
    <div class="meta">
      <div>核心表：dwd_ord_order_qy_execution_record_cost_all_d</div>
      <div id="generatedAt"></div>
    </div>
  </header>
  <div class="layout">
    <main class="main">
      <div class="toolbar">
        <input id="search" placeholder="搜索表名 / 说明" />
        <select id="layerFilter">
          <option value="">全部层级</option>
        </select>
        <button id="focusCore">聚焦核心表</button>
        <button id="toggleFocus">显示全图</button>
        <button id="showBold">只看重点表</button>
        <button id="reset">重置</button>
        <div class="legend">
          <span><i class="dot" style="background:#ef4444"></i>核心表</span>
          <span><i class="dot" style="background:#2563eb"></i>飞书加粗重点表</span>
          <span><i class="dot" style="background:#64748b"></i>DataWorks/文档链路</span>
        </div>
      </div>
      <div class="canvas-wrap" id="canvasWrap">
        <div class="graph" id="graph">
          <svg class="edges" id="edges"></svg>
        </div>
      </div>
    </main>
    <aside class="side" id="side">
      <h2>先看这条主线</h2>
      <div class="sub">默认是新手模式：只展示核心表的一跳上下游。先看核心表，再看右侧“直接上游/直接下游”。</div>
      <div class="stat-grid" id="stats"></div>
      <div class="section">
        <h3>怎么看</h3>
        <div class="empty">ODS 是源表，DIM 是维表，DWD 是明细事实，DWS 是汇总宽表，DM 是最终应用/看板。红框核心表是后续字段级血缘分析的锚点。</div>
      </div>
    </aside>
  </div>
  <script id="lineage-data" type="application/json">{safe_data_json}</script>
  <script>
    const data = JSON.parse(document.getElementById('lineage-data').textContent);
    const graph = document.getElementById('graph');
    const svg = document.getElementById('edges');
    const side = document.getElementById('side');
    const search = document.getElementById('search');
    const layerFilter = document.getElementById('layerFilter');
    const nodeById = new Map(data.nodes.map(n => [n.id, n]));
    let selected = data.coreTable;
    let boldOnly = false;
    let focusMode = true;

    document.getElementById('generatedAt').textContent = `生成时间：${{data.generatedAt}}`;
    data.layers.forEach(layer => {{
      const opt = document.createElement('option');
      opt.value = layer;
      opt.textContent = data.layerLabels[layer];
      layerFilter.appendChild(opt);
    }});

    function edgeSources(edge) {{
      if (edge.sources.includes('doc') && edge.sources.includes('dataworks')) return 'both';
      return edge.sources[0] || 'unknown';
    }}

    function visibleNode(n) {{
      if (focusMode) {{
        const adj = adjacent(selected);
        if (!adj.all.has(n.id)) return false;
      }}
      const q = search.value.trim().toLowerCase();
      if (boldOnly && !n.bold && !n.core) return false;
      if (layerFilter.value && n.layer !== layerFilter.value) return false;
      if (!q) return true;
      return n.table.toLowerCase().includes(q) || (n.comment || '').toLowerCase().includes(q);
    }}

    function adjacent(id) {{
      const up = [], down = [];
      data.edges.forEach(e => {{
        if (e.target === id) up.push(e.source);
        if (e.source === id) down.push(e.target);
      }});
      return {{ up, down, all: new Set([...up, ...down, id]) }};
    }}

    function render() {{
      graph.querySelectorAll('.layer').forEach(el => el.remove());
      data.layers.forEach(layer => {{
        const section = document.createElement('section');
        section.className = `layer ${{layer}}`;
        section.dataset.layer = layer;
        const layerNodes = data.nodes
          .filter(n => n.layer === layer && visibleNode(n))
          .sort((a, b) => Number(b.core) - Number(a.core) || Number(b.bold) - Number(a.bold) || a.short.localeCompare(b.short));
        const hint = layerHint(layer);
        section.innerHTML = `<div class="layer-title"><b>${{data.layerLabels[layer]}}</b><span>${{layerNodes.length}} 张表</span><em>${{hint}}</em></div><div class="nodes"></div>`;
        const box = section.querySelector('.nodes');
        layerNodes.forEach(n => box.appendChild(nodeEl(n)));
        graph.appendChild(section);
      }});
      updateSelection(selected);
      requestAnimationFrame(drawEdges);
      renderStats();
    }}

    function nodeEl(n) {{
      const el = document.createElement('div');
      el.className = `node ${{n.core ? 'core' : ''}} ${{n.bold ? 'bold' : ''}}`;
      el.id = `node-${{CSS.escape(n.id)}}`;
      el.dataset.id = n.id;
      const tags = [];
      if (n.core) tags.push('<span class="tag core-tag">核心</span>');
      if (n.bold) tags.push('<span class="tag bold-tag">重点</span>');
      n.sources.forEach(s => tags.push(`<span class="tag">${{s}}</span>`));
      el.innerHTML = `<div class="name">${{n.short}}</div><div class="desc">${{n.comment || n.table}}</div><div class="tags">${{tags.join('')}}</div>`;
      el.addEventListener('click', () => updateSelection(n.id));
      return el;
    }}

    function drawEdges() {{
      const rect = graph.getBoundingClientRect();
      svg.setAttribute('height', graph.scrollHeight);
      svg.setAttribute('width', graph.scrollWidth);
      svg.innerHTML = '';
      const selectedSet = adjacent(selected).all;
      data.edges.forEach(e => {{
        if (focusMode && !(selectedSet.has(e.source) && selectedSet.has(e.target))) return;
        const s = document.querySelector(`[data-id="${{CSS.escape(e.source)}}"]`);
        const t = document.querySelector(`[data-id="${{CSS.escape(e.target)}}"]`);
        if (!s || !t) return;
        const sr = s.getBoundingClientRect();
        const tr = t.getBoundingClientRect();
        const x1 = sr.left + sr.width / 2 - rect.left + graph.scrollLeft;
        const y1 = sr.bottom - rect.top + graph.scrollTop;
        const x2 = tr.left + tr.width / 2 - rect.left + graph.scrollLeft;
        const y2 = tr.top - rect.top + graph.scrollTop;
        const mid = (y1 + y2) / 2;
        const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        p.setAttribute('d', `M ${{x1}} ${{y1}} C ${{x1}} ${{mid}}, ${{x2}} ${{mid}}, ${{x2}} ${{y2}}`);
        const src = edgeSources(e);
        p.setAttribute('fill', 'none');
        p.setAttribute('stroke', src === 'both' ? '#0f172a' : (src === 'dataworks' ? '#2563eb' : '#94a3b8'));
        p.setAttribute('stroke-width', selectedSet.has(e.source) && selectedSet.has(e.target) ? '2.8' : '1.1');
        p.setAttribute('opacity', selectedSet.has(e.source) && selectedSet.has(e.target) ? '0.95' : '0.30');
        svg.appendChild(p);
      }});
    }}

    function updateSelection(id) {{
      selected = id;
      const adj = adjacent(id);
      document.querySelectorAll('.node').forEach(el => {{
        const isConnected = adj.all.has(el.dataset.id);
        el.classList.toggle('selected', el.dataset.id === id);
        el.classList.toggle('dimmed', !isConnected);
        el.classList.toggle('connected', isConnected);
      }});
      renderSide(id, adj);
      requestAnimationFrame(drawEdges);
    }}

    function renderSide(id, adj) {{
      const n = nodeById.get(id);
      if (!n) return;
      const up = adj.up.map(x => nodeById.get(x) || {{ id: x, table: x, short: x }});
      const down = adj.down.map(x => nodeById.get(x) || {{ id: x, table: x, short: x }});
      side.innerHTML = `
        <h2>${{n.short}}</h2>
        <div class="sub">${{n.table}}</div>
        <div class="stat-grid">
          <div class="stat"><b>${{up.length}}</b><span>直接上游</span></div>
          <div class="stat"><b>${{down.length}}</b><span>直接下游</span></div>
          <div class="stat"><b>${{n.layer.toUpperCase()}}</b><span>所在层级</span></div>
        </div>
        <div class="section"><h3>一句话</h3><div>${{oneLine(n)}}</div></div>
        <div class="section"><h3>说明</h3><div>${{n.comment || '暂无表说明'}}</div></div>
        <div class="section"><h3>标记</h3><div class="tags">${{n.core ? '<span class="tag core-tag">核心表</span>' : ''}}${{n.bold ? '<span class="tag bold-tag">飞书加粗重点表</span>' : ''}}${{n.sources.map(s => `<span class="tag">${{s}}</span>`).join('')}}</div></div>
        <div class="section"><h3>直接上游</h3><div class="list">${{up.length ? up.map(itemCard).join('') : '<div class="empty">暂无</div>'}}</div></div>
        <div class="section"><h3>直接下游</h3><div class="list">${{down.length ? down.map(itemCard).join('') : '<div class="empty">暂无</div>'}}</div></div>
      `;
      side.querySelectorAll('.item').forEach(el => el.addEventListener('click', () => {{
        const id = el.dataset.id;
        const target = document.querySelector(`[data-id="${{CSS.escape(id)}}"]`);
        if (target) {{
          target.scrollIntoView({{ block: 'center', inline: 'center', behavior: 'smooth' }});
          updateSelection(id);
        }}
      }}));
    }}

    function itemCard(n) {{
      return `<div class="item" data-id="${{n.id || n.table}}"><b>${{n.short || n.table}}</b><br><span>${{n.comment || n.table}}</span></div>`;
    }}

    function layerHint(layer) {{
      return {{
        ods: '源系统落地表，先确认哪些旧 ERP/财务源表进入链路',
        dim: '补充产品、耗材、门店、映射关系等维度',
        dwd: '明细事实层，核心成本表在这里',
        dws: '按主题聚合，通常给经营/财务统计继续加工',
        dm: '最终看板、机器人、飞书推送和分析报表',
        other: '跨项目、Holo/Doris/分析库等外部消费'
      }}[layer] || '';
    }}

    function oneLine(n) {{
      if (n.core) return '这是本次 ERP 迁移成本血缘的核心锚点：上游决定成本口径，下游决定毛利、看板和经营分析影响面。';
      if (n.layer === 'ods') return '源端落地表：用于回答“这条链路最早来自哪个业务系统/原始表”。';
      if (n.layer === 'dim') return '维度/映射表：用于补产品、耗材、门店、关系映射等解释字段。';
      if (n.layer === 'dwd') return '明细事实表：保留业务发生粒度，适合继续做字段级血缘。';
      if (n.layer === 'dws') return '汇总宽表：承接明细层，面向财务、毛利、库存、经营主题聚合。';
      if (n.layer === 'dm') return '应用结果表：通常是看板、机器人、飞书推送、经营报表的直接数据源。';
      return '外部或跨项目消费表：用于识别链路是否已经流向其他分析系统。';
    }}

    function renderStats() {{
      const stats = document.getElementById('stats');
      if (!stats) return;
      stats.innerHTML = `
        <div class="stat"><b>${{data.nodes.length}}</b><span>表节点</span></div>
        <div class="stat"><b>${{data.edges.length}}</b><span>血缘边</span></div>
        <div class="stat"><b>${{data.nodes.filter(n => n.bold).length}}</b><span>重点表</span></div>
      `;
    }}

    document.getElementById('focusCore').addEventListener('click', () => {{
      focusMode = true;
      document.getElementById('toggleFocus').textContent = '显示全图';
      const el = document.querySelector(`[data-id="${{CSS.escape(data.coreTable)}}"]`);
      if (el) el.scrollIntoView({{ block: 'center', inline: 'center', behavior: 'smooth' }});
      updateSelection(data.coreTable);
    }});
    document.getElementById('showBold').addEventListener('click', (e) => {{
      boldOnly = !boldOnly;
      e.target.textContent = boldOnly ? '显示全部表' : '只看重点表';
      render();
    }});
    document.getElementById('toggleFocus').addEventListener('click', (e) => {{
      focusMode = !focusMode;
      e.target.textContent = focusMode ? '显示全图' : '回到新手模式';
      render();
    }});
    document.getElementById('reset').addEventListener('click', () => {{
      search.value = '';
      layerFilter.value = '';
      boldOnly = false;
      document.getElementById('showBold').textContent = '只看重点表';
      render();
    }});
    search.addEventListener('input', render);
    layerFilter.addEventListener('change', render);
    window.addEventListener('resize', () => requestAnimationFrame(drawEdges));
    document.getElementById('canvasWrap').addEventListener('scroll', () => requestAnimationFrame(drawEdges));
    render();
  </script>
</body>
</html>
"""


def main() -> None:
    content = run_lark_fetch()
    nodes, edges, bold_tables = parse_doc_graph(content)
    add_node(nodes, CORE_TABLE, bold=True, source="doc")
    meta = enrich_with_dataworks(nodes, edges, bold_tables)
    html_text = build_html(graph_json(nodes, edges, meta))
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(html_text, encoding="utf-8")
    print(json.dumps({
        "output": str(OUT_PATH.resolve()),
        "nodes": len(nodes),
        "edges": len(edges),
        "bold_tables": len(bold_tables),
        "dataworks": meta,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
