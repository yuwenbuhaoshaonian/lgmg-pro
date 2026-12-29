# -*- coding: utf-8 -*-
r"""把第一代故障码字典（data\codes\*.js + sup.js）导入 PRO 库的 fc_* 表。

用法（在 PRO 根目录）：
    runtime\python.exe tools\导入_故障码.py                  # 只预览，不写库
    runtime\python.exe tools\导入_故障码.py --apply           # 写活库（写前自动备份）
    runtime\python.exe tools\导入_故障码.py --apply --db C:\..\_pro_fc\db\lgmg_pro.db

设计要点：
  · 唯一键 = (码, 控制器, 供应商, 下级变体)；同码不同含义自动降级加"下级"，逐条记冲突清单
  · 重导用 upsert（同键同名的就地更新），保证 fc.id 稳定，现场自己挂的经验 tip 不会被冲掉
  · 厂家来源的经验 tip 每次重导先清掉再写；来源为"现场"的永久保留
"""
import os
import sys
import json
import csv
import glob
import sqlite3
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server  # noqa: E402

SRC_DATA = r'C:\Users\100280\Doubao\测试版\当前桌面版\data'
SRC_CODES = os.path.join(SRC_DATA, 'codes')
LIMA = datetime.timezone(datetime.timedelta(hours=-5))
LINE2KIND = {'truck': '新能源', 'kw': '矿挖'}

# 保留进 fc.ext_json 的源字段（"这码出现时车会怎样 / 是什么故障 / 涉及什么件"）
EXT_KEYS = ['hv', 'power', 'charge', 'regen', 'lamp', 'mil', 'part',
            'mode', 'desc', 'report', 'unman', 'vehcode', 'dtc2', 'canceldur']

VENDOR_KEYS = [
    ('启源', '启源'), ('伊恩', '伊恩'), ('宁德', '宁德'), ('蓝海华腾', '蓝海华腾'),
    ('中德', '中德'), ('潍柴', '潍柴'), ('玉柴', '玉柴'), ('博世', '博世'),
    ('汇川', '汇川'), ('双特', '西安双特'), ('赫行', '赫行'), ('MTE', 'MTE'),
    ('凯博', '凯博易控'), ('绿控', '绿控'),
]

FIELD_MAP = {
    'tck': {'code': 'code', 'name': 'name_cn', 'ctrl': 'ctrl_id', 'sheet': 'src_sheet',
            'block': 'block', 'level': 'level_raw(+level_num)', 'dbc': 'dbc_var',
            'en': 'name_en', 'spn': 'spn', 'fmi': 'fmi', 'cond': 'cond',
            'reason': 'reason', 'cancel': 'cancel', 'dur': 'dur_ms',
            'dur2': 'dur_ms(备用列)', 'dur3': 'dur_ms(备用列)',
            'act': 'act', 'guide': 'fc_tip.step', 'cust': 'fc_alias(客户码)', 'k': '',
            'row': 'src_row', 'seq': '', 'col': '', 'fcnt': '', 'comp': 'remark(成分)',
            'invc': 'remark(内部变量)', 'invl': 'remark(显示等级)', 'tip': 'remark(弹窗文案)',
            'note': 'remark', 'note2': 'remark', 'src': 'remark'},
    'exc': {'code': 'code', 'name': 'name_cn', 'en': 'name_en', 'src': 'remark',
            'srcFull': 'ctrl_id', 'ctrl': 'ctrl_id', 'spn': 'spn', 'fmi': 'fmi',
            'popup': 'popup', 'buzz': 'buzz', 'inCur': 'in_cur', 'inHist': 'in_hist',
            'step': 'fc_tip.step', 'parts': 'fc_tip.parts', 'syn': 'fc_alias(同义)',
            'nocode': 'no_code', 'canPort': 'can_port', 'canId': 'can_id',
            'enSec': 'remark', 'sheet': 'src_sheet', 'block': 'block', 'row': 'src_row',
            'seq': '', 'k': '', 'remark': 'remark'},
    'sup': {'c': 'ctrl_id', 'v': 'vendor', 'o': 'remark(定义方)', 't': 'variant',
            'lc': 'code', 'ln': 'name_cn', 'n': 'name_cn', 'lv': 'level_raw',
            'step': 'cond(诊断条件)', 'src': 'src_sheet', 'loc': 'block',
            'ver': 'src_ver', 'k': '', 'note': 'remark', 'sd': 'sys_cls',
            'spn': 'spn', 'fmi': 'fmi', 'en': 'name_en', 'pop': 'popup',
            'fail': 'fc_tip.step(可能原因)', 'part': 'fc_tip.parts',
            'model': 'remark(适用机型)', 'sc': 'fc_alias(原始码)', 'ss': 'remark(原始码形式)',
            'cat': ''},
}
for _k in EXT_KEYS:
    FIELD_MAP['tck'].setdefault(_k, 'ext_json')
    FIELD_MAP['exc'].setdefault(_k, 'ext_json')

