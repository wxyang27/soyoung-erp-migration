# 新氧产品供应链 ERP 迁移与数仓血缘梳理

> 输出目标：辅助研发、数仓、数据分析同事快速理解“世纪天宏供应链系统 -> 公司自研 ERP”迁移背景下，产品供应链数据架构、表级血缘、字段级迁移风险，以及核心成本表 `soyoung_dw.dwd_ord_order_qy_execution_record_cost_all_d` 的影响面。
>
> 整理日期：2026-06-17  
> 资料来源：飞书 Wiki/Docx/Sheet 参考资料、用户补充业务背景、已读取的字段对齐表和数仓侧血缘盘点。

---

## 1. 一句话结论

本次迁移不是简单把世纪天宏表换成新 ERP 表，而是一次“供应链业务闭环 + 产品主数据 + 库存/批次/出入库 + 成本口径”的整体重构。

对数仓影响最大的核心链路是：

```text
世纪天宏/旧财务资产库 ODS
  -> 供应链产品维表、出入库明细、库存明细、批次明细
  -> dwd_ord_order_qy_execution_record_cost_all_d
  -> 毛利、经营盯盘、品项运营财务、机器人推送、门店资源/服务/核销宽表
```

新 ERP 上线后，旧系统的数据会按资料备注在 6.30 之后切到新系统新数据；建议正式方案中明确为 `2026-06-30` 或实际切换日期，并把它做成可配置的 `cutover_date`，不要写死在 SQL 中。旧线和新线必须在 DWD 前增加一层统一清洗，重点处理：

- 单位统一：旧系统存在大单位/小单位混用，新 ERP 统一最小单位或标准单位。
- 编码统一：旧系统 `product_id/cm_id/third_product_code` 多套编码，新 ERP 逐步收敛到 `product_code/code/third_unique_code/group_ware_no`。
- 枚举重映射：如旧 `business_type=3` 表示连锁，新 `service_type=1` 表示连锁；旧 `approval_type/approval_subtype` 到新 `in_out/order_type` 需要逐值映射。
- 成本口径：`dwd_ord_order_qy_execution_record_cost_all_d` 不能简单取采购单价或产品成本价，必须复现动态加权成本、追溯调价、负成本等逻辑。
- 消耗时点：ERP 出库不等于真实核销/消耗，医美套餐存在“销售出库提前、实际核销分次发生”的时差。

---

## 2. 业务背景：为什么这条链路复杂

### 2.1 老系统与新 ERP 的核心差异

旧系统主要来自世纪天宏/财务资产库，表名中常见：

- `ods_db_xy_erp_cloud_pro_*`：世纪天宏侧 ERP cloud 数据。
- `ods_db_financial_cw_*`：财务资产库、研发侧旧资产库数据。
- `tb_wms_centuryth_enterprise`：世纪天宏企业/机构信息。

新系统来自公司自研 ERP，表名中常见：

- `db_erp.tb_erp_product`
- `db_erp.tb_erp_product_first_business`
- `db_erp.tb_erp_entry_exit_detail`
- `db_erp.tb_erp_enterprise`

旧系统偏“资产库/第三方库/世纪天宏业务沉淀”，字段里有大量三方系统字段，例如：

- `third_product_code`
- `third_bill_no`
- `third_bill_code`
- `third_stockout_no`
- `third_vendor_bill_no`
- `batch_id`
- `unique_code`
- `serial_code`

新 ERP 更强调统一主数据、统一产品编码、统一出入库单据和审计字段，例如：

- `product_code`
- `code`
- `uniq_id`
- `entry_exit_rowno`
- `created_at`
- `updated_at`
- `deleted_at`
- `created_by`
- `updated_by`

这意味着数仓迁移时不能只做字段改名，还要重新定义“哪个字段是稳定主键、哪个字段是业务单据号、哪个字段仅用于历史追溯”。

### 2.2 单位换算问题

旧系统中，同一产品在不同业务环节可能使用不同单位。

示例：

```text
采购：盒，大单位 A
库存：支，小单位 a
换算：1A = 2a
```

老系统查库存时，经常需要从小单位回推大单位，或者从采购单位转换为库存单位。字段层面常见：

- `product_unit`：基本单位。
- `product_quantity`：出入库数量。
- `product_standard_quantity`：出入库最小数量。
- `third_standard_unit`：第三方库标准单位。
- `third_convert_unit`：第三方库库存单位转换，例如 5 表示 1 盒 5 片。
- `unit`：旧产品库存单位，例如发/片/支。
- `mid_qty/mid_unit`、`max_qty/whole_unit`：中包、整件包装层级。

新 ERP 侧把单位设计拆得更清晰：

- `product_unit`：采购单位。
- `standard_unit`：标准单位/采购单位。
- `product_assist_unit`：辅助单位。
- `assist_unit_count`：辅助单位换算量。
- `product_standard_quantity`：标准单位数量。
- `assist_product_quantity`：辅助单位数量。

数仓需要在 ODS 到 DWD 之间增加统一单位标准化逻辑，至少保留以下字段：

| 字段 | 建议含义 |
|---|---|
| `raw_quantity` | 原系统原始数量，保留不改。 |
| `raw_unit` | 原系统原始单位。 |
| `standard_quantity` | 统一后的标准/最小单位数量。 |
| `standard_unit` | 统一后的单位。 |
| `assist_quantity` | 辅助单位数量，如果新 ERP 有该字段则直接保留。 |
| `assist_unit` | 辅助单位。 |
| `unit_convert_factor` | 原始单位到标准单位的换算系数。 |
| `unit_convert_source` | 换算来源，例如产品主数据、三方字段、人工维护表。 |

否则旧线与新线 UNION 后，数量字段和成本单价字段会出现“看似字段名一致，实际单位不同”的问题。

### 2.3 完整业务闭环

带教给出的业务流程是：

```text
采购申请 -> 汇总申请 -> 采购 -> 入库 -> 出库 -> 采销管理 -> 验收 -> 门店入库 -> 门店出库
```

这里需要特别注意两个隐藏过程：

1. `汇总申请`：多个门店请购单合并为一张采购订单。ER 图中不一定显式体现，但 `tb_erp_purchase_order` 可能承载多门店采购需求。
2. `采销管理/验收`：中心仓出库后，并不是直接进入门店库存，中间存在验收确认、数量核对、质检等状态。因此中心仓出库到门店入库之间有“在途库存”时间差。

数仓建模时，不能只用一张出入库明细表解释所有库存变化，应拆成几个事件：

| 业务事件 | 可能对应的数据动作 | 数仓关注点 |
|---|---|---|
| 采购申请 | 门店/部门提出需求 | 需求来源、门店、产品、数量、申请人。 |
| 汇总申请 | 多张请购合并 | 一对多关系，不能丢失原门店需求。 |
| 采购 | 形成采购订单 | 供应商、采购价、税率、采购单位。 |
| 入库 | 中心仓/企业仓入库 | 批次、效期、唯一码、成本确认。 |
| 出库 | 中心仓/企业仓出库 | 客户/门店、销售单/调拨单、上游出库单。 |
| 采销/验收 | 出库后确认 | 在途库存、验收日期、物流签收、状态差。 |
| 门店入库 | 门店正式入库 | 门店库存增加，批次延续。 |
| 门店出库 | 划扣/消耗/调拨/退货 | 成本确认、核销关联、毛利计算。 |

