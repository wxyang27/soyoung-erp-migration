# 世纪天宏 ERP 供应链 MySQL ER v6 业务与数据链路梳理

> 资料来源：`file:///C:/Users/Soyoung/Downloads/db_erp_er_v6.html`  
> ER 图版本：`db_erp ER 图 v6`  
> 系统口径：外部世纪天宏 ERP 供应链 MySQL ER 图，不是公司自研新 ERP 的目标库模型  
> 图内规模：66 张表、30 条显式关系、12 个业务模块  
> 输出日期：2026-06-17

---

## 1. 总体理解

`db_erp_er_v6.html` 展示的是外部世纪天宏 ERP 的供应链 MySQL ER 图，不是公司自研新 ERP 的目标库模型。本文对这份 ER 图的定位是：把世纪天宏现有供应链源系统的数据结构、业务闭环、关键单据链路和成本相关字段梳理清楚，作为后续迁移至公司自研系统、重构 DataWorks 数仓链路、校准核心成本表口径的源端依据。

因此，文中出现的 `tb_erp_*` 表，均优先理解为“世纪天宏 ERP 源端表”。如果后续自研 ERP 复用了相同或相近表名，需要在 DataWorks 血缘和 ODS 命名中额外标明 `source_system = shijitianhong_erp`、`source_system = self_erp` 等来源，避免把老源系统结构误判成目标系统结构。

这套 ER 图不是单纯的库存系统，而是一套覆盖“组织/权限/主数据/首营/采购/收货/入库/库存/销售出库/退货/审批/系统支撑”的完整供应链业务系统。

从 ER 图看，数据结构可以分成三层：

1. **基础主数据层**：企业、库房、产品、客户、供应商、用户/角色/权限、字典等。
2. **业务单据层**：采购申请、采购订单、收货单、入库单、销售出库单、其他出入库、退货申请、调拨订单等。
3. **库存与流水层**：库存余额、库存明细、锁库存凭证、统一出入库明细、出入库关联单据表。

最核心的数据链路可以概括为：

```text
企业/门店/库房/产品/供应商/客户主数据
  -> 采购申请
  -> 采购订单
  -> 收货单
  -> 入库单
  -> 库存明细/库存余额
  -> 销售出库/划扣/其他出库/退货
  -> 统一出入库明细 tb_erp_entry_exit_detail
  -> 数仓供应链 DWD / 成本表 / 毛利与经营分析
```

`tb_erp_entry_exit_detail` 是世纪天宏 ERP 中最接近数仓 DWD 出入库事实表的中心表。它将单据、产品、批次、唯一码、库存方向、数量、金额、税率、业务类型、门店、库房、供应商、客户、上游单据等信息汇总到一张统一明细中，因此后续重构数仓时，应优先围绕它还原旧链路事实口径，再映射到自研 ERP 的新链路，而不是直接把它理解成自研 ERP 的事实表设计。

---

## 2. 业务模块总览

ER 图中 66 张表分布在 12 个业务模块。

| 业务模块 | 表数 | 作用概览 |
|---|---:|---|
| 权限管理 | 8 | 管理 ERP 用户、角色、菜单、权限、企业用户关系、操作日志、数据范围。 |
| 企业管理 | 5 | 管理企业、企业集团、企业与集团关系、经营范围、库房。 |
| 产品管理 | 6 | 管理产品主数据、产品首营、产品库存配置、产品可见范围、生产批次。 |
| 客户管理 | 5 | 管理客户主体、客户地址、客户首营、客户版本、客户可见范围。 |
| 供应商管理 | 4 | 管理供应商主体、供应商首营、供应商版本、供应商可见范围。 |
| 采购流程 | 6 | 覆盖采购申请、请购明细、采购订单、采购明细、采购订单关联单据、外采价格。 |
| 收货入库 | 6 | 覆盖收货单、到货数据、到货明细、入库单、入库明细、收货关联单据。 |
| 库存管理 | 6 | 覆盖调拨、中心仓库存、库存明细、统一出入库流水、锁库存、出入库关联单据。 |
| 销售出库 | 6 | 覆盖销售出库单、销售出库明细、正式出库单、出库明细、其他出入库申请。 |
| 退货流程 | 2 | 覆盖退货申请主表和退货申请明细。 |
| 审批流程 | 3 | 管理审批类型、审批表单配置、审批同步日志。 |
| 系统支撑 | 9 | 字典、上传文件、下载中心、单据号序列、操作日志、敏感/解密日志、密钥等。 |

---

## 3. 66 张表模块地图

### 3.1 权限管理

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_admin_log` | ERP 操作日志表 | 记录用户对模块、菜单、对象主键的增删改查、上传下载等操作。 |
| `tb_erp_admin_menu` | ERP 菜单 | 菜单树结构，承接权限按钮与页面。 |
| `tb_erp_admin_permission` | ERP 权限 | 权限 key、权限名称、API 清单。 |
| `tb_erp_admin_role` | ERP 角色 | 企业维度的角色定义。 |
| `tb_erp_admin_role_data_scope` | 角色数据范围 | 控制角色可见企业、企业组或全局范围。 |
| `tb_erp_admin_role_permission` | 角色权限关联 | 将角色、菜单、权限绑定起来。 |
| `tb_erp_admin_user` | 用户 | ERP 用户基础信息，含手机号、邮箱、新氧 UID、飞书用户 ID、在职状态等。 |
| `tb_erp_admin_user_enterprise` | 企业用户 | 用户与企业关系，记录用户在企业下拥有的角色 IDs。 |

权限管理对数仓供应链事实分析通常不是主事实来源，但它能解释“谁创建/提交/审核/操作了某张单据”。如果后续要做流程效率、操作审计、异常追责，需要把单据表中的 `created_by`、`updated_by`、`applicant_fs_user_id`、`approval_feishu_id` 与用户/角色体系打通。

### 3.2 企业管理

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_business_scope` | 经营范围表 | 支持 2002/2017 经营范围等资质范围维护。 |
| `tb_erp_enterprise` | 企业信息基础数据表 | 供应链组织主体，包含企业 code、三方唯一标识、机构名称、机构类型、门店 ID 等。 |
| `tb_erp_enterprise_group` | 企业集团 | 企业分组。 |
| `tb_erp_enterprise_group_relation` | 企业集团关系 | 企业与企业组的关系。 |
| `tb_erp_store` | 仓库 | 库房主数据，包含仓库 code、三方唯一标识、库房类型、所属企业、启停状态。 |

企业管理是所有单据的人货场基础。几乎所有核心单据都会出现以下字段：

- `tenant_id`：连锁门店 ID。
- `enterprise_id` / `enterprise_code` / `enterprise_name`：ERP 企业组织。
- `store_code` / `store_name`：库房。
- `third_unique_code`：世纪天宏 ERP 中保留的三方/外部唯一标识。迁移到自研 ERP 或数仓 ODS 后，应保留该字段作为源端追溯键，不能被目标系统新编码覆盖。

### 3.3 产品管理

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_product` | 产品基础表 | 产品主数据，统一产品编码、规格、单位、税率、追溯方式、耗材类型、初始价格等。 |
| `tb_erp_product_first_business` | 产品首营表 | 产品注册证、储运、生产许可、资质、首营资料。 |
| `tb_erp_product_first_business_version` | 产品首营版本表 | 产品首营历史版本，支持证照更新追溯。 |
| `tb_erp_product_inventory` | 产品库存表 | 产品在门店/企业/库房维度的库存余额、可用量、占用量、成本金额。 |
| `tb_erp_product_scope_relation` | 产品首营可见企业范围关联表 | 控制产品在哪些企业/门店可见、可采购或可经营。 |
| `tb_erp_production_batch` | 生产批次表 | 产品批号、生产日期等批次基础信息。 |

产品管理直接决定数仓中“产品 ID 怎么统一、单位怎么统一、成本怎么计算、批次怎么追溯”。核心字段包括：

- `tb_erp_product.code`：世纪天宏 ERP 内部产品编码，是该 ER 图源端产品主键口径之一。
- `third_unique_code`：世纪天宏 ERP 中保留的三方/外部唯一标识，迁移到自研 ERP 时应作为历史映射键保留；若目标系统另有新产品编码，需要维护源端 `code`、`third_unique_code` 与目标产品编码的映射关系。
- `product_unit`：采购单位。
- `product_assist_unit`：辅助单位。
- `assist_unit_count`：换算量。
- `is_scan_trace_code`：出库动作依赖字段，1扫追溯码、2扫 UDI、3扫序列号、4批号。
- `consumable_type`：HIVE 产品类型，区分高值耗材、针剂、低值耗材、药品、礼品等。
- `pur_tax` / `sale_tax`：进项/销项税率。
- `pur_price` / `sale_price` / `retail_price`：初始进价、初始销价、零售价。

### 3.4 客户管理

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_customer` | 客户 | ERP 客户主体，支持客户 code、外部唯一标识、对应组织 code、客户类型等。 |
| `tb_erp_customer_address` | 客户收货地址管理列表 | 采购、销售、调拨、收货所需地址。 |
| `tb_erp_customer_first_business` | 客户首营表 | 客户资质、证照、经营范围。 |
| `tb_erp_customer_first_business_version` | 客户首营版本表 | 客户首营历史版本。 |
| `tb_erp_customer_scope_relation` | 客户首营可见企业范围关联表 | 控制客户对企业/门店的可见范围。 |

