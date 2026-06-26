# -*- coding: utf-8 -*-
"""Build a focused ODS-to-core lineage funnel.

The page intentionally hides ordinary side tables. It keeps only:
1. User-specified important ODS source tables.
2. Intermediate tables that sit on a path from those ODS tables to the core table.
3. The core DWD cost table.
"""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_QUERY_DIR = Path(__file__).resolve().parents[1] / "skills" / "erp-migration-analysis" / "scripts"
for query_path in [REPO_QUERY_DIR, SCRIPT_DIR]:
    if (query_path / "query_lineage.py").exists():
        sys.path.insert(0, str(query_path))
        break

import query_lineage as q  # noqa: E402
from alibabacloud_dataworks_public20200518 import models  # noqa: E402
from alibabacloud_dataworks_public20200518.client import Client  # noqa: E402
from alibabacloud_tea_openapi.models import Config  # noqa: E402


PROJECT = "soyoung_dw"
CORE_TABLE = "soyoung_dw.dwd_ord_order_qy_execution_record_cost_all_d"
DEFAULT_ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = Path(
    sys.argv[1]
    if len(sys.argv) > 1
    else DEFAULT_ROOT / "output" / "ods_to_core_lineage_funnel.html"
)

MAX_UPSTREAM_DEPTH = 6
REQUEST_SLEEP_SECONDS = 0.9

FOCUS_ODS = [
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_m_all_d", "企业库存主表"),
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_c_all_d", "企业库存明细表"),
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_d_all_d", "企业产品批次表"),
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_c_ware_all_d", "产品信息表"),
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_c_vendor_all_d", "供应商信息表"),
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_c_store_all_d", "库房信息表"),
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_sys_bill_all_d", ""),
    ("ods_db_xy_erp_cloud", "soyoung_dw.ods_db_xy_erp_cloud_pro_sys_business_all_d", "企业信息"),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_base_market", ""),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_base_market_type", ""),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_base_finance_all_d", "财务导入表"),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_warehouse_product_all_d", "资产库的产品表"),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_warehouse_product_all_h", "资产库的产品表-小时级"),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_payment_online_all_d", ""),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_warehouse_consistent_all_d", ""),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_ns_youxiang_cost_all_d", ""),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_ns_fam_asset_all_d", ""),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_d", "资产库存管理出入库明细表"),
    ("ods_db_financial_cw", "soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_h", "资产库存管理出入库明细表-小时级"),
]

LAYER_ORDER = ["ods", "dim", "dwd", "dws", "dm", "other"]
LAYER_LABEL = {
    "ods": "重点 ODS 源表",
    "dim": "DIM 维度/映射",
    "dwd": "DWD 明细事实",
    "dws": "DWS 汇总中间层",
    "dm": "DM 应用层",
    "other": "其他/跨项目",
}