### 2.4 特殊库存变动类型

补充业务背景中提到四类特殊库存变动：

- 划扣
- 借用
- 调拨
- 退货

其中“划扣”对核心成本表最重要。医美场景中客户买一个套餐，例如包含 2 支玻尿酸，销售/ERP 出库可能一次性记录 2 支，但客户实际到院分两次消耗。数仓成本如果按 ERP 出库确认，就会提前确认成本；如果按核销/执行记录确认，才更贴近真实消耗时点。

因此成本表需要明确口径：

| 口径 | 含义 | 适合场景 | 风险 |
|---|---|---|---|
| ERP 出库口径 | 商品从仓库出库即确认消耗 | 仓库管理、物流/库存核对 | 医美套餐会提前确认成本，毛利按天会失真。 |
| 核销口径 | 客户实际执行/划扣时确认消耗 | 毛利、单客成本、经营分析 | 需要把核销明细和出库耗材做稳定关联。 |
| 混合口径 | 库存按 ERP，毛利按核销 | 管理看板 | 需要解释两个口径差异。 |

建议 `dwd_ord_order_qy_execution_record_cost_all_d` 以核销/执行记录为主口径，同时保留 ERP 出库单据字段作为追溯字段。

---

## 3. 数仓当前核心链路

### 3.1 从参考资料识别出的关键上游

围绕供应链和核心成本表，当前主要上游分三类。

#### A. 世纪天宏/ERP cloud 旧线

| ODS 表 | 中文说明 | 主要下游 |
|---|---|---|
| `soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_m_all_d` | 企业库存主表 | `dwd_qy_ware_stock_detail_info_all_d`、`dws_opt_qy_bus_ware_stock_stats_all_d` |
| `soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_c_all_d` | 企业库存明细表 | `dwd_qy_ware_stock_detail_info_all_d` |
| `soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_d_all_d` | 企业产品批次表 | `dwd_qy_ware_stock_detail_info_all_d` |
| `soyoung_dw.ods_db_xy_erp_cloud_pro_c_ware_all_d` | 产品信息表 | `dim_qy_sc_ware_info_all_d`、`dim_qy_sc_warehouse_product_info_all_d`、`dwd_ord_order_qy_execution_record_cost_all_d` |
| `soyoung_dw.ods_db_xy_erp_cloud_pro_c_vendor_all_d` | 供应商信息表 | `dim_qy_sc_vendor_info_all_d`、库存明细 |
| `soyoung_dw.ods_db_xy_erp_cloud_pro_c_store_all_d` | 库房信息表 | 库存明细 |
| `soyoung_dw.ods_db_xy_erp_cloud_pro_sys_business_all_d` | 企业信息 | `dim_qy_sc_sys_business_info_all_d`、库存明细、库存统计 |

#### B. 财务资产库/研发侧旧线

| ODS 表 | 中文说明 | 主要下游 |
|---|---|---|
| `soyoung_dw.ods_db_financial_cw_warehouse_product_all_d` | 资产库产品表 | `dim_qy_sc_warehouse_product_info_all_d`、`dwd_ord_order_qy_execution_record_cost_all_d` |
| `soyoung_dw.ods_db_financial_cw_warehouse_product_all_h` | 资产库产品表小时级 | 小时级出入库、成本小时表 |
| `soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_d` | 资产库存管理出入库明细表 | `dwd_qy_sc_product_entry_exit_detail_all_d`、`dwd_ord_order_qy_execution_record_cost_all_d` |
| `soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_h` | 出入库明细小时级 | `dwd_ord_order_qy_execution_record_cost_all_h`、小时级毛利 |
| `soyoung_dw.ods_db_financial_cw_warehouse_consistent_all_d` | 同源产品关系 | `dim_qy_product_ware_relation_all_d`、`dim_qy_warehouse_consistent_all_d` |

#### C. 订单/核销侧

| 表 | 中文说明 | 与成本表关系 |
|---|---|---|
| `soyoung_dw.dwd_ord_order_qy_execution_record_all_d` | 领健系统客户项目执行数据 | 提供核销/执行主记录。 |
| `soyoung_dw.dwd_ord_order_qy_total_execution_record_all_d` | 核销整体明细表，包含好物 | 与成本表共同支撑整体核销、收入、成本口径。 |
| `soyoung_dw.dwd_ord_order_qy_execution_record_detail_all_d` | 核销明细 | 细粒度关联执行项、订单项、人员。 |
| `soyoung_dw.dm_opt_qy_user_execution_record_all_d` | 连锁用户核销指标监控表 | 下游核心宽表，强依赖成本口径。 |

### 3.2 核心表的表级血缘

`dwd_ord_order_qy_execution_record_cost_all_d` 是“连锁店执行记录关联耗材消耗”表，属于 DWD 明细层。它把订单核销/执行记录与供应链耗材出库、产品主数据、批次/唯一码、成本字段连接起来。

可理解为：

```text
核销执行记录
  + 商品/品项/耗材映射
  + 供应链产品信息
  + 出入库明细/出库单
  + 批次/唯一码/效期
  + 动态加权成本
  = dwd_ord_order_qy_execution_record_cost_all_d
```

上游重点表：

| 上游表 | 作用 |
---|---|
| `dim_qy_sc_warehouse_product_info_all_d` | 资产库产品信息维表，提供产品名称、规格、单位、成本价、安全库存、耗材类型等。 |
| `dim_qy_product_ware_relation_all_d` | 品项耗材关系表，用于把业务品项与供应链耗材打通。 |
| `dwd_qy_sc_product_entry_exit_detail_all_d` | 连锁出入库明细宽表，提供出入库单号、类型、数量、单价、批次、供应商、客户、物流、税率等。 |
| `ods_db_financial_cw_warehouse_entry_exit_detail_all_d/all_h` | 旧出入库明细源，历史成本和小时级成本依赖。 |
| `ods_db_financial_cw_warehouse_product_all_d/all_h` | 旧资产库产品源，成本表会依赖产品维度和成本字段。 |
| `dwd_ord_order_qy_execution_record_all_d` | 执行/核销事实源。 |
| `dwd_ord_order_qy_total_execution_record_all_d` | 全量核销明细，用于好物及整体核销补充。 |

下游重点表：

| 下游表 | 影响类型 |
---|---|
| `dws_qy_finance_crm_execution_cost_log_all_d` | 执行记录成本流水。 |
| `dws_qy_finance_crm_execution_income_log_all_d` | 财务核销收入流水，通常与成本一起做毛利。 |
| `dm_opt_qy_sku_operation_finance_stats_d` | 品项 SKU 运营财务宽表，含 GMV、优惠、核销收入、成本、毛利。 |
| `dm_qy_item_system_sku_product_stats_all_d` | 品项管理系统服务商品统计。 |
| `dws_opt_qy_gross_margin_stats_all_d` | 门店 x 商品 x 天毛利汇总。 |
| `dws_opt_qy_ord_execution_topic_all_d` | 连锁用户核销订单主题。 |
| `dws_opt_qy_core_summary_all_d` | 连锁主题核心日统计。 |
| `dm_opt_qy_user_execution_record_all_d` | 连锁用户核销指标监控表。 |
| `dm_income_analysis_to_feishu_*` | 飞书机器人/经营推送表。 |
| `soyoung_analysis.big_store_verify_all2/all4` | 分析侧大店核销宽表。 |

