# -*- coding: utf-8 -*-
"""装配日期回填 · 执行器
默认只预览（不写库）：
    py tools\执行_装配日期回填.py
真写库（会先自动备份，写日志，可撤销）：
    py tools\执行_装配日期回填.py --apply
    py tools\执行_装配日期回填.py --apply --all      # 连档案已有值但和装配表不同的 53 台一起刷

口径：
  · 装配表日期 = part_asm.asm_date 里该车全部零件的众数（实测每车只有 1 种日期）
  · 默认只填档案为空的 180 台；--all 时把 53 台不一致的也按装配表覆盖（原值进日志，可撤销）
  · 写库同时登记字段来源=装配表回填，状态=有值
"""
import os, sys, sqlite3, csv, collections, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DB = os.path.join(ROOT, 'db', 'lgmg_pro.db')
OUT = os.path.join(ROOT, '回填结果清单.csv')
APPLY = '--apply' in sys.argv
ALL = '--all' in sys.argv
LIMA = datetime.timezone(datetime.timedelta(hours=-5))


def now():
    return datetime.datetime.now(LIMA).strftime('%Y-%m-%d %H:%M:%S')


c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
dates = collections.defaultdict(list)
for r in c.execute("SELECT veh_id, asm_date FROM part_asm WHERE asm_date IS NOT NULL AND asm_date<>''"):
    dates[r['veh_id']].append(str(r['asm_date'])[:10])

plan = []
for v in c.execute('SELECT sysid, vin, code, model_id, d_asm FROM veh'):
    parts = dates.get(v['sysid'], [])
    if not parts:
        continue
    target = collections.Counter(parts).most_common(1)[0][0]
    cur = str(v['d_asm'])[:10] if v['d_asm'] else ''
    if cur == target:
        continue
    if cur and not ALL:
        continue          # 档案有值但不一致：默认不动，等 --all
    plan.append({'sid': v['sysid'], 'vin': v['vin'], 'code': v['code'] or (v['vin'][-6:] + '（临）'),
                 'model': v['model_id'] or '', 'old': cur, 'new': target,
                 'kind': '补空' if not cur else '覆盖不一致'})

print('待写 %d 台（%s）' % (len(plan), '含不一致 53 台' if ALL else '仅补空'))
for p in plan[:5]:
    print('  %s %s  %s -> %s' % (p['code'], p['vin'], p['old'] or '（空）', p['new']))

with open(OUT, 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=['自编码', 'VIN', '机型', '原装配日期', '新装配日期', '类型'])
    w.writeheader()
    for p in plan:
        w.writerow({'自编码': p['code'], 'VIN': p['vin'], '机型': p['model'],
                    '原装配日期': p['old'], '新装配日期': p['new'], '类型': p['kind']})
print('清单已写出：' + OUT)

if not APPLY:
    print('（预览模式，未写库。要写库加 --apply）')
    c.close()
    sys.exit(0)

if not plan:
    print('没有需要改的，退出')
    c.close()
    sys.exit(0)

import server
print('先备份：' + server.bak())
batch = '回填-' + datetime.datetime.now(LIMA).strftime('%Y%m%d-%H%M%S')
cur = c.cursor()
n = 0
for p in plan:
    cur.execute("UPDATE veh SET d_asm=?, rev=rev+1, updated_at=? WHERE sysid=?", (p['new'], now(), p['sid']))
    cur.execute('''INSERT INTO log(veh_id,field,old_v,new_v,sys_time,side,actor,reason,rev,batch)
                   VALUES(?,?,?,?,?,?,?,?,?,?)''',
                (p['sid'], 'dasm', p['old'], p['new'], now(), 'PC', '黄兼顺',
                 '按装配表回填装配日期（%s）' % p['kind'], 0, batch))
    cur.execute('INSERT OR REPLACE INTO vsrc(veh_id,field,src,state,updated_at,updated_by) VALUES(?,?,?,?,?,?)',
                (p['sid'], 'dasm', '装配表回填', '有值', now(), '黄兼顺'))
    n += 1
c.commit()
c.close()
print('已写 %d 台，批次 %s' % (n, batch))
print('刷新只读快照…')
server.export_pack()
print('完成。要回退：界面批量维护页点「撤销」，或 py -c "import server;print(server.do_undo(\'%s\'))"' % batch)
