# 已连通 ODS 到核心成本表：关联字段与业务重要字段补充

> 输出日期：2026-06-18  
> 核心表：`soyoung_dw.dwd_ord_order_qy_execution_record_cost_all_d`  
> 范围：仅覆盖当前 DataWorks 表级血缘中已连通到核心表的重点 ODS 路径。  
> 依据：DataWorks 表级血缘 + PyODPS 表结构字段/注释。  
> 注意：本文中的“关联字段”是基于字段名、字段注释和上下游表结构推断出的候选 join/映射字段；尚未解析 DataWorks 节点 SQL，因此不能等同于最终字段级血缘。后续字段级血缘应以任务 SQL、字段 lineage API 或人工 SQL Review 复核。

---

## 1. 已连通路径总览

当前 19 张重点 ODS 表中，DataWorks 表级血缘可追溯到核心成本表的 ODS 起点有 3 张：

| 路径 | 起点 ODS | 中间表 | 终点 | 主体业务含义 |
|---:|---|---|---|---|
| 1 | `ods_db_xy_erp_cloud_pro_c_ware_all_d` | `dim_qy_sc_ware_info_all_d` → `dim_qy_sc_warehouse_product_info_all_d` | `dwd_ord_order_qy_execution_record_cost_all_d` | 世纪天宏产品主数据 → 数仓产品/耗材维表 → 成本表产品维度、税率、单位、产品类型 |
| 2 | `ods_db_financial_cw_warehouse_product_all_d` | `dim_qy_sc_warehouse_product_info_all_d` | `dwd_ord_order_qy_execution_record_cost_all_d` | 资产库产品表 → 产品/耗材维表 → 成本表材料 ID、成本/售价/税率、单位换算 |
| 3 | `ods_db_financial_cw_warehouse_product_all_d` | `dwd_qy_sc_product_entry_exit_detail_all_d` | `dwd_ord_order_qy_execution_record_cost_all_d` | 资产库产品表 → 出入库明细宽表 → 成本表出库成本、产品属性补充 |
| 4 | `ods_db_financial_cw_warehouse_entry_exit_detail_all_d` | `dwd_qy_sc_product_entry_exit_detail_all_d` | `dwd_ord_order_qy_execution_record_cost_all_d` | 资产出入库流水 → 出入库明细宽表 → 成本表数量、批次、唯一码、成本、销售金额 |

---

## 2. 字段优先级口径

| 优先级 | 字段类型 | 判断逻辑 | 影响 |
|---|---|---|---|
| P0 | 成本/收入/库存计算字段 | 直接影响 `unit_price`、`total_price`、`exclude_tax_amount`、`exclude_tax_sale_total_price`、`quantity` 等核心指标 | 成本、毛利、库存消耗、收入成本匹配 |
| P0 | 主关联键/映射键 | 决定产品、耗材、出入库流水是否能准确关联到核心表 | 错关联会导致成本挂错商品、门店或批次 |
| P1 | 单位/换算/批次/唯一码 | 影响数量标准化、核销消耗粒度、批次追溯 | 单位错会放大或缩小成本，批次错会影响库存成本 |
| P1 | 税率/含税未税字段 | 影响未税成本、未税收入、毛利率 | 毛利率、财务口径、税后口径 |
| P1 | 产品分类/耗材类型 | 影响品项结构、成本分组、高低值耗材判断 | 品项、毛利、库存结构分析 |
| P2 | 状态/时间/审计字段 | 影响数据有效性、撤销/退款、时间归属 | 日报、月报、核销周期、异常追踪 |

---

## 3. 边级字段分析

### 3.1 `ods_db_xy_erp_cloud_pro_c_ware_all_d` → `dim_qy_sc_ware_info_all_d`

这条边基本是世纪天宏产品信息 ODS 到产品信息维表的明细透传/类型标准化链路。两张表字段数量均为 70，字段名高度一致。