如果成本表字段发生口径变化，下游毛利率、单客毛利、SKU 财务、门店经营盯盘、机器人推送都会被影响。

---

## 4. 字段级梳理：出入库明细

### 4.1 旧表与新表

旧表：

```text
db_financial.cw_warehouse_entry_exit_detail
soyoung_dw.ods_db_financial_cw_warehouse_entry_exit_detail_all_d
```

新表：

```text
db_erp.tb_erp_entry_exit_detail
```

资料备注：

```text
目标：此表会换。
6.30 之后在新系统新数据，旧数据不保存，数据侧需要一起兼容。
```

### 4.2 正在使用的旧字段

从“ERP 数仓侧数据使用表情况”的“出入库明细（研发）”可见，下列字段都标记为正在使用：

| 字段 | 类型 | 描述 | 数仓使用意义 |
|---|---|---|---|
| `id` | bigint | 自增主键 | 旧源明细 ID。 |
| `entry_exit_number` | string | 入库单号/出库单号 | 单据主键/追溯主键。 |
| `approval_type` | bigint | 类型 1入库 2出库 | 判断库存方向。 |
| `entry_exit_date` | string | 入库时间/出库时间 | 成本/库存归属日期。 |
| `approval_subtype` | bigint | 出入库类型 | 区分采购、调拨、报损、销售等。 |
| `warehouse_type` | bigint | 仓库类型 | 中心仓/门店仓等。 |
| `business_type` | bigint | 业务类型：2代理，3连锁 | 过滤连锁主线时关键字段。 |
| `business_number` | string | 业务单号 | 审批/业务单追溯。 |
| `approval_id` | bigint | 审批单 ID | 老审批关联。 |
| `approval_detail_id` | bigint | 审批单明细 ID | 明细行关联。 |
| `product_type` | bigint | 商品类型 | 产品分类。 |
| `product_code` | bigint | 商品 ID | 老商品 ID。 |
| `product_name` | string | 商品名称 | 产品展示、模糊匹配。 |
| `product_spec` | string | 规格 | 产品规格。 |
| `product_unit` | string | 基本单位 | 单位换算关键字段。 |
| `make_no` | string | 批次号/序列号 | 批次追溯。 |
| `batch_id` | string | 库房批次号 | 批次库存关联。 |
| `unique_code` | string | 唯一码 | 高值耗材/针剂追溯。 |
| `sale_no` | string | 三方库销售订单号 | 销售出库追溯。 |
| `rowno` | bigint | 三方库明细行号 | 三方明细行关联。 |
| `production_date` | string | 生产日期 | 批次质量/效期。 |
| `expiration_date` | string | 失效日期 | 效期预警。 |
| `warehouse_number` | string | 仓库编码 | 仓库维度。 |
| `warehouse` | string | 仓库名称 | 仓库展示。 |
| `supplier_code` | string | 供应商编号/入库 | 入库供应商。 |
| `supplier_name` | string | 供应商名称/入库 | 入库供应商展示。 |
| `client_number` | string | 客户编码/出库 | 出库客户/门店编码。 |
| `client` | string | 客户名称/出库 | 出库客户/门店名称。 |
| `product_quantity` | bigint | 出库/入库数量 | 原始数量，单位不一定统一。 |
| `product_standard_quantity` | bigint | 出库/入库最小数量 | 更接近统一数量口径。 |
| `product_unit_price` | decimal | 出库/入库单价 | 旧侧单价。 |
| `product_total_price` | decimal | 出库/入库总价 | 旧侧金额。 |
| `sale_unit_price` | decimal | 销售单价含税 | 销售金额口径。 |
| `sale_total_price` | decimal | 销售总价含税 | 销售金额口径。 |
| `exclude_tax_amount` | decimal | 入库未税金额 | 成本未税金额，迁移风险高。 |
| `input_tax_rate` | decimal | 进项税率 | 税率。 |
| `sale_tax_rate` | decimal | 销项税率 | 税率。 |
| `accept_number` | string | 三方库验收单/入库 | 验收链路。 |
| `accept_date` | string | 验收日期 | 验收时点。 |
| `delivery_status` | bigint | 物流状态/出库 | 在途状态。 |
| `delivery_sign_date` | string | 物流签收时间/出库 | 签收时点。 |
| `third_*` | string/bigint | 三方单据/产品/供应商/库存字段 | 旧线追溯和新旧映射关键字段。 |

### 4.3 旧到新字段映射要点

| 旧字段 | 新字段 | 风险说明 |
|---|---|---|
| `id` | `id` | 类型由 `int` 到 `bigint`，语义一致。 |
| `entry_exit_number` | `entry_exit_number` | 单据号语义一致。 |
| `entry_exit_date` | `entry_exit_date` | 出入库时间语义一致。 |
| `product_name` | `product_name` | 名称一致，长度 100 -> 128。 |
| `product_spec` | `product_spec` | 规格一致，长度 100 -> 64，注意截断风险。 |
| `product_unit_price` | `product_unit_price` | 新表明确为未税单价。 |
| `product_total_price` | `product_total_price` | 新表明确为未税总价。 |
| `approval_type` | `in_out` | 旧 1入库/2出库，新 1入/2出，需确认完全一致。 |
| `approval_subtype` | `order_type` | 枚举体系完全重构，必须逐值映射。 |
| `business_type` | `service_type` | 旧 3连锁/2代理；新 1连锁/2代理，存在枚举反转。 |
| `business_number` | `approval_code` | 旧业务单号是否等同审批单 code 待确认。 |
| `approval_detail_id` | `entry_exit_rowno` | int -> varchar/UUID，语义等价待确认。 |
| `approval_detail_id` | `hive_serial_no` | 新增 HIVE 流水单号，需确认是否为原审批明细补充键。 |
| `product_type` | `product_big_type` | 旧商品类型到新产品大类，枚举体系变化。 |
| `product_unit` | `standard_unit` | 基本单位到标准单位，需和新 ERP 单位设计一起确认。 |
| `make_no` | `batch_no` | 批次号/序列号到产品批号。 |
| `batch_id` | `third_batch_no` | 库房批次号到三方系统批号。 |
| `unique_code` / `serial_code` | `unique_serial_code` | 唯一码统一，长度变化 255/64 -> 128。 |
| `sale_no` | `sale_code` | 三方销售订单号到上游销售订单编码。 |
| `warehouse_number` | `store_code` | 仓库编码到库房编码。 |
| `warehouse` | `store_name` | 仓库名称到库房名称。 |
| `supplier_code` | `vendor_code` | 供应商到 vendor 命名。 |
| `supplier_name` | `vendor_name` | 供应商到 vendor 命名。 |
| `client_number` | `customer_code` | 客户编码命名变化。 |
| `client` | `customer_name` | 客户名称命名变化。 |
| `client_type` | `customer_type` | varchar -> tinyint，枚举变化。 |
| `product_quantity` | `assist_product_quantity` | 旧出入库数量可能是基本单位，新字段是辅助单位，语义不同。 |
| `product_standard_quantity` | `product_standard_quantity` | bigint -> decimal，语义更接近标准单位数量。 |
| `sale_unit_price` | `tax_sale_unit_price` | 销售含税单价。 |
| `sale_total_price` | `total_tax_sale_amount` | 销售含税总额。 |
| `exclude_tax_amount` | `upstream_cost_amount` | 风险最高：旧字段是未税金额，新字段备注为上游出库成本未税单价，可能需要乘数量。 |
| `input_tax_rate` | `pur_tax` | decimal -> varchar，可能从 0.13 变成 13%。 |
| `sale_tax_rate` | `sale_tax` | decimal -> varchar，格式可能变化。 |
| `accept_number` | `receipt_order_code` | 验收单到收货订单编码。 |
| `accept_date` | `confirm_receipt_at` | 验收日期到确收时间。 |
| `delivery_sign_date` | `receipt_sign_date` | 物流签收时间。 |
| `create_date` | `created_at` | 创建时间。 |
| `upadte_date` | `updated_at` | 旧字段拼写错误，新字段修正。 |
| `operator_id` | `created_by` | 操作人到创建人，类型和语义都需确认。 |
| `operator_name` | `applicant_name` | 操作人到申请人，语义不一定一致。 |
| `third_bill_code` | `order_type` | 三方单据类型字符串到整型枚举，必须逐值映射。 |
| `approval_table` | `apply_type` | 审批表名到 `CG/XS/XT/CT`，需逐表确认。 |
| `third_vendor_bill_no` / `third_stockout_no` | `sale_out_code` | 两个旧字段可能映射到同一新字段，需确认优先级。 |
| `third_vendor_detail_id` / `third_stockout_detail_id` | `sale_out_order_rowno` | 两个旧字段可能映射到同一新字段，需确认优先级。 |
| `price_change_time` | `wma_time` | 成本变更时间到移动加权平均计算时间，影响动态成本。 |
| `delivery_status` | `logistics_status` | tinyint -> varchar，枚举变化。 |