FIELD_LINEAGE = {
    ("ods_db_xy_erp_cloud_pro_c_ware_all_d", "dim_qy_sc_ware_info_all_d"): {
        "summary": "世纪天宏产品 ODS 到产品信息维表，字段基本同名透传，重点是产品编码、集团耗材编码、税率、单位和耗材类型。",
        "joinFields": [
            {"from": "ware_no", "to": "ware_no", "priority": "P0", "note": "世纪天宏产品编码，产品主数据核心键。"},
            {"from": "bus_no", "to": "bus_no", "priority": "P0", "note": "企业编码，多企业场景下建议与 ware_no 组合确认唯一性。"},
            {"from": "group_ware_no", "to": "group_ware_no", "priority": "P0", "note": "集团产品/耗材编码，后续映射资产库 third_product_code 的关键候选字段。"},
        ],
        "businessFields": [
            {"category": "产品", "from": "ware_name, ware_nick_name, bar_code, external_code", "to": "同名字段", "impact": "材料名称、耗材简称、条码、货号展示与辅助匹配。", "priority": "P1"},
            {"category": "单位", "from": "ware_spac, ware_unit, maxqty, midqty", "to": "同名字段", "impact": "规格、标准单位、整件/中包数量，影响数量解释和单位换算。", "priority": "P1"},
            {"category": "税率", "from": "pur_tax, sale_tax", "to": "pur_tax, sale_tax", "impact": "进项/销项税率，影响后续未税成本和未税收入口径。", "priority": "P1"},
            {"category": "分类", "from": "ware_type_one, ware_type_two, consumable_type", "to": "同名字段", "impact": "产品大类、类别、HIVE 耗材类型，影响品类毛利和高低值耗材统计。", "priority": "P1"},
            {"category": "合规", "from": "producer, producer_reg, ware_reg, ware_reg_invalidate, udi_di_code", "to": "同名字段", "impact": "生产企业、许可证、注册证、UDI，主要用于合规追溯。", "priority": "P2"},
        ],
    },
    ("dim_qy_sc_ware_info_all_d", "dim_qy_sc_warehouse_product_info_all_d"): {
        "summary": "世纪天宏产品信息维表映射到资产库产品/耗材维表，关键是 ware/group_ware 编码体系到 product/material 编码体系的转换。",
        "joinFields": [
            {"from": "group_ware_no", "to": "third_product_code", "priority": "P0", "note": "下游注释明确 third_product_code 为集团耗材编码 group_ware_no，是最关键跨系统产品映射。"},
            {"from": "ware_no", "to": "third_product_code / centuryth_ware_no 候选", "priority": "P0", "note": "缺少 group_ware_no 时可能退化使用 ware_no 做世纪天宏产品编码映射。"},
        ],
        "businessFields": [
            {"category": "产品", "from": "ware_name, ware_nick_name", "to": "product_name, ware_nick_name, alias_name", "impact": "产品名称、别名和业务展示名称。", "priority": "P1"},
            {"category": "单位", "from": "ware_spac, ware_unit, maxqty, midqty, ratio", "to": "spec, unit, standard_unit, third_convert_unit, small_convert_unit, big_convert_unit", "impact": "大/小单位转换和标准单位映射，影响成本数量口径。", "priority": "P1"},
            {"category": "税率", "from": "pur_tax, sale_tax", "to": "pur_tax, sale_tax", "impact": "未税成本、未税收入计算因子。", "priority": "P1"},
            {"category": "分类", "from": "ware_type_one, ware_type_two, consumable_type", "to": "ware_big_type, ware_type1, ware_type2, consumable_type", "impact": "产品分类、高低值耗材、针剂/药品等分类分析。", "priority": "P1"},
        ],
    },
    ("dim_qy_sc_warehouse_product_info_all_d", "dwd_ord_order_qy_execution_record_cost_all_d"): {
        "summary": "产品/耗材维表进入核心成本表，主要补产品 ID、基础品 ID、世纪天宏编码、耗材类型、规格单位、税率和价格兜底。",
        "joinFields": [
            {"from": "id", "to": "material_id", "priority": "P0", "note": "上游 id 注释为对应出入库明细 product_code，疑似核心表材料 ID。"},
            {"from": "product_id / item_product_id", "to": "base_product_id", "priority": "P0", "note": "资产库产品 ID / 主库产品 ID 到核心表基础品 ID 的候选映射。"},
            {"from": "third_product_code", "to": "centuryth_group_ware_no", "priority": "P0", "note": "第三方/集团耗材编码映射到世纪天宏集团产品编码。"},
        ],
        "businessFields": [
            {"category": "成本", "from": "cost_price, pur_price", "to": "unit_price, total_price 候选兜底", "impact": "维表成本价/初始进价可能是核心成本兜底或校验字段，需 SQL 复核。", "priority": "P1"},
            {"category": "收入", "from": "sell_price, sale_price, retail_price", "to": "exclude_tax_sale_total_price, exclude_tax_sale_unit_amount 候选", "impact": "影响销售收入和毛利口径的价格兜底/校验。", "priority": "P1"},
            {"category": "税率", "from": "pur_tax, sale_tax", "to": "exclude_tax_amount, exclude_tax_sale_total_price 计算因子", "impact": "含税转未税。", "priority": "P1"},
            {"category": "单位", "from": "spec, unit, standard_unit, third_convert_unit, small_convert_unit, big_convert_unit", "to": "spec, unit, quantity / erp_out_quantity 候选影响", "impact": "规格单位展示和数量标准化。", "priority": "P1"},
            {"category": "分类", "from": "consumable_type, ware_big_type, product_type", "to": "consumable_type", "impact": "高值/低值/针剂/药品等分类毛利。", "priority": "P1"},
        ],
    },
    ("ods_db_financial_cw_warehouse_product_all_d", "dim_qy_sc_warehouse_product_info_all_d"): {
        "summary": "资产库产品 ODS 到产品维表，字段高度相似，是核心表产品维度、价格、税率、单位换算的主来源之一。",
        "joinFields": [
            {"from": "id", "to": "id", "priority": "P0", "note": "资产库产品/耗材主键，后续可能进入 material_id。"},
            {"from": "product_id, item_product_id", "to": "product_id, item_product_id", "priority": "P0", "note": "产品 ID、主库产品 ID。"},
            {"from": "third_product_code, third_product_code_jackyun, third_product_code_derong", "to": "同名字段", "priority": "P0", "note": "三方产品编码，影响跨系统产品匹配。"},
        ],
        "businessFields": [
            {"category": "成本", "from": "cost_price, pur_price", "to": "cost_price, pur_price", "impact": "成本价、初始进价，可能作为核心成本兜底或校验。", "priority": "P0/P1"},
            {"category": "收入", "from": "sell_price, sale_price, retail_price", "to": "sell_price, sale_price, retail_price", "impact": "B 端售价、初始销价、零售价。", "priority": "P1"},
            {"category": "库存", "from": "initial_stock_num, safe_stock, third_total_stock, third_wait_stock, third_available_stock", "to": "同名字段", "impact": "初始库存、安全库存、三方总量/占用/可用库存，主要影响库存校验和库存看板。", "priority": "P1"},
            {"category": "单位", "from": "third_standard_unit, third_convert_unit, mid_qty, max_qty", "to": "同名字段 + small_convert_unit, big_convert_unit, standard_unit", "impact": "单位标准化和大/小单位转换。", "priority": "P1"},
            {"category": "税率", "from": "pur_tax, sale_tax", "to": "pur_tax, sale_tax", "impact": "未税成本/收入计算。", "priority": "P1"},
        ],
    },
    ("ods_db_financial_cw_warehouse_product_all_d", "dwd_qy_sc_product_entry_exit_detail_all_d"): {
        "summary": "资产库产品 ODS 补充出入库明细宽表中的产品属性，不是流水事实本身，但影响出入库成本记录上的产品维度。",
        "joinFields": [
            {"from": "id", "to": "product_id", "priority": "P0", "note": "DWD 注释说明 product_id 是库存中的商品 ID，疑似来自 ODS id。"},
            {"from": "third_product_code", "to": "third_product_code", "priority": "P0", "note": "三方产品编码保留。"},
        ],
        "businessFields": [
            {"category": "产品", "from": "product_name, external_code", "to": "product_name, external_code, csm_name", "impact": "耗材展示名，DWD 中 csm_name 兼容 product_name 和 external_code。", "priority": "P1"},
            {"category": "单位", "from": "spec, unit", "to": "product_spec, product_unit", "impact": "出入库明细规格和基本单位。", "priority": "P1"},
            {"category": "成本", "from": "cost_price, sell_price", "to": "cost_price, sell_price", "impact": "产品维表成本价和 B 端售价，注意区别于流水发生价。", "priority": "P1"},
            {"category": "分类", "from": "product_type, ware_type1, ware_type2, ware_big_type, consumable_type", "to": "同名字段", "impact": "出入库明细上的产品分类。", "priority": "P1"},
        ],
    },
    ("ods_db_financial_cw_warehouse_entry_exit_detail_all_d", "dwd_qy_sc_product_entry_exit_detail_all_d"): {
        "summary": "资产库存出入库明细 ODS 到出入库明细宽表，是数量、金额、税率、批次、唯一码、仓库、供应商/客户的核心事实来源。",
        "joinFields": [
            {"from": "id", "to": "id", "priority": "P0", "note": "出入库明细主键。"},
            {"from": "entry_exit_number", "to": "entry_exit_number", "priority": "P0", "note": "入库单号/出库单号。"},
            {"from": "rowno, third_detail_id", "to": "rowno, third_detail_id", "priority": "P0", "note": "三方明细行号/明细 ID，防止同单多行混淆。"},
            {"from": "product_code, third_product_code", "to": "product_id, third_product_code", "priority": "P0", "note": "ODS product_code 在 DWD 中改为 product_id，三方产品编码保留。"},
        ],
        "businessFields": [
            {"category": "库存", "from": "approval_type, approval_subtype, third_sub_type, third_service_type", "to": "同名字段", "impact": "出入库方向和业务类型，决定库存增加/消耗以及是否纳入成本。", "priority": "P0"},
            {"category": "数量", "from": "product_quantity, product_standard_quantity", "to": "同名字段", "impact": "出入库数量、最小单位数量，后续影响核心表 quantity / erp_out_quantity。", "priority": "P0"},
            {"category": "成本", "from": "product_unit_price, product_total_price, exclude_tax_amount", "to": "同名字段", "impact": "出入库单价、总价、未税金额，是核心成本最关键来源。", "priority": "P0"},
            {"category": "收入", "from": "sale_unit_price, sale_total_price", "to": "同名字段", "impact": "含税销售单价/总价，后续转未税销售收入。", "priority": "P0"},
            {"category": "税率", "from": "input_tax_rate, sale_tax_rate", "to": "同名字段", "impact": "进项/销项税率，影响含税转未税。", "priority": "P1"},
            {"category": "批次", "from": "make_no, batch_id, serial_code, unique_code", "to": "同名字段", "impact": "批次、库房批次、唯一码追溯。", "priority": "P1"},
            {"category": "仓库/组织", "from": "warehouse_number, warehouse, third_bus_no, supplier_code, client_number", "to": "同名字段 + bus_name, chain_tenant_id 候选补充", "impact": "仓库、企业、供应商/客户、连锁门店维度。", "priority": "P1"},
        ],
    },
    ("dwd_qy_sc_product_entry_exit_detail_all_d", "dwd_ord_order_qy_execution_record_cost_all_d"): {
        "summary": "出入库明细宽表进入核心成本表，是本图最关键字段级链路，直接影响成本、收入、数量、批次、唯一码和库存消耗。",
        "joinFields": [
            {"from": "product_id", "to": "material_id", "priority": "P0", "note": "出入库明细产品 ID 到核心表材料 ID 的候选映射。"},
            {"from": "third_product_code / 产品维表补充字段", "to": "centuryth_ware_no, centuryth_group_ware_no, base_product_id", "priority": "P0", "note": "世纪天宏编码、集团编码、基础品 ID。"},
            {"from": "entry_exit_number, sale_no, third_bill_no, third_stockout_no", "to": "centuryth_retail_no, cost_group_no, jackyun_out_no 候选", "priority": "P1", "note": "出库/销售/划扣单据关联候选。"},
        ],
        "businessFields": [
            {"category": "数量", "from": "product_standard_quantity, product_quantity, product_transform_quantity", "to": "quantity, erp_out_quantity", "impact": "成本数量、ERP 出库数量；如果单位转换存在，优先核查 product_transform_quantity。", "priority": "P0"},
            {"category": "成本", "from": "product_unit_price, transform_pur_price, cost_price", "to": "unit_price, exclude_tax_unit_amount, not_expand_exclude_tax_unit_amount", "impact": "出入库单价、转换后单价、维表成本价，需区分实际发生价和兜底价。", "priority": "P0"},
            {"category": "成本", "from": "product_total_price, exclude_tax_amount", "to": "total_price, exclude_tax_amount, not_expand_exclude_tax_amount", "impact": "成本总价和未税成本，直接影响毛利。", "priority": "P0"},
            {"category": "收入", "from": "sale_unit_price, sale_total_price, sale_tax_rate", "to": "exclude_tax_sale_unit_amount, exclude_tax_sale_total_price, internal_vender_sale_total_price", "impact": "销售单价/总价转未税收入，影响收入和毛利。", "priority": "P0"},
            {"category": "批次", "from": "make_no, batch_id, third_vendor_batch_id", "to": "batch_no", "impact": "批次号取值优先级需要 SQL 复核。", "priority": "P1"},
            {"category": "唯一码", "from": "unique_code, serial_code", "to": "serial_code", "impact": "库存消耗追溯和单支/单件成本匹配。", "priority": "P1"},
            {"category": "单位", "from": "product_spec, product_unit", "to": "spec, unit", "impact": "规格单位展示和数量解释。", "priority": "P1"},
            {"category": "门店/仓库", "from": "chain_tenant_id, sy_hospital_id, warehouse_number, warehouse", "to": "tenant_id, warehouse_id, warehouse_name, centuryth_store_id", "impact": "门店和仓库维度成本归属。", "priority": "P1"},
            {"category": "状态时间", "from": "approval_type, approval_subtype, entry_exit_date, entry_exit_date_time", "to": "status, create_time, updated_time 候选", "impact": "是否纳入成本、撤销/退款、成本确认日期。", "priority": "P2"},
        ],
    },
}