| 类型 | 候选字段 | 说明 | 优先级 |
|---|---|---|---|
| 主关联键 | `ware_no` | 产品编码，是世纪天宏产品主数据的核心键。后续可映射到 `centuryth_ware_no` 或产品维表编码。 | P0 |
| 组织键 | `bus_no` | 企业编码；多企业产品编码存在重复风险时，需要和 `ware_no` 组合判断唯一性。 | P0 |
| 产品映射键 | `group_ware_no` | 组合/集团产品编号；下游 `dim_qy_sc_warehouse_product_info_all_d.third_product_code` 注释中明确提到“集团耗材编码 group_ware_no”。 | P0 |
| 产品识别 | `ware_name`、`ware_nick_name`、`bar_code`、`external_code` | 产品名称、简称、条码、货号，用于展示和辅助匹配。 | P1 |
| 规格单位 | `ware_spac`、`ware_unit`、`maxqty`、`midqty` | 规格、标准单位、整件/中包数量，影响单位换算和数量解释。 | P1 |
| 税率 | `pur_tax`、`sale_tax` | 进项/销项税率，后续可能影响未税成本和未税销售收入。 | P1 |
| 产品分类 | `ware_type_one`、`ware_type_two`、`consumable_type` | 产品大类、产品类别、HIVE 耗材类型；影响品类毛利、高低值耗材统计。 | P1 |
| 合规追溯 | `producer`、`producer_reg`、`ware_reg`、`ware_reg_invalidate`、`udi_di_code` | 生产企业、许可证、注册证、UDI，主要影响合规和追溯，不一定直接进成本表。 | P2 |
| 状态时间 | `ware_status`、`create_time`、`last_mid_time`、`first_in_time` | 产品是否有效、维表生命周期、首次入库时间。 | P2 |

对核心表的影响重点：

- `ware_no/group_ware_no` 影响核心表中 `centuryth_ware_no`、`centuryth_group_ware_no`、`material_id/base_product_id` 的映射准确性。
- `pur_tax/sale_tax` 可能影响 `exclude_tax_amount`、`exclude_tax_unit_amount`、`exclude_tax_sale_total_price` 的计算口径。
- `ware_unit/maxqty/midqty` 影响 `quantity`、`erp_out_quantity`、单位换算和成本摊销。
- `consumable_type` 会传递到核心表的 `consumable_type`，影响高值/低值/针剂/药品等分类毛利。

---

### 3.2 `dim_qy_sc_ware_info_all_d` → `dim_qy_sc_warehouse_product_info_all_d`

这条边是“世纪天宏产品信息”到“资产库产品/耗材信息维表”的关键映射。它不是简单同名字段透传，重点是把世纪天宏 `ware_*` 体系映射到资产库 `product_*` 体系。

| 类型 | 候选字段 | 下游字段 | 说明 | 优先级 |
|---|---|---|---|---|
| 产品映射键 | `group_ware_no` | `third_product_code` | 下游注释明确：`third_product_code` 为第三方库产品编码，括号中说明为集团耗材编码 `group_ware_no`。这是最重要的跨系统产品映射。 | P0 |
| 产品编码 | `ware_no` | `third_product_code` / `centuryth_ware_no` 候选 | 若某些产品没有 `group_ware_no`，可能退化用 `ware_no` 做世纪天宏编码映射。 | P0 |
| 产品名称 | `ware_name`、`ware_nick_name` | `product_name`、`ware_nick_name`、`alias_name` | 名称、简称和业务别名，影响报表展示和人工核对。 | P1 |
| 规格单位 | `ware_spac`、`ware_unit`、`maxqty`、`midqty` | `spec`、`unit`、`standard_unit`、`max_qty`、`mid_qty` | 影响产品规格、标准单位和大/小单位解释。 | P1 |
| 单位换算 | `maxqty`、`midqty`、`ratio` | `third_convert_unit`、`small_convert_unit`、`big_convert_unit` | 影响历史混合单位与目标最小单位之间的换算。 | P1 |
| 成本/售价 | `pur_tax`、`sale_tax` | `pur_tax`、`sale_tax` | 税率从世纪天宏产品主数据传入产品维表；单价主要由资产库产品表补充。 | P1 |
| 产品分类 | `ware_type_one`、`ware_type_two`、`consumable_type` | `ware_big_type`、`ware_type1`、`ware_type2`、`consumable_type` | 影响品类、耗材类型、高低值耗材。 | P1 |
| 状态 | `ware_status` | `status`、`status_type_name`、`first_camp_status` 候选 | 产品状态和可采购状态会影响是否纳入有效产品口径。 | P2 |