### 4.4 新系统新增但旧系统没有的字段

| 新字段 | 意义 |
|---|---|
| `uniq_id` | UUID v7 唯一 ID，建议作为新明细行稳定键之一。 |
| `updated_by` | 更新人。 |
| `deleted_at` | 软删除时间，增量同步需过滤或保留删除状态。 |
| `deal_type` | 入库类型：1内采，2外采。 |
| `tenant_id` | 连锁门店 ID，旧表往往需要通过其他表 JOIN。 |
| `enterprise_id` | 企业 ID。 |
| `enterprise_name` | 企业名称。 |

---

## 5. 字段级梳理：产品信息

### 5.1 旧表与新表

旧表：

```text
db_financial.tb_cw_warehouse_product
soyoung_dw.ods_db_financial_cw_warehouse_product_all_d
```

新表：

```text
db_erp.tb_erp_product
db_erp.tb_erp_product_first_business
```

产品信息是成本链路中最关键的维度来源之一。它不只是补名称、规格，还负责：

- 供应链产品编码。
- 业务品项映射。
- 单位和换算。
- 成本价。
- 安全库存。
- 高低值耗材分类。
- 批次/唯一码管理方式。

### 5.2 正在使用的旧字段

| 字段 | 描述 | 对成本表的意义 |
|---|---|---|
| `product_id` | 产品 ID | 旧资产库产品主键。 |
| `item_product_id` | 主库产品 ID | 打通业务品项。 |
| `product_name` | 产品名称 | 展示和模糊排查。 |
| `product_type` | 1针剂 2设备 3耗材 4材料 | 业务耗材分类。 |
| `initial_stock_num` | 初始库存 | 库存初始化。 |
| `spec` | 规格 | 产品标准化。 |
| `unit` | 库存单位 | 单位换算。 |
| `is_batch` | 批次管理 | 批次追溯。 |
| `status` | 1正常 2删除 | 有效产品过滤。 |
| `third_product_code` | 第三方库产品编码 | 三方/新旧关联。 |
| `third_product_code_jackyun` | 吉客云外部编码 | 吉客云链路追溯。 |
| `third_product_code_derong` | 德容外部编码 | 德容链路追溯。 |
| `third_standard_size` | 三方库标准规格 | 规格标准化。 |
| `third_standard_unit` | 三方库标准单位 | 单位标准化。 |
| `third_convert_unit` | 三方库库存单位转换 | 大小单位换算。 |
| `sell_price` | B端售价 | 经营分析参考。 |
| `cost_price` | 成本价 | 影响毛利率，但不能直接替代动态成本。 |
| `safe_stock` | 安全库存 | 库存预警。 |
| `third_total_stock` | 三方库总库存 | 历史库存。 |
| `third_wait_stock` | 三方库占用库存 | 历史占用库存。 |
| `third_available_stock` | 三方库可用库存 | 历史可用库存。 |
| `inventory_type` | 1批次码 0唯一码 | 批次/唯一码管理。 |
| `consumable_type` | 1设备耗材高、2低值耗材、3针剂高、4设备、5其他消耗品低、6药品低、7礼品低 | 高值耗材分析、成本分类。 |
| `pur_tax` / `sale_tax` | 进项/销项税率 | 税率口径。 |
| `cm_id` | 耗材 ID | 旧系统产品/耗材双 ID。 |
| `alias_name` | 业务使用别名 | 产品匹配辅助。 |

### 5.3 旧到新字段映射要点

| 旧字段 | 新字段 | 说明 |
|---|---|---|
| `product_name` | `name` | 字段名不同，语义一致。 |
| `alias_name` | `alias_name` | 语义一致，长度变化。 |
| `spec` | `specification` | 字段名变化。 |
| `model` | `model` | 一致。 |
| `unit` | `product_unit` | 旧库存单位 -> 新采购单位，需注意语义不完全相同。 |
| `bar_code` | `bar_code` | 一致。 |
| `external_code` | `external_code` | 一致。 |
| `producer` | `producer` | 一致。 |
| `ware_big_type` | `product_big_type` | string -> int，枚举为 0药品/1医疗器械/2其他。 |
| `consumable_type` | `consumable_type` | HIVE 产品类型 7 种，语义一致。 |
| `pur_tax` | `pur_tax` | 一致，但新字段长度变短。 |
| `sale_tax` | `sale_tax` | 一致。 |
| `maintain_type` | `maintain_category` | 养护类别字段名变化。 |
| `pur_price` | `pur_price` | string -> decimal。 |
| `sale_price` | `sale_price` | string -> decimal。 |
| `retail_price` | `retail_price` | string -> decimal。 |
| `single_sale` | `single_sale` | 旧 1是/0否，新 1是/2否，枚举变化。 |
| `is_fixed_assets` | `fixed_asset` | 字段名变化。 |
| `udi_code` | `udi_di_code` | 医疗器械 DI/药品标识码。 |
| `product_id` | `code` | 旧数字 ID 到 ERP 字符串编码，只能算部分映射。 |
| `third_product_code` | `third_unique_code` | 外部系统唯一标识，需确认映射。 |
| `product_type` | `product_big_type` | 分类维度不同。 |
| `status` | `product_status` | 旧 1正常/2删除；新 0未启用/1启用/2停用。 |
| `inventory_type` | `operate_type` | 批次码/唯一码到追溯码/UDI/序列号/批号，分类维度不同。 |
| `third_convert_unit` | `product_assist_unit + assist_unit_count` | 新 ERP 拆成辅助单位和换算量。 |

