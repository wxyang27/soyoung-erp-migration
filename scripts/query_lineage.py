# -*- coding: utf-8 -*-
"""
ERP 迁移分析 - Step 1: 下游血缘查询脚本
用法: python query_lineage.py <ods_table_full_name>
示例: python query_lineage.py ods_db_financial_cw_warehouse_product_all_d

依赖: pip install pyodps alibabacloud-dataworks-public20200518
"""
import sys
import json
import os
from odps import ODPS

# ===== 固定凭证 =====
ACCESS_ID = os.getenv("ALIYUN_ACCESS_KEY_ID", "")
SECRET_KEY = os.getenv("ALIYUN_ACCESS_KEY_SECRET", "")
PROJECT = os.getenv("ODPS_PROJECT", "soyoung_dw")
ENDPOINT = os.getenv("ODPS_ENDPOINT", "http://service.cn-beijing.maxcompute.aliyun.com/api")

# ===== DataWorks 血缘查询 =====
def query_lineage(table_name):
    """通过 DataWorks SDK 查询下游表级血缘"""
    from alibabacloud_dataworks_public20200518.client import Client
    from alibabacloud_dataworks_public20200518 import models
    from alibabacloud_tea_openapi.models import Config

    config = Config(
        access_key_id=ACCESS_ID,
        access_key_secret=SECRET_KEY,
        endpoint='dataworks.cn-beijing.aliyuncs.com'
    )
    client = Client(config)

    table_guid = f'odps.{PROJECT}.{table_name}'
    print(f"[血缘查询] table_guid = {table_guid}")

    def fetch_direct_downstream(src_table_name):
        """当前 SDK 不支持 depth 参数，按直接下游分页查询。"""
        src_guid = f'odps.{PROJECT}.{src_table_name}'
        tables = []
        next_primary_key = None
        while True:
            request = models.GetMetaTableLineageRequest(
                table_guid=src_guid,
                direction='down',
                page_size=100,
                next_primary_key=next_primary_key
            )
            response = client.get_meta_table_lineage(request)
            data = response.body.data if response.body else None
            if data and data.data_entity_list:
                for entity in data.data_entity_list:
                    tbl = getattr(entity, 'table_name', None)
                    if tbl and tbl not in tables:
                        tables.append(tbl)

            next_primary_key = getattr(data, 'next_primary_key', None) if data else None
            if not next_primary_key:
                break
        return tables

    # 直接下游
    direct_tables = fetch_direct_downstream(table_name)
    print(f"\n[直接下游] {len(direct_tables)} 张表:")
    for t in direct_tables:
        print(f"  → {t}")

    # 间接下游：对直接下游再查一跳
    indirect_tables = []
    for direct in direct_tables:
        try:
            for tbl in fetch_direct_downstream(direct):
                if tbl != table_name and tbl not in direct_tables and tbl not in indirect_tables:
                    indirect_tables.append(tbl)
        except Exception as e:
            print(f"  [二级血缘查询失败] {direct}: {e}")
    print(f"\n[间接下游] {len(indirect_tables)} 张表:")
    for t in indirect_tables:
        print(f"  →→ {t}")

    return direct_tables, indirect_tables

# ===== Schema 获取 =====
def get_schema(table_name):
    """通过 pyodps 获取表 schema"""
    o = ODPS(ACCESS_ID, SECRET_KEY, project=PROJECT, endpoint=ENDPOINT)
    t = o.get_table(table_name)
    fields = []
    for col in t.table_schema.simple_columns:
        fields.append({
            'name': col.name,
            'type': str(col.type),
            'comment': col.comment or ''
        })
    return fields

# ===== 核心表锚定 =====
CORE_COST_TABLE = 'dwd_ord_order_qy_execution_record_cost_all_d'

# ===== 供应链角色识别 =====
ROLE_P0_PATTERNS = {
    '产品主数据': {
        'detect': ['product', 'ware', 'item'],
        'p0_fields': ['price', 'cost', 'tax', 'id', 'code', 'product_id', 'type', 'consumable',
                      'unit', 'spec', 'bar_code', 'producer'],
        'description': '产品主数据表，核心关注价格/税率/分类/主键'
    },
    '库存管理': {
        'detect': ['inventory', 'stock', 'qty'],
        'p0_fields': ['quantity', 'total', 'available', 'occupied', 'cost', 'stock',
                      'safe', 'min', 'max', 'store', 'warehouse', 'tenant'],
        'description': '库存管理表，核心关注库存数量/上下限/仓库/单位成本'
    },
    '采购流程': {
        'detect': ['purchase', 'apply', 'procurement', 'order'],
        'p0_fields': ['qty', 'quantity', 'price', 'amount', 'supplier', 'vendor',
                      'status', 'code', 'date'],
        'description': '采购流程表，核心关注采购数量/价格/供应商/状态'
    },
    '销售出库': {
        'detect': ['sale', 'out_order', 'sell'],
        'p0_fields': ['qty', 'quantity', 'price', 'amount', 'customer', 'client',
                      'status', 'code', 'date', 'unit_price'],
        'description': '销售出库表，核心关注销售数量/单价/客户/状态'
    },
    '入库收货': {
        'detect': ['entry', 'stock_in', 'receipt', 'receive'],
        'p0_fields': ['qty', 'quantity', 'batch', 'expire', 'production_date',
                      'status', 'code', 'warehouse'],
        'description': '入库收货表，核心关注入库数量/批次/效期/状态'
    },
    '退货流程': {
        'detect': ['return', 'refund'],
        'p0_fields': ['qty', 'quantity', 'reason', 'order_code', 'status', 'code'],
        'description': '退货流程表，核心关注退货数量/原因/关联订单/状态'
    },
    '合规首营': {
        'detect': ['first_business', 'compliance', 'reg', 'permit'],
        'p0_fields': ['reg', 'permit', 'invalidate', 'validate', 'status',
                      'store', 'temp', 'production'],
        'description': '合规首营表，核心关注注册证/许可证/有效期/状态'
    },
    '客户/供应商': {
        'detect': ['customer', 'supplier', 'vendor'],
        'p0_fields': ['id', 'code', 'name', 'status', 'third_code', 'type'],
        'description': '客户/供应商主数据表，核心关注主键/编码/名称/状态'
    }
}