对核心表的影响重点：

- 该边决定“世纪天宏产品编码”能否被正确映射到资产库产品维度。
- 如果 `group_ware_no → third_product_code` 映射缺失，会导致核心表无法稳定拿到 `material_id/base_product_id`，进而影响成本归属。
- 单位字段在此边发生口径转换，后续字段级血缘必须确认 `third_convert_unit/small_convert_unit/big_convert_unit/standard_unit` 是否参与成本数量换算。

---

### 3.3 `dim_qy_sc_warehouse_product_info_all_d` → `dwd_ord_order_qy_execution_record_cost_all_d`

这条边是产品/耗材维表到核心成本表的产品维度补充链路。核心表的成本金额来自出入库/核销侧，但产品 ID、基础品、世纪天宏编码、耗材类型、规格单位等需要依赖该维表。

| 类型 | 上游候选字段 | 核心表候选字段 | 说明 | 优先级 |
|---|---|---|---|---|
| 材料主键 | `id` | `material_id` | 上游 `id` 注释为“对应出入库明细的 product_code”，核心表 `material_id` 为材料 ID，疑似主关联键。 | P0 |
| 基础品主键 | `product_id` / `item_product_id` | `base_product_id` | 资产库产品 ID、主库产品 ID 与核心表基础品 ID 的候选映射。 | P0 |
| 世纪天宏编码 | `third_product_code` | `centuryth_group_ware_no` | 上游为第三方/集团耗材编码，核心表有世纪天宏集团产品编码。 | P0 |
| 产品名称 | `product_name`、`alias_name` | `material_name`、`alias_name` | 成本明细的材料名称和耗材简称。 | P1 |
| 成本价 | `cost_price`、`pur_price` | `unit_price`、`total_price` 候选影响 | 维表成本价/初始进价可能作为兜底成本或校验字段，不能简单等同核心表实际出库成本。 | P1 |
| 销售价 | `sell_price`、`sale_price`、`retail_price` | `exclude_tax_sale_total_price`、`exclude_tax_sale_unit_amount` 候选影响 | 影响销售收入、销售单价的兜底/校验。 | P1 |
| 税率 | `pur_tax`、`sale_tax` | `exclude_tax_amount`、`exclude_tax_sale_total_price` 候选影响 | 影响含税转未税。 | P1 |
| 单位规格 | `spec`、`unit`、`standard_unit`、`third_standard_unit` | `spec`、`unit` | 影响成本表展示单位和数量解释。 | P1 |
| 单位换算 | `third_convert_unit`、`small_convert_unit`、`big_convert_unit` | `quantity`、`erp_out_quantity` 候选影响 | 如果核心成本数量做过大/小单位转换，这些字段是重点。 | P1 |
| 分类 | `consumable_type`、`ware_big_type`、`product_type` | `consumable_type` | 影响产品类型、毛利分类、高低值耗材。 | P1 |
| 状态过滤 | `status`、`is_attention_product`、`is_test_product` | 核心表有效数据过滤候选 | 是否正常、是否关注产品、是否测试品，影响分析口径。 | P2 |

需要特别确认：

1. `dim_qy_sc_warehouse_product_info_all_d.id` 是否一定等于出入库明细 `product_id/product_code`。
2. `product_id` 与 `item_product_id` 哪个对应核心表 `base_product_id`。
3. 核心表 `unit_price/total_price` 是从出入库流水动态成本来，还是在缺失时回退到维表 `cost_price/pur_price`。
4. `third_product_code` 是映射 `centuryth_ware_no` 还是 `centuryth_group_ware_no`，或二者均有不同场景。

---