### 5.4 产品主数据迁移风险

1. 旧系统存在 `product_id` 和 `cm_id` 双 ID，新 ERP 统一产品编码后，历史同源关系需要保留映射表，否则历史成本无法与新产品合并。
2. `cost_price` 是旧产品维表字段，但核心成本表不能简单取它，因为实际毛利应按动态加权成本和出库/核销时点处理。
3. `unit` 在旧表是库存单位，新表 `product_unit` 更像采购单位。字段名虽然能映射，但语义不能直接等同。
4. `third_convert_unit` 在旧系统承载了大小单位换算，新 ERP 拆成辅助单位与换算量，数仓需要把换算结果标准化为统一字段。
5. `status` 枚举变化，不处理会把删除、停用、未启用产品混入有效产品维度。

---

## 6. 字段级梳理：库存主表、库存明细、库存批次

### 6.1 主库存表

旧源：

```text
c_stock_m
soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_m_all_d
```

字段：

| 字段 | 描述 |
|---|---|
| `bus_no` | 企业编码 |
| `ware_no` | 产品编码 |
| `ware_qty` | 库存数量 |
| `wait_qty` | 占用库存数 |
| `max_day` | 最大存货天数 |
| `min_day` | 最小存货天数 |
| `max_qty` | 库存上限 |
| `min_qty` | 库存下限 |
| `last_sale` | 最新售价 |
| `last_purpice` | 最新进价 |
| `last_in_date` | 最后入库时间 |
| `last_out_date` | 最后出库时间 |
| `store_no` | 库房/库存编码 |
| `unit_taxed_cost` | 单价含税成本 |
| `unit_tax_free_cost` | 单价未税成本 |
| `total_inclusive_tax_amount` | 总成本 |
| `total_exclusive_tax_amount` | 未税总成本 |

这张表更偏库存余额和当前成本状态，不适合作为核销成本的唯一来源，但它对动态加权成本、库存余额校验、负成本问题排查非常重要。

### 6.2 库存明细表

旧源：

```text
c_stock_c
soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_c_all_d
```

字段：

| 字段 | 描述 |
|---|---|
| `bus_no` | 企业编码 |
| `batch_no` | 库存批次号 |
| `ware_no` | 产品编码 |
| `ware_qty` | 库存数量 |
| `wait_qty` | 占用库存数 |
| `status` | 库存状态，1正常，0锁定 |
| `main_time` | 养护时间，不一定正在使用 |
| `store_no` | 库存编码 |

### 6.3 库存批次表

旧源：

```text
c_stock_d
soyoung_dw.ods_db_xy_erp_cloud_pro_c_stock_d_all_d
```

字段与库存明细类似，重点是 `batch_no`、`ware_no`、`ware_qty`、`wait_qty`、`status`、`store_no`。

库存明细和批次表对成本表的意义：

- 支持批次追溯。
- 支持唯一码/批次码消耗核对。
- 支持效期、生产日期、库存锁定状态排查。
- 支持出库明细与库存余额勾稽。

---

## 7. 字段级梳理：企业信息

旧表：

```text
db_financial.tb_wms_centuryth_enterprise
soyoung_dw.ods_db_financial_tb_wms_centuryth_enterprise_all_d
```

新表：

```text
db_erp.tb_erp_enterprise
```

关键映射：

| 旧字段 | 新字段 | 说明 |
|---|---|---|
| `bus_no` | `code` | 企业编码，字段名变化。 |
| `bus_name` | `bus_name` | 机构名称，长度变化。 |
| `bus_abbreviation` | `bus_alias_name` | 机构简称。 |
| `address` | `address` | varchar -> text。 |
| `legal_person` | `legal_person` | 企业法人。 |
| `license` | `license` | 统一信用代码。 |
| `bus_type_one` | `bus_type_one` | 机构类型。 |
| `bus_type_two` | `bus_type_two` | 企业类型。 |
| `bus_difference` | `bus_difference` | 1经营公司/2门店。 |
| `bus_status` | `status` | 机构状态 1启用/2禁用。 |
| `status` | `status` | 旧 0删除/1正常；新 1启用/2禁用，枚举语义反转。 |
| `license_validate` | `license_vali_date` | datetime -> varchar，格式需确认。 |
| `deal_validate` | `deal_vali_date` | datetime -> varchar。 |
| `order_name` | `contact_name` | 联系人。 |
| `order_tel` | `contact_tel` | 联系电话。 |
| `chain_tenant_id` | `chain_tenant_id` | 连锁门店 ID。 |
| `create_time` | `created_at` | 创建时间。 |
| `update_time` | `updated_at` | 更新时间。 |
| 无 | `sy_hospital_id` | 新增新氧机构 ID。 |
| 无 | `chain_tenant_name` | 新增门店名冗余字段。 |
| 无 | `third_unique_code` | 可存旧 ID 或外部系统标识。 |

企业信息在成本表中看似不直接参与金额计算，但会影响：

- `tenant_id`、`chain_tenant_id`、`sy_hospital_id` 的门店归属。
- 门店/企业口径汇总。
- 中心仓、经营公司、门店之间的库存流向判断。
- 旧客户编码/机构编码到新 ERP 企业编码的转换。

---

## 8. 同源产品关系变化

旧表：

```text
db_financial.tb_cw_warehouse_consistent_product
soyoung_dw.ods_db_financial_cw_warehouse_consistent_all_d
```

新 ERP 侧不再保留独立同源映射表，相关概念融入产品主表和库存体系。

关键变化：

| 旧字段 | 新字段/新机制 | 说明 |
|---|---|---|
| `product_id` | `product_code` | 旧耗材产品 ID 对应 ERP 产品编码。 |
| `cm_id` | `product_code` | 旧产品/耗材双 ID 被新 ERP 统一编码吸收。 |
| `consistent_id` | 无独立字段 | 同源性概念进入产品主数据。 |
| `ep_id` | 无独立字段 | ERP 不再使用独立同源标识。 |
| 无 | `third_product_code` | 用于关联旧系统 `product_id/cm_id`。 |
| 无 | `group_ware_no` | 集团产品编码，可部分替代同源概念。 |

对数仓来说，不能直接删除旧同源表能力。建议保留一个桥接维表：

```text
dim_qy_product_legacy_bridge_all_d
```

建议字段：

| 字段 | 含义 |
|---|---|
| `source_system` | centuryth / financial_cw / new_erp / jackyun 等。 |
| `legacy_product_id` | 旧产品 ID。 |
| `legacy_cm_id` | 旧耗材 ID。 |
| `legacy_third_product_code` | 旧三方产品编码。 |
| `erp_product_code` | 新 ERP 产品编码。 |
| `erp_product_id` | 新 ERP 产品自增 ID，如存在。 |
| `group_ware_no` | 集团产品编码。 |
| `item_product_id` | 业务品项 ID。 |
| `is_current` | 当前有效映射。 |
| `effective_start_date` / `effective_end_date` | 映射生效期。 |