客户管理在供应链中不是 C 端消费者概念，而是 B 端业务对象，例如销售出库、调拨入库、客户地址、客户资质。出库单据中常见：

- `customer_code`
- `customer_name`
- `customer_type`
- `custom_code`
- `third_customer_code`
- `third_customer_address_code`

这些字段用于确认“货物出给谁”，并区分内部客户、外部客户、门店、经营公司等。

### 3.5 供应商管理

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_vendor` | 供应商表 | 供应商主体，包含供应商 code、外部唯一标识、对应组织 code、联系人、税率等。 |
| `tb_erp_vendor_first_business` | 供应商首营表 | 供应商证照、许可、授权书、质保协议、经营范围。 |
| `tb_erp_vendor_first_business_version` | 供应商首营版本 | 供应商首营历史版本。 |
| `tb_erp_vendor_scope_relation` | 供应商首营可见企业范围关联表 | 控制供应商可被哪些企业/门店关联和使用。 |

供应商管理对采购、入库、退货和成本非常关键。常见字段：

- `vendor_code`
- `vendor_name`
- `vendor_type`
- `tax_rate`
- `corresponding_enterprise_code`
- `third_unique_code`
- `third_vendor_store_code`

内采场景下，供应商可能对应内部企业组织；外采场景下，供应商是外部生产或经营企业。这个差异会影响采购订单、收货单、入库单和成本口径。

### 3.6 采购流程

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_apply_order` | 采购申请单 | 门店/企业发起采购需求，含审批信息。 |
| `tb_erp_apply_order_detail` | 请购单明细表 | 申请单下的产品明细、申请数量、单位、转单状态。 |
| `tb_erp_external_procurement_price` | 外采价格表 | 外采价格来源，用于采购价格参考。 |
| `tb_erp_purchase_order` | 采购订单表 | 采购主单，承接供应商、客户、门店、交易类型、审批、入库状态。 |
| `tb_erp_purchase_order_detail` | 采购单明细 | 采购产品明细，包含数量、单价、总金额、批次、唯一码、单位。 |
| `tb_erp_purchase_order_relation` | 采购订单关联单据表 | 采购单与其他单据/三方单据的关联桥。 |

采购流程是“需求 -> 订单”的链路。ER 图显式关系：

```text
tb_erp_apply_order_detail.apply_order_code -> tb_erp_apply_order.code
tb_erp_apply_order_detail.product_code -> tb_erp_product.code
tb_erp_purchase_order_detail.purchase_order_code -> tb_erp_purchase_order.code
tb_erp_purchase_order_relation.purchase_order_code -> tb_erp_purchase_order.code
```

虽然 ER 图没有直接画出 `apply_order_detail.apply_po_code -> apply_order.code` 或 `purchase_order_detail.apply_po_code -> apply_order.code` 的关系，但字段注释显示采购明细会记录来源申请单和申请明细：

- `purchase_order_detail.apply_rowno`：采购申请明细单的 id。
- `purchase_order_detail.apply_po_code`：采购申请单编码。
- `purchase_order_detail.purchase_order_code`：采购订单编码。

因此实际业务链路应理解为：

```text
采购申请单 tb_erp_apply_order
  -> 请购明细 tb_erp_apply_order_detail
  -> 采购订单 tb_erp_purchase_order
  -> 采购明细 tb_erp_purchase_order_detail
```

### 3.7 收货入库

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_receipt_order` | 收货单 | 收货主单，包含采购订单、供应商、门店、仓库、到货状态。 |
| `tb_erp_receipt_order_data` | 到货单数据表 | 到货数据明细或外部回传数据。 |
| `tb_erp_receipt_order_detail` | 到货单明细表 | 到货产品明细，包含批次、序列号、UDI、追溯码、到货数量、含税金额。 |
| `tb_erp_receipt_order_relation` | 入到货单关联单据表 | 收货单与其他单据/三方单据的关联桥。 |
| `tb_erp_stock_in_doc` | 入库单 | 正式入库主单，承接收货订单和采购订单。 |
| `tb_erp_stock_in_doc_item` | 入库单明细 | 入库产品明细，形成库存增加和入库成本来源。 |

显式 ER 关系：

```text
tb_erp_receipt_order_detail.receipt_order_code -> tb_erp_receipt_order.code
tb_erp_receipt_order_data.receipt_order_code -> tb_erp_receipt_order.code
tb_erp_receipt_order_relation.receipt_order_code -> tb_erp_receipt_order.code
tb_erp_stock_in_doc.receipt_order_code -> tb_erp_receipt_order.code
tb_erp_stock_in_doc_item.stock_in_doc_code -> tb_erp_stock_in_doc.code
```

收货入库链路可理解为：

```text
采购订单
  -> 收货单 tb_erp_receipt_order
  -> 到货明细 tb_erp_receipt_order_detail
  -> 入库单 tb_erp_stock_in_doc
  -> 入库明细 tb_erp_stock_in_doc_item
  -> 库存明细 tb_erp_inventory_detail
  -> 统一出入库明细 tb_erp_entry_exit_detail
```

入库明细中值得重点关注：

- `quantity`：数量。
- `receipt_qty`：到货数量。
- `product_unit`：主计量单位。
- `product_assist_unit`：辅助单位。
- `assist_quantity`：辅助单位数量。
- `tax_unit_price`：销售含税单价。
- `unit_price`：销售无税单价。
- `total_tax_amount`：合计金额含税。
- `total_amount`：合计金额不含税。
- `batch_no` / `third_batch_no` / `unique_serial_code` / `udi_code` / `trace_code`：批次与追溯字段。

### 3.8 库存管理

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_allot_order` | 调拨订单主表 | 门店/库房间调拨，含调出/调入门店、库房、客户地址、采购订单号。 |
| `tb_erp_center_inventory_qty` | 中心仓库库存 | 中心仓库存余额，按企业、库房、产品统计总量和可用量。 |
| `tb_erp_entry_exit_detail` | 库存明细主库存表 | 统一出入库流水明细，是数仓出入库事实核心来源。 |
| `tb_erp_entry_exit_relation` | 出入库关联单据表 | 将统一出入库流水与业务单据、三方单据、行号关联。 |
| `tb_erp_inventory_detail` | 库存明细主库存表 | 库存余额明细，按产品、批次、唯一码、入库单行保留库存数量和成本。 |
| `tb_erp_lock_inventory_voucher` | 锁库存凭证表 | 记录库存明细被某业务单据锁定和释放的凭证。 |

库存管理是从业务单据到库存结果的落点。它可以拆成三个层次：

1. **库存余额**：`tb_erp_product_inventory`、`tb_erp_center_inventory_qty`。
2. **库存明细**：`tb_erp_inventory_detail`，包含批次、唯一码、UDI、追溯码、数量、成本、入库来源。
3. **出入库流水**：`tb_erp_entry_exit_detail`，记录每次入/出动作和金额。

`tb_erp_inventory_detail` 的核心字段：

