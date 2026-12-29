# -*- coding: utf-8 -*-
"""导入《五合一仪表故障代码 V1.19》（用户 2026-12-29 提供，冲突以本表为准）。

要点（均已实测核对，勿凭记忆改）：
1. 区块小标题就是「部位判据」，本表 2 个 sheet 共 9 个区块标题、10 个取数区间。
   sheet1：行6 横排 6 块（PDU1 / TM1 / TM2 / EPS / ACM / DCDC），行68 另起 PDU2；
   sheet2：行1 PDU2-从驱、行30 PDU3-ISG、行93 TM3（GCU）。
2. 各块列位不一样（DCDC 块没有 DBC 列，客户码在 AW；GCU 块等级在 F 列），
   所以列位在 BLOCKS 里逐块写死，不做自动推断。
3. 唯一键仍是 (code_norm, ctrl_id, vendor, variant)：老库 vendor 全空，先把这批
   五合一码的 vendor 回填成「汇川」再按新表 upsert，重导不会重复建行。
4. 2038 在老库有两行不同含义（开盖互锁 / CANB DCDC 节点丢失），新表里
   2031=开盖互锁、2038=CANB DCDC。老的那行「开盖互锁·2038」标为「已合并」而不是删掉，
   留痕可查、可回退。
5. 新表未收录的老码（1137 条）一律不动。

用法：
  python 导入_五合一V119.py                # 预览，不写库
  python 导入_五合一V119.py --apply        # 写库（自动备份）
  python 导入_五合一V119.py --apply --db <别的库副本>
"""
import os, sys, json, sqlite3, shutil, zipfile, datetime
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XLSX = os.path.join(ROOT, '源数据', '五合一仪表故障代码V1.19.xlsx')
DBP = os.path.join(ROOT, 'db', 'lgmg_pro.db')
BAK = os.path.join(ROOT, 'db', 'backup')
CTRL = '五合一（多合一控制器）'
VENDOR = '汇川'
SRC_SET = '五合一仪表故障代码V1.19'
LIMA = datetime.timezone(datetime.timedelta(hours=-5))

NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'

