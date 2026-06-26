# -*- coding: utf-8 -*-
"""
精简版血缘漏斗图 - 纯DataWorks API版
只用 direction='down' / 'up' 做BFS，不做pyodps全表扫描
"""
import json, sys, time, os, re
from collections import deque, defaultdict
from datetime import datetime
from pathlib import Path

ACCESS_ID = os.getenv("ALIYUN_ACCESS_KEY_ID", "")
SECRET_KEY = os.getenv("ALIYUN_ACCESS_KEY_SECRET", "")
PROJECT = "soyoung_dw"

CORE_TABLE = "soyoung_dw.dwd_ord_order_qy_execution_record_cost_all_d"

KEY_ODS = [
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_m_all_d",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_c_all_d",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_d_all_d",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_ware_all_d",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_vendor_all_d",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_store_all_d",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_sys_bill_all_d",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_sys_business_all_d",
    "soyoung_dw.ods_db_financial_cw_base_market",
    "soyoung_dw.ods_db_financial_cw_base_market_type",
    "soyoung_dw.ods_db_financial_cw_base_finance_all_d",
    "soyoung_dw.ods_db_financial_cw_warehouse_product_all_d",
    "soyoung_dw.ods_db_financial_cw_warehouse_product_all_h",
    "soyoung_dw.ods_db_financial_cw_payment_online_all_d",
    "soyoung_dw.ods_db_financial_cw_warehouse_consistent_all_d",
    "soyoung_dw.ods_db_financial_cw_ns_youxiang_cost_all_d",
    "soyoung_dw.ods_db_financial_cw_ns_fam_asset_all_d",
    "soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_d",
    "soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_h",
]

COMMENTS = {
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_m_all_d": "企业库存主表",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_c_all_d": "企业库存明细表",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_d_all_d": "企业产品批次表",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_ware_all_d": "产品信息表",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_vendor_all_d": "供应商信息表",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_c_store_all_d": "库房信息表",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_sys_bill_all_d": "企业单据表",
    "soyoung_dw.ods_db_xy_erp_cloud_pro_sys_business_all_d": "企业信息",
    "soyoung_dw.ods_db_financial_cw_base_market": "市场基础表",
    "soyoung_dw.ods_db_financial_cw_base_market_type": "市场类型表",
    "soyoung_dw.ods_db_financial_cw_base_finance_all_d": "财务导入表",
    "soyoung_dw.ods_db_financial_cw_warehouse_product_all_d": "资产库产品表",
    "soyoung_dw.ods_db_financial_cw_warehouse_product_all_h": "资产库产品表(小时级)",
    "soyoung_dw.ods_db_financial_cw_payment_online_all_d": "在线支付表",
    "soyoung_dw.ods_db_financial_cw_warehouse_consistent_all_d": "资产库同源表",
    "soyoung_dw.ods_db_financial_cw_ns_youxiang_cost_all_d": "邮箱成本表",
    "soyoung_dw.ods_db_financial_cw_ns_fam_asset_all_d": "固定资产表",
    "soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_d": "资产库存出入库明细表",
    "soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_h": "资产库存出入库明细表(小时级)",
    CORE_TABLE: "连锁店执行记录关联耗材消耗",
}

LAYER_ORDER = ["ods", "dim", "dwd", "dws", "dm", "other"]
LAYER_LABEL = {"ods":"ODS 源数据层","dim":"DIM 维度层","dwd":"DWD 明细层","dws":"DWS 汇总层","dm":"DM 应用层","other":"外部/推送/分析"}

def sn(full): return full.split(".")[-1]
def fn(short): return short if "." in short else f"soyoung_dw.{short}"
def layer_of(t):
    n = sn(t).lower()
    for p in ["ods_","dim_","dwd_","dws_","dm_"]:
        if n.startswith(p): return p[:-1]
    return "other"

# ===== DataWorks =====
from alibabacloud_dataworks_public20200518.client import Client
from alibabacloud_dataworks_public20200518 import models
from alibabacloud_tea_openapi.models import Config