---

## 9. 核心成本逻辑：动态加权与负成本

### 9.1 为什么毛利率可能超过 100%

用户补充的例子非常关键：

```text
初始进货 100 个，单价 1 元，总成本 100 元。
卖掉 60 个，结转成本 60 元。
剩余 40 个，账面成本 40 元。
供应商调价或采购返利，追溯后总成本变成 50 元。
已经结转 60 元，剩余库存成本 = 50 - 60 = -10 元。
后续再入库 100 个，新增成本 50 元。
累计成本 = -10 + 50 = 40 元。
总库存 = 140 个。
动态单位成本 = 40 / 140 = 0.286 元。
```

这说明：

- 成本可以被追溯调整。
- 剩余库存可能出现负成本。
- 后续入库会把负成本继续摊薄。
- 毛利率超过 100% 并不一定是脏数据，也可能是动态成本模型的自然结果。

### 9.2 成本字段不能简单取哪个字段

不能简单取：

- 产品维表 `cost_price`：这是产品维度成本价，无法反映批次、出库、动态加权。
- 出入库明细 `product_unit_price`：单据单价，不等于核销时动态成本。
- 新 ERP `upstream_cost_amount`：备注是“上游出库成本未税单价”，如果当金额使用会严重错。
- 库存主表 `unit_tax_free_cost`：它是余额状态，不一定等于某次核销的成本。

建议成本表至少区分：

| 字段 | 建议定义 |
|---|---|
| `purchase_unit_price` | 采购单价，仅作来源参考。 |
| `entry_unit_cost_ex_tax` | 入库未税单价。 |
| `entry_total_cost_ex_tax` | 入库未税总成本。 |
| `out_unit_cost_ex_tax` | 出库时未税单位成本。 |
| `out_total_cost_ex_tax` | 出库时未税总成本。 |
| `wma_unit_cost_ex_tax` | 动态加权未税单位成本。 |
| `wma_total_cost_ex_tax` | 动态加权未税总成本。 |
| `execution_cost_ex_tax` | 按核销/执行分摊后的未税成本。 |
| `execution_cost_in_tax` | 按核销/执行分摊后的含税成本。 |
| `cost_adjust_amount` | 成本追溯调整额。 |
| `is_negative_cost` | 是否负成本。 |
| `cost_calc_version` | 成本算法版本，便于迁移期对账。 |
| `cost_source_system` | 成本来源：old_cw / old_erp_cloud / new_erp / manual_adjust 等。 |

### 9.3 动态加权成本建议口径

建议以“产品 + 企业/门店 + 库房 + 批次/唯一码 + 日期时间”为成本计算粒度，按照实际出入库事件排序。

简化公式：

```text
入库后移动平均单价 =
  (入库前库存金额 + 本次入库金额 + 追溯调整金额)
  / (入库前库存数量 + 本次入库数量)

出库成本 =
  本次出库标准数量 * 当前移动平均单价
```

需要允许：

- 库存金额为负。
- 单位成本为负。
- 出库后库存为 0 时成本结转。
- 追溯调整发生在历史出库之后。
- 同一天多笔入库、出库按业务时间和单据行号排序。

---

## 10. 核销时差与成本归属

ERP 出库和实际消耗之间存在时差，尤其是套餐类项目。

示例：

```text
客户购买套餐：2 支玻尿酸
ERP 销售出库：一次性出库 2 支
实际核销：今天用 1 支，下周用 1 支
```

如果按 ERP 出库算成本：

- 今天确认 2 支成本。
- 今天毛利偏低。
- 下周核销没有成本或成本不足。

如果按核销算成本：

- 今天确认 1 支成本。
- 下周确认 1 支成本。
- 更符合经营分析和单客毛利。

建议在 `dwd_ord_order_qy_execution_record_cost_all_d` 中同时保留两个时间：

| 字段 | 含义 |
|---|---|
| `entry_exit_date` | ERP 出入库时间。 |
| `delivery_sign_date` / `confirm_receipt_at` | 物流签收/验收时间。 |
| `executed_time` | 客户实际执行/核销时间。 |
| `cost_recognition_date` | 成本确认日期，建议按核销口径。 |
| `stock_movement_date` | 库存移动日期，建议按 ERP 出库口径。 |

这样库存报表和毛利报表可以各取所需，而不是互相污染。

---

## 11. 新数仓建模建议

### 11.1 ODS 层：保留原始字段，不做业务解释

旧线和新线分别落 ODS：

```text
ods_old_financial_cw_warehouse_entry_exit_detail_all_d
ods_old_financial_cw_warehouse_product_all_d
ods_old_xy_erp_cloud_c_stock_m_all_d
ods_old_xy_erp_cloud_c_stock_c_all_d
ods_old_xy_erp_cloud_c_stock_d_all_d

ods_new_erp_entry_exit_detail_all_d
ods_new_erp_product_all_d
ods_new_erp_product_first_business_all_d
ods_new_erp_enterprise_all_d
```

ODS 不建议做字段覆盖，尤其不要直接把旧字段 rename 成新字段后丢掉原始值。迁移期应该保留：

- `source_system`
- `source_table`
- `source_pk`
- `source_row_hash`
- `sync_time`
- `is_deleted`
- `deleted_at`

### 11.2 DWD 前置清洗层：新旧统一

建议增加统一清洗层，名称可类似：

```text
dwd_qy_sc_entry_exit_detail_union_clean_all_d
dwd_qy_sc_product_union_clean_all_d
dwd_qy_sc_stock_union_clean_all_d
dim_qy_product_legacy_bridge_all_d
```

清洗层的职责：

1. 新旧字段统一命名。
2. 新旧枚举统一。
3. 单位统一。
4. 产品编码统一。
5. 成本字段拆分为金额/单价/含税/未税。
6. 保留来源字段，支持回溯。

### 11.3 DWD 层：核心事实表

#### 出入库明细

```text
dwd_qy_sc_product_entry_exit_detail_all_d
```

建议核心字段：

| 字段 | 说明 |
|---|---|
| `entry_exit_number` | 入库/出库单号。 |
| `entry_exit_rowno` | 明细行号，兼容旧 `approval_detail_id/third_detail_id` 和新 `entry_exit_rowno/uniq_id`。 |
| `in_out` | 统一出入方向，1入，2出。 |
| `order_type` | 统一单据类型。 |
| `service_type` | 统一业务类型，1连锁，2代理。 |
| `apply_type` | CG/XS/XT/CT 等申请类型。 |
| `tenant_id` | 连锁门店 ID。 |
| `enterprise_id` / `enterprise_code` | 企业 ID/编码。 |
| `store_code` / `store_name` | 库房编码/名称。 |
| `product_code` | 新 ERP 产品编码。 |
| `legacy_product_id` | 旧产品 ID。 |
| `item_product_id` | 品项 ID。 |
| `batch_no` | 产品批号。 |
| `third_batch_no` | 三方批号。 |
| `unique_serial_code` | 唯一码。 |
| `standard_quantity` | 标准单位数量。 |
| `assist_quantity` | 辅助单位数量。 |
| `standard_unit` | 标准单位。 |
| `unit_convert_factor` | 换算系数。 |
| `unit_price_ex_tax` | 未税单价。 |
| `total_amount_ex_tax` | 未税金额。 |
| `tax_sale_unit_price` | 含税销售单价。 |
| `total_tax_sale_amount` | 含税销售金额。 |
| `pur_tax_rate` / `sale_tax_rate` | 税率，统一为 decimal。 |
| `wma_time` | 移动加权平均计算时间。 |
| `source_system` | old/new 来源。 |