### 3.4 `ods_db_financial_cw_warehouse_product_all_d` → `dim_qy_sc_warehouse_product_info_all_d`

这条边是资产库产品 ODS 到产品维表的主链路。两张表字段高度相似，维表在 ODS 基础上补充了更多单位换算、首营状态、产品分类名称和测试品标记。

| 类型 | ODS 字段 | DIM 字段 | 说明 | 优先级 |
|---|---|---|---|---|
| 主键 | `id` | `id` | 产品/耗材在资产库中的主键，可能是后续出入库明细和核心表材料 ID 的关键。 | P0 |
| 产品 ID | `product_id`、`item_product_id` | `product_id`、`item_product_id` | 产品 ID、主库产品 ID。 | P0 |
| 三方编码 | `third_product_code`、`third_product_code_jackyun`、`third_product_code_derong` | 同名字段 | 三方系统产品编码，影响跨系统产品匹配。 | P0 |
| 成本/售价 | `cost_price`、`sell_price`、`pur_price`、`sale_price`、`retail_price` | 同名字段 | 成本价、B 端售价、初始进价/销价/零售价。 | P0/P1 |
| 库存 | `initial_stock_num`、`safe_stock`、`third_total_stock`、`third_wait_stock`、`third_available_stock` | 同名字段 | 初始库存、安全库存、三方库存总量/占用/可用。 | P1 |
| 单位换算 | `third_standard_unit`、`third_convert_unit`、`mid_qty`、`max_qty` | 同名字段 + `small_convert_unit`、`big_convert_unit`、`standard_unit` | 单位标准化的关键来源。 | P1 |
| 税率 | `pur_tax`、`sale_tax` | 同名字段 | 未税成本/未税收入计算依赖。 | P1 |
| 产品类型 | `product_type`、`ware_big_type`、`ware_type1`、`ware_type2`、`consumable_type` | 同名字段 + 名称字段 | 影响品类和耗材类型分析。 | P1 |
| 状态 | `status`、`is_batch`、`is_fixed_assets`、`single_sale` | 同名字段 + `is_attention_product`、`is_test_product` | 产品有效性、批次管理、固定资产、是否单独售卖、是否测试品。 | P2 |

对核心表的影响重点：

- 资产库产品表是产品维度字段最完整的来源，后续字段级血缘应优先解析它到 `dim_qy_sc_warehouse_product_info_all_d` 的 SQL。
- 成本价和销售价字段是高风险字段：如果核心表使用出入库流水成本，则这些字段多为校验/兜底；如果部分历史数据回退到维表价格，则会直接影响毛利。
- 库存字段主要影响库存看板和产品库存统计，不一定直接进入核心成本表，但会影响“库存是否足够、库存消耗是否合理”的校验。

---

### 3.5 `ods_db_financial_cw_warehouse_product_all_d` → `dwd_qy_sc_product_entry_exit_detail_all_d`

这条边表示资产库产品 ODS 被用于补充出入库明细宽表中的产品属性。它通常不是出入库事实本身的来源，而是出入库流水的产品维度补充来源。

| 类型 | ODS 字段 | DWD 字段 | 说明 | 优先级 |
|---|---|---|---|---|
| 关联主键 | `id` | `product_id` | DWD 注释为“产品ID, 非内部通用商品id，库存中的商品id”。ODS `id` 很可能是该库存商品 ID。 | P0 |
| 产品编码 | `third_product_code` | `third_product_code` | 三方产品编码，辅助关联世纪天宏/资产库产品。 | P0 |
| 产品名称 | `product_name`、`external_code` | `product_name`、`external_code`、`csm_name` | DWD 中 `csm_name` 兼容 `product_name` 和 `external_code`。 | P1 |
| 规格单位 | `spec`、`unit` | `product_spec`、`product_unit` | 出入库明细中的规格和基本单位。 | P1 |
| 成本/售价 | `cost_price`、`sell_price` | `cost_price`、`sell_price` | 出入库明细宽表中保留产品维表成本价和 B 端售价。 | P1 |
| 产品分类 | `product_type`、`ware_type1`、`ware_type2`、`ware_big_type`、`consumable_type` | 同名字段 | 用于品类、产品类型、耗材类型分析。 | P1 |
| 状态库存 | `initial_stock_num`、`status`、`is_batch` | `initial_stock_num`、`product_status`、`is_batch` | 初始库存、产品状态、批次管理。 | P2 |

