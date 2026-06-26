---
name: erp-migration-analysis
description: ERP 迁移字段影响分析工具。用于：(1) 通过 pyodps 查询 MaxCompute 表的下游血缘依赖并识别关键字段；(2) 对比业务旧表与 ERP 新表的字段差异，输出飞书电子表格格式；(3) 评估关键字段变更对下游的影响。当用户提到"字段对比"、"血缘分析"、"迁移影响评估"、"ERP迁移"、"表对比"时使用。
---

# ERP 迁移字段影响分析

三步完成一张 ERP 业务表的迁移影响评估：血缘分析 → 字段对比 → 影响评估。

## 前置依赖

```bash
pip install pyodps alibabacloud-dataworks-public20200518 openpyxl
```

## 连接凭证（固定）

```
access_id:     <ALIYUN_ACCESS_KEY_ID>
secret_key:    <ALIYUN_ACCESS_KEY_SECRET>
project:       soyoung_dw
endpoint:      http://service.cn-beijing.maxcompute.aliyun.com/api
```

## 用户输入

使用本 Skill 前，需向用户确认：

1. **ODS 表全名**（如 `soyoung_dw.ods_db_financial_cw_warehouse_product_all_d`）
2. **业务旧表 A** 的 DDL 或表名（如 `cw_warehouse_product`）
3. **ERP 新表 B** 的表名或 ER 图来源（如 `tb_erp_product` + `tb_erp_product_first_business`）

---

## Step 1：下游血缘分析

**目标**：找出 ODS 表的所有下游依赖表，识别对下游计算至关重要的字段。

### 1.1 查询下游表级血缘

使用 DataWorks SDK（`alibabacloud-dataworks-public20200518`）查询表级血缘。

运行 `scripts/query_lineage.py`：
```bash
python scripts/query_lineage.py <ods_table_full_name>
```

**关键 API 调用**：
```python
from alibabacloud_dataworks_public20200518.client import Client
from alibabacloud_tea_openapi.models import Config

config = Config(access_key_id='<ALIYUN_ACCESS_KEY_ID>',
                access_key_secret='<ALIYUN_ACCESS_KEY_SECRET>',
                endpoint='dataworks.cn-beijing.aliyuncs.com')
client = Client(config)

# table_guid 格式：odps.<project>.<table>
request = GetMetaTableLineageRequest(table_guid='odps.soyoung_dw.<table_name>',
                                      direction='downstream', depth=2)
response = client.get_meta_table_lineage(request)
```

### 1.2 获取下游表 schema

对每个下游表，用 pyodps 获取字段列表：
```python
from odps import ODPS
o = ODPS(access_id, secret_key, project='soyoung_dw', endpoint=endpoint)
t = o.get_table(table_name)
for col in t.table_schema.simple_columns:
    print(col.name, col.type, col.comment)
```

### 1.3 识别关键字段（双维度评估）

关键字段的判定基于**两个维度的加权**，而非简单按字段名出现频率排序。

#### 维度 A：核心表锚定（客观权重）

核心表为 `dwd_ord_order_qy_execution_record_cost_all_d`（成本/毛利率表，43 字段）。
评估源表每个字段对核心表的影响路径和关联程度：

**操作步骤**：
1. 用 pyodps 获取核心表 schema
2. 获取所有下游中间表 schema（dim/dwd 层）
3. 逐字段追踪：源表字段 → 中间表字段 → 核心表字段的传递链

**关联程度分级**：

| 等级 | 判定规则 | 示例 |
|------|---------|------|
| **直接计算** | 源字段直接参与核心表的金额计算（加减乘除） | cost_price → unit_price/total_price |
| **去税因子** | 税率字段影响核心表的不含税金额 | pur_tax → exclude_tax_amount |
| **JOIN 主键** | 源字段是关联核心表的主键/外键 | product_id → material_id |
| **冗余传递** | 源字段原样冗余到核心表（不影响计算） | consumable_type → consumable_type |
| **间接关联** | 源字段仅影响中间表，不传递到核心表 | ware_type1 → dim 表但不进 cost 表 |
| **无关联** | 源字段不出现在任何下游表中 | bill_no（老系统遗留） |

**输出每个字段的传递路径**：
```
源字段 → 中间表1.字段 → 中间表2.字段 → 核心表.字段
```

#### 维度 B：供应链角色定位（动态权重）

根据源表在供应链中的业务角色，动态调整关键字段的优先级。

**角色识别规则**（按表名/表注释/字段特征推断）：