- `tenant_id`、`enterprise_code`、`store_code`：库存归属。
- `product_code`、`product_name`、`product_spec`：产品。
- `vendor_code`、`vendor_name`：供应商。
- `batch_no`、`third_batch_no`、`unique_serial_code`、`udi_code`、`trace_code`：追溯。
- `total_quantity`、`available_quantity`、`occupied_quantity`：采购单位数量。
- `assist_total_quantity`、`assist_available_quantity`、`assist_occupied_quantity`：辅助单位数量。
- `unit_tax_cost`、`total_tax_amount`：库存成本。
- `stock_in_doc_code`、`stock_in_doc_rowno`：入库来源。
- `order_type`：库存来源单据类型，包括采购入库、采退出库、其他出库、其他入库、划扣出库、撤销划扣入库、进价调整、期初采购入库。

`tb_erp_lock_inventory_voucher` 通过 `inventory_detail_uniq_id` 锁定库存明细，并记录关联单据类型和单据号。销售出库、退货、其他出库等需要先锁库存再扣减。

### 3.9 销售出库

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_sale_out_order` | 销售出库单 | 上游销售出库主单，包含三方出库单号、销售订单、采购订单、门店、库房、客户。 |
| `tb_erp_sale_out_order_detail` | 销售出库单明细表 | 销售出库产品明细，包含出库数量、销售金额、成本金额、批次追溯。 |
| `tb_erp_stock_out_doc` | 出库单 | ERP 正式出库主单，包含采退出库、其他出库、划扣出库。 |
| `tb_erp_stock_out_doc_item` | 出库单明细 | ERP 正式出库明细，记录扣减数量、批号、原入库单、FIFO 库存明细。 |
| `tb_erp_stock_other_apply_doc` | 其他出入库申请主表 | 其他入库/出库申请，例如非采购/销售主流程的库存调整。 |
| `tb_erp_stock_other_apply_doc_item` | 其他出入库申请明细表 | 其他出入库产品明细。 |

显式 ER 关系：

```text
tb_erp_sale_out_order_detail.sale_out_order_code -> tb_erp_sale_out_order.code
tb_erp_stock_out_doc.sale_out_order_code -> tb_erp_sale_out_order.code
tb_erp_stock_out_doc_item.stock_out_doc_code -> tb_erp_stock_out_doc.code
tb_erp_stock_other_apply_doc_item.apply_doc_code -> tb_erp_stock_other_apply_doc.code
```

销售出库链路：

```text
销售出库单 tb_erp_sale_out_order
  -> 销售出库明细 tb_erp_sale_out_order_detail
  -> 出库单 tb_erp_stock_out_doc
  -> 出库单明细 tb_erp_stock_out_doc_item
  -> 库存明细扣减 tb_erp_inventory_detail
  -> 统一出入库流水 tb_erp_entry_exit_detail
```

`tb_erp_stock_out_doc.type` 是出库分析的关键枚举：

| type | 含义 |
|---:|---|
| 2 | 采退出库 |
| 3 | 其他出库 |
| 5 | 划扣出库 |

其中 `type=5` 划扣出库与医美履约/核销成本最相关。`tb_erp_stock_out_doc.deduct_code` 是连锁划扣单号，`tb_erp_stock_out_doc_item.deduct_detail_rowno` 是划扣明细行号。后续对接 `dwd_ord_order_qy_execution_record_cost_all_d` 时，这两个字段很可能是从 ERP 出库明细关联核销执行记录的关键线索。

### 3.10 退货流程

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_stock_return_doc` | 退货申请主表 | 采退/其他退货/划扣出库退货申请，含审批、门店、库房、供应商、退货原因。 |
| `tb_erp_stock_return_doc_item` | 退货申请明细表 | 退货产品明细，含数量、批号、原入库单、原采购单、FIFO 库存明细。 |

显式 ER 关系：

```text
tb_erp_stock_return_doc_item.return_doc_code -> tb_erp_stock_return_doc.code
```

退货表特别强调来源追溯：

- `original_stock_in_doc_code`
- `original_stock_in_rowno`
- `original_purchase_order_code`
- `original_purchase_order_rowno`
- `inventory_detail_uniq_id`

这意味着退货不是只按产品和数量扣减，而是要回到原入库批次、原采购订单、原库存明细，支持先进先出和成本追溯。

### 3.11 审批流程

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_approval_form_setting` | 审批控件配置表 | 配置审批表单字段。 |
| `tb_erp_approval_syn_api_log` | 审批同步记录表 | 记录与飞书审批同步结果。 |
| `tb_erp_approval_type` | 审批类型配置表 | 定义审批类型与飞书审批 code。 |

审批字段广泛存在于采购申请、采购订单、入库单、其他出入库申请、退货申请等主表：

- `approval_instance_code`
- `approval_node_name`
- `approval_feishu_id`
- `approval_status`
- `approval_submit_at`
- `approval_pass_at`

数据分析时需要区分“ERP 单据状态”和“飞书审批状态”：

- ERP 单据状态通常用于判断业务是否生效、取消、作废、出库完成。
- 飞书审批状态用于判断流程是否审核中、通过、驳回、撤回。

### 3.12 系统支撑

| 表名 | 说明 | 关键作用 |
|---|---|---|
| `tb_erp_dict` | ERP 字典表 | 维护枚举字典。 |
| `tb_erp_download_center` | 下载中心任务表 | 异步下载任务。 |
| `tb_erp_mask_decode_log` | 解密数据查看日志表 | 敏感数据解密审计。 |
| `tb_erp_order_code_sequence` | ERP 单据号日流水序列表 | 生成业务单据号。 |
| `tb_erp_order_operation_log` | 订单操作日志表 | 单据操作日志。 |
| `tb_erp_secret_key` | 密钥表 | 敏感字段加解密。 |
| `tb_erp_sensitive_log` | 掩码操作日记 | 敏感字段操作日志。 |
| `tb_erp_upload_file` | 上传文件表 | 单据附件、随行单、质检报告、飞书审批文件。 |
| `tb_mask_decode_log` | 解密数据查看日志表 | 另一套解密日志。 |

`tb_erp_upload_file.doc_type` 和 `tb_erp_order_operation_log.document_type` 都使用类似单据类型编码：

| 编码 | 含义 |
|---|---|
| `CGS` | 采购申请单 |
| `CG` | 采购订单 |
| `XS` | 销售订单 |
| `XSCK` | 销售出库单 |
| `CGR` | 采购入库单 |
| `CT` | 采退申请单 |
| `SH` | 收货单 |
| `CTC` | 采退出库 |
| `DB` | 调拨出库 |

这些编码建议在数仓中沉淀为统一单据类型维表，不要散落在 SQL CASE WHEN 中。

---

## 4. ER 图显式关系梳理

ER 图显式画出了 30 条关系。它们大多是 `code` 或 `id` 级别的主从关系。

| 来源字段 | 目标字段 | 业务含义 |
|---|---|---|
| `tb_erp_admin_role.enterprise_id` | `tb_erp_enterprise.id` | 角色归属企业。 |
| `tb_erp_admin_role_data_scope.role_id` | `tb_erp_admin_role.id` | 角色数据范围。 |
| `tb_erp_admin_role_permission.enterprise_id` | `tb_erp_enterprise.id` | 企业维度角色权限。 |
| `tb_erp_admin_user_enterprise.enterprise_id` | `tb_erp_enterprise.id` | 用户归属企业。 |
| `tb_erp_enterprise_group_relation.enterprise_id` | `tb_erp_enterprise.id` | 企业加入企业组。 |
| `tb_erp_enterprise_group_relation.group_id` | `tb_erp_enterprise_group.id` | 企业组关系。 |
| `tb_erp_apply_order_detail.apply_order_code` | `tb_erp_apply_order.code` | 请购明细归属采购申请。 |
| `tb_erp_apply_order_detail.product_code` | `tb_erp_product.code` | 请购产品。 |
| `tb_erp_purchase_order_detail.purchase_order_code` | `tb_erp_purchase_order.code` | 采购明细归属采购订单。 |
| `tb_erp_purchase_order_relation.purchase_order_code` | `tb_erp_purchase_order.code` | 采购订单关联其他单据。 |
| `tb_erp_receipt_order_detail.receipt_order_code` | `tb_erp_receipt_order.code` | 收货明细归属收货单。 |
| `tb_erp_receipt_order_data.receipt_order_code` | `tb_erp_receipt_order.code` | 到货数据归属收货单。 |
| `tb_erp_receipt_order_relation.receipt_order_code` | `tb_erp_receipt_order.code` | 收货单关联其他单据。 |
| `tb_erp_stock_in_doc_item.stock_in_doc_code` | `tb_erp_stock_in_doc.code` | 入库明细归属入库单。 |
| `tb_erp_stock_in_doc.receipt_order_code` | `tb_erp_receipt_order.code` | 入库单来源收货单。 |
| `tb_erp_center_inventory_qty.product_code` | `tb_erp_product.code` | 中心仓库存归属产品。 |
| `tb_erp_inventory_detail.product_code` | `tb_erp_product.code` | 库存明细归属产品。 |
| `tb_erp_entry_exit_detail.product_code` | `tb_erp_product.code` | 出入库流水归属产品。 |
| `tb_erp_allot_order.vendor_code` | `tb_erp_vendor.code` | 调拨订单关联供应商。 |
| `tb_erp_sale_out_order_detail.sale_out_order_code` | `tb_erp_sale_out_order.code` | 销售出库明细归属销售出库单。 |
| `tb_erp_stock_out_doc_item.stock_out_doc_code` | `tb_erp_stock_out_doc.code` | 出库明细归属出库单。 |
| `tb_erp_stock_out_doc.sale_out_order_code` | `tb_erp_sale_out_order.code` | 出库单来源销售出库单。 |
| `tb_erp_stock_other_apply_doc_item.apply_doc_code` | `tb_erp_stock_other_apply_doc.code` | 其他出入库明细归属申请单。 |
| `tb_erp_stock_return_doc_item.return_doc_code` | `tb_erp_stock_return_doc.code` | 退货明细归属退货申请。 |
| `tb_erp_customer_address.customer_code` | `tb_erp_customer.code` | 客户地址归属客户。 |
| `tb_erp_customer_first_business.customer_code` | `tb_erp_customer.code` | 客户首营归属客户。 |
| `tb_erp_vendor_first_business.vendor_code` | `tb_erp_vendor.code` | 供应商首营归属供应商。 |
| `tb_erp_product_first_business.product_code` | `tb_erp_product.code` | 产品首营归属产品。 |
| `tb_erp_product_inventory.product_code` | `tb_erp_product.code` | 产品库存归属产品。 |
| `tb_erp_production_batch.product_code` | `tb_erp_product.code` | 生产批次归属产品。 |

需要注意：ER 图只画了 30 条显式关系，但业务上还有大量隐式关系。例如：

- `tb_erp_purchase_order_detail.apply_po_code` 可追到 `tb_erp_apply_order.code`。
- `tb_erp_receipt_order.purchase_order_code` 可追到 `tb_erp_purchase_order.code`。
- `tb_erp_stock_in_doc.purchase_order_code` 可追到采购订单。
- `tb_erp_stock_out_doc_item.inventory_detail_uniq_id` 可追到库存明细。
- `tb_erp_entry_exit_detail.entry_exit_rowno` 可追到出入库明细唯一行。
- 各 `relation` 表通过 `document_type/document_code/rowno/third_document_code` 承接多态单据关系。

这些隐式关系在 DataWorks 血缘中需要通过 SQL JOIN、字段注释和业务规则补齐，不能只依赖 ER 图的 30 条线。

---

## 5. 端到端业务链路

### 5.1 采购申请到采购订单

```text
tb_erp_apply_order
  -> tb_erp_apply_order_detail
  -> tb_erp_purchase_order
  -> tb_erp_purchase_order_detail
  -> tb_erp_purchase_order_relation