#### 产品维度

```text
dim_qy_sc_warehouse_product_info_all_d
```

迁移后建议把旧 `product_id/cm_id/third_product_code` 与新 `product_code/code/third_unique_code/group_ware_no` 全部保留，避免历史成本无法回溯。

#### 核销成本表

```text
dwd_ord_order_qy_execution_record_cost_all_d
```

建议定位：核销执行记录 x 耗材消耗 x 成本追溯的明细事实表。

建议主键：

```text
record_id / execution_id
+ detail_id 或 execution_detail_id
+ product_code / material_id
+ batch_no / unique_serial_code
+ entry_exit_number / entry_exit_rowno
+ source_system
```

若存在一条执行记录对应多个耗材条目，不能直接 `count(record_id)`，必须按成本明细行去重或按执行记录聚合。

---

## 12. DataWorks 血缘梳理方法

### 12.1 表级血缘要画三层

建议在 DataWorks 中把血缘分成三张图。

第一张：供应链源表到 DWD。

```text
ods_db_financial_cw_warehouse_product_all_d
ods_db_financial_cw_warehouse_entry_exit_detail_all_d
ods_db_xy_erp_cloud_pro_c_stock_m_all_d
ods_db_xy_erp_cloud_pro_c_stock_c_all_d
ods_db_xy_erp_cloud_pro_c_stock_d_all_d
ods_db_xy_erp_cloud_pro_c_ware_all_d
ods_db_xy_erp_cloud_pro_c_vendor_all_d
ods_db_xy_erp_cloud_pro_c_store_all_d
ods_db_xy_erp_cloud_pro_sys_business_all_d
    -> dim_qy_sc_warehouse_product_info_all_d
    -> dim_qy_product_ware_relation_all_d
    -> dwd_qy_sc_product_entry_exit_detail_all_d
    -> dwd_qy_ware_stock_detail_info_all_d
```

第二张：供应链 DWD 到核心成本表。

```text
dim_qy_sc_warehouse_product_info_all_d
dim_qy_product_ware_relation_all_d
dwd_qy_sc_product_entry_exit_detail_all_d
dwd_ord_order_qy_execution_record_all_d
dwd_ord_order_qy_total_execution_record_all_d
    -> dwd_ord_order_qy_execution_record_cost_all_d
```

第三张：核心成本表到经营/毛利/机器人。

```text
dwd_ord_order_qy_execution_record_cost_all_d
    -> dws_qy_finance_crm_execution_cost_log_all_d
    -> dm_opt_qy_sku_operation_finance_stats_d
    -> dws_opt_qy_gross_margin_stats_all_d
    -> dws_opt_qy_ord_execution_topic_all_d
    -> dws_opt_qy_core_summary_all_d
    -> dm_opt_qy_user_execution_record_all_d
    -> dm_income_analysis_to_feishu_*
```

### 12.2 字段级血缘优先级

字段级血缘不要一上来全量铺开，建议先按影响毛利和库存的优先级梳理。

P0 字段：

| 字段组 | 典型字段 |
|---|---|
| 执行记录 | `record_id`、`execution_id`、`detail_id`、`executed_time` |
| 门店/企业 | `tenant_id`、`enterprise_id`、`enterprise_code`、`bus_no` |
| 产品编码 | `product_code`、`legacy_product_id`、`cm_id`、`third_product_code`、`item_product_id` |
| 数量单位 | `product_quantity`、`product_standard_quantity`、`assist_product_quantity`、`standard_unit`、`unit_convert_factor` |
| 成本金额 | `product_unit_price`、`product_total_price`、`exclude_tax_amount`、`upstream_cost_amount`、`unit_tax_free_cost`、`total_exclusive_tax_amount` |
| 税率 | `input_tax_rate`、`sale_tax_rate`、`pur_tax`、`sale_tax` |
| 出入库方向 | `approval_type`、`in_out` |
| 单据类型 | `approval_subtype`、`order_type`、`third_bill_code`、`apply_type` |
| 批次追溯 | `make_no`、`batch_id`、`batch_no`、`third_batch_no`、`unique_code`、`unique_serial_code` |

P1 字段：

- 供应商：`supplier_code/vendor_code`、`supplier_name/vendor_name`。
- 客户/门店出库对象：`client_number/customer_code`、`client/customer_name`。
- 物流验收：`accept_number/receipt_order_code`、`accept_date/confirm_receipt_at`、`delivery_sign_date/receipt_sign_date`。
- 审计字段：`created_at`、`updated_at`、`deleted_at`、`created_by`、`updated_by`。

P2 字段：

- 备注字段。
- 传真、承运商、用友状态等已经明确新系统不保留的字段。

---

## 13. 迁移期校验建议

### 13.1 新旧 UNION 校验

按切换日期检查新旧数据是否衔接：

```sql
-- 示例逻辑，字段名需按实际表调整
select
  source_system,
  dt,
  count(*) as row_cnt,
  count(distinct entry_exit_number) as bill_cnt,
  sum(standard_quantity) as qty,
  sum(total_amount_ex_tax) as amount_ex_tax
from dwd_qy_sc_entry_exit_detail_union_clean_all_d
where dt between date_sub('${cutover_date}', 7) and date_add('${cutover_date}', 7)
group by source_system, dt;
```

关注点：

- 切换日前后是否断档。
- 新旧是否重复入仓。
- 同一单据号是否在新旧系统都出现。
- 数量单位统一后是否突然跳变。

### 13.2 单位换算校验

```sql
select
  product_code,
  raw_unit,
  standard_unit,
  unit_convert_factor,
  count(*) as row_cnt,
  sum(raw_quantity) as raw_qty,
  sum(standard_quantity) as std_qty
from dwd_qy_sc_entry_exit_detail_union_clean_all_d
group by product_code, raw_unit, standard_unit, unit_convert_factor
having count(distinct unit_convert_factor) > 1;
```

如果同一个产品、同一原始单位出现多个换算系数，需要人工确认。

### 13.3 成本异常校验

```sql
select
  tenant_id,
  product_code,
  cost_recognition_date,
  sum(execution_cost_ex_tax) as cost_ex_tax,
  sum(execution_income) as income,
  case when sum(execution_income) = 0 then null
       else (sum(execution_income) - sum(execution_cost_ex_tax)) / sum(execution_income)
  end as gross_margin_rate,
  sum(case when execution_cost_ex_tax < 0 then 1 else 0 end) as negative_cost_rows
from dwd_ord_order_qy_execution_record_cost_all_d
where cost_recognition_date >= date_sub(current_date, 30)
group by tenant_id, product_code, cost_recognition_date;
```