PINNED_NODE_FIELDS = {
    "ods_db_financial_cw_warehouse_product_all_d": [
        {"name": "third_convert_unit", "category": "单位", "priority": "P1", "note": "黄色高亮：第三方库存单位转换"},
        {"name": "sell_price", "category": "收入", "priority": "P1", "note": "黄色高亮：B端售价"},
        {"name": "cost_price", "category": "成本", "priority": "P0", "note": "黄色高亮：成本价"},
        {"name": "third_total_stock", "category": "库存", "priority": "P1", "note": "三方库总库存"},
        {"name": "third_available_stock", "category": "库存", "priority": "P1", "note": "三方库可用库存"},
        {"name": "third_product_code", "category": "关联键", "priority": "P0", "note": "第三方库产品编码"},
    ],
    "dim_qy_sc_warehouse_product_info_all_d": [
        {"name": "id", "category": "关联键", "priority": "P0", "note": "候选映射 material_id"},
        {"name": "third_product_code", "category": "关联键", "priority": "P0", "note": "集团耗材/三方产品编码"},
        {"name": "third_convert_unit", "category": "单位", "priority": "P1", "note": "第三方库存单位转换"},
        {"name": "small_convert_unit", "category": "单位", "priority": "P1", "note": "小单位转换"},
        {"name": "sell_price", "category": "收入", "priority": "P1", "note": "B端售价"},
        {"name": "cost_price", "category": "成本", "priority": "P0", "note": "成本价"},
    ],
    "ods_db_xy_erp_cloud_pro_c_ware_all_d": [
        {"name": "ware_no", "category": "关联键", "priority": "P0", "note": "世纪天宏产品编码"},
        {"name": "group_ware_no", "category": "关联键", "priority": "P0", "note": "集团耗材编码"},
        {"name": "ware_unit", "category": "单位", "priority": "P1", "note": "标准单位"},
        {"name": "pur_tax", "category": "税率", "priority": "P1", "note": "进项税率"},
        {"name": "sale_tax", "category": "税率", "priority": "P1", "note": "销项税率"},
        {"name": "consumable_type", "category": "分类", "priority": "P1", "note": "耗材类型"},
    ],
    "dim_qy_sc_ware_info_all_d": [
        {"name": "ware_no", "category": "关联键", "priority": "P0", "note": "世纪天宏产品编码"},
        {"name": "group_ware_no", "category": "关联键", "priority": "P0", "note": "集团耗材编码"},
        {"name": "ware_unit", "category": "单位", "priority": "P1", "note": "标准单位"},
        {"name": "pur_tax", "category": "税率", "priority": "P1", "note": "进项税率"},
        {"name": "sale_tax", "category": "税率", "priority": "P1", "note": "销项税率"},
        {"name": "consumable_type", "category": "分类", "priority": "P1", "note": "耗材类型"},
    ],
    "ods_db_financial_cw_warehouse_entry_exit_detail_all_d": [
        {"name": "entry_exit_number", "category": "关联键", "priority": "P0", "note": "入库/出库单号"},
        {"name": "product_code", "category": "关联键", "priority": "P0", "note": "商品ID"},
        {"name": "product_standard_quantity", "category": "数量", "priority": "P0", "note": "最小单位数量"},
        {"name": "product_unit_price", "category": "成本", "priority": "P0", "note": "出入库单价"},
        {"name": "product_total_price", "category": "成本", "priority": "P0", "note": "出入库总价"},
        {"name": "exclude_tax_amount", "category": "成本", "priority": "P0", "note": "未税金额"},
    ],
    "dwd_qy_sc_product_entry_exit_detail_all_d": [
        {"name": "product_id", "category": "关联键", "priority": "P0", "note": "候选映射 material_id"},
        {"name": "product_standard_quantity", "category": "数量", "priority": "P0", "note": "最小单位数量"},
        {"name": "product_transform_quantity", "category": "单位", "priority": "P0", "note": "转换后库存数量"},
        {"name": "product_unit_price", "category": "成本", "priority": "P0", "note": "出入库单价"},
        {"name": "exclude_tax_amount", "category": "成本", "priority": "P0", "note": "未税金额"},
        {"name": "sale_total_price", "category": "收入", "priority": "P0", "note": "销售总价"},
    ],
    "dwd_ord_order_qy_execution_record_cost_all_d": [
        {"name": "material_id", "category": "关联键", "priority": "P0", "note": "材料ID"},
        {"name": "quantity", "category": "数量", "priority": "P0", "note": "消耗数量"},
        {"name": "unit_price", "category": "成本", "priority": "P0", "note": "成本单价"},
        {"name": "total_price", "category": "成本", "priority": "P0", "note": "成本总价"},
        {"name": "exclude_tax_amount", "category": "成本", "priority": "P0", "note": "未税成本"},
        {"name": "exclude_tax_sale_total_price", "category": "收入", "priority": "P0", "note": "未税销售收入"},
    ],
}