def detect_role(table_name, table_comment, fields):
    """根据表名/注释/字段推断供应链角色"""
    name_lower = (table_name + ' ' + (table_comment or '')).lower()
    best_role = None
    best_score = 0
    for role, info in ROLE_P0_PATTERNS.items():
        score = sum(1 for kw in info['detect'] if kw in name_lower)
        if score > best_score:
            best_score = score
            best_role = role
    return best_role or '通用业务表', ROLE_P0_PATTERNS.get(best_role, {
        'p0_fields': ['id', 'code', 'name', 'status', 'type', 'price', 'amount', 'date'],
        'description': '通用业务表'
    })

# ===== 维度A：核心表关联度评估 =====
def trace_to_core_table(source_field_name, source_fields, downstream_schemas, core_schema):
    """
    追踪源字段到核心表的传递路径。
    返回: (关联等级, 传递路径, 核心表影响字段列表)
    关联等级: direct_calc / tax_factor / join_key / passthrough / indirect / none
    """
    core_fields = {f['name'] for f in core_schema}
    core_calc_keywords = ['price', 'cost', 'amount', 'total', 'unit_price', 'exclude_tax']
    core_join_keywords = ['material_id', 'base_product_id', 'id']

    # 在下游表中查找该源字段的传递
    paths = []
    reaches_core = False
    core_impact_fields = []
    is_calc = False
    is_tax = False
    is_join = False

    for tbl_name, fields in downstream_schemas.items():
        for df in fields:
            # 字段名匹配（精确或包含）
            if source_field_name == df['name'] or source_field_name in df['name']:
                path = f"{source_field_name} → {tbl_name}.{df['name']}"
                # 检查是否到达核心表
                if tbl_name == CORE_COST_TABLE or df['name'] in core_fields:
                    reaches_core = True
                    core_impact_fields.append(df['name'])
                    # 判断是否参与计算
                    for kw in core_calc_keywords:
                        if kw in df['name'].lower():
                            is_calc = True
                    # 判断是否是税率因子
                    if 'tax' in source_field_name.lower():
                        is_tax = True
                    # 判断是否是 JOIN 主键
                    for kw in core_join_keywords:
                        if kw in df['name'].lower():
                            is_join = True
                    paths.append(path + ' [核心表]')
                else:
                    paths.append(path)

    # 确定关联等级
    if not paths:
        return 'none', [], []
    if reaches_core:
        if is_calc:
            return 'direct_calc', paths, core_impact_fields
        if is_tax:
            return 'tax_factor', paths, core_impact_fields
        if is_join:
            return 'join_key', paths, core_impact_fields
        return 'passthrough', paths, core_impact_fields
    return 'indirect', paths, []