UPD_COLS = ['block', 'level_raw', 'level_num', 'name_cn', 'name_en', 'spn', 'fmi', 'dbc_var',
            'popup', 'buzz', 'in_cur', 'in_hist', 'cond', 'reason', 'cancel', 'dur_ms', 'act',
            'sys_cls', 'no_code', 'can_port', 'can_id', 'remark', 'ext_json', 'src_kind',
            'src_set', 'src_sheet', 'src_row', 'src_ver', 'status', 'rev', 'upd_at']


def load_js(path):
    s = open(path, encoding='utf-8-sig').read().strip()
    s = s[s.index('{'):]
    while s and s[-1] in '); \t\r\n':
        s = s[:-1]
    return json.loads(s)


def guess_vendor(sheet):
    for k, v in VENDOR_KEYS:
        if k in (sheet or ''):
            return v
    return ''


def level_num(raw):
    if raw is None:
        return None
    t = str(raw).strip()
    if t in ('1', '一级', '1级'):
        return 1
    if t in ('2', '二级', '2级'):
        return 2
    if t in ('3', '三级', '3级'):
        return 3
    for d, n in (('三', 3), ('二', 2), ('一', 1)):
        if d in t:
            return n
    tail = t.replace('级', '').replace('故障', '').strip()
    if tail.isdigit():
        return int(tail)
    return None


def parse_dur(r):
    pairs = []
    for k in ('dur', 'dur2', 'dur3'):
        v = r.get(k)
        if v not in (None, ''):
            pairs.append('%s=%s' % (k, v))
    val = None
    for k in ('dur', 'dur2', 'dur3'):
        v = r.get(k)
        if v not in (None, ''):
            try:
                val = int(float(v))
            except Exception:
                val = None
            break
    return val, pairs