FIELD_CATEGORY_RULES = [
    ("收入", ["sale", "sell", "retail"]),
    ("成本", ["cost", "price", "amount", "pur_price", "unit_price", "total_price", "exclude_tax"]),
    ("库存", ["stock", "qty", "quantity", "available", "occupied", "safe_stock"]),
    ("单位", ["unit", "convert", "standard", "spec"]),
    ("关联键", ["id", "code", "no", "rowno", "number"]),
    ("批次", ["batch", "serial", "unique", "udi", "make_no"]),
    ("税率", ["tax"]),
    ("分类", ["type", "category", "consumable"]),
]


def field_category(field_name: str, comment: str = "") -> str:
    text = f"{field_name} {comment}".lower()
    for category, keywords in FIELD_CATEGORY_RULES:
        if any(keyword in text for keyword in keywords):
            return category
    return "字段"


def field_priority(category: str, field_name: str) -> str:
    if category in {"成本", "收入", "库存", "数量", "关联键"}:
        return "P0"
    if category in {"单位", "批次", "税率", "分类"}:
        return "P1"
    return "P2"


def key_fields_for_table(table: str) -> list[dict]:
    name = short_name(table)
    pinned = PINNED_NODE_FIELDS.get(name)
    if pinned:
        return pinned
    try:
        fields = q.get_schema(name)
    except Exception:
        return []

    scored = []
    for field in fields:
        fname = field["name"]
        comment = field.get("comment", "")
        category = field_category(fname, comment)
        if category == "字段":
            continue
        priority = field_priority(category, fname)
        score = {"P0": 3, "P1": 2, "P2": 1}[priority]
        if category in {"成本", "收入", "库存"}:
            score += 2
        if category == "关联键":
            score += 1
        scored.append((score, {
            "name": fname,
            "category": category,
            "priority": priority,
            "note": comment,
        }))

    dedup = {}
    for _, item in sorted(scored, key=lambda x: (-x[0], x[1]["name"])):
        dedup.setdefault(item["name"], item)
    return list(dedup.values())[:6]


def short_name(table: str) -> str:
    return table.split(".")[-1]


def full_name(name: str) -> str:
    return name if "." in name else f"{PROJECT}.{name}"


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
    if name.startswith("dm_") or ".dm_" in table:
        return "dm"
    return "other"


def table_guid(table: str) -> str:
    return f"odps.{PROJECT}.{short_name(table)}"


def dataworks_client() -> Client:
    return Client(
        Config(
            access_key_id=q.ACCESS_ID,
            access_key_secret=q.SECRET_KEY,
            endpoint="dataworks.cn-beijing.aliyuncs.com",
        )
    )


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
        for attempt in range(3):
            try:
                response = client.get_meta_table_lineage(request)
                break
            except Exception as exc:
                text = str(exc)
                if "Throttling.User" in text and attempt < 2:
                    time.sleep(2.5 + attempt)
                    continue
                raise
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


def build_upstream_graph() -> tuple[dict[str, set[str]], dict]:
    """Return child -> parents for the core table's upstream graph."""
    client = dataworks_client()
    parents_by_child: dict[str, set[str]] = defaultdict(set)
    query_errors: list[str] = []
    queried: set[str] = set()
    queue = deque([(CORE_TABLE, 0)])

    while queue:
        child, depth = queue.popleft()
        if child in queried or depth > MAX_UPSTREAM_DEPTH:
            continue
        queried.add(child)
        try:
            parents = [full_name(t) for t in fetch_lineage(client, child, "up")]
        except Exception as exc:
            query_errors.append(f"{child}: {exc}")
            continue
        time.sleep(REQUEST_SLEEP_SECONDS)
        for parent in parents:
            parents_by_child[child].add(parent)
            if depth < MAX_UPSTREAM_DEPTH:
                queue.append((parent, depth + 1))

    meta = {
        "query_count": len(queried),
        "errors": query_errors,
        "max_depth": MAX_UPSTREAM_DEPTH,
    }
    return parents_by_child, meta


def reverse_graph(parents_by_child: dict[str, set[str]]) -> dict[str, set[str]]:
    children_by_parent: dict[str, set[str]] = defaultdict(set)
    for child, parents in parents_by_child.items():
        for parent in parents:
            children_by_parent[parent].add(child)
    return children_by_parent


def find_paths_from_focus(children_by_parent: dict[str, set[str]]) -> dict[str, list[list[str]]]:
    paths_by_ods: dict[str, list[list[str]]] = {}
    for _, ods, _ in FOCUS_ODS:
        paths: list[list[str]] = []
        stack = [(ods, [ods])]
        while stack:
            current, path = stack.pop()
            if current == CORE_TABLE:
                paths.append(path)
                continue
            if len(path) > MAX_UPSTREAM_DEPTH + 2:
                continue
            for child in sorted(children_by_parent.get(current, [])):
                if child in path:
                    continue
                stack.append((child, path + [child]))
        if paths:
            paths.sort(key=lambda p: (len(p), p))
            paths_by_ods[ods] = paths[:5]
    return paths_by_ods