对核心表的影响重点：

- 该边影响 `dwd_qy_sc_product_entry_exit_detail_all_d` 中的产品属性，而该 DWD 又进入核心成本表。
- `id → product_id`、`third_product_code → third_product_code` 是最值得优先验证的字段级 join。
- 产品维度成本 `cost_price` 与流水成本 `product_unit_price/product_total_price` 必须区分：前者是产品维表价格，后者是发生流水价格。

---

### 3.6 `ods_db_financial_cw_warehouse_entry_exit_detail_all_d` → `dwd_qy_sc_product_entry_exit_detail_all_d`

这条边是资产库存出入库明细 ODS 到出入库明细宽表的核心事实链路。它直接承载数量、金额、税率、批次、唯一码、仓库、供应商/客户、出入库类型。

| 类型 | ODS 字段 | DWD 字段 | 说明 | 优先级 |
|---|---|---|---|---|
| 流水主键 | `id` | `id` | 出入库明细主键。 | P0 |
| 单据号 | `entry_exit_number` | `entry_exit_number` | 入库单号/出库单号，是出入库事实的业务单据键。 | P0 |
| 明细行号 | `rowno`、`third_detail_id` | `rowno`、`third_detail_id` | 三方明细行号/明细 ID，防止同单多行混淆。 | P0 |
| 出入库方向 | `approval_type` | `approval_type` | 1 入库、2 出库，决定成本是入库增加还是出库消耗。 | P0 |
| 出入库类型 | `approval_subtype`、`third_sub_type`、`third_service_type` | 同名字段 | 区分采购入库、销售出库、划扣、退货、调拨等业务。 | P0 |
| 产品键 | `product_code`、`third_product_code` | `product_id`、`third_product_code` | ODS `product_code` 在 DWD 中改为 `product_id`，三方产品编码保留。 | P0 |
| 数量 | `product_quantity`、`product_standard_quantity` | 同名字段 | 出入库数量、最小单位数量。 | P0 |
| 成本金额 | `product_unit_price`、`product_total_price`、`exclude_tax_amount` | 同名字段 | 出入库单价、总价、未税金额。 | P0 |
| 销售收入 | `sale_unit_price`、`sale_total_price` | 同名字段 | 含税销售单价/总价，后续可能转未税销售收入。 | P0 |
| 税率 | `input_tax_rate`、`sale_tax_rate` | 同名字段 | 进项税率、销项税率，影响未税成本/收入。 | P1 |
| 批次追溯 | `make_no`、`batch_id`、`serial_code`、`unique_code` | 同名字段 | 批次号、库房批次、唯一码。 | P1 |
| 效期 | `production_date`、`expiration_date` | 同名字段 | 生产日期、失效日期。 | P1 |
| 仓库 | `warehouse_number`、`warehouse` | 同名字段 | 仓库编码和名称。 | P1 |
| 供应商/客户 | `supplier_code`、`supplier_name`、`client_number`、`client` | 同名字段 | 入库供应商、出库客户。 | P1 |
| 业务组织 | `third_bus_no` | `third_bus_no`、`bus_name`、`chain_tenant_id` 候选 | DWD 补充了企业名称、连锁门店 ID 等维度。 | P1 |
| 时间 | `entry_exit_date`、`entry_exit_date_time` 候选 | `entry_exit_date`、`entry_exit_date_time` | 成本确认日期、库存发生日期。 | P1 |

对核心表的影响重点：