| 供应链角色 | 识别特征 | 该角色的 P0 字段类型 |
|-----------|---------|-------------------|
| **产品主数据** | 表名含 product/ware/item | 价格(pur_price/sale_price/cost_price)、税率(pur_tax/sale_tax)、分类(consumable_type/product_big_type)、主键(id/code) |
| **库存管理** | 表名含 inventory/stock/qty | 库存数量(total/available/occupied)、库存上下限(safe_stock/min_stock)、单位成本(unit_cost)、仓库(store_code) |
| **采购流程** | 表名含 purchase/apply/procurement | 采购数量(qty)、采购价格(price)、供应商(supplier)、状态(status) |
| **销售出库** | 表名含 sale/out_order | 销售数量(qty)、销售单价(unit_price)、客户(customer)、出库状态(status) |
| **入库收货** | 表名含 entry/stock_in/receipt | 入库数量(qty)、批次(batch_no)、有效期(expire_date)、验收状态(status) |
| **退货流程** | 表名含 return/refund | 退货数量(qty)、退货原因(reason)、关联订单号(order_code)、状态(status) |
| **合规首营** | 表名含 first_business/compliance | 注册证(reg)、生产许可(permit)、有效期(invalidate)、状态(status) |
| **客户/供应商** | 表名含 customer/supplier/vendor | 主键(id/code)、名称(name)、状态(status)、编码(third_code) |

#### 综合评分

最终关键字段等级 = 维度A（核心表关联度）× 维度B（角色权重）

```
P0 致命：维度A=直接计算/去税因子/JOIN主键，且维度B中属于该角色的P0字段类型
P1 重要：维度A=冗余传递，或维度A=直接计算但维度B中不属于该角色P0
P2 一般：维度A=间接关联/无关联，或仅影响展示层
```

**输出格式**：Markdown 表格，包含字段名、说明、维度A等级、维度B角色适配、传递路径、核心表影响字段。

---

## Step 2：字段级对比（旧表 A vs 新表 B）

**目标**：对比业务旧表 A 和 ERP 新表 B 的每个字段，输出飞书电子表格。

### 2.1 获取两张表的字段定义

- **旧表 A**：用户提供 DDL 文本，或 pyodps 查 MaxCompute 的 ODS 表
- **新表 B**：用户提供 ER 图 HTML 文件，解析 `const SCHEMA={...}` 中的 JSON

### 2.2 建立映射关系

逐字段匹配，分为四类状态：

| 状态 | 映射符号 | 含义 |
|------|---------|------|
| ✓ 匹配 | → | 字段语义一致（字段名/类型/长度可能不同） |
| ≈ 部分 | ≈ | 语义相近但分类维度/枚举值不同 |
| ← 业务独有 | — | 旧表有，新表无对应 |
| → ERP新增 | ← | 新表有，旧表无对应 |

### 2.3 输出到飞书电子表格

**必须严格遵循此格式**（参见 [references/output-format.md](references/output-format.md)）：

```
第 1 行（标题行，合并单元格）：
  B1 = "旧<旧表名>"
  F1 = "新<新表名>"

第 2 行（列头）：
  A2=序号  B2=对齐分类  C2=旧表类型  D2=旧表注释  E2=映射  F2=新表字段  G2=新表类型  H2=新表注释  I2=备注  J2=状态

第 3+ 行（数据行）：
  A=自增序号  B=旧表字段名  C=旧表类型  D=旧表注释  E=映射符号  F=新表字段名  G=新表类型  H=新表注释  I=备注  J=状态标签
```

**排列顺序**：✓ 匹配 → ≈ 部分 → ← 业务独有 → → ERP新增

**写入飞书**：使用 `lark-cli sheets +create` 创建表格，或 `+append` 追加数据到已有表格。

---

## Step 3：迁移影响评估

**目标**：结合 Step 1 的血缘分析和 Step 2 的字段对比，评估每个关键字段变更的影响。

### 3.1 交叉分析

将 Step 1 识别的 P0/P1 字段与 Step 2 的映射结果交叉：

| 场景 | 风险等级 | 处理方式 |
|------|---------|---------|
| P0 字段 + 状态=✓ 匹配 | 中 | 确认类型转换逻辑 |
| P0 字段 + 状态=≈ 部分 | 高 | 需建立映射表，验证 ETL 逻辑 |
| P0 字段 + 状态=← 业务独有 | 极高 | 确认新系统中字段去向，补建数据链路 |
| P0 字段 + 状态=→ ERP新增 | 低 | 确认下游是否需要该字段 |

### 3.2 输出影响评估

以飞书电子表格的**新 sheet** 输出，列结构：

```
A=影响类别(含风险等级)  B=涉及字段  C=影响说明  D=建议处理方式
```

按风险从高到低排序：极高(红) → 高(橙) → 中(黄) → 低(绿)。

---

## 完整工作流 Checklist

```
- [ ] 确认用户输入：ODS表名、旧表DDL、新表来源
- [ ] Step 1: 运行血缘查询脚本，获取下游表列表
- [ ] Step 1: 获取下游表 schema，识别 P0/P1/P2 字段
- [ ] Step 2: 解析旧表和新表字段定义
- [ ] Step 2: 建立字段映射关系
- [ ] Step 2: 创建飞书电子表格，写入对比数据
- [ ] Step 3: 交叉分析，生成影响评估
- [ ] Step 3: 写入飞书表格新 sheet
```