client = Client(Config(access_key_id=ACCESS_ID, access_key_secret=SECRET_KEY,
                       endpoint="dataworks.cn-beijing.aliyuncs.com"))

def dw_query(table_short, direction):
    """1-hop query. Returns list of short names."""
    guid = f"odps.{PROJECT}.{table_short}"
    results = []
    npk = None
    while True:
        req = models.GetMetaTableLineageRequest(
            table_guid=guid, direction=direction, page_size=100, next_primary_key=npk)
        resp = None
        for attempt in range(3):
            try:
                resp = client.get_meta_table_lineage(req)
                break
            except Exception as e:
                es = str(e)
                if "Throttling" in es:
                    time.sleep(5 * (attempt + 1))
                elif "TableNotExist" in es or "Invalid.Meta" in es:
                    return results  # Table not in metadata, return what we have
                else:
                    return results
        if resp is None:
            break
        data = resp.body.data if resp.body else None
        if data and data.data_entity_list:
            for ent in data.data_entity_list:
                t = getattr(ent, "table_name", None)
                if t and t not in results:
                    results.append(t)
        npk = getattr(data, "next_primary_key", None) if data else None
        if not npk: break
    return results

def bfs(start_short, direction, max_hops=5):
    """BFS from start. Returns {short_name: depth}, [(src_short, tgt_short)]."""
    visited = {}
    edges = []
    queue = deque([(start_short, 0)])
    while queue:
        cur, depth = queue.popleft()
        if cur in visited: continue
        visited[cur] = depth
        if depth >= max_hops: continue
        children = dw_query(cur, direction)
        for c in children:
            if direction == "down":
                edges.append((cur, c))
            else:
                edges.append((c, cur))
            if c not in visited:
                queue.append((c, depth + 1))
        time.sleep(1.0)
    return visited, edges

