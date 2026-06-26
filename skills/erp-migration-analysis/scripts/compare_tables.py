# -*- coding: utf-8 -*-
"""
ERP 迁移分析 - Step 2: 字段对比脚本
用法: python compare_tables.py <old_table_json> <new_table_json> <output_xlsx>

输入: 两个 JSON 文件, 每个包含字段列表 [{"name":"...","type":"...","comment":"..."}, ...]
输出: 飞书格式 XLSX 文件

依赖: pip install openpyxl
"""
import sys, json, re
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ===== 样式定义 =====
hdr_fill = PatternFill('solid', fgColor='1F4E79')
hdr_font = Font(bold=True, color='FFFFFF', size=11, name='Arial')
match_fill = PatternFill('solid', fgColor='C6EFCE')
partial_fill = PatternFill('solid', fgColor='FFEB9C')
old_only_fill = PatternFill('solid', fgColor='FFC7CE')
new_only_fill = PatternFill('solid', fgColor='BDD7EE')
body_font = Font(size=10, name='Arial')
mono_font = Font(size=10, name='Consolas')
thin_border = Border(
    left=Side(style='thin', color='D9D9D9'), right=Side(style='thin', color='D9D9D9'),
    top=Side(style='thin', color='D9D9D9'), bottom=Side(style='thin', color='D9D9D9')
)

# ===== 映射逻辑 =====
def build_mapping(old_fields, new_fields):
    """
    建立字段映射关系。
    返回: [(status, old_field, old_type, old_comment, arrow, new_field, new_type, new_comment, note)]
    """
    # 构建新表字段索引 (字段名 -> field)
    new_index = {}
    for f in new_fields:
        new_index[f['name']] = f
        # 也加入去掉前缀的版本
        for prefix in ['ware_', 'product_']:
            if f['name'].startswith(prefix):
                short = f['name'][len(prefix):]
                if short not in new_index:
                    new_index[short] = f

    results = []
    used_new = set()

    # 第一轮: 精确匹配
    for of in old_fields:
        matched = False
        for nf_name, nf in new_index.items():
            if of['name'] == nf_name:
                results.append(('match', of, nf, '字段名一致'))
                used_new.add(nf_name)
                matched = True
                break
        if not matched:
            # 尝试语义匹配
            for nf_name, nf in new_index.items():
                if nf_name in used_new:
                    continue
                if is_semantic_match(of, nf):
                    status = 'match' if is_close_match(of, nf) else 'partial'
                    note = build_note(of, nf)
                    results.append((status, of, nf, note))
                    used_new.add(nf_name)
                    matched = True
                    break
            if not matched:
                results.append(('old_only', of, None, '业务表独有'))

    # 新表独有字段
    for nf_name, nf in new_index.items():
        if nf_name not in used_new:
            results.append(('new_only', None, nf, 'ERP新增'))

    return results

def is_semantic_match(old_f, new_f):
    """判断两个字段是否语义匹配"""
    old_name = old_f['name'].lower()
    new_name = new_f['name'].lower()

    # 直接包含
    if old_name in new_name or new_name in old_name:
        return True

    # 常见映射
    mappings = {
        'product_name': ['name'], 'spec': ['specification'],
        'unit': ['product_unit'], 'notes': ['remark'],
        'create_date': ['created_at'], 'update_date': ['updated_at'],
        'is_fixed_assets': ['fixed_asset'], 'maintain_type': ['maintain_category'],
        'ware_big_type': ['product_big_type'], 'udi_code': ['udi_di_code'],
        'product_id': ['code'], 'third_product_code': ['third_unique_code'],
        'status': ['product_status'], 'inventory_type': ['operate_type'],
    }
    for old_key, new_vals in mappings.items():
        if old_name == old_key and new_name in new_vals:
            return True
        if new_name == old_key and old_name in new_vals:
            return True
    return False

def is_close_match(old_f, new_f):
    """判断是否为紧密匹配（字段名或类型基本一致）"""
    return old_f['name'] == new_f['name'] and old_f['type'] == new_f['type']

def build_note(old_f, new_f):
    """生成备注说明"""
    notes = []
    if old_f['name'] != new_f['name']:
        notes.append('字段名不同')
    # 简化类型比较
    old_type = normalize_type(old_f['type'])
    new_type = normalize_type(new_f['type'])
    if old_type != new_type:
        notes.append(f'类型不同: {old_f["type"]}→{new_f["type"]}')
    return ', '.join(notes) if notes else '一致'