def build():
    rows, tips, aliases, legends = [], [], [], []
    ctrls, impmap, seen = {}, [], set()

    def note_map(kind, f):
        if (kind, f) in seen:
            return
        seen.add((kind, f))
        impmap.append((kind, f, FIELD_MAP.get(kind, {}).get(f, '')))

    for p in sorted(glob.glob(os.path.join(SRC_CODES, '*.js'))):
        if os.path.basename(p) == '_common.js':
            continue
        d = load_js(p)
        kind = 'tck' if d.get('line') == 'truck' else 'exc'
        k2 = LINE2KIND[d.get('line')]
        for r in d.get('records', []):
            for f in r.keys():
                note_map(kind, f)
            ctrl = r.get('ctrl') or ''
            sheet = r.get('sheet') or d.get('sheet') or ''
            code = '' if r.get('code') is None else str(r.get('code')).strip()
            vendor = guess_vendor(sheet)
            dms, dpairs = parse_dur(r)
            remark = []
            if len(dpairs) > 1:
                remark.append('原表多列时长: ' + ', '.join(dpairs))
            if r.get('comp'):
                remark.append('成分: ' + str(r.get('comp')))
            if r.get('src'):
                remark.append('源表缩写: ' + str(r.get('src')))
            if r.get('enSec'):
                remark.append('子机型: ' + str(r.get('enSec')))
            ext = {k: r[k] for k in EXT_KEYS if r.get(k) not in (None, '')}
            rows.append(dict(
                code=code, code_norm=code.upper(), ctrl_id=ctrl, vendor=vendor, variant='',
                block=r.get('block') or '', level_raw=r.get('level') or '',
                level_num=level_num(r.get('level')),
                name_cn=(r.get('name') or r.get('ln') or '').strip(), name_en=r.get('en') or '',
                spn=str(r.get('spn') or ''), fmi=str(r.get('fmi') or ''), dbc_var=r.get('dbc') or '',
                popup=r.get('popup') or '', buzz=r.get('buzz') or '',
                in_cur=r.get('inCur') or '', in_hist=r.get('inHist') or '',
                cond=r.get('cond') or '', reason=r.get('reason') or '', cancel=r.get('cancel') or '',
                dur_ms=dms, act=r.get('act') or '', sys_cls='',
                no_code=1 if r.get('nocode') else 0,
                can_port=r.get('canPort') or '', can_id=r.get('canId') or '',
                remark='; '.join(remark), ext_json=json.dumps(ext, ensure_ascii=False) if ext else '',
                src_kind=kind, src_set=d.get('id') or '', src_sheet=sheet, src_row=r.get('row'),
                src_ver=(d.get('meta') or {}).get('ver') or '',
            ))
            ctrls.setdefault(ctrl, {'line': k2, 'n': 0, 'vendor': ''})
            ctrls[ctrl]['n'] += 1
            if r.get('step') or r.get('parts'):
                tips.append((code, ctrl, vendor, r.get('step') or '', r.get('parts') or '',
                             '厂家表', k2))
            if r.get('guide'):
                tips.append((code, ctrl, vendor, r.get('guide') or '', '', '厂家表(指导)', k2))
            for a in (r.get('syn') or []):
                aliases.append((code, ctrl, vendor, str(a), '同义'))
            cust = str(r.get('cust') or '').strip()
            if cust and cust != code:
                aliases.append((code, ctrl, vendor, cust, '客户码'))

    sp = os.path.join(SRC_DATA, 'sup.js')
    if os.path.exists(sp):
        for r in load_js(sp).get('recs', []):
            for f in r.keys():
                note_map('sup', f)
            code = str(r.get('lc') or '').strip()
            remark = []
            if r.get('o'):
                remark.append('定义方: ' + str(r.get('o')))
            if r.get('note'):
                remark.append(str(r.get('note')))
            if r.get('model'):
                remark.append('适用机型: ' + str(r.get('model')))
            if r.get('ss'):
                remark.append('原始码形式: ' + str(r.get('ss')))
            if r.get('loc'):
                remark.append('源表位置: ' + str(r.get('loc')))
            rows.append(dict(
                code=code, code_norm=code.upper(), ctrl_id=r.get('c') or '', vendor=r.get('v') or '',
                variant=r.get('t') or '', block=r.get('loc') or '',
                level_raw=r.get('lv') or '', level_num=level_num(r.get('lv')),
                name_cn=(r.get('n') or r.get('ln') or '').strip(), name_en=r.get('en') or '',
                spn=str(r.get('spn') or ''), fmi=str(r.get('fmi') or ''), dbc_var='',
                popup=r.get('pop') or '', buzz='', in_cur='', in_hist='',
                cond=r.get('step') or '', reason=r.get('fail') or '', cancel='', dur_ms=None, act='',
                sys_cls=r.get('sd') or '', no_code=0, can_port='', can_id='',
                remark='; '.join(remark), ext_json='', src_kind='sup', src_set='sup',
                src_sheet=r.get('src') or '', src_row=None, src_ver=r.get('ver') or '',
            ))
            if r.get('fail') or r.get('part'):
                tips.append((code, r.get('c') or '', r.get('v') or '', r.get('fail') or '',
                             r.get('part') or '', '厂家表(可能原因)', '通用'))
            al = str(r.get('sc') or '').strip()
            if al:
                aliases.append((code, r.get('c') or '', r.get('v') or '', al, '原始码'))
            ck = r.get('c') or ''
            ctrls.setdefault(ck, {'line': '通用', 'n': 0, 'vendor': r.get('v') or ''})
            ctrls[ck]['n'] += 1

    cm = os.path.join(SRC_CODES, '_common.js')
    if os.path.exists(cm):
        c = load_js(cm)
        for k, v in (c.get('truck', {}).get('legend') or {}).items():
            kd = '弹窗文案' if str(k).endswith('_tip') else '等级含义'
            legends.append((kd, str(v), str(k)))
        for t in (c.get('truck', {}).get('tipmap') or []):
            legends.append(('批量提示', str(t.get('text')),
                            json.dumps(t.get('codes') or [], ensure_ascii=False)))
    return rows, tips, aliases, legends, ctrls, impmap


