# -*- coding: utf-8 -*-
"""装配日期回填 · 预览（只读，不改库）
用法：py tools\预览_装配日期回填.py
产出：回填对照_装配日期.csv（Excel 可直接打开）
口径：
  · 现装配日期 = veh.d_asm（车辆档案里的值，233 台里只有 53 台有）
  · 装配表日期 = part_asm.asm_date 里该车所有零件的日期（取出现次数最多的那天=众数）
  · 只有「档案空 + 装配表有」的车才建议回填；档案已有值但和装配表不一致的，只标出来给你判断，不自动改
"""
import os, sqlite3, csv, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, 'db', 'lgmg_pro.db')
OUT = os.path.join(ROOT, '回填对照_装配日期.csv')

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row

dates = collections.defaultdict(list)
for r in c.execute("SELECT veh_id, asm_date FROM part_asm WHERE asm_date IS NOT NULL AND asm_date<>''"):
    dates[r['veh_id']].append(str(r['asm_date'])[:10])

rows = []
stat = {'same': 0, 'fill': 0, 'conflict': 0, 'nodata': 0, 'empty_both': 0}
for v in c.execute('''SELECT sysid, vin, code, model_id, proj_id, d_asm, product_line FROM veh'''):
    sid = v['sysid']
    cur = (v['d_asm'] or '')
    parts = dates.get(sid, [])
    if parts:
        cnt = collections.Counter(parts)
        mode, hit = cnt.most_common(1)[0]
        nkind = len(cnt)
        first, last = min(parts), max(parts)
    else:
        mode = nkind = first = last = ''
    proj = ''
    if v['proj_id']:
        p = c.execute('SELECT name FROM proj WHERE id=?', (v['proj_id'],)).fetchone()
        proj = p['name'] if p else ''
    if not cur and mode:
        act, stat_key = '建议回填', 'fill'
    elif cur and mode and str(cur)[:10] == str(mode):
        act, stat_key = '已一致', 'same'
    elif cur and mode and str(cur)[:10] != str(mode):
        act, stat_key = '不一致·需人工判断', 'conflict'
    elif not cur and not mode:
        act, stat_key = '两边都空', 'empty_both'
    else:
        act, stat_key = '装配表无此车', 'nodata'
    stat[stat_key] += 1
    rows.append({
        '自编码': v['code'] or (v['vin'][-6:] + '（临）'),
        'VIN': v['vin'], '机型': (v['model_id'] or ''), '产品线': (v['product_line'] or ''), '项目': proj,
        '现有装配日期': str(cur)[:10],
        '装配表日期(众数)': mode, '装配表日期种类数': nkind,
        '最早': first, '最晚': last, '涉及零件数': len(parts),
        '判定': act,
    })
c.close()

order = {'建议回填': 0, '不一致·需人工判断': 1, '两边都空': 2, '装配表无此车': 3, '已一致': 4}
rows.sort(key=lambda r: (order.get(r['判定'], 9), r['自编码']))

head = list(rows[0].keys())
with open(OUT, 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=head)
    w.writeheader()
    w.writerows(rows)

print('总车数', len(rows))
for k, v in stat.items():
    print(' ', k, v)
print('已写出', OUT)