```

业务含义：

1. 门店或企业提出采购申请，形成 `tb_erp_apply_order`。
2. 每个申请单下有多个产品明细，记录在 `tb_erp_apply_order_detail`。
3. 申请明细转成采购订单，采购订单主表为 `tb_erp_purchase_order`。
4. 采购订单明细为 `tb_erp_purchase_order_detail`。
5. `tb_erp_purchase_order_relation` 记录采购订单与其他单据或三方单据的关系。

核心字段：

| 阶段 | 主表/明细 | 关键字段 |
|---|---|---|
| 采购申请 | `apply_order` | `code`、`tenant_id`、`enterprise_code`、`store_code`、`status`、`approval_status` |
| 请购明细 | `apply_order_detail` | `apply_order_code`、`product_code`、`apply_qty`、`product_unit`、`transfer_status` |
| 采购订单 | `purchase_order` | `code`、`vendor_code`、`customer_code`、`deal_type`、`service_type`、`inbound_status` |
| 采购明细 | `purchase_order_detail` | `purchase_order_code`、`apply_po_code`、`apply_rowno`、`product_code`、`purchase_qty`、`unit_price`、`total_amount` |

数仓建模要点：

- 一张采购订单可能来自多个申请或多个申请明细，不能只按主单一对一理解。
- `apply_qty` 是需求数量，`purchase_qty` 是实际采购数量，后续入库数量还会再变化。
- 采购明细中已经保留产品快照、批次、税率、单位和换算字段，可作为采购事实的基础。

### 5.2 采购订单到收货入库

```text
tb_erp_purchase_order
  -> tb_erp_receipt_order
  -> tb_erp_receipt_order_detail
  -> tb_erp_stock_in_doc
  -> tb_erp_stock_in_doc_item
  -> tb_erp_inventory_detail
  -> tb_erp_entry_exit_detail
```

业务含义：

1. 采购订单执行后生成收货单。
2. 收货单明细记录实际到货产品、批次、序列号、到货数量、含税成本等。
3. 收货确认后生成入库单。
4. 入库单明细落到库存，形成库存明细。
5. 最终在统一出入库流水中形成入库记录。

核心字段：

| 阶段 | 表 | 关键字段 |
|---|---|---|
| 收货主单 | `receipt_order` | `code`、`purchase_order_code`、`receipt_enterprise_code`、`tenant_id`、`store_code`、`vendor_code`、`status` |
| 到货明细 | `receipt_order_detail` | `receipt_order_code`、`purchase_order_code`、`product_code`、`receipt_qty`、`tax_unit_price`、`total_tax_amount`、`batch_no`、`unique_serial_code` |
| 入库主单 | `stock_in_doc` | `code`、`type`、`receipt_order_code`、`purchase_order_code`、`stock_in_enterprise_code`、`store_code`、`status` |
| 入库明细 | `stock_in_doc_item` | `doc_code`、`receipt_rowno`、`purchase_order_rowno`、`product_code`、`quantity`、`unit_price`、`total_amount`、`batch_no`、`unique_serial_code` |
| 库存明细 | `inventory_detail` | `stock_in_doc_code`、`stock_in_doc_rowno`、`product_code`、`total_quantity`、`available_quantity`、`unit_tax_cost` |

入库单类型 `tb_erp_stock_in_doc.type`：

| type | 含义 |
|---:|---|
| 1 | 内采购入库 |
| 2 | 外采购入库 |
| 5 | 调拨-采购入库 |
| 8 | 其他入库 |
| 10 | 撤销划扣入库 |
| 11 | 进价调整 |
| 12 | 期初采购入库单 |

这组枚举非常重要，因为它直接影响库存增加原因和成本变化原因。特别是 `11 进价调整`，它可能导致历史动态成本重算或库存成本追溯。

### 5.3 库存余额与库存明细

```text
tb_erp_product_inventory
tb_erp_center_inventory_qty
tb_erp_inventory_detail
tb_erp_lock_inventory_voucher
```

库存余额有两套视角：

1. `tb_erp_product_inventory`：门店/企业/库房/产品层面的库存余额，含采购单位和辅助单位。
2. `tb_erp_center_inventory_qty`：中心仓库库存，含企业编码、三方企业编码、库房、三方库房、产品、三方产品编码、库存数量和可用数量。

库存明细 `tb_erp_inventory_detail` 是更细粒度的库存底账，按批次/唯一码/入库单行保留：

- `total_quantity`：库存总量，采购单位。
- `available_quantity`：可用库存。
- `occupied_quantity`：占用库存/锁定库存。
- `assist_total_quantity`：辅助单位库存总量。
- `unit_tax_cost`：标准单位库存成本。
- `total_tax_amount`：库存成本总金额。
- `stock_in_doc_code`、`stock_in_doc_rowno`：入库来源。
- `stock_out_method`：出库方式。
- `order_type`：库存对应单据类型。

锁库存凭证 `tb_erp_lock_inventory_voucher` 将库存明细与待处理业务单据连接起来：

```text
tb_erp_lock_inventory_voucher.inventory_detail_uniq_id
  -> tb_erp_inventory_detail.uniq_id