def apply(rows, tips, aliases, legends, ctrls, impmap, dbp):
    bak = server.bak() if os.path.abspath(dbp) == os.path.abspath(server.DBP) else ''
    c = sqlite3.connect(dbp)
    cur = c.cursor()
    for sql in server.FC_DDL:
        cur.execute(sql)
    cols = [x[1] for x in cur.execute('PRAGMA table_info(fc)')]
    if 'ext_json' not in cols:
        cur.execute("ALTER TABLE fc ADD COLUMN ext_json TEXT DEFAULT ''")
    # 只清派生表；fc 走 upsert 保 id 稳定；厂家来源的经验重写，现场来源保留
    for t in ('fc_ctrl', 'fc_legend', 'fc_impmap', 'fc_imp'):
        cur.execute('DELETE FROM "%s"' % t)
    cur.execute("DELETE FROM fc_tip WHERE src LIKE '厂家表%'")

    now = datetime.datetime.now(LIMA).strftime('%Y-%m-%d %H:%M:%S')
    batch = '故障码导入-' + datetime.datetime.now(LIMA).strftime('%Y%m%d-%H%M%S')
    for i, (name, info) in enumerate(sorted(ctrls.items(), key=lambda x: -x[1]['n'])):
        cur.execute('INSERT OR REPLACE INTO fc_ctrl(id,name,vendor,line,note,ord) VALUES(?,?,?,?,?,?)',
                    (name, name, info.get('vendor') or '', info.get('line') or '', '共 %d 条' % info['n'], i))

    ins_cols = ['code', 'code_norm', 'ctrl_id', 'vendor', 'variant', 'block', 'level_raw', 'level_num',
                'name_cn', 'name_en', 'spn', 'fmi', 'dbc_var', 'popup', 'buzz', 'in_cur', 'in_hist',
                'cond', 'reason', 'cancel', 'dur_ms', 'act', 'sys_cls', 'no_code', 'can_port',
                'can_id', 'remark', 'ext_json', 'src_kind', 'src_set', 'src_sheet', 'src_row',
                'src_ver', 'status', 'rev', 'upd_at']
    ins_sql = 'INSERT INTO fc(%s) VALUES(%s)' % (','.join(ins_cols), ','.join(['?'] * len(ins_cols)))

    def vals(r, variant):
        return (r['code'], r['code_norm'], r['ctrl_id'], r['vendor'], variant, r['block'],
                r['level_raw'], r['level_num'], r['name_cn'], r['name_en'], r['spn'], r['fmi'],
                r['dbc_var'], r['popup'], r['buzz'], r['in_cur'], r['in_hist'], r['cond'],
                r['reason'], r['cancel'], r['dur_ms'], r['act'], r['sys_cls'], r['no_code'],
                r['can_port'], r['can_id'], r['remark'], r['ext_json'], r['src_kind'], r['src_set'],
                r['src_sheet'], r['src_row'], r['src_ver'], '启用', 0, now)

    idmap, conflict_rows, lost, merged = {}, [], [], []
    for r in rows:
        cands = []
        for v in (r['variant'], r['block'] or '',
                  (r['block'] or '') + '#' + str(r['src_row'])):
            if v not in cands:
                cands.append(v)
        chosen, mode = None, None
        for v in cands:
            ex = cur.execute('SELECT id,name_cn FROM fc WHERE code_norm=? AND ctrl_id=? AND vendor=? '
                             'AND variant=?', (r['code_norm'], r['ctrl_id'], r['vendor'], v)).fetchone()
            if ex is None:
                chosen, mode = v, 'new'
                break
            if (ex[1] or '') == (r['name_cn'] or ''):
                chosen, mode = v, 'same'
                merged.append((r['code'], r['ctrl_id'], r['vendor'], r['name_cn'], v))
                break
        if chosen is None:
            base = cands[-1] or ''
            i = 1
            while True:
                v = '%s#%d' % (base, i)
                ex = cur.execute('SELECT id,name_cn FROM fc WHERE code_norm=? AND ctrl_id=? AND vendor=? '
                                 'AND variant=?', (r['code_norm'], r['ctrl_id'], r['vendor'], v)).fetchone()
                if ex is None:
                    chosen, mode = v, 'new'
                    break
                if (ex[1] or '') == (r['name_cn'] or ''):
                    chosen, mode = v, 'same'
                    merged.append((r['code'], r['ctrl_id'], r['vendor'], r['name_cn'], v))
                    break
                i += 1
                if i > 60:
                    lost.append((r['code'], r['ctrl_id'], r['vendor'], r['block'], r['src_sheet'],
                                 r['name_cn']))
                    break
            if chosen is None:
                continue
        try:
            if mode == 'new':
                cur.execute(ins_sql, vals(r, chosen))
            else:
                sets = ','.join('%s=?' % cn for cn in UPD_COLS)
                cur.execute('UPDATE fc SET %s WHERE code_norm=? AND ctrl_id=? AND vendor=? AND variant=?'
                            % sets, vals(r, chosen)[5:] + (r['code_norm'], r['ctrl_id'], r['vendor'], chosen))
        except sqlite3.Error as e:
            lost.append((r['code'], r['ctrl_id'], r['vendor'], r['block'], r['src_sheet'], r['name_cn']))
            continue
        if chosen != r['variant']:
            conflict_rows.append((r['code'], r['ctrl_id'], r['vendor'], r['block'], r['src_sheet'],
                                  r['name_cn'], chosen))
        fid = cur.execute('SELECT id FROM fc WHERE code_norm=? AND ctrl_id=? AND vendor=? AND variant=?',
                          (r['code_norm'], r['ctrl_id'], r['vendor'], chosen)).fetchone()
        if fid:
            idmap[(r['code'], r['ctrl_id'], r['vendor'])] = fid[0]
            if r['src_kind'] == 'sup':
                kind, note = '通用', '系统大类: %s' % (r['sys_cls'] or '未知')
            else:
                kind, note = LINE2KIND.get('truck' if r['src_kind'] == 'tck' else 'kw'), ''
            cur.execute('INSERT OR IGNORE INTO fc_apply(fc_id,target_kind,note) VALUES(?,?,?)',
                        (fid[0], kind, note))

    nfc = cur.execute('SELECT COUNT(*) FROM fc').fetchone()[0]
    ntip = 0
    for (code, ctrl, vendor, step, parts, src, kind) in tips:
        fid = idmap.get((code, ctrl, vendor))
        if not fid or not (step or parts):
            continue
        cur.execute('INSERT INTO fc_tip(fc_id,step,parts,author,src,ts,hits,img,target_kind,status) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?)', (fid, step, parts, '', src, now, 0, '', kind, '正常'))
        ntip += 1
    nal = 0
    for (code, ctrl, vendor, alias, kd) in aliases:
        fid = idmap.get((code, ctrl, vendor))
        if not fid:
            continue
        cur.execute('INSERT OR IGNORE INTO fc_alias(fc_id,alias_code,kind,note) VALUES(?,?,?,?)',
                    (fid, alias, kd, ''))
        nal += 1
    for (kd, text, codes) in legends:
        cur.execute('INSERT INTO fc_legend(ctrl_id,kind,text,codes_json,src_set) VALUES(?,?,?,?,?)',
                    ('', kd, text, codes, ''))
    for (sk, sf, tf) in impmap:
        cur.execute('INSERT OR REPLACE INTO fc_impmap(src_kind,src_field,target_field,note) VALUES(?,?,?,?)',
                    (sk, sf, tf, ''))
    cur.execute('INSERT OR REPLACE INTO fc_imp(batch,kind,n,ts,src_ver,note) VALUES(?,?,?,?,?,?)',
                (batch, '全量', nfc, now, '第一代 V2.0.0(2026-11-26)', 'TCK+EXC+sup 全量导入/UPSERT'))
    c.commit()
    stats = dict(n=nfc, tip=ntip, alias=nal, legend=len(legends),
                 conflict=len(conflict_rows), merged=len(merged), lost=len(lost),
                 batch=batch, bak=bak)
    c.close()
    return stats, conflict_rows, lost, merged