def create_payload() -> dict:
    parents_by_child, meta = build_upstream_graph()
    children_by_parent = reverse_graph(parents_by_child)
    paths_by_ods = find_paths_from_focus(children_by_parent)

    focus_info = {table: {"group": group, "comment": comment} for group, table, comment in FOCUS_ODS}
    kept_nodes: set[str] = {CORE_TABLE}
    kept_edges: set[tuple[str, str]] = set()
    for paths in paths_by_ods.values():
        for path in paths:
            kept_nodes.update(path)
            kept_edges.update(zip(path, path[1:]))

    # Keep disconnected focus ODS nodes visible in a small "not connected" state.
    kept_nodes.update(table for _, table, _ in FOCUS_ODS)

    nodes = []
    for table in sorted(kept_nodes, key=lambda t: (LAYER_ORDER.index(layer_of(t)), t)):
        info = focus_info.get(table, {})
        nodes.append(
            {
                "id": table,
                "table": table,
                "short": short_name(table),
                "layer": layer_of(table),
                "group": info.get("group", ""),
                "comment": info.get("comment", ""),
                "focusOds": table in focus_info,
                "connected": table in paths_by_ods or any(table in path for paths in paths_by_ods.values() for path in paths),
                "core": table == CORE_TABLE,
                "keyFields": key_fields_for_table(table),
            }
        )

    edges = []
    for s, t in sorted(kept_edges):
        info = FIELD_LINEAGE.get((short_name(s), short_name(t)), {
            "summary": "该边位于重点 ODS 到核心表的有效路径中；暂无内置字段级说明，建议后续解析 DataWorks SQL 补齐。",
            "joinFields": [],
            "businessFields": [],
        })
        edges.append({
            "id": f"{s}__TO__{t}",
            "source": s,
            "target": t,
            "summary": info["summary"],
            "joinFields": info["joinFields"],
            "businessFields": info["businessFields"],
            "joinFieldCount": len(info["joinFields"]),
            "businessFieldCount": len(info["businessFields"]),
            "p0Count": sum(1 for item in info["joinFields"] + info["businessFields"] if str(item.get("priority", "")).startswith("P0")),
        })
    layer_counts = defaultdict(int)
    for node in nodes:
        layer_counts[node["layer"]] += 1

    meta["focus_ods_count"] = len(FOCUS_ODS)
    meta["connected_ods_count"] = len(paths_by_ods)
    meta["edge_count"] = len(edges)
    meta["node_count"] = len(nodes)

    return {
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "coreTable": CORE_TABLE,
        "focusOds": FOCUS_ODS,
        "nodes": nodes,
        "edges": edges,
        "pathsByOds": paths_by_ods,
        "layers": LAYER_ORDER,
        "layerLabels": LAYER_LABEL,
        "layerCounts": dict(layer_counts),
        "meta": meta,
    }