- 该 ODS 是核心成本事实最重要的源头之一，因为它直接提供数量、单价、金额、批次和唯一码。
- `product_standard_quantity` 与核心表 `quantity/erp_out_quantity` 的关系必须优先确认；单位换算错误会直接导致成本总额偏高或偏低。
- `exclude_tax_amount` 是否直接进入核心表 `exclude_tax_amount`，还是由含税金额和税率计算得出，需要字段级 SQL 复核。
- `approval_type/approval_subtype/third_sub_type/third_service_type` 决定哪些出入库流水进入成本表，尤其要关注出库、划扣、撤销、退货。

---

### 3.7 `dwd_qy_sc_product_entry_exit_detail_all_d` → `dwd_ord_order_qy_execution_record_cost_all_d`

这是已连通链路中最关键的一条边：出入库明细宽表进入订单执行记录成本核心表。核心表中的成本、数量、批次、唯一码、产品编码、未税成本/收入大多与这条边有关。

| 类型 | DWD 出入库字段 | 核心成本表字段 | 说明 | 优先级 |
|---|---|---|---|---|
| 产品关联 | `product_id` | `material_id` | 出入库明细产品 ID 到核心表材料 ID 的候选映射。 | P0 |
| 基础品关联 | `third_product_code` / 产品维表补充字段 | `centuryth_ware_no`、`centuryth_group_ware_no`、`base_product_id` | 世纪天宏编码、集团编码、基础品 ID。 | P0 |
| 数量 | `product_standard_quantity`、`product_quantity`、`product_transform_quantity` | `quantity`、`erp_out_quantity` | 数量、ERP 出库数量；若有单位转换，优先看 `product_transform_quantity`。 | P0 |
| 成本单价 | `product_unit_price`、`transform_pur_price`、`cost_price` | `unit_price`、`exclude_tax_unit_amount`、`not_expand_exclude_tax_unit_amount` | 出入库单价、转换后单价、产品维表成本价。需区分实际发生价与维表价。 | P0 |
| 成本总价 | `product_total_price`、`exclude_tax_amount` | `total_price`、`exclude_tax_amount`、`not_expand_exclude_tax_amount` | 成本总价、未税成本。 | P0 |
| 销售收入 | `sale_unit_price`、`sale_total_price` | `exclude_tax_sale_unit_amount`、`exclude_tax_sale_total_price`、`internal_vender_sale_total_price` | 销售单价/总价，后续可能转未税收入。 | P0 |
| 税率 | `input_tax_rate`、`sale_tax_rate` | 未税成本/收入字段计算因子 | 影响含税转未税。 | P1 |
| 批次 | `make_no`、`batch_id`、`third_vendor_batch_id` | `batch_no` | 批次号映射，需要确认取哪个字段。 | P1 |
| 唯一码 | `unique_code`、`serial_code` | `serial_code` | 唯一码/序列号，用于库存消耗追溯。 | P1 |
| 效期 | `production_date`、`expiration_date` | `production_date`、`expire_date` | 生产日期、有效期。 | P1 |
| 规格单位 | `product_spec`、`product_unit` | `spec`、`unit` | 成本表材料规格和单位。 | P1 |
| 仓库 | `warehouse_number`、`warehouse` | `warehouse_id`、`warehouse_name`、`centuryth_store_id` | 仓库/世纪天宏仓库 ID。 | P1 |
| 单据 | `entry_exit_number`、`sale_no`、`third_bill_no`、`third_stockout_no` | `centuryth_retail_no`、`cost_group_no`、`jackyun_out_no` 候选 | 出库/销售/划扣单据关联。 | P1 |
| 状态时间 | `approval_type`、`approval_subtype`、`entry_exit_date`、`entry_exit_date_time` | `status`、`create_time`、`updated_time` 候选 | 成本确认、撤销/退款、发生时间。 | P2 |
| 分类 | `consumable_type`、`product_type`、`ware_big_type` | `consumable_type` | 耗材类型和产品分类。 | P1 |
| 门店组织 | `chain_tenant_id`、`sy_hospital_id`、`tenant_name` | `tenant_id` | 连锁门店和机构维度。 | P1 |

必须优先做字段级确认的计算链：