def report(rows, tips, aliases, legends, ctrls, impmap):
    bk = {}
    for r in rows:
        bk[r['src_kind']] = bk.get(r['src_kind'], 0) + 1
    print('解析：fc %d（TCK %d / EXC %d / sup %d）｜经验 tip %d｜别名 %d｜共性规则 %d｜控制器 %d'
          % (len(rows), bk.get('tck', 0), bk.get('exc', 0), bk.get('sup', 0),
             len(tips), len(aliases), len(legends), len(ctrls)))
    lv = {}
    for r in rows:
        k = r['level_raw'] or '(空)'
        lv[k] = lv.get(k, 0) + 1
    print('等级原文取值（前 6）：', sorted(lv.items(), key=lambda x: -x[1])[:6])
    vd = {}
    for r in rows:
        if r['vendor']:
            vd[r['vendor']] = vd.get(r['vendor'], 0) + 1
    print('供应商区分命中：', vd)
    sd = {}
    for r in rows:
        if r['src_kind'] == 'sup':
            sd[r['sys_cls'] or '(空)'] = sd.get(r['sys_cls'] or '(空)', 0) + 1
    print('其他故障码系统大类：', sd)
    ext = sum(1 for r in rows if r['ext_json'])
    print('带 ext_json（影响/部件/故障模式等）的记录：%d' % ext)
    um = [(i[0], i[1]) for i in impmap if not i[2]]
    print('未映射源字段（%d 个，丢弃）：%s' % (len(um), um))