# 区块 -> (取数列名, 起行, 止行, 仪表提示语, 规范部位名, 部位说明)
BLOCKS = [
    ('PDU1部分故障说明', dict(name='B', dbc='C', inv='D', code='E', lv='H', vlv='I'), 8, 67,
     '显示：多合一故障，请检修', '多合一主控柜·PDU1 主回路',
     '主驱/辅驱主接触器、预充、互锁、CAN 主站、除霜/加热/空调/慢充接触器'),
    ('PDU2部分故障说明', dict(name='B', dbc='C', inv='D', code='E', lv='H', vlv='I'), 70, 102,
     '显示：多合一故障，请检修', '多合一主控柜·PDU2 回路', '第二组主回路接触器与预充（2060 段）'),
    ('PDU2部分故障说明-从驱', dict(name='B', dbc='C', inv='D', code='E', lv='H', vlv=''), 3, 25,
     '', '多合一主控柜·PDU2 从驱', '从驱/辅驱回路专用码（7001 段）'),
    ('PDU3部分故障说明-ISG', dict(name='B', dbc='C', inv='D', code='E', lv='H', vlv=''), 32, 86,
     '', 'ISG 发电/启动一体控制器', 'ISG 侧回路（7031 段）'),
    ('TM1驱动电机故障信息', dict(name='M', dbc='N', inv='O', code='P', lv='Q', vlv='R'), 8, 102,
     '电机系统故障', '1 号驱动电机控制器（TM1）', '电机本体、IGBT、霍尔、调谐、报文'),
    ('TM2 驱动电机故障信息', dict(name='U', dbc='V', inv='W', code='X', lv='Y', vlv='Z'), 8, 102,
     '电机系统故障', '2 号驱动电机控制器（TM2）', '电机本体、IGBT、霍尔、调谐、报文'),
    ('EPS油泵电机故障信息', dict(name='AC', dbc='AD', inv='AE', code='AF', lv='AG', vlv='AH'), 8, 102,
     '转向故障，请检修', '转向油泵电机（EPS）', '转向系统；这里的“输出过流”指转向泵电机/泵负载'),
    ('ACM电机故障信息', dict(name='AK', dbc='AL', inv='AM', code='AN', lv='AO', vlv='AP'), 8, 102,
     '空压机故障，请检修', '空压机电机（ACM）', '打气泵；这里的“输出过流”指空压机电机/泵负载'),
    ('DCDC 故障信息', dict(name='AU', dbc='', inv='AV', code='AW', lv='AX', vlv='AY'), 8, 102,
     'DCDC故障，请检修', 'DC-DC 变换器', '低压供电模块（2500 段）'),
    ('TM3（GCU） 发电机故障信息', dict(name='B', dbc='C', inv='D', code='E', lv='F', vlv=''), 95, 172,
     '', '发电机控制器（GCU）', '发电控制、励磁、输出过流等（7101 段）'),
]
# 老库里有、新表没收录的区块：部位名一并登记，前端筛选才不会漏
SHEET2 = {'PDU2部分故障说明-从驱', 'PDU3部分故障说明-ISG', 'TM3（GCU） 发电机故障信息'}
LEGACY_BLOCKS = [
    ('PDU3部分故障说明', '多合一主控柜·PDU3（旧表遗留）', '新版把该块拆成 7031 段（PDU3-ISG），旧 57 条待对照'),
    ('PDU4部分故障说明', '多合一主控柜·PDU4（旧表遗留）', '新版未收录，沿用旧数据'),
    ('PDU5部分故障说明', '多合一主控柜·PDU5（旧表遗留）', '新版未收录，沿用旧数据'),
    ('PDU6部分故障说明', '多合一主控柜·PDU6（旧表遗留）', '新版未收录，沿用旧数据'),
    ('PDU7部分故障说明', '多合一主控柜·PDU7（旧表遗留）', '新版未收录，沿用旧数据'),
    ('PDU8部分故障说明', '多合一主控柜·PDU8（旧表遗留）', '新版未收录，沿用旧数据'),
    ('TM3驱动电机故障信息', '3 号驱动电机控制器（TM3·旧表遗留）', '新版未单列，沿用旧数据'),
    ('TM4驱动电机故障信息', '4 号驱动电机控制器（TM4·旧表遗留）', '新版未单列，沿用旧数据'),
    ('RE1制动电阻故障信息', '制动电阻 1（RE1·旧表遗留）', '新版未收录，沿用旧数据'),
    ('RE2制动电阻故障信息', '制动电阻 2（RE2·旧表遗留）', '新版未收录，沿用旧数据'),
    ('举升电机故障信息', '举升电机（旧表遗留）', '新版未收录，沿用旧数据'),
    ('五合一控制器故障码7501-7800', '多合一控制器·7501 段（旧表遗留）', '新版未收录，沿用旧数据'),
    ('五合一故障（11101~11500）', '多合一控制器·11101 段（旧表遗留）', '新版未收录，沿用旧数据'),
]


def now():
    return datetime.datetime.now(LIMA).strftime('%Y-%m-%d %H:%M:%S')


def load_sheets():
    z = zipfile.ZipFile(XLSX)
    sst = [''.join(t.text or '' for t in si.iter(NS + 't'))
           for si in ET.fromstring(z.read('xl/sharedStrings.xml')).iter(NS + 'si')]

    def load(path):
        sh = ET.fromstring(z.read(path))
        cells = {}
        for c in sh.iter(NS + 'c'):
            v = c.find(NS + 'v')
            t = c.get('t')
            if t == 's' and v is not None:
                txt = sst[int(v.text)]
            elif t == 'inlineStr':
                txt = ''.join(x.text or '' for x in c.iter(NS + 't'))
            elif v is not None:
                txt = v.text
            else:
                txt = ''
            if txt not in (None, ''):
                cells[c.get('r')] = txt.strip()
        return cells

    return load('xl/worksheets/sheet1.xml'), load('xl/worksheets/sheet2.xml')