```

虽然 ER 图没有显式画这条线，但字段注释已经说明它是库存锁定的核心关联。

### 5.4 销售出库与划扣出库

```text
tb_erp_sale_out_order
  -> tb_erp_sale_out_order_detail
  -> tb_erp_stock_out_doc
  -> tb_erp_stock_out_doc_item
  -> tb_erp_inventory_detail
  -> tb_erp_entry_exit_detail
```

销售出库单 `tb_erp_sale_out_order` 保留三方销售出库信息：

- `third_stockout_no`：销售出库单号。
- `stockout_date`：出库时间。
- `sale_code`：销售订单编码。
- `purchase_order_code`：采购订单编码。
- `service_type`：业务类别，1销售经营，2连锁门店。
- `bill_custom_type`：客户类型，1代理，2直营，3连锁。
- `custom_code`：客户编码字段。结合本 ER 图口径，应先按世纪天宏 ERP 源端客户编码理解；如果后续与自研客户主数据打通，需要确认它是否已被映射为公司侧客户编码。

销售出库明细 `tb_erp_sale_out_order_detail` 保留出库数量、销售金额与成本金额：

- `stockout_qty`：出库数量。
- `tax_sale_unit_price`：销售含税单价。
- `total_tax_sale_amount`：销售含税金额。
- `tax_unit_price`：成本含税单价。
- `total_tax_amount`：成本含税金额。
- `batch_no`、`unique_serial_code`、`udi_code`、`trace_code`：追溯信息。

正式出库单 `tb_erp_stock_out_doc` 将出库业务类型统一：

| type | 含义 | 数仓解释 |
|---:|---|---|
| 2 | 采退出库 | 采购退货，通常减少库存并冲回采购链路。 |
| 3 | 其他出库 | 盘亏、报损、借用等非标准销售/采退出库。 |
| 5 | 划扣出库 | 医美履约消耗，直接影响核销成本和毛利。 |

出库明细 `tb_erp_stock_out_doc_item` 有几个对数仓非常关键的字段：

- `deduct_detail_rowno`：划扣明细行号。
- `inventory_detail_rowno`：库存明细 uniq_id。
- `inventory_detail_uniq_id`：关联 `tb_erp_inventory_detail.uniq_id`，先进先出匹配后填充。
- `original_stock_in_doc_code` / `original_stock_in_rowno`：原入库单号和行号。
- `original_purchase_order_code` / `original_purchase_order_rowno`：原采购订单号和行号。
- `quantity` / `assist_quantity`：出库数量，分别是采购单位和辅助单位。
- `tax_unit_price` / `unit_price` / `total_tax_amount` / `total_amount`：金额与成本口径。

这说明世纪天宏 ERP 源端已经在出库明细中保留了“本次出库消耗了哪一条库存明细、追溯到哪一张原入库单、原采购单”的链路。数仓成本表在重构旧链路或做迁移校验时，应优先使用这类字段，而不是只靠产品和时间模糊匹配；迁移到自研 ERP 后，也应要求目标链路保留同等粒度的库存明细追溯能力。

### 5.5 其他出入库

```text
tb_erp_stock_other_apply_doc
  -> tb_erp_stock_other_apply_doc_item
  -> 入库单或出库单
  -> tb_erp_entry_exit_detail
```

其他出入库申请用于非标准采购/销售/采退流程的库存变动。主表 `biz_type` 表示：

| biz_type | 含义 |
|---:|---|
| 1 | 入库 |
| 2 | 出库 |

明细表同样保留：

- `product_code`
- `batch_no`
- `quantity`
- `assist_quantity`
- `original_stock_in_doc_code`
- `inventory_detail_uniq_id`
- `tax_unit_price`
- `unit_price`
- `total_tax_amount`
- `total_amount`
- `review_status`

这类单据会影响库存和成本，但不一定来自标准采购或销售。因此进入数仓时需要有单据类型标识，避免和销售出库/划扣出库混淆。

### 5.6 退货流程

```text
tb_erp_stock_return_doc
  -> tb_erp_stock_return_doc_item
  -> 采退出库/退货出库
  -> tb_erp_entry_exit_detail