def build_html(payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>重点 ODS 到核心成本表血缘漏斗图</title>
  <style>
    :root {{
      --bg: #f6f7f9;
      --panel: #ffffff;
      --ink: #17202a;
      --muted: #667085;
      --line: #d8e0ea;
      --blue: #2563eb;
      --red: #e11d48;
      --green: #059669;
      --amber: #d97706;
      --ods: #e8f4ff;
      --dim: #eef8f1;
      --dwd: #fff4df;
      --dws: #f1edff;
      --dm: #ffeef5;
      --other: #eef1f5;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--bg); color: var(--ink); font: 14px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
    header {{ height: 76px; background: #111827; color: #fff; padding: 14px 22px; display: flex; justify-content: space-between; align-items: center; gap: 16px; }}
    header h1 {{ margin: 0; font-size: 20px; }}
    header p {{ margin: 4px 0 0; color: #cbd5e1; font-size: 12px; }}
    .layout {{ display: grid; grid-template-columns: 1fr; gap: 14px; padding: 14px; height: calc(100vh - 76px); min-height: 760px; }}
    body.details-open .layout {{ grid-template-columns: 1fr 390px; }}
    .main, .side {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; min-height: 0; }}
    .main {{ display: grid; grid-template-rows: auto 1fr; overflow: hidden; }}
    .toolbar {{ display: flex; gap: 8px; align-items: center; padding: 12px; border-bottom: 1px solid var(--line); flex-wrap: wrap; }}
    input, select, button {{ height: 34px; border: 1px solid var(--line); border-radius: 6px; background: #fff; color: var(--ink); }}
    input {{ width: 330px; padding: 0 10px; }}
    select, button {{ padding: 0 10px; }}
    button.primary {{ background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8; }}
    .summary {{ margin-left: auto; display: flex; gap: 8px; flex-wrap: wrap; }}
    .pill {{ display: inline-flex; align-items: center; gap: 4px; border-radius: 999px; padding: 4px 9px; background: #f1f5f9; color: #475569; font-size: 12px; }}
    .canvas {{ position: relative; overflow: auto; padding: 18px; }}
    .graph {{ position: relative; min-width: 1120px; padding-bottom: 70px; }}
    svg.edges {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }}
    .layer {{ position: relative; display: grid; grid-template-columns: 190px 1fr; gap: 14px; padding: 14px 0; min-height: 120px; border-bottom: 1px dashed #dfe6ef; }}
    .layer:last-child {{ border-bottom: 0; }}
    .layer-title {{ position: sticky; left: 0; z-index: 5; align-self: start; background: #fff; border: 1px solid var(--line); border-left: 5px solid #94a3b8; border-radius: 8px; padding: 10px; }}
    .layer-title b {{ display: block; font-size: 15px; }}
    .layer-title span, .layer-title em {{ display: block; color: var(--muted); font-size: 12px; font-style: normal; margin-top: 4px; }}
    .nodes {{ display: flex; flex-wrap: wrap; gap: 10px; align-content: flex-start; }}
    .node {{ width: 260px; min-height: 78px; border: 1px solid var(--line); border-radius: 8px; padding: 10px; cursor: pointer; background: #fff; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04); transition: 120ms ease; }}
    .node:hover {{ transform: translateY(-1px); box-shadow: 0 8px 18px rgba(15, 23, 42, 0.10); }}
    .node.core {{ border-color: var(--red); box-shadow: 0 0 0 2px rgba(225,29,72,.16); }}
    .node.focus {{ border-left: 5px solid var(--blue); }}
    .node.disconnected {{ opacity: .46; filter: grayscale(.2); }}
    .node.selected {{ outline: 3px solid rgba(37,99,235,.22); border-color: var(--blue); opacity: 1; filter: none; }}
    .node.dimmed {{ opacity: .18; }}
    .node.connected {{ opacity: 1; filter: none; }}
    .node .name {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; font-weight: 800; word-break: break-word; }}
    .node .desc {{ color: var(--muted); font-size: 12px; margin-top: 6px; }}
    .tags {{ display: flex; gap: 5px; flex-wrap: wrap; margin-top: 8px; }}
    .tag {{ border-radius: 999px; padding: 1px 7px; background: #eef2f7; color: #475569; font-size: 11px; }}
    .tag.core {{ background: #ffe4e6; color: #9f1239; }}
    .tag.focus {{ background: #dbeafe; color: #1e40af; }}
    .tag.ok {{ background: #dcfce7; color: #166534; }}
    .tag.no {{ background: #f1f5f9; color: #64748b; }}
    .key-tags {{ display: flex; flex-wrap: wrap; gap: 5px; margin-top: 9px; }}
    .key-tag {{ border-radius: 999px; padding: 2px 7px; font-size: 11px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; max-width: 150px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    .key-cost {{ background: #ffe4e6; color: #9f1239; }}
    .key-income {{ background: #dcfce7; color: #166534; }}
    .key-stock {{ background: #dbeafe; color: #1e40af; }}
    .key-unit {{ background: #fef3c7; color: #92400e; }}
    .key-join {{ background: #ede9fe; color: #5b21b6; }}
    .key-batch {{ background: #e0f2fe; color: #075985; }}
    .key-tax {{ background: #ffedd5; color: #9a3412; }}
    .key-type {{ background: #fce7f3; color: #9d174d; }}
    .key-other {{ background: #f1f5f9; color: #475569; }}
    .ods .layer-title {{ border-left-color: #0ea5e9; }} .ods .node {{ background: var(--ods); }}
    .dim .layer-title {{ border-left-color: #22c55e; }} .dim .node {{ background: var(--dim); }}
    .dwd .layer-title {{ border-left-color: #f59e0b; }} .dwd .node {{ background: var(--dwd); }}
    .dws .layer-title {{ border-left-color: #8b5cf6; }} .dws .node {{ background: var(--dws); }}
    .dm .layer-title {{ border-left-color: #ec4899; }} .dm .node {{ background: var(--dm); }}
    .other .node {{ background: var(--other); }}
    .side {{ display: none; padding: 16px; overflow: auto; }}
    body.details-open .side {{ display: block; }}
    .side h2 {{ margin: 0 0 6px; font-size: 18px; word-break: break-word; }}
    .side .sub {{ color: var(--muted); word-break: break-all; }}
    .stat-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 14px 0; }}
    .stat {{ border: 1px solid var(--line); border-radius: 8px; padding: 9px; background: #f8fafc; }}
    .stat b {{ display: block; font-size: 18px; }}
    .section {{ margin-top: 16px; }}
    .section h3 {{ margin: 0 0 8px; font-size: 14px; }}
    .list {{ display: grid; gap: 6px; }}
    .item {{ padding: 8px; border: 1px solid var(--line); border-radius: 6px; background: #fbfcfe; cursor: pointer; word-break: break-all; }}
    .item:hover {{ border-color: #93c5fd; }}
    .edge-card {{ border: 1px solid var(--line); border-radius: 8px; padding: 10px; background: #fbfcfe; margin-bottom: 10px; cursor: pointer; }}
    .edge-card:hover {{ border-color: #93c5fd; }}
    .edge-title {{ font-weight: 800; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; word-break: break-word; }}
    .edge-summary {{ color: var(--muted); margin-top: 6px; }}
    .field-table {{ display: grid; gap: 6px; margin-top: 8px; }}
    .field-row {{ border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px; background: #fff; }}
    .field-row b {{ color: #0f172a; }}
    .field-row code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: #f1f5f9; padding: 1px 4px; border-radius: 4px; }}
    .field-meta {{ color: var(--muted); font-size: 12px; margin-top: 4px; }}
    .priority {{ display: inline-block; border-radius: 999px; padding: 1px 7px; font-size: 11px; margin-right: 5px; }}
    .p0 {{ background: #ffe4e6; color: #9f1239; }}
    .p1 {{ background: #fef3c7; color: #92400e; }}
    .p2 {{ background: #e0f2fe; color: #075985; }}
    .path {{ border: 1px solid var(--line); border-radius: 8px; padding: 9px; background: #fff; margin-bottom: 8px; }}
    .path span {{ display: inline-block; margin: 2px 0; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }}
    .empty {{ color: var(--muted); }}
    @media (max-width: 980px) {{
      header {{ height: auto; flex-direction: column; align-items: flex-start; }}
      .layout {{ grid-template-columns: 1fr; height: auto; }}
      body.details-open .layout {{ grid-template-columns: 1fr; }}
      input {{ width: 100%; }}
      .summary {{ margin-left: 0; }}
    }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>重点 ODS → 核心成本表血缘漏斗图</h1>
      <p>只展示用户指定重点 ODS 到核心表的有效路径，中间普通旁路表已隐藏。</p>
    </div>
    <p id="generated"></p>
  </header>
  <div class="layout">
    <main class="main">
      <div class="toolbar">
        <input id="search" placeholder="搜索重点 ODS / 中间表 / 核心表" />
        <select id="groupFilter">
          <option value="">全部来源组</option>
          <option value="ods_db_xy_erp_cloud">ods_db_xy_erp_cloud</option>
          <option value="ods_db_financial_cw">ods_db_financial_cw</option>
        </select>
        <button id="coreBtn" class="primary">看核心表</button>
        <button id="connectedBtn">只看已连通 ODS</button>
        <button id="resetBtn">重置</button>
        <button id="detailsBtn">显示详情</button>
        <div class="summary" id="summary"></div>
      </div>
      <div class="canvas" id="canvas">
        <div class="graph" id="graph">
          <svg class="edges" id="edges"></svg>
        </div>
      </div>
    </main>
    <aside class="side" id="side"></aside>
  </div>
  <script id="lineage-data" type="application/json">{data}</script>
  <script>
    const data = JSON.parse(document.getElementById('lineage-data').textContent);
    const graph = document.getElementById('graph');
    const svg = document.getElementById('edges');
    const side = document.getElementById('side');
    const search = document.getElementById('search');
    const groupFilter = document.getElementById('groupFilter');
    const detailsBtn = document.getElementById('detailsBtn');
    const nodeById = new Map(data.nodes.map(n => [n.id, n]));
    const edgeById = new Map(data.edges.map(e => [e.id, e]));
    let selected = data.coreTable;
    let selectedEdge = null;
    let connectedOnly = false;
    let detailsOpen = false;

    document.getElementById('generated').textContent = `生成时间：${{data.generatedAt}}`;
    document.getElementById('summary').innerHTML = `
      <span class="pill">重点 ODS：${{data.meta.focus_ods_count}}</span>
      <span class="pill">已连通：${{data.meta.connected_ods_count}}</span>
      <span class="pill">图中表：${{data.meta.node_count}}</span>
      <span class="pill">血缘边：${{data.meta.edge_count}}</span>
    `;

    function setDetailsOpen(open) {{
      detailsOpen = open;
      document.body.classList.toggle('details-open', detailsOpen);
      detailsBtn.textContent = detailsOpen ? '隐藏详情' : '显示详情';
      requestAnimationFrame(drawEdges);
    }}

    function layerHint(layer) {{
      return {{
        ods: '只保留你指定的重点源表',
        dim: '保留通向核心表所需的维度/映射表',
        dwd: '核心成本表和必要明细事实',
        dws: '仅当路径必须经过时展示',
        dm: '本图以核心表为终点，通常为空',
        other: '跨项目或特殊表，仅路径必须经过时展示'
      }}[layer] || '';
    }}

    function adjacent(id) {{
      const up = [], down = [];
      data.edges.forEach(e => {{
        if (e.target === id) up.push(e.source);
        if (e.source === id) down.push(e.target);
      }});
      return {{ up, down, all: new Set([...up, ...down, id]) }};
    }}

    function edgesForNode(id) {{
      return data.edges.filter(e => e.source === id || e.target === id);
    }}

    function visibleNode(n) {{
      const q = search.value.trim().toLowerCase();
      if (connectedOnly && n.focusOds && !n.connected) return false;
      if (groupFilter.value && n.focusOds && n.group !== groupFilter.value) return false;
      if (groupFilter.value && !n.focusOds && n.layer === 'ods') return false;
      if (!q) return true;
      return n.table.toLowerCase().includes(q) || (n.comment || '').toLowerCase().includes(q);
    }}

    function render() {{
      graph.querySelectorAll('.layer').forEach(el => el.remove());
      data.layers.forEach(layer => {{
        const layerNodes = data.nodes
          .filter(n => n.layer === layer && visibleNode(n))
          .sort((a, b) => Number(b.core) - Number(a.core) || Number(b.connected) - Number(a.connected) || a.short.localeCompare(b.short));
        if (!layerNodes.length && layer !== 'ods' && layer !== 'dwd') return;
        const section = document.createElement('section');
        section.className = `layer ${{layer}}`;
        section.innerHTML = `<div class="layer-title"><b>${{data.layerLabels[layer]}}</b><span>${{layerNodes.length}} 张表</span><em>${{layerHint(layer)}}</em></div><div class="nodes"></div>`;
        const box = section.querySelector('.nodes');
        layerNodes.forEach(n => box.appendChild(nodeEl(n)));
        graph.appendChild(section);
      }});
      updateSelection(selected);
      requestAnimationFrame(drawEdges);
    }}

    function nodeEl(n) {{
      const el = document.createElement('div');
      el.className = `node ${{n.core ? 'core' : ''}} ${{n.focusOds ? 'focus' : ''}} ${{!n.connected && n.focusOds ? 'disconnected' : ''}}`;
      el.dataset.id = n.id;
      const tags = [];
      if (n.core) tags.push('<span class="tag core">核心终点</span>');
      if (n.focusOds) tags.push('<span class="tag focus">重点 ODS</span>');
      if (n.focusOds) tags.push(n.connected ? '<span class="tag ok">已连通</span>' : '<span class="tag no">未在血缘中连到核心</span>');
      if (n.group) tags.push(`<span class="tag">${{n.group}}</span>`);
      el.innerHTML = `<div class="name">${{n.short}}</div><div class="desc">${{n.comment || n.table}}</div><div class="tags">${{tags.join('')}}</div>${{nodeKeyTags(n)}}`;
      el.addEventListener('click', () => updateSelection(n.id));
      return el;
    }}

    function drawEdges() {{
      const rect = graph.getBoundingClientRect();
      svg.setAttribute('height', graph.scrollHeight);
      svg.setAttribute('width', graph.scrollWidth);
      svg.innerHTML = '<defs><marker id="arrow-active" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L7,3.5 L0,7 Z" fill="#111827"></path></marker><marker id="arrow-muted" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L7,3.5 L0,7 Z" fill="#94a3b8"></path></marker></defs>';
      const adj = adjacent(selected).all;
      data.edges.forEach(e => {{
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
        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('d', `M ${{x1}} ${{y1}} C ${{x1}} ${{mid}}, ${{x2}} ${{mid}}, ${{x2}} ${{y2}}`);
        const active = adj.has(e.source) && adj.has(e.target);
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', active ? '#111827' : '#94a3b8');
        path.setAttribute('stroke-width', active ? '1.8' : '0.9');
        path.setAttribute('stroke-linecap', 'round');
        path.setAttribute('marker-end', active ? 'url(#arrow-active)' : 'url(#arrow-muted)');
        path.setAttribute('opacity', active ? '0.88' : '0.32');
        path.setAttribute('style', 'pointer-events:stroke;cursor:pointer;');
        path.addEventListener('click', () => renderEdgeSide(e.id));
        svg.appendChild(path);
      }});
    }}

    function updateSelection(id) {{
      selected = id;
      const adj = adjacent(id);
      document.querySelectorAll('.node').forEach(el => {{
        const active = adj.all.has(el.dataset.id);
        el.classList.toggle('selected', el.dataset.id === id);
        el.classList.toggle('connected', active);
        el.classList.toggle('dimmed', !active);
      }});
      renderSide(id, adj);
      requestAnimationFrame(drawEdges);
    }}

    function renderSide(id, adj) {{
      const n = nodeById.get(id);
      if (!n) return;
      const paths = data.pathsByOds[id] || [];
      const upstream = adj.up.map(x => nodeById.get(x)).filter(Boolean);
      const downstream = adj.down.map(x => nodeById.get(x)).filter(Boolean);
      const relatedEdges = edgesForNode(id);
      side.innerHTML = `
        <h2>${{n.short}}</h2>
        <div class="sub">${{n.table}}</div>
        <div class="stat-grid">
          <div class="stat"><b>${{upstream.length}}</b><span>直接上游</span></div>
          <div class="stat"><b>${{downstream.length}}</b><span>直接下游</span></div>
          <div class="stat"><b>${{n.layer.toUpperCase()}}</b><span>所在层级</span></div>
        </div>
        <div class="section"><h3>怎么理解</h3><div>${{explain(n)}}</div></div>
        <div class="section"><h3>标记</h3><div class="tags">${{n.core ? '<span class="tag core">核心终点</span>' : ''}}${{n.focusOds ? '<span class="tag focus">重点 ODS</span>' : ''}}${{n.focusOds ? (n.connected ? '<span class="tag ok">已连通</span>' : '<span class="tag no">未连通</span>') : ''}}</div></div>
        <div class="section"><h3>框内关键字段 Tag</h3>${{keyFieldRows(n.keyFields)}}</div>
        <div class="section"><h3>字段级血缘边</h3>${{relatedEdges.length ? relatedEdges.map(edgeCard).join('') : '<div class="empty">暂无字段级边信息</div>'}}</div>
        ${{paths.length ? `<div class="section"><h3>到核心表路径</h3>${{paths.map(pathCard).join('')}}</div>` : ''}}
        <div class="section"><h3>直接上游</h3><div class="list">${{upstream.length ? upstream.map(itemCard).join('') : '<div class="empty">暂无</div>'}}</div></div>
        <div class="section"><h3>直接下游</h3><div class="list">${{downstream.length ? downstream.map(itemCard).join('') : '<div class="empty">暂无</div>'}}</div></div>
      `;
      side.querySelectorAll('.edge-card').forEach(el => el.addEventListener('click', () => renderEdgeSide(el.dataset.edgeId)));
      side.querySelectorAll('.item').forEach(el => el.addEventListener('click', () => {{
        const target = document.querySelector(`[data-id="${{CSS.escape(el.dataset.id)}}"]`);
        if (target) target.scrollIntoView({{ block: 'center', inline: 'center', behavior: 'smooth' }});
        updateSelection(el.dataset.id);
      }}));
    }}

    function explain(n) {{
      if (n.core) return '本图终点。所有保留下来的边，都表示重点 ODS 经过若干中间表后最终影响这张成本核心表。';
      if (n.focusOds && n.connected) return '重点源表，DataWorks 血缘中能追到核心成本表，后续字段级血缘优先从这里开始。';
      if (n.focusOds && !n.connected) return '重点源表，但在当前 DataWorks 上游血缘递归深度内没有连到核心表。可能是未接入、链路断层、或只影响其他主题。';
      if (n.layer === 'dim') return '必要维度或映射表，通常负责产品、耗材、资产库、关系映射等补充信息。';
      if (n.layer === 'dwd') return '必要明细事实表，适合作为下一步字段级血缘分析的中间锚点。';
      return '该表位于重点 ODS 到核心表的路径上，因此被保留。';
    }}

    function pathCard(path) {{
      return `<div class="path">${{path.map((p, i) => `<span>${{i + 1}}. ${{p.split('.').pop()}}</span>`).join('<br>')}}</div>`;
    }}

    function itemCard(n) {{
      return `<div class="item" data-id="${{n.id}}"><b>${{n.short}}</b><br><span>${{n.comment || n.table}}</span></div>`;
    }}

    function nodeKeyTags(n) {{
      const fields = (n.keyFields || []).slice(0, 5);
      if (!fields.length) return '<div class="key-tags"><span class="key-tag key-other">待补字段</span></div>';
      const rest = (n.keyFields || []).length - fields.length;
      return `<div class="key-tags">${{fields.map(f => `<span class="key-tag ${{keyClass(f.category)}}" title="${{f.category}}｜${{f.note || ''}}">${{f.name}}</span>`).join('')}}${{rest > 0 ? `<span class="key-tag key-other">+${{rest}}</span>` : ''}}</div>`;
    }}

    function keyClass(category) {{
      return {{
        '成本': 'key-cost',
        '收入': 'key-income',
        '库存': 'key-stock',
        '数量': 'key-stock',
        '单位': 'key-unit',
        '关联键': 'key-join',
        '批次': 'key-batch',
        '税率': 'key-tax',
        '分类': 'key-type'
      }}[category] || 'key-other';
    }}

    function keyFieldRows(fields) {{
      if (!fields || !fields.length) return '<div class="empty">暂无关键字段 tag。可通过后续解析黄色高亮或 SQL 字段血缘补齐。</div>';
      return `<div class="field-table">${{fields.map(f => `
        <div class="field-row">
          <div><span class="priority ${{priorityClass(f.priority)}}">${{f.priority || 'P?'}}</span><span class="key-tag ${{keyClass(f.category)}}">${{f.category || '字段'}}</span> <b><code>${{f.name}}</code></b></div>
          <div class="field-meta">${{f.note || ''}}</div>
        </div>
      `).join('')}}</div>`;
    }}

    function edgeCard(e) {{
      const direction = e.source === selected ? '下游' : '上游';
      return `
        <div class="edge-card" data-edge-id="${{e.id}}">
          <div class="edge-title">${{short(e.source)}} → ${{short(e.target)}}</div>
          <div class="edge-summary">${{direction}}字段血缘：关联字段 ${{e.joinFieldCount}} 个，业务字段 ${{e.businessFieldCount}} 组，P0 ${{e.p0Count}} 项</div>
          <div class="tags"><span class="tag">${{direction}}</span><span class="tag core">字段级</span></div>
        </div>
      `;
    }}

    function renderEdgeSide(edgeId) {{
      const e = edgeById.get(edgeId);
      if (!e) return;
      setDetailsOpen(true);
      selectedEdge = edgeId;
      selected = e.target;
      const source = nodeById.get(e.source);
      const target = nodeById.get(e.target);
      document.querySelectorAll('.node').forEach(el => {{
        const active = el.dataset.id === e.source || el.dataset.id === e.target;
        el.classList.toggle('selected', active);
        el.classList.toggle('connected', active);
        el.classList.toggle('dimmed', !active);
      }});
      side.innerHTML = `
        <h2>字段级血缘</h2>
        <div class="sub">${{short(e.source)}} → ${{short(e.target)}}</div>
        <div class="stat-grid">
          <div class="stat"><b>${{e.joinFieldCount}}</b><span>关联字段</span></div>
          <div class="stat"><b>${{e.businessFieldCount}}</b><span>业务字段组</span></div>
          <div class="stat"><b>${{e.p0Count}}</b><span>P0 高优</span></div>
        </div>
        <div class="section"><h3>链路说明</h3><div>${{e.summary}}</div></div>
        <div class="section"><h3>上游表</h3><div class="item" data-id="${{e.source}}"><b>${{source ? source.short : short(e.source)}}</b><br><span>${{source ? source.comment || source.table : e.source}}</span></div></div>
        <div class="section"><h3>下游表</h3><div class="item" data-id="${{e.target}}"><b>${{target ? target.short : short(e.target)}}</b><br><span>${{target ? target.comment || target.table : e.target}}</span></div></div>
        <div class="section"><h3>关联字段 / JOIN 候选</h3>${{fieldRows(e.joinFields, true)}}</div>
        <div class="section"><h3>业务重要字段</h3>${{fieldRows(e.businessFields, false)}}</div>
        <div class="section"><h3>说明</h3><div class="empty">这些字段来自 PyODPS schema、字段注释和已连通表级血缘推断。后续字段级血缘应继续解析 DataWorks SQL 进行最终确认。</div></div>
      `;
      side.querySelectorAll('.item').forEach(el => el.addEventListener('click', () => {{
        const targetEl = document.querySelector(`[data-id="${{CSS.escape(el.dataset.id)}}"]`);
        if (targetEl) targetEl.scrollIntoView({{ block: 'center', inline: 'center', behavior: 'smooth' }});
        updateSelection(el.dataset.id);
      }}));
      requestAnimationFrame(drawEdges);
    }}

    function fieldRows(items, isJoin) {{
      if (!items || !items.length) return '<div class="empty">暂无内置字段说明</div>';
      return `<div class="field-table">${{items.map(item => `
        <div class="field-row">
          <div><span class="priority ${{priorityClass(item.priority)}}">${{item.priority || 'P?'}}</span><b>${{isJoin ? '关联' : item.category}}</b></div>
          <div class="field-meta">上游：<code>${{item.from}}</code></div>
          <div class="field-meta">下游：<code>${{item.to}}</code></div>
          <div class="field-meta">${{item.note || item.impact || ''}}</div>
        </div>
      `).join('')}}</div>`;
    }}

    function priorityClass(priority) {{
      const p = String(priority || '').toLowerCase();
      if (p.startsWith('p0')) return 'p0';
      if (p.startsWith('p1')) return 'p1';
      return 'p2';
    }}

    function short(table) {{
      return table.split('.').pop();
    }}

    detailsBtn.addEventListener('click', () => setDetailsOpen(!detailsOpen));
    document.getElementById('coreBtn').addEventListener('click', () => {{
      const target = document.querySelector(`[data-id="${{CSS.escape(data.coreTable)}}"]`);
      if (target) target.scrollIntoView({{ block: 'center', inline: 'center', behavior: 'smooth' }});
      updateSelection(data.coreTable);
    }});
    document.getElementById('connectedBtn').addEventListener('click', e => {{
      connectedOnly = !connectedOnly;
      e.target.textContent = connectedOnly ? '显示全部重点 ODS' : '只看已连通 ODS';
      render();
    }});
    document.getElementById('resetBtn').addEventListener('click', () => {{
      search.value = '';
      groupFilter.value = '';
      connectedOnly = false;
      document.getElementById('connectedBtn').textContent = '只看已连通 ODS';
      render();
    }});
    search.addEventListener('input', render);
    groupFilter.addEventListener('change', render);
    window.addEventListener('resize', () => requestAnimationFrame(drawEdges));
    document.getElementById('canvas').addEventListener('scroll', () => requestAnimationFrame(drawEdges));
    render();
  </script>
</body>
</html>
"""


def main() -> None:
    payload = create_payload()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(build_html(payload), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(OUT_PATH.resolve()),
                "nodes": payload["meta"]["node_count"],
                "edges": payload["meta"]["edge_count"],
                "focus_ods": payload["meta"]["focus_ods_count"],
                "connected_ods": payload["meta"]["connected_ods_count"],
                "query_count": payload["meta"]["query_count"],
                "errors": payload["meta"]["errors"][:5],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