def normalize_type(t):
    """简化类型字符串用于比较"""
    t = t.lower().strip()
    t = re.sub(r'\(\d+(?:,\d+)?\)', '', t)  # 去掉长度
    t = t.replace('unsigned', '').strip()
    return t

# ===== XLSX 生成 =====
def generate_xlsx(old_table_name, new_table_name, mappings, output_path):
    """生成飞书格式 XLSX"""
    wb = Workbook()
    ws = wb.active
    ws.title = "字段对比"

    # 第1行: 标题
    ws.merge_cells('A1:E1')
    ws['A1'] = f'旧{old_table_name}'
    ws['A1'].font = Font(bold=True, size=14, name='Arial', color='1F4E79')
    ws['A1'].alignment = Alignment(horizontal='center')

    ws.merge_cells('F1:J1')
    ws['F1'] = f'新{new_table_name}'
    ws['F1'].font = Font(bold=True, size=14, name='Arial', color='1F4E79')
    ws['F1'].alignment = Alignment(horizontal='center')

    # 第2行: 列头
    headers = ['序号', '对齐分类', '旧表类型', '旧表注释', '映射',
               '新表字段', '新表类型', '新表注释', '备注', '状态']
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=2, column=col, value=h)
        c.font = hdr_font
        c.fill = hdr_fill
        c.alignment = Alignment(horizontal='center', vertical='center')
        c.border = thin_border

    widths = [6, 28, 18, 28, 5, 32, 18, 28, 28, 14]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # 排序: match → partial → old_only → new_only
    order = {'match': 0, 'partial': 1, 'old_only': 2, 'new_only': 3}
    mappings.sort(key=lambda x: order.get(x[0], 9))

    fill_map = {'match': match_fill, 'partial': partial_fill, 'old_only': old_only_fill, 'new_only': new_only_fill}
    status_map = {'match': '✓ 匹配', 'partial': '≈ 部分', 'old_only': '← 业务独有', 'new_only': '→ ERP新增'}
    arrow_map = {'match': '→', 'partial': '≈', 'old_only': '—', 'new_only': '←'}

    for i, (status, old_f, new_f, note) in enumerate(mappings, 3):
        fill = fill_map[status]
        seq = i - 2
        old_name = old_f['name'] if old_f else '—'
        old_type = old_f['type'] if old_f else '—'
        old_comment = old_f['comment'] if old_f else '无'
        new_name = new_f['name'] if new_f else '—'
        new_type = new_f['type'] if new_f else '—'
        new_comment = new_f['comment'] if new_f else '无'

        row_data = [seq, old_name, old_type, old_comment, arrow_map[status],
                    new_name, new_type, new_comment, note, status_map[status]]
        for j, val in enumerate(row_data, 1):
            c = ws.cell(row=i, column=j, value=val)
            c.fill = fill
            c.border = thin_border
            c.font = mono_font if j in (2, 6) else body_font
            if j == 10:
                c.font = Font(bold=True, size=10, name='Arial')
                c.alignment = Alignment(horizontal='center', vertical='center')

    ws.freeze_panes = 'A3'
    wb.save(output_path)
    print(f'OK: {output_path}')

# ===== Main =====
def main():
    if len(sys.argv) < 4:
        print("用法: python compare_tables.py <old_fields.json> <new_fields.json> <output.xlsx>")
        print("JSON 格式: [{\"name\":\"...\",\"type\":\"...\",\"comment\":\"...\"}, ...]")
        sys.exit(1)

    with open(sys.argv[1], 'r', encoding='utf-8') as f:
        old_fields = json.load(f)
    with open(sys.argv[2], 'r', encoding='utf-8') as f:
        new_fields = json.load(f)

    old_name = sys.argv[1].replace('.json', '')
    new_name = sys.argv[2].replace('.json', '')
    output = sys.argv[3]

    mappings = build_mapping(old_fields, new_fields)
    generate_xlsx(old_name, new_name, mappings, output)

    # 统计
    counts = {}
    for status, *_ in mappings:
        counts[status] = counts.get(status, 0) + 1
    print(f"统计: 匹配={counts.get('match',0)} 部分={counts.get('partial',0)} "
          f"业务独有={counts.get('old_only',0)} ERP新增={counts.get('new_only',0)}")

if __name__ == '__main__':
    main()