```

退货申请主表中有：

- `code`：退货申请单号，CT 前缀。
- `exit_code`：退货出库单号，CTC 前缀，审批通过后生成。
- `deal_type`：1内采退，2外采退。
- `type`：2采退出库，3其他出库，5划扣出库。
- `return_reason_code`：退回原因。
- `allocate_code`：调拨单编码。
- `warehouse_return_code`：仓库销退单号，世纪天宏回传。
- `warehouse_sale_plan_code`：仓库销售计划单号，世纪天宏回传。

退货明细中保留的 `original_*` 字段可追溯到原入库/原采购：

```text
original_stock_in_doc_code
original_stock_in_rowno
original_purchase_order_code
original_purchase_order_rowno
inventory_detail_uniq_id
```

因此退货不是简单负数出库，而是带来源批次和成本回溯的库存动作。

### 5.7 统一出入库流水

`tb_erp_entry_exit_detail` 是本 ER 图中最重要的“统一事实表”。它的字段覆盖范围非常完整：

| 字段组 | 典型字段 | 含义 |
|---|---|---|
| 唯一键 | `id`、`uniq_id`、`entry_exit_number`、`entry_exit_rowno` | 自增 ID、UUID、单据号、明细行号。 |
| 出入方向 | `in_out` | 1入，2出。 |
| 业务类型 | `deal_type`、`service_type`、`apply_type`、`order_type` | 内采/外采、连锁/代理、申请类型、单据类型。 |
| 来源单据 | `approval_code`、`sale_code`、`sale_out_code`、`receipt_order_code`、`purchase_order_code` | 审批、销售、出库、收货、采购来源。 |
| 组织仓库 | `tenant_id`、`enterprise_id`、`enterprise_code`、`store_code`、`store_name` | 人货场中的“场”。 |
| 产品 | `product_code`、`product_name`、`product_spec`、`product_big_type`、`consumable_type` | 产品及分类。 |
| 供应商/客户 | `vendor_code`、`vendor_name`、`customer_code`、`customer_name`、`customer_type` | 入库供应商、出库客户。 |
| 批次追溯 | `third_batch_no`、`batch_no`、`production_date`、`expiration_date`、`unique_serial_code`、`udi_code`、`trace_code`、`sy_code` | 批次、唯一码、UDI、追溯码、效期。 |
| 单位数量 | `standard_unit`、`assist_unit`、`assist_unit_quantity`、`assist_product_quantity`、`product_standard_quantity` | 采购单位/辅助单位/换算量/出入库数量。 |
| 采购/出入库金额 | `tax_product_unit_price`、`product_unit_price`、`tax_product_total_price`、`product_total_price` | 出入库含税/未税单价和总价。 |
| 上游销售与成本 | `upstream_tax_sale_unit_price`、`upstream_sale_unit_price`、`upstream_tax_cost_amount`、`upstream_cost_amount` | 上游销售单价和上游成本单价。 |
| 销售金额 | `tax_sale_unit_price`、`sale_unit_price`、`total_tax_sale_amount`、`total_sale_amount` | 销售含税/未税单价和金额。 |
| 物流验收 | `express_number`、`receipt_sign_date`、`confirm_receipt_at`、`logistics_status` | 物流和确收。 |
| 申请审批 | `apply_reason`、`hive_apply_desc`、`hive_serial_no`、`hive_apply_no`、`apply_at`、`applicant_name`、`apply_department` | 申请信息。 |
| 划扣状态 | `deduct_status` | 1未撤销，2撤销。 |

`order_type` 是统一出入库明细最重要的口径字段之一：

| order_type | 含义 |
|---:|---|
| 1 | 采购入库 |
| 2 | 采退出库 |
| 3 | 其他出库 |
| 4 | 其他入库 |
| 5 | 划扣出库 |
| 6 | 撤销划扣入库 |
| 7 | 进价调整 |
| 8 | 期初采购入库单 |

这张表建议作为数仓 `dwd_qy_sc_product_entry_exit_detail_all_d` 的主要新来源。

---

## 6. 关键主键与关联键

### 6.1 统一编码规则

ER 图显示，世纪天宏 ERP 大量业务表以 `code` 作为业务唯一编码，而不是只依赖自增 `id`。数仓建模应区分：

| 字段 | 用途 |
|---|---|
| `id` | MySQL 自增主键，适合表内定位，不一定适合作为跨系统业务键。 |
| `code` | 业务单据/主体编码，采购单、收货单、产品、客户、供应商、企业、仓库均大量使用。 |
| `uniq_id` | UUID v7 唯一 ID，常见于明细行或库存流水行，适合作为明细稳定键。 |
| `rowno` / `*_rowno` | 业务明细行号，用于关联单据明细、三方明细和库存明细。 |
| `third_unique_code` | 世纪天宏 ERP 中保留的三方/外部唯一标识。迁移后应作为源端追溯键保留。 |
| `third_*_code` | 三方单据、三方产品、三方企业、三方库房、三方客户等回传编码。 |

建议数仓字段设计同时保留：

```text
erp_id
erp_code
erp_uniq_id
source_system
third_unique_code
third_document_code
```

避免迁移期把世纪天宏源端追溯字段覆盖掉。推荐在 ODS/DWD 中显式保留 `source_system`、`source_table`、`source_pk`、`source_code`、`target_code`，这样既能解释历史数据，也能对齐自研 ERP 的新编码。

### 6.2 人货场关键字段

| 维度 | 字段 | 说明 |
|---|---|---|
| 人/组织 | `tenant_id` | 连锁门店 ID，是连锁业务分析核心维度。 |
| 人/组织 | `enterprise_id` / `enterprise_code` | ERP 企业组织，可能是经营公司、门店或门店总部。 |
| 场 | `store_code` / `store_name` | 库房编码/名称。 |
| 货 | `product_code` | 世纪天宏 ERP 源端产品编码；迁移后需映射到自研 ERP 产品编码或统一商品中心编码。 |
| 货 | `product_big_type` | 产品大类，0药品、1医疗器械、2其他。 |
| 货 | `consumable_type` | HIVE 耗材类型，区分高值/低值/针剂/设备/药品/礼品。 |
| 供应方 | `vendor_code` | 供应商编码。 |
| 客户方 | `customer_code` / `custom_code` | 客户编码，出库对象。 |
| 追溯 | `batch_no` / `third_batch_no` | 批号/三方批号。 |
| 追溯 | `unique_serial_code` / `udi_code` / `trace_code` | 序列号、UDI、药品追溯码。 |

---

## 7. 数量、单位、成本口径

### 7.1 单位体系

世纪天宏 ERP 源端已经存在一套相对结构化的单位字段，但它仍然属于老系统口径。迁移到自研 ERP 时，不能只看字段名相似，还要确认采购、入库、库存、出库、划扣各环节是否都落在同一个最小单位口径。主要字段是：

| 字段 | 来源表 | 含义 |
|---|---|---|
| `product_unit` | `tb_erp_product`、单据明细 | 采购单位/主计量单位。 |
| `product_assist_unit` | `tb_erp_product`、采购/入库/退货明细 | 辅助单位。 |
| `assist_unit_count` / `assist_unit_quantity` | 产品、单据、库存 | 换算量。 |
| `standard_unit` | 库存、统一出入库 | 标准单位，注释中多为采购单位。 |
| `product_standard_quantity` | `tb_erp_entry_exit_detail` | 出库/入库标准单位数量。 |
| `assist_product_quantity` | `tb_erp_entry_exit_detail` | 出库/入库辅助单位数量。 |
| `quantity` | 入库/出库/退货明细 | 单据数量，通常为采购单位。 |
| `assist_quantity` | 入库/出库/退货明细 | 辅助单位数量。 |

数仓清洗时建议保留四组字段：

```text
raw_quantity
raw_unit
standard_quantity
standard_unit
assist_quantity
assist_unit
unit_convert_factor
unit_convert_source
```

不要把 `quantity`、`product_standard_quantity`、`assist_product_quantity` 直接合并成一个字段，否则后续库存和成本都可能错位。

### 7.2 成本金额字段

统一出入库表 `tb_erp_entry_exit_detail` 已经提供多层金额：

| 字段 | 含义 |
|---|---|
| `tax_product_unit_price` | 出入库含税单价。 |
| `product_unit_price` | 出入库未税单价。 |
| `tax_product_total_price` | 出入库含税总价。 |
| `product_total_price` | 出入库未税总价。 |
| `upstream_tax_sale_unit_price` | 上游销售含税单价。 |
| `upstream_sale_unit_price` | 上游销售未税单价。 |
| `upstream_tax_cost_amount` | 上游出库成本含税单价。 |
| `upstream_cost_amount` | 上游出库成本未税单价。 |
| `tax_sale_unit_price` | 销售含税单价。 |
| `sale_unit_price` | 销售未税单价。 |
| `total_tax_sale_amount` | 合计销售金额含税。 |
| `total_sale_amount` | 合计销售金额未税。 |

特别注意：`upstream_cost_amount` 字段注释是“上游出库成本未税单价”，不是总金额。进入数仓成本表时应结合数量计算，不能直接当总成本。

### 7.3 库存成本字段

库存明细 `tb_erp_inventory_detail`：

| 字段 | 含义 |
|---|---|
| `unit_tax_cost` | 标准单位库存成本。 |
| `total_tax_amount` | 库存成本总金额。 |
| `total_quantity` | 采购单位库存总量。 |
| `available_quantity` | 可用库存。 |
| `occupied_quantity` | 锁定库存。 |

产品库存 `tb_erp_product_inventory`：

| 字段 | 含义 |
|---|---|
| `unit_cost` | 单位库存成本。 |
| `total_amount` | 库存总金额。 |
| `total_quantity` | 库存总量，采购单位。 |
| `available_quantity` | 可用库存，采购单位。 |
| `occupied_quantity` | 占用库存，采购单位。 |

这两张表偏库存余额，`tb_erp_entry_exit_detail` 偏流水。数仓中应同时保留“余额表”和“流水表”，不要用余额表反推所有历史发生。

---

## 8. 与数仓重构的关系

### 8.1 推荐 ODS 接入范围

围绕供应链和成本，建议先把世纪天宏 ERP 源端表完整接入 ODS，并在 ODS 表名或字段中显式标识来源，例如 `ods_shjt_erp_*` 或 `source_system='shijitianhong_erp'`。这些表不是自研 ERP 的目标表，而是迁移重构时必须对齐的源端事实和主数据依据。

建议世纪天宏 ERP ODS 至少接入以下表：

| 优先级 | 表 | 原因 |
|---|---|---|
| P0 | `tb_erp_entry_exit_detail` | 统一出入库流水，是 DWD 出入库明细核心来源。 |
| P0 | `tb_erp_inventory_detail` | 库存明细，支持批次、唯一码、FIFO、成本追溯。 |
| P0 | `tb_erp_product` | 产品主数据，统一产品编码、单位、税率、追溯方式。 |
| P0 | `tb_erp_product_inventory` | 产品库存余额，支持库存看板。 |
| P0 | `tb_erp_stock_out_doc` / `tb_erp_stock_out_doc_item` | 出库和划扣明细，影响核销成本。 |
| P0 | `tb_erp_stock_in_doc` / `tb_erp_stock_in_doc_item` | 入库明细，影响库存成本来源。 |
| P0 | `tb_erp_purchase_order` / `tb_erp_purchase_order_detail` | 采购成本、采购数量、供应商、内外采。 |
| P0 | `tb_erp_receipt_order` / `tb_erp_receipt_order_detail` | 收货、验收、在途到正式入库链路。 |
| P1 | `tb_erp_vendor` / `tb_erp_customer` / `tb_erp_enterprise` / `tb_erp_store` | 主数据补维度。 |
| P1 | `tb_erp_stock_return_doc` / `tb_erp_stock_return_doc_item` | 退货、采退、成本回冲。 |
| P1 | `tb_erp_lock_inventory_voucher` | 锁库存、占用库存、FIFO 排查。 |
| P1 | `tb_erp_entry_exit_relation`、各 `*_relation` 表 | 多态单据关系和三方单据追溯。 |
| P2 | 权限、审批、上传文件、操作日志 | 流程效率、审计、附件追溯。 |

### 8.2 建议 DWD 层模型

#### 1. 统一出入库明细 DWD

建议以 `tb_erp_entry_exit_detail` 为主源，建设：

```text
dwd_qy_sc_product_entry_exit_detail_all_d
```

保留字段组：

- 出入方向：`in_out`。
- 单据类型：`order_type`、`apply_type`。
- 业务类型：`deal_type`、`service_type`。
- 来源单据：采购、收货、销售出库、审批、HIVE 流水。
- 产品：`product_code`、`product_name`、`product_spec`、`product_big_type`、`consumable_type`。
- 组织：`tenant_id`、`enterprise_code`、`store_code`。
- 批次：`batch_no`、`third_batch_no`、`unique_serial_code`、`udi_code`、`trace_code`。
- 数量：标准单位数量、辅助单位数量。
- 金额：含税/未税单价、含税/未税金额、上游成本单价、销售金额。
- 状态：`deleted_at`、`deduct_status`、`logistics_status`。
- 来源：`source_system='shijitianhong_erp'`、`source_table='tb_erp_entry_exit_detail'`。后续如果自研 ERP 也产出同类流水，需要以同一 DWD 字段模型承接，但保留不同 `source_system`。

#### 2. 库存明细 DWD

以 `tb_erp_inventory_detail` 为主源：

```text
dwd_qy_sc_inventory_detail_all_d
```

作用：

- 保留库存余额明细。
- 支持批次、唯一码、UDI、追溯码。
- 支持先进先出匹配和成本追溯。
- 支持库存锁定和可用库存校验。

#### 3. 产品维表 DIM

以 `tb_erp_product`、`tb_erp_product_first_business`、`tb_erp_product_inventory`、`tb_erp_production_batch` 为源：

```text
dim_qy_sc_warehouse_product_info_all_d
dim_qy_sc_product_first_business_all_d
dim_qy_sc_product_batch_all_d
```

产品维表必须保留：

- `product_code`
- `third_unique_code`
- `product_unit`
- `product_assist_unit`
- `assist_unit_count`
- `product_big_type`
- `consumable_type`
- `is_scan_trace_code`
- `pur_tax`
- `sale_tax`
- `product_status`
- `deleted_at`

#### 4. 出库与核销成本桥接表

以 `tb_erp_stock_out_doc_item`、`tb_erp_entry_exit_detail`、`tb_erp_inventory_detail` 为关键源，建设或补强：

```text
dwd_ord_order_qy_execution_record_cost_all_d
```

重点使用：

- `stock_out_doc.type=5`：划扣出库。
- `stock_out_doc.deduct_code`：连锁划扣单号。
- `stock_out_doc_item.deduct_detail_rowno`：划扣明细行号。
- `stock_out_doc_item.inventory_detail_uniq_id`：库存明细来源。
- `stock_out_doc_item.original_stock_in_doc_code` / `original_stock_in_rowno`：原入库来源。
- `entry_exit_detail.order_type=5`：划扣出库流水。
- `entry_exit_detail.deduct_status`：划扣是否撤销。

这比只依赖三方出库单号和模糊批次匹配更稳定。需要注意的是，这里说的是世纪天宏源端已经具备较细的追溯字段；迁移到自研 ERP 后，应检查目标系统是否也能保留 `inventory_detail_uniq_id`、`original_stock_in_doc_code`、`original_purchase_order_code` 等同等粒度字段。

---

## 9. 对核心成本表的启发

结合世纪天宏 ER 图，`dwd_ord_order_qy_execution_record_cost_all_d` 在历史成本回溯、迁移校验和新旧链路并行期，应重点从以下源端链路取数或做字段对照：

```text
核销/划扣业务侧执行记录
  -> 世纪天宏 ERP 出库单 tb_erp_stock_out_doc(type=5)
  -> 世纪天宏 ERP 出库单明细 tb_erp_stock_out_doc_item
  -> 库存明细 tb_erp_inventory_detail
  -> 统一出入库流水 tb_erp_entry_exit_detail(order_type=5)
  -> 产品维表 tb_erp_product
  -> 成本、批次、唯一码、单位、金额