def main():
    dbp = server.DBP
    if '--db' in sys.argv:
        dbp = sys.argv[sys.argv.index('--db') + 1]
    rows, tips, aliases, legends, ctrls, impmap = build()
    report(rows, tips, aliases, legends, ctrls, impmap)
    if '--apply' not in sys.argv:
        print('（预览模式，未写库；加 --apply 才写）')
        return
    stats, conflict_rows, lost, merged = apply(rows, tips, aliases, legends, ctrls, impmap, dbp)
    print('写库完成 ->', stats)
    ts = datetime.datetime.now(LIMA).strftime('%Y%m%d')
    cp = os.path.join(ROOT, '故障码导入_冲突清单_%s.csv' % ts)
    with open(cp, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['故障码', '控制器', '供应商', '原分块', '源sheet', '名称', '下级变体'])
        w.writerows(conflict_rows)
    mp = os.path.join(ROOT, '故障码导入_字段映射_%s.csv' % ts)
    with open(mp, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['源类型', '源字段', '落到字段'])
        for i in impmap:
            w.writerow([i[0], i[1], i[2] or '（未映射，未导入）'])
    print('冲突清单：%s（%d 行）' % (cp, len(conflict_rows)))
    print('字段映射：%s（%d 行）' % (mp, len(impmap)))
    if merged:
        mq = os.path.join(ROOT, '故障码导入_同码同名合并_%s.csv' % ts)
        with open(mq, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(['故障码', '控制器', '供应商', '名称', '保留的下级'])
            w.writerows(merged)
        print('同码同名已合并：%s（%d 行）' % (mq, len(merged)))
    if lost:
        lp = os.path.join(ROOT, '故障码导入_未入库_%s.csv' % ts)
        with open(lp, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(['故障码', '控制器', '供应商', '分块', '源sheet', '名称'])
            w.writerows(lost)
        print('未入库清单：%s（%d 行）' % (lp, len(lost)))
    c = sqlite3.connect(dbp)
    print('库内核对：' + '｜'.join('%s %d' % (t, c.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0])
                              for t in ('fc', 'fc_tip', 'fc_alias', 'fc_ctrl', 'fc_legend', 'fc_apply')))
    print('按适用范围：', c.execute('SELECT target_kind,COUNT(*) FROM fc_apply GROUP BY target_kind').fetchall())
    print('按业务线：', c.execute('SELECT src_kind,COUNT(*) FROM fc GROUP BY src_kind').fetchall())
    c.close()


if __name__ == '__main__':
    main()