这里不要简单把负成本当错误，应结合 `cost_adjust_amount`、`wma_time`、调价记录判断。

### 13.4 核销时差校验

```sql
select
  tenant_id,
  product_code,
  datediff(cost_recognition_date, stock_movement_date) as lag_days,
  count(*) as row_cnt,
  sum(execution_cost_ex_tax) as cost_ex_tax
from dwd_ord_order_qy_execution_record_cost_all_d
group by tenant_id, product_code, datediff(cost_recognition_date, stock_movement_date);
```

如果大量成本确认日期早于实际核销日期，说明仍然在用 ERP 出库口径确认经营成本。

---

## 14. 对 `dwd_ord_order_qy_execution_record_cost_all_d` 的重点影响

### 14.1 可能受影响的业务字段

| 字段类型 | 可能受影响字段 | 原因 |
|---|---|---|
| 产品字段 | `material_id`、`base_product_id`、`product_code`、`item_product_id`、`product_name`、`spec` | 新旧产品编码体系变化，旧 `product_id/cm_id` 到新 `product_code` 需要桥接。 |
| 单位数量 | `quantity`、`standard_quantity`、`product_unit`、`standard_unit` | 旧系统混合单位，新 ERP 统一单位。 |
| 成本字段 | `total_price`、`exclude_tax_amount`、`unit_cost`、`total_cost` | 新字段中金额/单价含义变化，动态加权成本不能简单映射。 |
| 税率字段 | `input_tax_rate`、`sale_tax_rate`、`pur_tax`、`sale_tax` | decimal 到 varchar，格式可能变化。 |
| 批次字段 | `batch_no`、`make_no`、`batch_id`、`third_batch_no` | 字段名和语义变化。 |
| 唯一码字段 | `unique_code`、`serial_code`、`unique_serial_code` | 长度和字段来源变化。 |
| 单据字段 | `entry_exit_number`、`entry_exit_rowno`、`jackyun_out_no`、`centuryth_retail_no` | 新 ERP 明细行 UUID 机制变化。 |
| 门店字段 | `tenant_id`、`enterprise_id`、`enterprise_code`、`customer_code` | 新系统直接有 tenant/enterprise 字段，旧系统需 JOIN。 |
| 状态字段 | `status`、`deleted_at`、退款/撤回状态 | 新 ERP 软删除机制，成本表还需过滤撤回/退款。 |

### 14.2 最容易出错的 8 个点

1. 把 `upstream_cost_amount` 当成总金额使用。资料备注显示它可能是“上游出库成本未税单价”，需要乘数量。
2. 把旧 `business_type=3` 和新 `service_type=1` 当成同一个枚举值直接 UNION。
3. 把旧 `product_quantity` 与新 `assist_product_quantity` 直接 UNION。
4. 把旧产品 `product_id` 与新产品 `code/product_code` 直接等值关联。
5. 忽略 `deleted_at`，导致新 ERP 软删除数据进入成本。
6. 忽略 `price_change_time/wma_time`，导致动态成本追溯丢失。
7. 用 ERP 出库日期替代核销日期，导致经营毛利日口径错位。
8. 将负成本过滤掉，导致毛利率被“修正”成看起来正常但不符合财务真实逻辑。

---

## 15. 建议推进清单

### 第一阶段：血缘确认

- 在 DataWorks 拉取 `dwd_ord_order_qy_execution_record_cost_all_d` 的直接上游 SQL。
- 标出每个字段来自哪个上游表、哪个字段、经过什么计算。
- 对照本文 P0 字段组补齐字段级血缘。
- 对 `dwd_qy_sc_product_entry_exit_detail_all_d`、`dim_qy_sc_warehouse_product_info_all_d`、`dim_qy_product_ware_relation_all_d` 做同样处理。

### 第二阶段：新旧字段映射确认

- 与 ERP 研发确认 `tb_erp_entry_exit_detail` 的 `order_type` 枚举。
- 与 ERP 研发确认 `apply_type=CG/XS/XT/CT` 与旧 `approval_table/third_bill_code` 的对应。
- 与 ERP 研发确认 `upstream_cost_amount` 是单价还是金额。
- 与 ERP 研发确认 `product_standard_quantity`、`assist_product_quantity`、`standard_unit`、`product_assist_unit`、`assist_unit_count` 的关系。
- 与财务确认动态加权成本算法和负成本处理是否需要数仓完整复现。

### 第三阶段：模型重构

- 新增或改造统一清洗层，承接旧 ODS 与新 ERP ODS。
- 保留 `source_system/source_table/source_pk`，便于问题回溯。
- 新增产品桥接维表，解决旧 `product_id/cm_id/third_product_code` 到新 `product_code` 的转换。
- 成本表增加 `cost_calc_version` 和 `cost_source_system`，支持迁移期间并行对账。

### 第四阶段：对账验收

- 对比切换日前后 14 天的出入库数量、金额、成本。
- 对比核心毛利表 `dws_opt_qy_gross_margin_stats_all_d` 的门店 x 商品 x 天结果。
- 对比 `dm_opt_qy_sku_operation_finance_stats_d` 中核销收入、成本、毛利。
- 抽样追溯高值耗材唯一码，从入库、出库、核销到成本表全链路核对。

---

## 16. 仍待确认的问题

1. 资料中提到“6.30之后在新系统新数据”，需要确认准确切换日期和是否为 2026-06-30。
2. 新 ERP 66 张表的完整 ER 关系尚未全部落到本文，只基于已提供资料重点梳理了产品、企业、库存、出入库、批次和成本链路。
3. `tb_erp_entry_exit_detail.order_type` 的 1-8 枚举需要完整定义。
4. `apply_type=CG/XS/XT/CT` 的业务含义和旧审批表名映射需要研发确认。
5. 新 ERP 是否保留销售出库、采销、验收、门店入库之间的单据关联链路，需要补充 ER 图或 SQL。
6. `dwd_ord_order_qy_execution_record_cost_all_d` 当前 SQL 中成本计算逻辑尚未直接读取，本文基于血缘资料和业务背景推导，需要后续用 DataWorks SQL 校准。
7. 动态加权成本是否由 ERP 直接提供结果，还是仍由数仓复现，需要财务与研发共同确认。
8. 旧线历史数据是否冻结、是否继续修数、是否有回补窗口，需要明确，否则迁移后对历史毛利重跑会出现差异。

---

## 17. 给同事的快速阅读路径

如果只想快速理解业务：

1. 先看第 2 章，理解为什么单位、核销时差、动态成本会导致复杂。
2. 再看第 3 章，理解核心表上下游。
3. 然后看第 4、5 章，掌握出入库和产品字段映射。
4. 最后看第 14 章，重点关注 `dwd_ord_order_qy_execution_record_cost_all_d` 的影响字段和高风险点。

如果要开始动 DataWorks：

1. 先拉 `dwd_ord_order_qy_execution_record_cost_all_d` 的 SQL 和字段血缘。
2. 对照第 12 章的 P0 字段组逐个标注来源。
3. 对照第 13 章写对账 SQL。
4. 先不要改下游毛利表，先在新旧并行表里跑 7-14 天结果对比。