# ===== 双维度综合评估 =====
def identify_key_fields(source_fields, source_table_name, source_table_comment,
                        downstream_schemas, core_schema):
    """
    双维度识别关键字段:
    - 维度A: 核心表关联度 (direct_calc > tax_factor > join_key > passthrough > indirect > none)
    - 维度B: 供应链角色适配 (角色 P0 字段类型匹配)
    """
    # 维度B: 识别角色
    role, role_info = detect_role(source_table_name, source_table_comment, source_fields)
    print(f"\n[角色识别] {source_table_name} → {role}")
    print(f"  {role_info['description']}")
    role_p0_patterns = role_info['p0_fields']

    # 核心表关联度等级映射
    level_a_map = {
        'direct_calc': 4, 'tax_factor': 4, 'join_key': 4,
        'passthrough': 2, 'indirect': 1, 'none': 0
    }
    level_a_label = {
        'direct_calc': '直接计算', 'tax_factor': '去税因子',
        'join_key': 'JOIN主键', 'passthrough': '冗余传递',
        'indirect': '间接关联', 'none': '无关联'
    }

    results = {'P0': [], 'P1': [], 'P2': []}

    for sf in source_fields:
        name = sf['name']

        # 维度A: 核心表关联度
        a_level, paths, core_impact = trace_to_core_table(
            name, source_fields, downstream_schemas, core_schema
        )
        a_score = level_a_map[a_level]

        # 维度B: 角色适配
        b_match = any(kw in name.lower() for kw in role_p0_patterns)
        b_score = 2 if b_match else 1

        # 综合评分
        total_score = a_score * b_score

        # 分级
        if total_score >= 6:   # 维度A高(4) × 维度B高(2) = 8, 或 维度A高(4) × 维度B中(1) + 额外加分
            level = 'P0'
        elif total_score >= 3: # 维度A中(2) × 维度B高(2) = 4, 或 维度A高(4) × 维度B低(1) = 4
            level = 'P1'
        elif total_score >= 1:
            level = 'P2'
        else:
            continue  # 无关联，跳过

        results[level].append({
            'field': name,
            'type': sf['type'],
            'comment': sf['comment'],
            'dim_a_level': a_level,
            'dim_a_label': level_a_label[a_level],
            'dim_b_role': role,
            'dim_b_match': b_match,
            'score': total_score,
            'paths': paths[:5],  # 最多5条路径
            'core_impact_fields': core_impact[:5]
        })

    # 每个等级内按分数降序排列
    for level in results:
        results[level].sort(key=lambda x: -x['score'])

    results['_role'] = role
    results['_role_description'] = role_info['description']

    return results

# ===== Main =====
def main():
    if len(sys.argv) < 2:
        print("用法: python query_lineage.py <ods_table_name>")
        print("示例: python query_lineage.py ods_db_financial_cw_warehouse_product_all_d")
        sys.exit(1)

    ods_table = sys.argv[1]
    # 去掉 project 前缀
    if '.' in ods_table:
        ods_table = ods_table.split('.')[-1]

    print(f"===== Step 1: 下游血缘分析（双维度） =====")
    print(f"源表: {PROJECT}.{ods_table}")
    print(f"核心锚定表: {CORE_COST_TABLE}\n")

    # 1. 查询血缘
    direct, indirect = query_lineage(ods_table)
    all_downstream = direct + indirect

    # 2. 获取源表 schema 和 comment
    o = ODPS(ACCESS_ID, SECRET_KEY, project=PROJECT, endpoint=ENDPOINT)
    source_table = o.get_table(ods_table)
    source_fields = []
    for col in source_table.table_schema.simple_columns:
        source_fields.append({'name': col.name, 'type': str(col.type), 'comment': col.comment or ''})
    source_comment = source_table.comment or ''

    print(f"\n[Schema] 源表 {ods_table}: {len(source_fields)} 个字段")

    # 3. 获取核心表 schema
    print(f"\n[核心表] 获取 {CORE_COST_TABLE} schema...")
    core_schema = get_schema(CORE_COST_TABLE)
    print(f"  核心表字段数: {len(core_schema)}")

    # 4. 获取所有下游表 schema
    downstream_schemas = {}
    # 始终包含核心表
    downstream_schemas[CORE_COST_TABLE] = core_schema

    for tbl in all_downstream:
        if tbl == CORE_COST_TABLE:
            continue
        try:
            fields = get_schema(tbl)
            downstream_schemas[tbl] = fields
            print(f"  [Schema] {tbl}: {len(fields)} 个字段")
        except Exception as e:
            print(f"  [Error] {tbl}: {e}")

    # 5. 双维度识别关键字段
    print(f"\n===== 关键字段识别（双维度） =====")
    key_fields = identify_key_fields(
        source_fields, ods_table, source_comment,
        downstream_schemas, core_schema
    )

    role = key_fields.pop('_role', 'unknown')
    role_desc = key_fields.pop('_role_description', '')
    print(f"\n[供应链角色] {role} — {role_desc}")

    for level in ['P0', 'P1', 'P2']:
        fields = key_fields[level]
        if fields:
            print(f"\n[{level}] {len(fields)} 个字段:")
            for f in fields:
                dim_a = f['dim_a_label']
                core_fields_str = ', '.join(f['core_impact_fields'][:3])
                print(f"  {f['field']:40s} {f['type']:20s} "
                      f"维度A={dim_a} 维度B={'命中' if f['dim_b_match'] else '未命中'} "
                      f"分数={f['score']}")
                if core_fields_str:
                    print(f"    → 核心表影响: {core_fields_str}")

    # 6. 输出 JSON
    output = {
        'source_table': ods_table,
        'source_field_count': len(source_fields),
        'source_comment': source_comment,
        'supply_chain_role': role,
        'core_anchor_table': CORE_COST_TABLE,
        'direct_downstream': direct,
        'indirect_downstream': indirect,
        'key_fields': key_fields
    }
    output_path = f'lineage_{ods_table}.json'
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"\n[输出] 结果已保存到 {output_path}")

if __name__ == '__main__':
    main()