```

字段建议：

| 成本表字段组 | 来源建议 |
|---|---|
| 执行/划扣关联 | `deduct_code`、`deduct_detail_rowno`、业务侧执行记录 ID。 |
| 产品 | `product_code`、`product_name`、`product_spec`、`consumable_type`。 |
| 批次追溯 | `batch_no`、`third_batch_no`、`unique_serial_code`、`udi_code`、`trace_code`。 |
| 数量 | `quantity`、`assist_quantity`、`product_standard_quantity`、`assist_product_quantity`。 |
| 单位 | `product_unit`、`standard_unit`、`assist_unit`、`assist_unit_quantity`。 |
| 成本 | `unit_price`、`tax_unit_price`、`total_amount`、`total_tax_amount`、`upstream_cost_amount`。 |
| 来源单据 | `stock_out_doc_code`、`stock_out_doc_item.id/uniq_id`、`entry_exit_number`、`entry_exit_rowno`。 |
| 原始入库 | `original_stock_in_doc_code`、`original_stock_in_rowno`、`original_purchase_order_code`、`original_purchase_order_rowno`。 |
| 库存来源 | `inventory_detail_uniq_id`。 |
| 状态 | `deleted_at`、`deduct_status`、`review_status`。 |

特别提醒：

1. `order_type=5` 是划扣出库，适合成本确认；`order_type=6` 是撤销划扣入库，需要冲回。
2. `deduct_status=2` 表示撤销，不能当正常消耗。
3. `stock_out_doc_item.inventory_detail_uniq_id` 是先进先出匹配后的库存明细关联，适合做成本追溯。
4. 统一出入库明细中的 `upstream_cost_amount` 是上游成本未税单价，不能直接当总成本。
5. 退货和撤销划扣会让成本出现冲回，需要保留正负方向。

---

## 10. DataWorks 血缘梳理建议

### 10.1 表级血缘

建议在 DataWorks 中按四张图梳理。

#### 图 1：主数据血缘

```text
tb_erp_enterprise
tb_erp_store
tb_erp_product
tb_erp_product_first_business
tb_erp_product_inventory
tb_erp_production_batch
tb_erp_vendor
tb_erp_customer
  -> DIM 企业/库房/产品/供应商/客户维表
```

#### 图 2：采购入库血缘

```text
tb_erp_apply_order
tb_erp_apply_order_detail
tb_erp_purchase_order
tb_erp_purchase_order_detail
tb_erp_receipt_order
tb_erp_receipt_order_detail
tb_erp_stock_in_doc
tb_erp_stock_in_doc_item
  -> dwd_qy_sc_product_entry_exit_detail_all_d
  -> dwd_qy_sc_inventory_detail_all_d
```

#### 图 3：库存与出库血缘

```text
tb_erp_inventory_detail
tb_erp_product_inventory
tb_erp_center_inventory_qty
tb_erp_lock_inventory_voucher
tb_erp_sale_out_order
tb_erp_sale_out_order_detail
tb_erp_stock_out_doc
tb_erp_stock_out_doc_item
tb_erp_stock_other_apply_doc
tb_erp_stock_other_apply_doc_item
tb_erp_stock_return_doc
tb_erp_stock_return_doc_item
  -> dwd_qy_sc_product_entry_exit_detail_all_d
  -> dwd_ord_order_qy_execution_record_cost_all_d