1. `product_standard_quantity/product_transform_quantity` → `quantity/erp_out_quantity`
2. `product_unit_price/product_total_price/exclude_tax_amount` → `unit_price/total_price/exclude_tax_amount`
3. `sale_unit_price/sale_total_price` + `sale_tax_rate` → `exclude_tax_sale_unit_amount/exclude_tax_sale_total_price`
4. `input_tax_rate` + 含税成本 → `exclude_tax_amount/exclude_tax_unit_amount`
5. `unique_code/serial_code/batch_id/make_no` → `serial_code/batch_no`
6. `approval_type/approval_subtype/third_sub_type` → 核心表是否纳入成本、是否撤销/退款

---

## 4. 核心表字段影响分组

| 核心表字段 | 来源链路候选 | 业务影响 | 优先级 |
|---|---|---|---|
| `material_id` | `dim_qy_sc_warehouse_product_info_all_d.id` 或 `dwd_qy_sc_product_entry_exit_detail_all_d.product_id` | 材料/耗材归属，影响所有成本聚合维度。 | P0 |
| `base_product_id` | `dim_qy_sc_warehouse_product_info_all_d.product_id/item_product_id` | 基础品归属，影响品项和商品口径。 | P0 |
| `centuryth_ware_no` | `ods_db_xy_erp_cloud_pro_c_ware_all_d.ware_no` / `dwd_qy_sc_product_entry_exit_detail_all_d.third_product_code` | 世纪天宏产品编码追溯。 | P0 |
| `centuryth_group_ware_no` | `ods_db_xy_erp_cloud_pro_c_ware_all_d.group_ware_no` / `dim_qy_sc_warehouse_product_info_all_d.third_product_code` | 世纪天宏集团耗材编码追溯。 | P0 |
| `quantity` | `dwd_qy_sc_product_entry_exit_detail_all_d.product_standard_quantity/product_transform_quantity` | 成本数量、核销消耗数量。 | P0 |
| `erp_out_quantity` | `dwd_qy_sc_product_entry_exit_detail_all_d.product_quantity/product_standard_quantity` | ERP 出库数量，与实际核销数量存在时差风险。 | P0 |
| `unit_price` | `dwd_qy_sc_product_entry_exit_detail_all_d.product_unit_price/transform_pur_price` | 成本单价。 | P0 |
| `total_price` | `dwd_qy_sc_product_entry_exit_detail_all_d.product_total_price` | 成本总价。 | P0 |
| `exclude_tax_amount` | `dwd_qy_sc_product_entry_exit_detail_all_d.exclude_tax_amount` 或含税成本按 `input_tax_rate` 计算 | 未税出库成本，毛利率核心字段。 | P0 |
| `exclude_tax_unit_amount` | `exclude_tax_amount / quantity` 或含税单价按税率转换 | 未税成本单价。 | P0 |
| `not_expand_exclude_tax_amount` | 出入库未税成本或销售公司/直采成本规则 | 成本展开前口径，影响内采/直采成本拆解。 | P0 |
| `exclude_tax_sale_total_price` | `sale_total_price` + `sale_tax_rate` | 未税销售收入。 | P0 |
| `exclude_tax_sale_unit_amount` | `sale_unit_price` + `sale_tax_rate` | 未税销售单价。 | P0 |
| `internal_vender_sale_total_price` | 销售公司销售总价逻辑 | 内采销售收入口径。 | P1 |
| `internal_vender_sale_cost_price` | 销售公司成本总价逻辑 | 内采成本口径。 | P1 |
| `serial_code` | `unique_code/serial_code` | 唯一码追溯，影响库存消耗追溯。 | P1 |
| `batch_no` | `make_no/batch_id/third_vendor_batch_id` | 批次追溯。 | P1 |
| `production_date` | `production_date` | 生产日期。 | P2 |
| `expire_date` | `expiration_date` | 有效期。 | P2 |
| `spec`、`unit` | `product_spec/product_unit` 或产品维表 `spec/unit/standard_unit` | 规格单位展示与数量解释。 | P1 |
| `consumable_type` | 产品维表或出入库 DWD `consumable_type` | 高值/低值/针剂/药品分类。 | P1 |
| `tenant_id` | `chain_tenant_id/sy_hospital_id` 及机构维表补充 | 门店维度成本归属。 | P1 |
| `warehouse_id/warehouse_name/centuryth_store_id` | `warehouse_number/warehouse` | 仓库维度与世纪天宏库房追溯。 | P1 |
| `status` | 出入库/核销状态、撤销退款逻辑 | 是否有效、是否撤回、是否退款。 | P0 |