def parse():
    S1, S2 = load_sheets()
    rows = []
    for blk, m, r0, r1, panel, sub, snote in BLOCKS:
        C = S2 if blk in SHEET2 else S1
        for r in range(r0, r1 + 1):
            code = C.get('%s%d' % (m['code'], r), '').strip()
            if not code.isdigit():
                continue
            rows.append({
                'code': code, 'block': blk, 'subsys': sub, 'snote': snote, 'panel': panel,
                'name': C.get('%s%d' % (m['name'], r), ''),
                'dbc': C.get('%s%d' % (m['dbc'], r), '') if m['dbc'] else '',
                'err': C.get('%s%d' % (m['inv'], r), ''),
                'lv': C.get('%s%d' % (m['lv'], r), ''),
                'vlv': C.get('%s%d' % (m['vlv'], r), '') if m['vlv'] else '',
                'sheet': '五合一2000-2599' if C is S1 else '五合一故障-7001-7300',
                'row': r,
            })
    return rows


LV_NUM = {'一级': 1, '二级': 2, '三级': 3}


def num_of_vlv(s):
    s = (s or '').strip()
    return int(s) if s.isdigit() else None


def norm(s):
    return (s or '').replace('(', '（').replace(')', '）').replace(' ', '').strip()


def plan(db):
    rows = parse()
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    cur = c.cursor()
    cur.execute('PRAGMA table_info(fc)')
    cols = {r[1] for r in cur.fetchall()}
    has_new = 'subsys' in cols and 'panel_msg' in cols and 'veh_lv' in cols
    old = [dict(r) for r in cur.execute(
        'SELECT * FROM fc WHERE ctrl_id=?', (CTRL,)).fetchall()]

    by_code = {}
    for o in old:
        by_code.setdefault(o['code_norm'], []).append(o)

    upd, ins, off, same = [], [], [], []
    for r in rows:
        cands = by_code.get(r['code'], [])
        cands = [o for o in cands if norm(o['name_cn']) == norm(r['name'])] or \
                [o for o in cands if o['status'] == '启用'] or cands
        if not cands:
            ins.append(r)
            continue
        o = sorted(cands, key=lambda x: (0 if norm(x['name_cn']) == norm(r['name']) else 1,
                                         0 if x['variant'] == '' else 1, x['id']))[0]
        # 同码但名字不同的其它行：留痕停用（2038 那种旧表错位）
        for x in by_code.get(r['code'], []):
            if x['id'] != o['id'] and norm(x['name_cn']) != norm(r['name']) and x['status'] == '启用':
                off.append({'id': x['id'], 'code': x['code'], 'name': x['name_cn'], 'new': r['name']})
        if (o['name_cn'] or '') == r['name'] and o['block'] == r['block'] and \
           (o['level_raw'] or '') == r['lv'] and (o.get('subsys') or '') == r['subsys']:
            same.append(o['code'])
        upd.append((r, o))
    c.close()
    return {'rows': rows, 'upd': upd, 'ins': ins, 'off': off, 'same': same, 'has_new': has_new}