# ===== Main =====
def main():
    core_s = sn(CORE_TABLE)
    ods_set = set(sn(t) for t in KEY_ODS)
    nodes = {}
    all_edges = {}

    def add_node(t, comment="", bold=False, source="dataworks"):
        f = fn(t)
        if f not in nodes:
            nodes[f] = {"id":f,"table":f,"short":sn(f),"layer":layer_of(f),
                        "comment":comment,"bold":bold,"core":f==CORE_TABLE,"sources":[]}
        if comment and not nodes[f]["comment"]: nodes[f]["comment"] = comment
        nodes[f]["bold"] = nodes[f]["bold"] or bold
        if source not in nodes[f]["sources"]: nodes[f]["sources"].append(source)

    def add_edge(s, t, source="dataworks"):
        sf, tf = fn(s), fn(t)
        if sf == tf: return
        k = (sf, tf)
        if k not in all_edges:
            all_edges[k] = {"source":sf,"target":tf,"sources":[]}
        if source not in all_edges[k]["sources"]:
            all_edges[k]["sources"].append(source)

    # Seed
    for ods in KEY_ODS:
        add_node(ods, COMMENTS.get(ods,""), bold=True, source="doc")
    add_node(CORE_TABLE, COMMENTS.get(CORE_TABLE,""), bold=True, source="doc")

    # Step 1: BFS upstream from core (up to 5 hops)
    print("Step 1: BFS upstream from core table...")
    up_vis, up_edges = bfs(core_s, "up", max_hops=5)
    print(f"  Found {len(up_vis)} upstream tables, {len(up_edges)} edges")
    for t in up_vis: add_node(t)
    for s, t in up_edges: add_edge(s, t)

    core_upstream_ods = [t for t in up_vis if t in ods_set]
    print(f"  ODS tables in upstream: {len(core_upstream_ods)}")
    for t in core_upstream_ods:
        print(f"    {t} (depth {up_vis[t]})")

    # Step 2: BFS downstream from each ODS (up to 4 hops)
    print("\nStep 2: BFS downstream from each ODS table...")
    for ods in KEY_ODS:
        ods_s = sn(ods)
        dn_vis, dn_edges = bfs(ods_s, "down", max_hops=4)
        reached = core_s in dn_vis
        print(f"  {ods_s}: {len(dn_vis)} tables, reaches_core={reached}")
        for t in dn_vis: add_node(t)
        for s, t in dn_edges: add_edge(s, t)

    # Step 3: Prune to paths ODS → core
    print("\nStep 3: Pruning...")
    dn_adj = defaultdict(set)
    up_adj = defaultdict(set)
    for (s, t) in all_edges:
        dn_adj[s].add(t)
        up_adj[t].add(s)

    # BFS upstream from core on our graph
    reaches_core = set()
    q = deque([CORE_TABLE])
    v = set()
    while q:
        c = q.popleft()
        if c in v: continue
        v.add(c)
        reaches_core.add(c)
        for p in up_adj.get(c, []):
            if p not in v: q.append(p)

    # BFS downstream from each ODS on our graph
    from_ods = set()
    for ods in KEY_ODS:
        q = deque([ods])
        v2 = set()
        while q:
            c = q.popleft()
            if c in v2: continue
            v2.add(c)
            from_ods.add(c)
            for ch in dn_adj.get(c, []):
                if ch not in v2: q.append(ch)

    on_path = reaches_core & from_ods
    filt_edges = {k:v for k,v in all_edges.items() if k[0] in on_path and k[1] in on_path}
    filt_nodes = {k:v for k,v in nodes.items() if k in on_path}

    # Fill comments
    for t in on_path:
        if t in filt_nodes and not filt_nodes[t]["comment"]:
            uc = len(up_adj.get(t, set()) & on_path)
            dc = len(dn_adj.get(t, set()) & on_path)
            parts = []
            if uc: parts.append(f"{uc}个上游")
            if dc: parts.append(f"{dc}个下游")
            filt_nodes[t]["comment"] = f"中间表({', '.join(parts)})" if parts else "中间表"

    lc = defaultdict(int)
    for n in filt_nodes.values(): lc[n["layer"]] += 1
    print(f"  On-path: {len(filt_nodes)} nodes, {len(filt_edges)} edges")
    for l in LAYER_ORDER:
        if lc.get(l,0) > 0: print(f"    {l.upper()}: {lc[l]}")

    # Step 4: Generate HTML
    print("\nStep 4: Generating HTML...")
    payload = {
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "docUrl": "https://soyoung.feishu.cn/wiki/Eh5Mwt3woiRchGk4GzLcvH3OnkA",
        "coreTable": CORE_TABLE,
        "nodes": list(filt_nodes.values()),
        "edges": list(filt_edges.values()),
        "layers": [l for l in LAYER_ORDER if lc.get(l,0) > 0],
        "layerLabels": LAYER_LABEL,
    }
    data_json = json.dumps(payload, ensure_ascii=False)
    safe_json = data_json.replace("</", "<\\/")

    tmpl_path = Path(__file__).resolve().parents[1] / "output" / "soyoung_dw_erp_lineage_funnel.html"
    if not tmpl_path.exists():
        print("[ERROR] Template not found!"); sys.exit(1)
    template = tmpl_path.read_text(encoding="utf-8")
    new_html = re.sub(
        r'(<script id="lineage-data" type="application/json">).*?(</script>)',
        rf'\g<1>{safe_json}\2', template, flags=re.DOTALL)
    new_html = new_html.replace(
        "soyoung_dw ERP 迁移表级血缘漏斗图",
        "soyoung_dw ERP 迁移·重点表血缘漏斗图")

    out = Path(__file__).resolve().parents[1] / "output" / "soyoung_dw_focused_lineage.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(new_html, encoding="utf-8")
    print(f"\nDone! Output: {out}")
    print(f"Nodes: {len(filt_nodes)}, Edges: {len(filt_edges)}")

    print("\nPath summary:")
    for ods in KEY_ODS:
        if ods in on_path:
            direct = sorted([sn(t) for t in dn_adj.get(ods, set()) & on_path])
            print(f"  ✓ {sn(ods)} -> {direct}")
        else:
            print(f"  x {sn(ods)}: no path to core")

if __name__ == "__main__":
    main()