---

## 5. 后续字段级血缘建议

### 5.1 优先解析的 SQL 节点

| 优先级 | 目标边 | 原因 |
|---|---|---|
| 1 | `dwd_qy_sc_product_entry_exit_detail_all_d` → `dwd_ord_order_qy_execution_record_cost_all_d` | 直接决定核心表成本、收入、数量、批次、唯一码。 |
| 2 | `ods_db_financial_cw_warehouse_entry_exit_detail_all_d` → `dwd_qy_sc_product_entry_exit_detail_all_d` | 出入库事实源头，决定成本发生口径。 |
| 3 | `dim_qy_sc_warehouse_product_info_all_d` → `dwd_ord_order_qy_execution_record_cost_all_d` | 产品、耗材、基础品、世纪天宏编码映射。 |
| 4 | `ods_db_financial_cw_warehouse_product_all_d` → `dim_qy_sc_warehouse_product_info_all_d` | 产品维表主来源，影响成本/售价/税率/单位换算。 |
| 5 | `ods_db_xy_erp_cloud_pro_c_ware_all_d` → `dim_qy_sc_ware_info_all_d` → `dim_qy_sc_warehouse_product_info_all_d` | 世纪天宏产品主数据映射链，影响老 ERP 迁移编码对齐。 |

### 5.2 字段级校验清单

1. 产品 ID：确认 `id/product_id/item_product_id/product_code` 到 `material_id/base_product_id` 的真实映射。
2. 世纪天宏编码：确认 `ware_no/group_ware_no/third_product_code` 分别进入 `centuryth_ware_no/centuryth_group_ware_no` 的规则。
3. 数量：确认 `product_quantity/product_standard_quantity/product_transform_quantity` 哪个进入 `quantity`，哪个进入 `erp_out_quantity`。
4. 成本：确认 `product_unit_price/product_total_price/exclude_tax_amount/transform_pur_price/cost_price` 哪些直接计算核心表成本字段。
5. 收入：确认 `sale_unit_price/sale_total_price/sale_tax_rate` 到未税销售收入字段的计算公式。
6. 税率：确认 `input_tax_rate/sale_tax_rate/pur_tax/sale_tax` 的优先级和空值兜底。
7. 单位换算：确认 `third_convert_unit/small_convert_unit/big_convert_unit/product_transform_quantity` 是否参与数量标准化。
8. 出入库类型：确认哪些 `approval_type/approval_subtype/third_sub_type/third_service_type` 会进入成本表。
9. 撤销/退款：确认核心表 `status=2/3` 来源于哪些出入库或核销状态。
10. 批次唯一码：确认 `make_no/batch_id/unique_code/serial_code` 到 `batch_no/serial_code` 的取值优先级。

---

## 6. 本轮结论

从已连通链路看，核心成本表当前最重要的上游不是所有 ERP 库存 ODS，而是两类路径：

1. **产品维度路径**：`ods_db_xy_erp_cloud_pro_c_ware_all_d`、`ods_db_financial_cw_warehouse_product_all_d` 经产品维表进入核心表，主要影响产品编码、材料 ID、耗材类型、税率、单位和价格兜底。
2. **出入库事实路径**：`ods_db_financial_cw_warehouse_entry_exit_detail_all_d` 经 `dwd_qy_sc_product_entry_exit_detail_all_d` 进入核心表，直接影响成本、收入、数量、批次、唯一码和库存消耗口径。

后续如果要进入字段级血缘，建议先从 `dwd_qy_sc_product_entry_exit_detail_all_d -> dwd_ord_order_qy_execution_record_cost_all_d` 这条边开始，因为它对成本收入和库存消耗的影响最大。