def apply(db):
    P = plan(db)
    os.makedirs(BAK, exist_ok=True)
    dst = os.path.join(BAK, 'lgmg_pro_%s.db' % datetime.datetime.now(LIMA).strftime('%Y%m%d_%H%M%S'))
    src = sqlite3.connect(db)
    src.execute('VACUUM INTO ?', (dst,))
    src.close()

    batch = '故障码V1.19-' + datetime.datetime.now(LIMA).strftime('%Y%m%d-%H%M%S')
    c = sqlite3.connect(db)
    cur = c.cursor()
    cur.execute('PRAGMA table_info(fc)')
    cols = {r[1] for r in cur.fetchall()}
    if 'subsys' not in cols:
        cur.execute("ALTER TABLE fc ADD COLUMN subsys TEXT DEFAULT ''")
    if 'panel_msg' not in cols:
        cur.execute("ALTER TABLE fc ADD COLUMN panel_msg TEXT DEFAULT ''")
    if 'veh_lv' not in cols:
        cur.execute('ALTER TABLE fc ADD COLUMN veh_lv INTEGER')
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fc_block'").fetchone():
        cur.execute('''CREATE TABLE fc_block(block_raw TEXT PRIMARY KEY, subsys TEXT DEFAULT '',
            note TEXT DEFAULT '', panel_msg TEXT DEFAULT '', kind TEXT DEFAULT '', ord INTEGER DEFAULT 0)''')
    # vendor 回填（唯一键含 vendor，必须先统一，否则 upsert 会撞出重复行）
    n_v = cur.execute("UPDATE fc SET vendor=? WHERE ctrl_id=? AND (vendor IS NULL OR vendor='')",
                      (VENDOR, CTRL)).rowcount
    n_upd = 0
    for r, o in P['upd']:
        ext = {}
        try:
            ext = json.loads(o['ext_json'] or '{}') or {}
        except Exception:
            ext = {}
        if r['err']:
            ext['err'] = r['err']
        if r['dbc']:
            ext['dbc'] = r['dbc']
        cur.execute('''UPDATE fc SET name_cn=?, block=?, level_raw=?, level_num=?, dbc_var=?,
                subsys=?, panel_msg=?, veh_lv=?, ext_json=?, src_sheet=?, src_row=?, src_ver=?,
                upd_at=?, rev=rev+1, status='启用' WHERE id=?''',
                    (r['name'], r['block'], r['lv'], LV_NUM.get(r['lv'].strip()), r['dbc'] or o['dbc_var'] or '',
                     r['subsys'], r['panel'], num_of_vlv(r['vlv']), json.dumps(ext, ensure_ascii=False),
                     r['sheet'], r['row'], 'V1.19', now(), o['id']))
        n_upd += 1
    n_off = 0
    for x in P['off']:
        cur.execute("""UPDATE fc SET status='已合并', upd_at=?,
                remark=CASE WHEN remark IS NULL OR remark='' THEN ? ELSE remark||'；'||? END
                WHERE id=?""",
                    (now(), '旧表错位：新版把“%s”归到 %s（V1.19 修正）' % (x['name'], x['new']),
                     '旧表错位：新版把“%s”归到 %s（V1.19 修正）' % (x['name'], x['new']), x['id']))
        n_off += 1
    n_ins = 0
    for r in P['ins']:
        ext = {'err': r['err']} if r['err'] else {}
        cur.execute('''INSERT INTO fc(code,code_norm,ctrl_id,vendor,variant,block,level_raw,level_num,
                name_cn,dbc_var,subsys,panel_msg,veh_lv,ext_json,src_kind,src_set,src_sheet,src_row,
                src_ver,status,rev,upd_at)
                VALUES(?,?,?,?,'',?,?,?,?,?,?,?,?,?,'厂家表',?,?,?,?,'启用',1,?)''',
                    (r['code'], r['code'], CTRL, VENDOR, r['block'], r['lv'], LV_NUM.get(r['lv'].strip()),
                     r['name'], r['dbc'], r['subsys'], r['panel'], num_of_vlv(r['vlv']),
                     json.dumps(ext, ensure_ascii=False), SRC_SET, r['sheet'], r['row'], 'V1.19', now()))
        n_ins += 1
    # 部位字典：新版 10 块 + 旧表遗留 13 块
    dic = []
    for i, (blk, m, r0, r1, panel, sub, snote) in enumerate(BLOCKS):
        dic.append((blk, sub, snote, panel, '新版V1.19', (i + 1) * 10))
    for i, (blk, sub, note) in enumerate(LEGACY_BLOCKS):
        dic.append((blk, sub, note, '', '旧表遗留', 500 + i))
    for blk, sub, note, panel, kind, o in dic:
        cur.execute('''INSERT INTO fc_block(block_raw,subsys,note,panel_msg,kind,ord)
                       VALUES(?,?,?,?,?,?)
                       ON CONFLICT(block_raw) DO UPDATE SET subsys=excluded.subsys, note=excluded.note,
                       panel_msg=excluded.panel_msg, kind=excluded.kind, ord=excluded.ord''',
                    (blk, sub, note, panel, kind, o))
    # 字典没登记、库里却存在的区块，补一条占位（部位留空=前端归“其他”），保证不漏码也不乱标部位
    for r in cur.execute("SELECT DISTINCT block FROM fc WHERE block<>'' AND block NOT IN (SELECT block_raw FROM fc_block)"):
        cur.execute("INSERT INTO fc_block(block_raw,subsys,note,kind,ord) VALUES(?,?,?,'未登记',900)",
                    (r[0], '', '字典未登记，暂归“其他”'))
    # 全库按字典补部位与仪表提示语（只补空的，不覆盖手工改过的）
    n_sub = cur.execute('''UPDATE fc SET
            subsys=(SELECT subsys FROM fc_block b WHERE b.block_raw=fc.block),
            panel_msg=COALESCE(NULLIF(panel_msg,''),(SELECT panel_msg FROM fc_block b WHERE b.block_raw=fc.block))
            WHERE status='启用' AND (subsys IS NULL OR subsys='')
            AND block IN (SELECT block_raw FROM fc_block WHERE subsys<>'')''').rowcount
    cur.execute('INSERT OR REPLACE INTO fc_imp(batch,kind,n,ts,src_ver,note) VALUES(?,?,?,?,?,?)',
                (batch, '五合一V1.19覆盖', n_upd + n_ins, now(), 'V1.19',
                 '区块归位/等级补全/部位维度写入；停用旧表错位行 %d 条；vendor 回填 %d 条；按字典补部位 %d 条'
                 % (n_off, n_v, n_sub)))
    c.commit()
    c.close()
    return {'batch': batch, 'bak': os.path.basename(dst), 'upd': n_upd, 'ins': n_ins,
            'off': n_off, 'vendor': n_v, 'sub': n_sub}