```

#### 图 4：统一流水到分析宽表

```text
tb_erp_entry_exit_detail
tb_erp_entry_exit_relation
  -> dwd_qy_sc_product_entry_exit_detail_all_d
  -> dws_qy_sc_ware_stock_stats_all_d
  -> dm_ware_tenant_stock_stats_all_d
  -> dwd_ord_order_qy_execution_record_cost_all_d
  -> dws_opt_qy_gross_margin_stats_all_d
  -> dm_opt_qy_sku_operation_finance_stats_d
```

### 10.2 字段级血缘优先级

P0 字段：

- `product_code`
- `tenant_id`
- `enterprise_code`
- `store_code`
- `entry_exit_number`
- `entry_exit_rowno`
- `in_out`
- `order_type`
- `apply_type`
- `service_type`
- `batch_no`
- `unique_serial_code`
- `inventory_detail_uniq_id`
- `quantity`
- `assist_quantity`
- `product_standard_quantity`
- `assist_product_quantity`
- `unit_price`
- `tax_unit_price`
- `total_amount`
- `total_tax_amount`
- `upstream_cost_amount`
- `deduct_code`
- `deduct_detail_rowno`
- `deduct_status`
- `deleted_at`

P1 字段：

- `vendor_code`
- `customer_code`
- `receipt_order_code`
- `purchase_order_code`
- `sale_out_code`
- `original_stock_in_doc_code`
- `original_stock_in_rowno`
- `original_purchase_order_code`
- `original_purchase_order_rowno`
- `approval_instance_code`
- `approval_status`
- `receipt_sign_date`
- `confirm_receipt_at`

P2 字段：

- 附件、文件、日志、操作人、审批节点等审计字段。

---

## 11. 迁移与校验风险

### 11.1 软删除

多数世纪天宏 ERP 源端表都有 `deleted_at`。数仓需要明确：

- 明细事实表是否保留软删除记录。
- 分析口径是否默认过滤 `deleted_at is null`。
- 软删除后是否需要对历史 DWD 做冲销。

### 11.2 状态枚举

不同表的 `status` 含义不一致。例如：

- 采购申请/采购订单：1暂存、2审核中、3已生效、4已取消，采购订单还可能有 -1 作废。
- 收货单：1待入库、2部分入库、3全部入库。
- 出库单：按业务类型区分。
- 产品状态：0未启用、1启用、2停用。
- 供应商状态：1启用、2停用。

建议在数仓中建设统一枚举维表：

```text
dim_erp_enum_mapping
```

字段包括：

- `table_name`
- `field_name`
- `enum_value`
- `enum_name`
- `business_status_group`
- `is_valid_for_analysis`

### 11.3 单据类型

ERP 中至少存在三套类型体系：

1. `stock_in_doc.type`
2. `stock_out_doc.type`
3. `entry_exit_detail.order_type`
4. `upload_file.doc_type` / `order_operation_log.document_type`

这些类型相互有关但不是完全相同，不能混用。

### 11.4 单位换算

世纪天宏 ERP 源端已经有采购单位、辅助单位、换算量、标准单位，但不同表字段名仍有差异：

- `product_assist_unit`
- `assist_unit`
- `assist_unit_count`
- `assist_unit_quantity`
- `aassist_unit_quantity`，产品库存表中存在疑似拼写问题。

进入数仓时需要做字段标准化。

### 11.5 成本单价与金额

同一张表中同时存在单价、总价、含税、未税、上游成本、销售金额。建议字段命名显式区分：

- `_unit_price`
- `_total_amount`
- `_tax_`
- `_ex_tax_`
- `_sale_`
- `_cost_`

不要只命名为 `amount` 或 `price`。

### 11.6 划扣与实际消耗

ERP 出库单 `type=5` 和统一出入库 `order_type=5` 都指向划扣出库，但医美履约仍要确认：

- 划扣单号是否能稳定关联订单执行记录。
- `deduct_detail_rowno` 是否等于业务核销明细行。
- 撤销划扣是否进入 `order_type=6`。
- 成本确认日期按出库时间还是实际核销时间。

---

## 12. 建议落地步骤

### 第一步：建立 ER 字典

把 66 张表、字段、注释、模块、显式关系沉淀为一张数据字典：

```text
table_name
module_name
table_comment
column_name
column_type
column_key
column_comment
nullable
extra
```

### 第二步：建立关系字典

除了 ER 图 30 条显式关系，还要补充隐式业务关系：

```text
from_table
from_column
to_table
to_column
relation_type: explicit / implicit / polymorphic
business_desc
```

重点补充：

- `inventory_detail_uniq_id -> tb_erp_inventory_detail.uniq_id`
- `purchase_order_detail.apply_po_code -> tb_erp_apply_order.code`
- `receipt_order.purchase_order_code -> tb_erp_purchase_order.code`
- `stock_in_doc.purchase_order_code -> tb_erp_purchase_order.code`
- `stock_out_doc_item.deduct_detail_rowno -> 划扣/核销明细`
- `entry_exit_relation.document_code -> 各业务单据 code`

### 第三步：按业务链路建 DWD

不要按源表一张张平铺到 DWD，而要按业务过程建模：

| DWD 主题 | 主来源 |
|---|---|
| 采购申请明细 | `apply_order` + `apply_order_detail` |
| 采购订单明细 | `purchase_order` + `purchase_order_detail` |
| 收货明细 | `receipt_order` + `receipt_order_detail` |
| 入库明细 | `stock_in_doc` + `stock_in_doc_item` |
| 出库明细 | `stock_out_doc` + `stock_out_doc_item` |
| 退货明细 | `stock_return_doc` + `stock_return_doc_item` |
| 统一出入库明细 | `entry_exit_detail` |
| 库存余额明细 | `inventory_detail` + `product_inventory` |

### 第四步：与原数仓成本链路对齐

把世纪天宏 ERP 源端表映射到现有核心链路，同时预留自研 ERP 目标表的对照关系：

```text
tb_erp_product
  -> dim_qy_sc_warehouse_product_info_all_d

tb_erp_entry_exit_detail
  -> dwd_qy_sc_product_entry_exit_detail_all_d

tb_erp_inventory_detail
  -> dwd_qy_ware_stock_detail_info_all_d / 迁移后的统一库存明细 DWD

tb_erp_stock_out_doc + tb_erp_stock_out_doc_item
  -> dwd_ord_order_qy_execution_record_cost_all_d
```

---

## 13. 给同事的快速阅读路径

如果只想理解业务：

1. 看第 2 章模块总览。
2. 看第 5 章端到端业务链路。
3. 看第 7 章数量、单位、成本口径。

如果要做数仓开发：

1. 先接 `tb_erp_entry_exit_detail`、`tb_erp_inventory_detail`、`tb_erp_product`。
2. 再接入采购、收货、入库、出库、退货各主从表。
3. 建统一编码、统一单位、统一枚举、统一成本字段。
4. 最后对齐 `dwd_ord_order_qy_execution_record_cost_all_d` 和毛利下游。

如果要做 DataWorks 血缘：

1. 先画主数据。
2. 再画采购入库。
3. 再画库存和出库。
4. 最后画统一出入库流水到数仓成本/毛利链路。

---

## 14. 仍需确认的问题

1. `deduct_code` 与连锁订单执行记录/核销记录的准确关联表和字段。
2. `deduct_detail_rowno` 是否能稳定关联核销明细行。
3. `entry_exit_detail.upstream_cost_amount` 是否一定是未税单价，是否存在历史数据填总金额的情况。
4. `entry_exit_detail.product_standard_quantity` 与 `stock_out_doc_item.quantity` 的单位是否完全一致。
5. `entry_exit_detail.order_type=7` 进价调整如何影响历史库存成本和核销成本。
6. `inventory_detail.unit_tax_cost` 是否是动态加权成本、批次成本，还是入库单成本。
7. `stock_in_doc.type=10` 撤销划扣入库与 `entry_exit_detail.order_type=6` 是否完全一一对应。
8. `tb_erp_allot_order` 与采购订单、退货、出入库流水之间是否还有未画出的关联表。
9. 系统中“收货”“入库”“确收”“签收”的时间字段口径需要业务确认。
10. 世纪天宏 ERP 源端 `code/third_unique_code/third_*` 字段到自研 ERP 目标编码的映射是否已经全量建设，是否覆盖企业、库房、产品、供应商、客户、采购单、入库单、出库单、划扣单等关键对象。