def main():
    argv = sys.argv[1:]
    db = DBP
    if '--db' in argv:
        db = argv[argv.index('--db') + 1]
    P = plan(db)
    print('新版 xlsx：%s' % XLSX)
    print('解析到 %d 条，涉及 %d 个区块' % (len(P['rows']), len({r['block'] for r in P['rows']})))
    print('  将就地更新 %d 条 / 新增 %d 条 / 停用旧表错位行 %d 条' % (len(P['upd']), len(P['ins']), len(P['off'])))
    for x in P['off']:
        print('    停用：%s %s（新版该码是「%s」）' % (x['code'], x['name'], x['new']))
    for r in P['ins']:
        print('    新增：%s %s（%s）' % (r['code'], r['name'], r['block']))
    if not P['has_new']:
        print('  提示：库里还没 subsys/panel_msg/veh_lv 列，--apply 时会自动加上')
    if '--apply' not in argv:
        print('预览模式，未写库。确认无误后加 --apply 执行（写前自动备份）。')
        return
    r = apply(db)
    print('已写库：更新 %(upd)d 条、新增 %(ins)d 条、停用 %(off)d 条、回填供应商 %(vendor)d 条' % r)
    print('  批次 %(batch)s' % r)
    print('  写前备份 db\\backup\\%(bak)s' % r)


if __name__ == '__main__':
    main()
