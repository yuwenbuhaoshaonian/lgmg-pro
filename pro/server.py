# -*- coding: utf-8 -*-
"""临工助手 PRO 测试版 · 本地服务
作用：把 web/ 界面和 db/lgmg_pro.db 连起来，让界面上的修改真正落库（写日志、留来源）。
只用 Python 标准库，不需要 pip 安装任何东西。
启动：双击 启动.bat，或在本目录执行 py server.py
"""
import base64, hashlib, io, json, os, re, sqlite3, sys, threading, time, webbrowser, datetime, shutil, zipfile
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
DBP = os.path.join(ROOT, 'db', 'lgmg_pro.db')
WEB = os.path.join(ROOT, 'web')
BAK = os.path.join(ROOT, 'db', 'backup')
PORT = int(os.environ.get('PRO_PORT', '8766'))
ACTOR = '黄兼顺'
LIMA = datetime.timezone(datetime.timedelta(hours=-5))

# ---------------- 在线更新（v0.9）：git 当发布源，工具内自己更新 ----------------
APP_VER = '1.2.0'            # 程序版本（界面右上角显示的就是它，唯一来源）
DB_SCHEMA = 11                # 库结构版本；只有远端 manifest.schema 比它大才需要动库
VER_FILE = os.path.join(ROOT, 'version.json')   # 本机代码指纹：当前版本 + 每个文件的 sha256
CFG_FILE = os.path.join(ROOT, 'upd.json')       # 更新源地址（设置页可改）
CODEBAK = os.path.join(ROOT, '_code_bak')       # 换版前的旧代码放这里，出问题能回滚
DEFAULT_MANIFEST = 'https://cdn.jsdelivr.net/gh/yuwenbuhaoshaonian/lgmg-pro@main/pro/manifest.json'
# 同一份清单多源并发取，取版本号最高的那个：GitHub raw 的 CDN 会缓存旧清单（实测能卡十几分钟），
# jsDelivr 通常立刻可见；api.github.com 作为最后兜底（匿名每小时 60 次，正常用不到）
MANIFEST_MIRRORS = (
    'https://cdn.jsdelivr.net/gh/yuwenbuhaoshaonian/lgmg-pro@main/pro/manifest.json',
    'https://raw.githubusercontent.com/yuwenbuhaoshaonian/lgmg-pro/main/pro/manifest.json',
    'https://api.github.com/repos/yuwenbuhaoshaonian/lgmg-pro/contents/pro/manifest.json',
)
# 只有这几类文件允许被在线更新覆盖；db / 源数据 / 截图 / runtime / web\data 永远不碰
UPD_FIXED = ('server.py', '说明.txt', '启动.bat', '备份.bat')

# 可维护字段：前端键 -> (列名, 类型)
FIELDS = {
    'code': ('code', 'text'), 'proj': ('proj_id', 'ref'), 'site': ('site_id', 'ref'),
    'country': ('country', 'text'), 'region': ('region', 'text'), 'contract': ('contract_no', 'text'),
    'order': ('order_no', 'text'), 'cfg': ('cfg_id', 'ref'), 'wst': ('w_status', 'text'),
    'dbuy': ('d_buy', 'date'), 'dws': ('d_wstart', 'date'), 'dwe': ('d_wend', 'date'),
    'dwl': ('d_wlast', 'date'), 'darr': ('d_arrive', 'date'), 'dasm': ('d_asm', 'date'),
    'dleave': ('d_leave', 'date'), 'dship': ('d_ship', 'date'),
    'wm': ('w_months', 'num'), 'wh': ('w_hours', 'num'), 'va': ('v_attr', 'text'), 'rm': ('remark', 'text'),
}
REQUIRED = ['code', 'proj', 'site']   # 现场必须补齐的定位三件套
# 待补口径（2026-12-29 用户定）：定位三件套 + 起保日期；合同号暂可为空、不纳入待补
PENDING = ['code', 'proj', 'site', 'dws']
COL2KEY = {v[0]: k for k, v in FIELDS.items()}

LABELS = {
    'code': '自编码', 'proj': '项目', 'site': '服务网点', 'country': '国家', 'region': '区域',
    'contract': '合同号', 'order': '订货号', 'cfg': '配置号', 'wst': '保修状态',
    'dbuy': '购车日期', 'dws': '起保日期', 'dwe': '整车出保日期', 'dwl': '最后出保日期',
    'darr': '到货日期', 'dasm': '装配日期', 'dleave': '离港日期', 'dship': '发货时间',
    'wm': '保修期(月)', 'wh': '质保工作量(H)', 'va': '车辆属性', 'rm': '备注',
}


def conn():
    c = sqlite3.connect(DBP)
    c.row_factory = sqlite3.Row
    return c


def now():
    """统一记秘鲁本地时间（UTC-5，秘鲁无夏令时），避免和北京时间的电脑系统时钟错开"""
    return datetime.datetime.now(LIMA).strftime('%Y-%m-%d %H:%M:%S')


def today():
    return datetime.datetime.now(LIMA).date().isoformat()


def bak():
    os.makedirs(BAK, exist_ok=True)
    dst = os.path.join(BAK, 'lgmg_pro_%s.db' % datetime.datetime.now(LIMA).strftime('%Y%m%d_%H%M%S'))
    try:
        c = sqlite3.connect(DBP)
        c.execute('VACUUM INTO ?', (dst,))
        c.close()
        old = sorted(f for f in os.listdir(BAK) if f.endswith('.db'))[:-10]
        for f in old:
            os.remove(os.path.join(BAK, f))
        return os.path.basename(dst)
    except Exception as e:
        return '备份失败:%s' % e


def export_pack():
    """把库导出成 web/data/*.js，供 file:// 双击时只读查看；口径与界面一致"""
    out = os.path.join(WEB, 'data')
    os.makedirs(out, exist_ok=True)
    c = conn()
    cur = c.cursor()
    veh = []
    for r in cur.execute(VEH_SQL):
        d = dict(r)
        d['sid'] = d.pop('sysid')
        veh.append(d)
    meta = {'built': now()[:10], 'n': len(veh)}
    ph = {}
    for r in cur.execute('SELECT h.veh_id,p.name,h.from_date,h.src,h.memo FROM veh_proj_hist h LEFT JOIN proj p ON p.id=h.proj_id ORDER BY h.id'):
        ph.setdefault(r['veh_id'], []).append([r['name'] or '', r['from_date'] or '', '', r['src'] or '', r['memo'] or ''])
    sw = {}
    for r in cur.execute('SELECT veh_id,sw_model,coll_time,module,ver FROM sw_ver ORDER BY id'):
        sw.setdefault(r['veh_id'], []).append([r['module'], r['ver'], r['sw_model'] or '', r['coll_time'] or ''])
    pa = {}
    for r in cur.execute('SELECT veh_id,part_code,part_name,part_sn,supplier,is_key,asm_date FROM part_asm ORDER BY id'):
        pa.setdefault(r['veh_id'], []).append([r['part_code'], r['part_name'], r['part_sn'] or '', r['supplier'] or '', r['is_key'] or '', r['asm_date'] or ''])
    c.close()

    def dump(name, var, obj, extra=None):
        txt = 'window.%s=%s;\n' % (var, json.dumps(obj, ensure_ascii=False, separators=(',', ':')))
        if extra:
            txt += 'window.PRO_DATA_META=%s;\n' % json.dumps(meta, ensure_ascii=False)
        open(os.path.join(out, name), 'w', encoding='utf-8').write(txt)

    dump('vehicles.js', 'PRO_DATA_VEH', veh, True)
    dump('proj_hist.js', 'PRO_DATA_PH', ph)
    dump('sw.js', 'PRO_DATA_SW', sw)
    dump('parts.js', 'PRO_DATA_PA', pa)
    return len(veh)


FC_DDL = [
    '''CREATE TABLE IF NOT EXISTS fc_ctrl(
        id TEXT PRIMARY KEY, name TEXT, vendor TEXT DEFAULT '', line TEXT DEFAULT '',
        note TEXT DEFAULT '', ord INTEGER DEFAULT 0)''',
    '''CREATE TABLE IF NOT EXISTS fc(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT NOT NULL, code_norm TEXT NOT NULL,
        ctrl_id TEXT NOT NULL, vendor TEXT DEFAULT '', variant TEXT DEFAULT '',
        block TEXT DEFAULT '', level_raw TEXT DEFAULT '', level_num INTEGER,
        name_cn TEXT NOT NULL, name_en TEXT DEFAULT '',
        spn TEXT DEFAULT '', fmi TEXT DEFAULT '', dbc_var TEXT DEFAULT '',
        popup TEXT DEFAULT '', buzz TEXT DEFAULT '', in_cur TEXT DEFAULT '', in_hist TEXT DEFAULT '',
        cond TEXT DEFAULT '', reason TEXT DEFAULT '', cancel TEXT DEFAULT '',
        dur_ms INTEGER, act TEXT DEFAULT '', sys_cls TEXT DEFAULT '',
        no_code INTEGER DEFAULT 0, can_port TEXT DEFAULT '', can_id TEXT DEFAULT '',
        remark TEXT DEFAULT '', ext_json TEXT DEFAULT '',
        src_kind TEXT DEFAULT '', src_set TEXT DEFAULT '', src_sheet TEXT DEFAULT '',
        src_row INTEGER, src_ver TEXT DEFAULT '',
        status TEXT DEFAULT '启用', rev INTEGER DEFAULT 0, upd_at TEXT,
        UNIQUE(code_norm, ctrl_id, vendor, variant))''',
    '''CREATE TABLE IF NOT EXISTS fc_apply(
        fc_id INTEGER NOT NULL, target_kind TEXT NOT NULL, note TEXT DEFAULT '',
        PRIMARY KEY(fc_id, target_kind))''',
    '''CREATE TABLE IF NOT EXISTS fc_alias(
        id INTEGER PRIMARY KEY AUTOINCREMENT, fc_id INTEGER NOT NULL,
        alias_code TEXT NOT NULL, kind TEXT DEFAULT '', note TEXT DEFAULT '',
        UNIQUE(fc_id, alias_code))''',
    '''CREATE TABLE IF NOT EXISTS fc_tip(
        id INTEGER PRIMARY KEY AUTOINCREMENT, fc_id INTEGER NOT NULL,
        step TEXT NOT NULL, parts TEXT DEFAULT '', author TEXT DEFAULT '',
        src TEXT DEFAULT '', ts TEXT DEFAULT '', hits INTEGER DEFAULT 0,
        img TEXT DEFAULT '', target_kind TEXT DEFAULT '', status TEXT DEFAULT '正常')''',
    '''CREATE TABLE IF NOT EXISTS fc_legend(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ctrl_id TEXT DEFAULT '',
        kind TEXT DEFAULT '', text TEXT DEFAULT '', codes_json TEXT DEFAULT '',
        src_set TEXT DEFAULT '')''',
    '''CREATE TABLE IF NOT EXISTS fc_impmap(
        src_kind TEXT, src_field TEXT, target_field TEXT, note TEXT DEFAULT '',
        PRIMARY KEY(src_kind, src_field))''',
    '''CREATE TABLE IF NOT EXISTS fc_imp(
        batch TEXT PRIMARY KEY, kind TEXT, n INTEGER, ts TEXT, src_ver TEXT, note TEXT)''',
    # v0.8 部位字典：区块小标题 -> 规范部位名 + 仪表提示语（用户 2026-12-29 定：区块就是部位判据）
    '''CREATE TABLE IF NOT EXISTS fc_block(
        block_raw TEXT PRIMARY KEY, subsys TEXT DEFAULT '', note TEXT DEFAULT '',
        panel_msg TEXT DEFAULT '', kind TEXT DEFAULT '', ord INTEGER DEFAULT 0)''',
    '''CREATE INDEX IF NOT EXISTS ix_fc_code ON fc(code_norm)''',
    '''CREATE INDEX IF NOT EXISTS ix_fc_ctrl ON fc(ctrl_id)''',
    '''CREATE INDEX IF NOT EXISTS ix_fc_name ON fc(name_cn)''',
    '''CREATE INDEX IF NOT EXISTS ix_fc_block ON fc(block)''',
    '''CREATE INDEX IF NOT EXISTS ix_fc_subsys ON fc(subsys)''',
]
# v1.1 故障码页的口径：查询历史 / 常用码（都是"人的行为"，和码的事实分开存）
FCV_DDL = [
    '''CREATE TABLE IF NOT EXISTS fc_hist(
        id INTEGER PRIMARY KEY AUTOINCREMENT, q TEXT NOT NULL, kind TEXT DEFAULT '',
        n_hit INTEGER DEFAULT 0, ts TEXT DEFAULT '')''',
    '''CREATE TABLE IF NOT EXISTS fc_fav(
        code TEXT PRIMARY KEY, note TEXT DEFAULT '', ord INTEGER DEFAULT 0, ts TEXT DEFAULT '')''',
    '''CREATE INDEX IF NOT EXISTS ix_fc_hist_q ON fc_hist(q)''',
]
# 部位 → 系统大类（用户 2026-12-29 定：按各自系统大类自动分，先分动力/电驱/电控三类）
# 只做"归类显示与分组排序"，不改 fc.subsys 本身；规则按关键字匹配，未命中归「其他」
FC_CATS = ['动力', '电驱', '电控', '其他']
FC_CAT_RULES = [
    ('动力', ['ISG', 'GCU', '发电', '发动机', 'ECU', '燃油']),
    ('电驱', ['PDU', 'TM', '电机', '举升', '制动电阻', 'EPS', '转向油泵', 'ACM']),
    ('电控', ['DC-DC', 'DCDC', '空压机', '7501', '11101', '整车', 'BCM', 'VCU']),
]


def fc_cat(sub):
    """部位名 → 系统大类。按 FC_CAT_RULES 顺序匹配，命中即返回。"""
    s = (sub or '').strip()
    for cat, kws in FC_CAT_RULES:
        for k in kws:
            if k and k in s:
                return cat
    return '其他'


# ---------------- v1.2 码源分区 + 码段分块（对齐第一代"左栏一块一行、带码段和条数"） ----------------
# 分区顺序即显示顺序：五合一 V1.19 是最常用的，永远排第一
FC_SET_DEF = [
    ('v119', '五合一 V1.19', '权威', "COALESCE(src_ver,'')='V1.19'"),
    ('tck',  '矿车 TCK',   '',     "src_kind='tck'"),
    ('exc',  '挖机',       '',     "src_kind='exc'"),
    ('sup',  '其他手册',   '',     "src_kind='sup'"),
    ('misc', '未归类',     '',     "COALESCE(src_kind,'') NOT IN ('tck','exc','sup') AND COALESCE(src_ver,'')<>'V1.19'"),
]
FC_SET_SQL = {k: w for k, _n, _g, w in FC_SET_DEF}


def fc_num(code):
    """码 → 用于排序/显示码段的整数。'21-0' 取 21；纯字母码返回 None。"""
    s = str(code or '')
    m = re.match(r'^[A-Za-z]{0,3}(\d{1,6})', s)
    return int(m.group(1)) if m else None


# 五合一 V1.19 十个块的短名（左栏一屏扫完；全名仍在详情/区块原文里）
FC_GRP_SHORT = {
    'PDU1部分故障说明': 'PDU1 主回路',
    'PDU2部分故障说明': 'PDU2 回路',
    'PDU2部分故障说明-从驱': 'PDU2 从驱',
    'PDU3部分故障说明-ISG': 'ISG 发电/启动',
    'TM1驱动电机故障信息': 'TM1 驱动电机',
    'TM2 驱动电机故障信息': 'TM2 驱动电机',
    'EPS油泵电机故障信息': 'EPS 转向油泵',
    'ACM电机故障信息': 'ACM 空压机',
    'DCDC 故障信息': 'DC-DC 变换器',
    'TM3（GCU） 发电机故障信息': 'GCU 发电机',
}


def fc_grp_name(set_key, sheet, block, dic):
    """块显示名。五合一 V1.19 用短名（无短名时退回字典规范名）；其余用源表名（本身带码段）。"""
    if set_key == 'v119':
        if block in FC_GRP_SHORT:
            return FC_GRP_SHORT[block]
        s = (dic.get('subsys') or '').strip() or (block or '').strip()
        s = s.replace('多合一主控柜·', '多合一·').replace('（旧表遗留）', ' · 旧').replace('·旧表遗留', ' · 旧')
        return s
    n = (sheet or '').strip() or (block or '').strip()
    n = re.sub(r'\.(xlsx|xls|pdf|docx|doc|csv)$', '', n, flags=re.I)
    return n


def api_fc_sets(ctrl=''):
    """码源分区 + 每个分区里的码段块（名称、码段、条数）。前端左栏直接用这个渲染。"""
    c = conn()
    cond2, args2 = '', []
    if ctrl:
        cond2, args2 = ' AND ctrl_id=?', [ctrl]
    dic = {r['block_raw']: dict(r) for r in c.execute('SELECT * FROM fc_block')}
    sets = []
    for key, name, badge, cond in FC_SET_DEF:
        rows = list(c.execute("""SELECT COALESCE(src_sheet,'') sheet, COALESCE(block,'') blk, code_norm
                FROM fc WHERE status='启用' AND """ + cond + cond2, args2))
        if not rows:
            continue
        bucket = {}
        for r in rows:
            if key == 'v119':
                gid = r['blk']
            else:
                gid = r['sheet'] or r['blk'] or '未分区'
            b = bucket.get(gid)
            if b is None:
                b = bucket[gid] = {'gid': gid, 'n': 0, 'nums': [], 'prefix': set(), 'sheet': r['sheet'], 'blk': r['blk']}
            b['n'] += 1
            v = fc_num(r['code_norm'])
            if v is not None:
                b['nums'].append(v)
        grps = []
        for gid, b in bucket.items():
            d = dic.get(b['blk'], {}) if key == 'v119' else {}
            lo = min(b['nums']) if b['nums'] else 999999
            hi = max(b['nums']) if b['nums'] else None
            name_g = fc_grp_name(key, b['sheet'], b['blk'], d)
            rng = ''
            if key != 'v119':            # 源表名里自带码段就用它（如"热管理机组4401-4800"），比实测 min/max 更稳
                m = re.search(r'(\d{3,5})\s*[-–~至]\s*(\d{3,5})', name_g)
                if m:
                    lo, hi = int(m.group(1)), int(m.group(2))
                    rng = '%s–%s' % (lo, hi)
            elif lo != 999999:
                rng = '%s–%s' % (lo, hi)
            item = {'gid': gid, 'name': name_g, 'n': b['n'], 'range': rng,
                    'lo': None if lo == 999999 else lo, 'hi': hi,
                    'note': d.get('note', ''), 'panel': d.get('panel_msg', ''),
                    'full': (b['sheet'] or b['blk']), 'ord': d.get('ord', 500),
                    'cat': (fc_cat(d.get('subsys') or '') if key == 'v119' else '')}
            grps.append(item)
        lof = lambda x: x['lo'] if x['lo'] is not None else 999999
        if key == 'v119':
            grps.sort(key=lambda x: (x['ord'], lof(x), x['name']))
        elif key == 'tck':
            grps.sort(key=lambda x: (lof(x), x['name']))
        elif key == 'exc':
            grps.sort(key=lambda x: x['name'])
        else:
            grps.sort(key=lambda x: (-x['n'], x['name']))
        sets.append({'key': key, 'name': name, 'badge': badge, 'n': len(rows), 'grps': grps})
    tot = c.execute("SELECT COUNT(*) FROM fc WHERE status='启用'").fetchone()[0]
    c.close()
    return {'sets': sets, 'n_total': tot}


# v0.8 给 fc 补的列（老库没有，启动时自动加，不动已有数据）
FC_ADD_COLS = [('subsys', "TEXT DEFAULT ''"), ('panel_msg', "TEXT DEFAULT ''"), ('veh_lv', 'INTEGER')]


def init():
    c = conn()
    cur = c.cursor()
    for sql in FC_DDL:
        cur.execute(sql)
    have = {r[1] for r in cur.execute('PRAGMA table_info(fc)').fetchall()}
    for col, ddl in FC_ADD_COLS:
        if col not in have:
            cur.execute('ALTER TABLE fc ADD COLUMN %s %s' % (col, ddl))
    cur.execute('''CREATE TABLE IF NOT EXISTS vsrc(
        veh_id TEXT, field TEXT, src TEXT, state TEXT, updated_at TEXT, updated_by TEXT,
        PRIMARY KEY(veh_id, field))''')
    cur.execute('''CREATE TABLE IF NOT EXISTS upd_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, ver_from TEXT, ver_to TEXT,
        n_files INTEGER, backup TEXT, src TEXT, db_backup TEXT, note TEXT)''')
    for sql in CSE_DDL:
        cur.execute(sql)
    for sql in FCV_DDL:
        cur.execute(sql)
    n = cur.execute('SELECT COUNT(*) FROM vsrc').fetchone()[0]
    if n == 0:
        for r in cur.execute('SELECT * FROM veh').fetchall():
            for k, (col, typ) in FIELDS.items():
                v = r[col]
                state = '有值' if (v not in (None, '')) else '未填'
                cur.execute('INSERT OR REPLACE INTO vsrc(veh_id,field,src,state,updated_at,updated_by) VALUES(?,?,?,?,?,?)',
                            (r['sysid'], k, '系统导入' if state == '有值' else '', state, now(), '导入'))
    c.commit()
    c.close()


VEH_SQL = '''SELECT v.sysid,v.vin,v.code,m.name model,v.product_line pl,p.name proj,o.name org,s.name site,
    v.country,v.region,v.order_no,v.contract_no,cf.code cfg,v.w_status wst,
    v.d_buy dbuy,v.d_wstart dws,v.d_wend dwe,v.d_wlast dwl,v.d_arrive darr,v.d_asm dasm,
    v.d_leave dleave,v.d_ship dship,v.w_months wm,v.w_hours wh,v.v_attr va,v.remark rm,v.rev
    FROM veh v LEFT JOIN model m ON m.id=v.model_id LEFT JOIN proj p ON p.id=v.proj_id
    LEFT JOIN org o ON o.id=v.org_customer LEFT JOIN site s ON s.id=v.site_id
    LEFT JOIN cfg cf ON cf.id=v.cfg_id ORDER BY v.vin'''


def wst_of(ws, we, t=None):
    """保修状态按日期派生（2026-12-29 口径）：无起保日期 -> 空；未到起保 -> 未起保；
    过了出保日期 -> 出保；否则保内。只作派生显示与一键写回，不改变日期本身。"""
    t = t or today()
    if not ws:
        return ''
    if t < str(ws)[:10]:
        return '未起保'
    if we and t > str(we)[:10]:
        return '出保'
    return '保内'


def api_list():
    c = conn()
    veh = [dict(r) for r in c.execute(VEH_SQL)]
    st = {}
    for r in c.execute("SELECT veh_id,field,state,src FROM vsrc"):
        st.setdefault(r['veh_id'], {})[r['field']] = {'st': r['state'], 'src': r['src']}
    pend, stat_field = {}, {k: 0 for k in PENDING}
    for v in veh:
        s = st.get(v['sysid'], {})
        v['st'] = s
        v['wstc'] = wst_of(v['dws'], v['dwe'])      # 按日期派生的保修状态
        miss = [k for k in PENDING if s.get(k, {}).get('st', '未填') in ('未填', '')]
        pend[v['sysid']] = len(miss)
        for k in miss:
            stat_field[k] += 1
    meta = {'built': c.execute("SELECT v FROM meta WHERE k='built_at'").fetchone()[0],
            'n': len(veh), 'labels': LABELS, 'required': REQUIRED, 'pending_cols': PENDING,
            'fields': [{'key': k, 'label': LABELS[k], 'type': t} for k, (col, t) in FIELDS.items()],
            'field_missing': stat_field}
    c.close()
    return {'veh': veh, 'pending': pend, 'meta': meta}


def api_dict():
    c = conn()
    d = {'proj': [r[0] for r in c.execute('SELECT name FROM proj ORDER BY name')],
         'site': [r[0] for r in c.execute('SELECT name FROM site ORDER BY name')],
         'cfg': [r[0] for r in c.execute('SELECT code FROM cfg ORDER BY code')],
         'wst': ['未起保', '保内', '出保'],
         'pl': ['矿机', '挖机', '洒水车']}
    c.close()
    return d


def api_detail(sid, mod):
    c = conn()
    if mod == 'hist':
        rows = c.execute('''SELECT p.name,h.from_date,h.to_date,h.src,h.operator,h.memo,h.created_at
            FROM veh_proj_hist h LEFT JOIN proj p ON p.id=h.proj_id WHERE h.veh_id=? ORDER BY h.id''', (sid,)).fetchall()
        out = [dict(r) for r in rows]
    elif mod == 'sw':
        rows = c.execute('SELECT module,ver,sw_model,coll_time FROM sw_ver WHERE veh_id=? ORDER BY id', (sid,)).fetchall()
        out = [dict(r) for r in rows]
    elif mod == 'parts':
        rows = c.execute('''SELECT a.part_code,a.part_name,a.part_sn,a.supplier,a.is_key,a.asm_date
            FROM part_asm a JOIN veh v ON v.sysid=a.veh_id WHERE a.veh_id=? ORDER BY a.id''', (sid,)).fetchall()
        out = [dict(r) for r in rows]
    elif mod == 'log':
        rows = c.execute('''SELECT field,old_v,new_v,sys_time,actor,reason,batch,rev FROM log
            WHERE veh_id=? ORDER BY id DESC LIMIT 200''', (sid,)).fetchall()
        out = [dict(r) for r in rows]
    else:
        out = []
    c.close()
    return out


def resolve_ref(cur, typ, value):
    """把项目/网点/配置号的名字转成 id，没有就建一条"""
    if value in (None, ''):
        return None
    if typ == 'ref':
        pass
    return value


def do_save(items, note=''):
    """items: [{sid, field, value}] 或 [{sid, field, state}] ；返回 {ok, changed, skipped}"""
    c = conn()
    cur = c.cursor()
    batch = '手动-' + datetime.datetime.now(LIMA).strftime('%Y%m%d-%H%M%S')
    changed, skipped, detail = 0, 0, []
    for it in items:
        sid, key = it.get('sid'), it.get('field')
        if key not in FIELDS:
            skipped += 1
            continue
        col, typ = FIELDS[key]
        row = cur.execute('SELECT * FROM veh WHERE sysid=?', (sid,)).fetchone()
        if not row:
            skipped += 1
            continue
        old = row[col]
        # 状态标记（确认无 / 不适用 / 未填）
        if 'state' in it and it['state']:
            st = it['state']
            cur.execute('INSERT OR REPLACE INTO vsrc(veh_id,field,src,state,updated_at,updated_by) VALUES(?,?,?,?,?,?)',
                        (sid, key, '', st, now(), ACTOR))
            if st in ('确认无', '不适用'):
                # 值清空但要留状态
                if old not in (None, ''):
                    cur.execute('UPDATE veh SET %s=NULL, rev=rev+1 WHERE sysid=?' % col, (sid,))
                    cur.execute('''INSERT INTO log(veh_id,field,old_v,new_v,sys_time,side,actor,reason,rev,batch)
                                   VALUES(?,?,?,?,?,?,?,?,?,?)''',
                                (sid, key, str(old), '（%s）' % st, now(), 'PC', ACTOR, note or '人工标注', row['rev'] + 1, batch))
            changed += 1
            detail.append({'sid': sid, 'field': key, 'state': st})
            continue
        if 'value' not in it:
            skipped += 1
            continue
        v = it['value']
        if isinstance(v, str):
            v = v.strip()
        if v == '':
            v = None
        # 类型转换
        if typ == 'num':
            v = None if v is None else float(v)
        elif typ == 'ref':
            refmap = {'proj': ('proj', 'name'), 'site': ('site', 'name'), 'cfg': ('cfg', 'code')}
            tbl = {'proj': 'proj', 'site': 'site', 'cfg': 'cfg'}[key]
            nm = {'proj': 'name', 'site': 'name', 'cfg': 'code'}[tbl]
            if v is None:
                v = None
            else:
                rr = cur.execute('SELECT id FROM %s WHERE %s=?' % (tbl, nm), (v,)).fetchone()
                if rr:
                    v = rr[0]
                else:
                    if tbl == 'cfg':
                        cur.execute('INSERT INTO cfg(code) VALUES(?)', (v,))
                    elif tbl == 'site':
                        cur.execute('INSERT INTO site(name) VALUES(?)', (v,))
                    else:
                        cur.execute('INSERT INTO proj(name) VALUES(?)', (v,))
                    v = cur.lastrowid
        # 旧值比较
        oldc = str(old) if old is not None else ''
        newc = str(v) if v is not None else ''
        if typ == 'ref':
            newc = str(v) if v is not None else ''
        if oldc == newc:
            skipped += 1
            continue
        # 日志里记人话：引用型字段记名称不记 id
        old_disp, new_disp = oldc, newc
        if typ == 'ref':
            tbl = {'proj': 'proj', 'site': 'site', 'cfg': 'cfg'}[key]
            nm = 'code' if key == 'cfg' else 'name'
            q = 'SELECT %s FROM %s WHERE id=?' % (nm, tbl)
            if old:
                r1 = cur.execute(q, (old,)).fetchone()
                old_disp = r1[0] if r1 else str(old)
            if v:
                r2 = cur.execute(q, (v,)).fetchone()
                new_disp = r2[0] if r2 else str(v)
        cur.execute('UPDATE veh SET %s=?, rev=rev+1 WHERE sysid=?' % col, (v, sid))
        cur.execute('''INSERT INTO log(veh_id,field,old_v,new_v,sys_time,side,actor,reason,rev,batch)
                       VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (sid, key, old_disp, new_disp, now(), 'PC', ACTOR, note or '人工修改', row['rev'] + 1, batch))
        cur.execute('INSERT OR REPLACE INTO vsrc(veh_id,field,src,state,updated_at,updated_by) VALUES(?,?,?,?,?,?)',
                    (sid, key, '人工填写', '有值' if v is not None else '未填', now(), ACTOR))
        # 项目改了要落履历
        if key == 'proj' and v:
            cur.execute('''INSERT INTO veh_proj_hist(veh_id,proj_id,from_date,to_date,src,operator,memo,created_at)
                           VALUES(?,?,?,?,?,?,?,?)''',
                        (sid, v, it.get('from_date') or today(), None,
                         '人工调换', ACTOR, note or '设备页修改项目', now()))
        changed += 1
        detail.append({'sid': sid, 'field': key, 'old': oldc, 'new': newc})
    c.commit()
    c.close()
    if changed:
        export_pack()   # 让 file:// 只读快照同步到最新
    return {'ok': True, 'changed': changed, 'skipped': skipped, 'batch': batch, 'detail': detail}


def asm_plan(mode='blank'):
    """装配日期回填计划。口径（2026-12-29 用户定：出场日期即装配日期）：
    1) 优先取档案里的「发货时间 d_ship」当装配日期；
    2) 没有发货时间的车，退回装配表 part_asm.asm_date 的众数（实测逐台唯一）；
    3) 两者都没有的车不列、不猜。
    mode='blank' 只补档案为空的；mode='all' 连档案有值但不一致的也覆盖。
    实测依据：档案原有 53 台 d_asm 全部晚于 d_ship 40~492 天（物理不可能），是占位值；
    装配表 asm_date 则全部早于 d_ship（-133~0 天，中位 -24），物理自洽。"""
    c = conn()
    dates = {}
    for r in c.execute("SELECT veh_id, asm_date FROM part_asm WHERE asm_date IS NOT NULL AND asm_date<>''"):
        dates.setdefault(r['veh_id'], []).append(str(r['asm_date'])[:10])
    plan, seen, none = [], 0, 0
    for v in c.execute('''SELECT v.sysid, v.vin, v.code, m.name model, v.d_asm, v.d_ship
                          FROM veh v LEFT JOIN model m ON m.id=v.model_id'''):
        cur = str(v['d_asm'])[:10] if v['d_asm'] else ''
        ship = str(v['d_ship'])[:10] if v['d_ship'] else ''
        if ship:
            target, src = ship, '出场日期'
        else:
            parts = dates.get(v['sysid'], [])
            if not parts:
                none += 1
                continue
            cnt = {}
            for d in parts:
                cnt[d] = cnt.get(d, 0) + 1
            target, src = sorted(cnt.items(), key=lambda kv: -kv[1])[0][0], '装配表'
        if cur == target:
            seen += 1
            continue
        if cur and mode != 'all':
            continue
        plan.append({'sid': v['sysid'], 'vin': v['vin'],
                     'code': v['code'] or (v['vin'][-6:] + '（临）'),
                     'model': v['model'] or '', 'old': cur, 'new': target,
                     'src': src, 'kind': '补空' if not cur else '覆盖不一致'})
    c.close()
    return {'plan': plan, 'n': len(plan), 'same': seen, 'none': none,
            'fill': sum(1 for p in plan if p['kind'] == '补空'),
            'conflict': sum(1 for p in plan if p['kind'] != '补空'),
            'from_ship': sum(1 for p in plan if p['src'] == '出场日期'),
            'from_asm': sum(1 for p in plan if p['src'] == '装配表')}


def asm_apply(mode='blank'):
    r = asm_plan(mode)
    plan = r['plan']
    if not plan:
        return {'ok': False, 'msg': '没有需要回填的车'}
    b = bak()
    batch = '回填-' + datetime.datetime.now(LIMA).strftime('%Y%m%d-%H%M%S')
    c = conn()
    cur = c.cursor()
    for p in plan:
        cur.execute('UPDATE veh SET d_asm=?, rev=rev+1 WHERE sysid=?', (p['new'], p['sid']))
        cur.execute('''INSERT INTO log(veh_id,field,old_v,new_v,sys_time,side,actor,reason,rev,batch)
                       VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (p['sid'], 'dasm', p['old'], p['new'], now(), 'PC', ACTOR,
                     '装配日期回填（%s·取自%s）' % (p['kind'], p['src']), 0, batch))
        cur.execute('INSERT OR REPLACE INTO vsrc(veh_id,field,src,state,updated_at,updated_by) VALUES(?,?,?,?,?,?)',
                    (p['sid'], 'dasm', ('出场日期回填' if p['src'] == '出场日期' else '装配表回填'),
                     '有值', now(), ACTOR))
    c.commit()
    c.close()
    export_pack()
    return {'ok': True, 'n': len(plan), 'batch': batch, 'bak': b, 'none': r['none'],
            'fill': r['fill'], 'conflict': r['conflict'],
            'from_ship': r['from_ship'], 'from_asm': r['from_asm']}


def wst_plan():
    """保修状态按日期派生的写回计划：跳过日期都空的车；只列与现状不一致的"""
    c = conn()
    plan, same, none = [], 0, 0
    for v in c.execute('SELECT sysid,vin,code,d_wstart,d_wend,w_status FROM veh ORDER BY vin'):
        new = wst_of(v['d_wstart'], v['d_wend'])
        if not new:
            none += 1
            continue
        old = v['w_status'] or ''
        if old == new:
            same += 1
            continue
        plan.append({'sid': v['sysid'], 'vin': v['vin'], 'code': v['code'] or (v['vin'][-6:] + '（临）'),
                     'old': old or '空', 'new': new, 'ws': str(v['d_wstart'])[:10], 'we': str(v['d_wend'])[:10]})
    c.close()
    return {'plan': plan, 'n': len(plan), 'same': same, 'none': none}


def wst_apply():
    r = wst_plan()
    plan = r['plan']
    if not plan:
        return {'ok': False, 'msg': '没有需要刷新的车（全部已一致）'}
    b = bak()
    batch = '保修-' + datetime.datetime.now(LIMA).strftime('%Y%m%d-%H%M%S')
    c = conn()
    cur = c.cursor()
    for p in plan:
        cur.execute('UPDATE veh SET w_status=?, rev=rev+1 WHERE sysid=?', (p['new'], p['sid']))
        cur.execute('''INSERT INTO log(veh_id,field,old_v,new_v,sys_time,side,actor,reason,rev,batch)
                       VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (p['sid'], 'wst', '' if p['old'] == '空' else p['old'], p['new'], now(), 'PC', ACTOR,
                     '保修状态按日期派生：起保 %s / 出保 %s' % (p['ws'], p['we'] or '空'), 0, batch))
        cur.execute('INSERT OR REPLACE INTO vsrc(veh_id,field,src,state,updated_at,updated_by) VALUES(?,?,?,?,?,?)',
                    (p['sid'], 'wst', '按日期派生', '有值', now(), ACTOR))
    c.commit()
    c.close()
    export_pack()
    return {'ok': True, 'n': len(plan), 'batch': batch, 'bak': b, 'none': r['none']}


def api_batches(limit=12):
    c = conn()
    undone = set()
    for r in c.execute("SELECT reason FROM log WHERE batch LIKE '撤销-%' AND reason LIKE '撤销批次 %'"):
        undone.add((r['reason'] or '')[len('撤销批次 '):].strip())
    rows = c.execute('''SELECT batch, COUNT(*) n, MIN(sys_time) t
        FROM log WHERE batch LIKE '手动-%' OR batch LIKE '回填-%' OR batch LIKE '保修-%'
        GROUP BY batch ORDER BY MAX(id) DESC LIMIT ?''', (limit,)).fetchall()
    c.close()
    return [{'batch': r['batch'], 'n': r['n'], 'time': r['t'],
             'undone': 1 if r['batch'] in undone else 0} for r in rows]


def api_stats():
    c = conn()
    st = {
        'veh': c.execute('SELECT COUNT(*) FROM veh').fetchone()[0],
        'log': c.execute('SELECT COUNT(*) FROM log').fetchone()[0],
        'hist': c.execute('SELECT COUNT(*) FROM veh_proj_hist').fetchone()[0],
        'manual': c.execute("SELECT COUNT(*) FROM vsrc WHERE src='人工填写'").fetchone()[0],
        'last': (c.execute("SELECT MAX(sys_time) FROM log WHERE batch LIKE '手动-%'").fetchone()[0] or ''),
        'db_size': round(os.path.getsize(DBP) / 1048576, 2),
    }
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fc'").fetchone():
        st['fc'] = c.execute("SELECT COUNT(*) FROM fc WHERE status='启用'").fetchone()[0]
        st['fctip'] = c.execute('SELECT COUNT(*) FROM fc_tip').fetchone()[0]
    c.close()
    return st


# ---------------- 故障码（v0.8）：部位=区块小标题 ----------------
def api_fc_meta(ctrl=''):
    """筛选口径：部位（=区块小标题的规范名）+ 控制器 + 等级 + 供应商 + 总量。
    部位只认 fc_block 字典里的规范名；字典没登记的区块统一归「未分部位」，
    避免把上千个表名/页号当成部位挑出来。"""
    c = conn()
    ctrl0 = ctrl
    cond, cargs = '', []
    if ctrl:
        cond, cargs = ' AND ctrl_id=?', [ctrl]
    subs = []
    for r in c.execute('''SELECT CASE WHEN COALESCE(f.subsys,'')='' THEN '未分部位' ELSE f.subsys END sub,
            COUNT(*) n, MAX(COALESCE(f.panel_msg,'')) pm, COUNT(DISTINCT f.block) nblk,
            MIN(CASE WHEN f.code_norm GLOB '[0-9]*' THEN CAST(f.code_norm AS INTEGER) ELSE 999999 END) lo
            FROM fc f WHERE f.status='启用' ''' + cond + ''' GROUP BY sub''', cargs):
        d = {'sub': r['sub'], 'n': r['n'], 'panel': r['pm'], 'nblk': r['nblk'],
             'lo': r['lo'], 'cat': fc_cat(r['sub'])}
        subs.append(d)
    # 排序：先按系统大类（动力→电驱→电控→其他），组内按该部位最小码升序，码都非数字的排后
    ci = {k: i for i, k in enumerate(FC_CATS)}
    subs.sort(key=lambda x: (ci.get(x['cat'], 9), 1 if x['sub'] == '未分部位' else 0, x['lo'], x['sub']))
    groups = []
    for cat in FC_CATS:
        ss = [x for x in subs if x['cat'] == cat]
        if ss:
            groups.append({'cat': cat, 'n': sum(x['n'] for x in ss), 'subs': [x['sub'] for x in ss]})
    ctrl = []
    for r in c.execute("""SELECT ctrl_id, COUNT(*) n FROM fc WHERE status='启用'
            GROUP BY ctrl_id ORDER BY n DESC"""):
        ctrl.append({'id': r['ctrl_id'], 'n': r['n']})
    vd = [r[0] for r in c.execute('SELECT DISTINCT vendor FROM fc WHERE status=\'启用\' ORDER BY vendor')]
    lvn = [(r[0], r[1]) for r in c.execute("""SELECT level_num, COUNT(*) FROM fc WHERE status='启用'
            AND level_num IN (1,2,3) GROUP BY level_num ORDER BY level_num""")]
    tot = c.execute("SELECT COUNT(*) FROM fc WHERE status='启用'" + cond, cargs).fetchone()[0]
    tip = c.execute('SELECT COUNT(*) FROM fc_tip').fetchone()[0]
    tipcodes = c.execute('SELECT COUNT(DISTINCT fc_id) FROM fc_tip').fetchone()[0]
    nolv = c.execute("SELECT COUNT(*) FROM fc WHERE status='启用' AND (level_num IS NULL)" + cond, cargs).fetchone()[0]
    c.close()
    sets = api_fc_sets(ctrl0)
    return {'subs': subs, 'groups': groups, 'ctrl': ctrl, 'vendors': vd,
            'levels': [{'v': str(a), 'n': b} for a, b in lvn], 'n_nolv': nolv,
            'n_total': tot, 'n_tip': tip, 'n_tipcode': tipcodes,
            'sets': sets['sets'], 'n_all': sets['n_total']}


def api_fc_list(q='', sub='', ctrl='', lv='', vendor='', only_tip='', limit=200, offset=0, codes='',
                set='', grp='', gk=''):
    where, args = ["f.status='启用'"], []
    asked = [x for x in re.split(r'[\s,;，；、]+', (codes or '').strip()) if x]
    if asked:                          # 多码一次查：一次粘一车十几条码
        where.append('f.code_norm IN (%s)' % ','.join('?' * len(asked)))
        args += [x.upper() for x in asked]
        q = ''
    if set in FC_SET_SQL:              # 码源分区（五合一 V1.19 / 矿车 TCK / 挖机 / 其他手册）
        where.append('(' + FC_SET_SQL[set] + ')')
        if grp:                        # 分区内的一个码段块
            if gk == 'block':
                where.append("COALESCE(f.block,'')=?")
            else:
                where.append("COALESCE(f.src_sheet,'')=?")
            args.append(grp)
    if sub == '未分部位':
        where.append("COALESCE(f.subsys,'')=''")
    elif sub:
        where.append('f.subsys=?')
        args.append(sub)
    if ctrl:
        where.append('f.ctrl_id=?')
        args.append(ctrl)
    if lv == '0':                      # 等级写法五花八门，单独看“没解析出 1/2/3 的”
        where.append('f.level_num IS NULL')
    elif lv:
        where.append('f.level_num=?')
        args.append(int(lv))
    if vendor:
        where.append('f.vendor=?')
        args.append(vendor)
    if q:
        where.append('(f.code_norm LIKE ? OR f.name_cn LIKE ? OR f.block LIKE ? OR f.subsys LIKE ? OR f.dbc_var LIKE ? OR f.remark LIKE ?)')
        args += ['%' + q + '%'] * 6
    if str(only_tip) in ('1', 'true'):
        where.append('EXISTS(SELECT 1 FROM fc_tip t WHERE t.fc_id=f.id)')
    w = ' AND '.join(where)
    c = conn()
    total = c.execute('SELECT COUNT(*) FROM fc f WHERE ' + w, args).fetchone()[0]
    rows = []
    for r in c.execute('''SELECT f.id,f.code,f.name_cn,f.block,f.subsys,f.panel_msg,f.level_raw,f.level_num,
            f.veh_lv,f.vendor,f.variant,f.dbc_var,f.src_ver,f.status,
            (SELECT COUNT(*) FROM fc_tip t WHERE t.fc_id=f.id) ntip
            FROM fc f WHERE ''' + w + ''' ORDER BY CASE WHEN f.code_norm GLOB '[0-9]*' THEN 0 ELSE 1 END,
            CAST(f.code_norm AS INTEGER), f.code_norm
            LIMIT ? OFFSET ?''', args + [int(limit), int(offset)]):
        rows.append(dict(r))
    c.close()
    out = {'rows': rows, 'total': total, 'limit': int(limit), 'offset': int(offset)}
    if asked:                          # 告诉界面：要了几条、找到几条、哪几个查不到
        got = {str(x.get('code') or '').upper() for x in rows}
        out['multi'] = True
        out['asked'] = asked
        out['missing'] = [x for x in asked if x.upper() not in got]
    return out


def api_fc_detail(fid):
    c = conn()
    r = c.execute('SELECT * FROM fc WHERE id=?', (fid,)).fetchone()
    if not r:
        c.close()
        return {'ok': False, 'msg': '找不到这条故障码'}
    d = dict(r)
    d['ext'] = {}
    try:
        d['ext'] = json.loads(d.get('ext_json') or '{}') or {}
    except Exception:
        pass
    d['block_dic'] = (dict(c.execute('SELECT subsys,note,panel_msg,kind FROM fc_block WHERE block_raw=?',
                                    (d['block'] or '',)).fetchone() or {}))
    d['tips'] = [dict(x) for x in c.execute('''SELECT id,step,parts,author,src,ts,hits,status
        FROM fc_tip WHERE fc_id=? AND status<>'删除' ORDER BY id''', (fid,))]
    d['alias'] = [dict(x) for x in c.execute('SELECT alias_code,kind,note FROM fc_alias WHERE fc_id=?', (fid,))]
    d['apply'] = [dict(x) for x in c.execute('SELECT target_kind,note FROM fc_apply WHERE fc_id=?', (fid,))]
    # 同码的其他部位（同码不同区块，靠区块区分部件）
    d['same_code'] = [dict(x) for x in c.execute('''SELECT id,block,subsys,name_cn FROM fc
        WHERE code_norm=? AND id<>? AND status='启用' ORDER BY block''', (d['code_norm'], fid))]
    c.close()
    return d


def fc_tip_add(body):
    fid = body.get('fc_id')
    step = (body.get('step') or '').strip()
    if not fid or not step:
        return {'ok': False, 'msg': '经验内容不能为空'}
    c = conn()
    cur = c.cursor()
    if not cur.execute('SELECT 1 FROM fc WHERE id=?', (fid,)).fetchone():
        c.close()
        return {'ok': False, 'msg': '找不到这条故障码'}
    cur.execute('''INSERT INTO fc_tip(fc_id,step,parts,author,src,ts,hits,status)
                   VALUES(?,?,?,?,?,?,0,'正常')''',
                (fid, step, (body.get('parts') or '').strip(), ACTOR, '现场录入', now()))
    c.commit()
    tid = cur.lastrowid
    c.close()
    return {'ok': True, 'id': tid}


def fc_tip_del(tid):
    c = conn()
    cur = c.cursor()
    cur.execute("UPDATE fc_tip SET status='删除' WHERE id=?", (tid,))
    c.commit()
    n = cur.rowcount
    c.close()
    return {'ok': bool(n), 'msg': '' if n else '找不到这条经验'}


# ---------- v1.1：查询历史 / 常用码（人的行为，单独存，不进码的事实表） ----------
def fc_hist_add(body):
    q = (body.get('q') or '').strip()
    if not q:
        return {'ok': False, 'msg': '查询内容为空'}
    kind = body.get('kind') or '单码'
    n_hit = int(body.get('n_hit') or 0)
    c = conn()
    cur = c.cursor()
    last = cur.execute('SELECT id,q,ts FROM fc_hist ORDER BY id DESC LIMIT 1').fetchone()
    # 同一个查询 2 分钟内重复（边打边搜）只更新时间，不刷一屏重复记录
    if last and last['q'] == q and _mins_between(last['ts']) < 2:
        cur.execute('UPDATE fc_hist SET ts=?, n_hit=?, kind=? WHERE id=?', (now(), n_hit, kind, last['id']))
    else:
        cur.execute('INSERT INTO fc_hist(q,kind,n_hit,ts) VALUES(?,?,?,?)', (q, kind, n_hit, now()))
    # 只留最近 300 条，老的清掉（历史不是资产，够回溯就行）
    cur.execute('DELETE FROM fc_hist WHERE id NOT IN (SELECT id FROM fc_hist ORDER BY id DESC LIMIT 300)')
    c.commit()
    c.close()
    return {'ok': True}


def _mins_between(ts):
    try:
        d = datetime.datetime.strptime((ts or '')[:19], '%Y-%m-%d %H:%M:%S')
        return abs((datetime.datetime.now(LIMA).replace(tzinfo=None) - d).total_seconds()) / 60.0
    except Exception:
        return 9999


def fc_hist_list(limit=15):
    """同一条查询只显示一行（按最近一次时间排），带查过几次，不刷一屏重复"""
    c = conn()
    rows = [dict(x) for x in c.execute(
        '''SELECT h.id, h.q, h.kind, h.n_hit, h.ts, g.n AS times
           FROM fc_hist h
           JOIN (SELECT q, MAX(id) mid, COUNT(*) n FROM fc_hist GROUP BY q) g ON g.mid=h.id
           ORDER BY h.id DESC LIMIT ?''', (int(limit),))]
    c.close()
    return {'rows': rows}


def fc_hist_clear():
    c = conn()
    c.execute('DELETE FROM fc_hist')
    c.commit()
    c.close()
    return {'ok': True}


def fc_top(limit=10):
    """最常查：按同一查询出现的次数排（只算码类查询，关键字搜索不进榜）"""
    c = conn()
    rows = [{'q': r['q'], 'n': r['n']} for r in c.execute(
        """SELECT q, COUNT(*) n FROM fc_hist WHERE kind IN ('单码','多码')
           GROUP BY q ORDER BY n DESC, MAX(id) DESC LIMIT ?""", (int(limit),))]
    c.close()
    return {'rows': rows}


def fc_fav(body):
    act = body.get('act') or 'add'
    code = (body.get('code') or '').strip().upper()
    if not code:
        return {'ok': False, 'msg': '码为空'}
    c = conn()
    cur = c.cursor()
    if act == 'del':
        cur.execute('DELETE FROM fc_fav WHERE code=?', (code,))
    else:
        cur.execute('INSERT INTO fc_fav(code,note,ord,ts) VALUES(?,?,0,?) '
                    "ON CONFLICT(code) DO UPDATE SET note=excluded.note",
                    (code, (body.get('note') or '').strip(), now()))
    c.commit()
    c.close()
    return {'ok': True, 'code': code}


def fc_fav_list():
    c = conn()
    rows = [dict(x) for x in c.execute('SELECT code,note,ts FROM fc_fav ORDER BY ord, code')]
    c.close()
    return {'rows': rows}


def do_undo(batch):
    """把某个批次的改动逐字段回过原值，并新写一批撤销日志（只追加，不删历史）"""
    c = conn()
    cur = c.cursor()
    rows = cur.execute('SELECT * FROM log WHERE batch=? ORDER BY id', (batch,)).fetchall()
    if not rows:
        c.close()
        return {'ok': False, 'msg': '找不到批次：%s' % batch}
    nb = '撤销-' + datetime.datetime.now(LIMA).strftime('%Y%m%d-%H%M%S')
    n = 0
    for r in rows:
        key = r['field']
        if key not in FIELDS:
            continue
        col, typ = FIELDS[key]
        raw = r['old_v']
        if typ == 'ref':
            tbl = {'proj': 'proj', 'site': 'site', 'cfg': 'cfg'}[key]
            nm = 'code' if key == 'cfg' else 'name'
            if not raw:
                v = None
            else:
                rr = cur.execute('SELECT id FROM %s WHERE %s=?' % (tbl, nm), (raw,)).fetchone()
                v = rr[0] if rr else None
        elif typ == 'num':
            try:
                v = float(raw) if raw not in (None, '') else None
            except ValueError:
                v = None
        else:
            v = raw if raw not in (None, '') else None
        cur.execute('UPDATE veh SET %s=?, rev=rev+1 WHERE sysid=?' % col, (v, r['veh_id']))
        cur.execute('''INSERT INTO log(veh_id,field,old_v,new_v,sys_time,side,actor,reason,rev,batch)
                       VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (r['veh_id'], key, r['new_v'], r['old_v'], now(), 'PC', ACTOR,
                     '撤销批次 ' + batch, 0, nb))
        cur.execute('INSERT OR REPLACE INTO vsrc(veh_id,field,src,state,updated_at,updated_by) VALUES(?,?,?,?,?,?)',
                    (r['veh_id'], key, '人工填写' if v is not None else '', '有值' if v is not None else '未填', now(), ACTOR))
        if key == 'proj' and v:
            cur.execute('''INSERT INTO veh_proj_hist(veh_id,proj_id,from_date,to_date,src,operator,memo,created_at)
                           VALUES(?,?,?,?,?,?,?,?)''',
                        (r['veh_id'], v, today(), None, '撤销回原项目', ACTOR,
                         '撤销批次 ' + batch, now()))
        n += 1
    c.commit()
    c.close()
    if n:
        export_pack()
    return {'ok': True, 'changed': n, 'batch': nb, 'src': batch}


# ---------------- 在线更新：只换代码，不碰库 ----------------
def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _rj(path, d=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return d


def _wj(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': 'lgmg-pro/%s' % APP_VER,
                                               'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def upd_allow(p):
    """白名单：只允许这几种路径被更新覆盖"""
    p = (p or '').replace('\\', '/').strip('/')
    if not p or '..' in p.split('/') or ':' in p:
        return False
    if p in UPD_FIXED:
        return True
    if p.startswith('web/') and not p.startswith('web/data/'):
        return True
    if p.startswith('tools/') and p.endswith('.py'):
        return True
    return False


def upd_scan():
    """本机可更新的文件清单（和 upd_allow 同一口径）"""
    out = list(UPD_FIXED)
    skip = os.path.join(ROOT, 'web', 'data')
    for sub in ('web', 'tools'):
        for dp, dn, fn in os.walk(os.path.join(ROOT, sub)):
            if dp == skip or dp.startswith(skip + os.sep):
                continue
            for f in fn:
                rp = os.path.relpath(os.path.join(dp, f), ROOT).replace('\\', '/')
                if upd_allow(rp):
                    out.append(rp)
    return sorted(set(out))


def upd_version():
    v = _rj(VER_FILE)
    if isinstance(v, dict) and v.get('app_ver'):
        return v
    return {'app_ver': APP_VER, 'schema': DB_SCHEMA,
            'files': {p: _sha(os.path.join(ROOT, p.replace('/', os.sep)))
                      for p in upd_scan() if os.path.exists(os.path.join(ROOT, p.replace('/', os.sep)))}}


def upd_cfg():
    cfg = {'manifest_url': DEFAULT_MANIFEST}
    c = _rj(CFG_FILE)
    if isinstance(c, dict):
        cfg.update(c)
    return cfg


def _ver_key(v):
    out = []
    for p in str(v or '0').replace('-', '.').split('.'):
        out.append(int(p) if p.isdigit() else 0)
    return out + [0] * (4 - len(out))


def _fetch_manifest():
    cfg_url = (_rj(CFG_FILE) or {}).get('manifest_url')
    urls = [cfg_url] if cfg_url else list(MANIFEST_MIRRORS)
    best, base, errs = None, '', []
    for url in urls:
        sep = '&' if '?' in url else '?'
        try:
            raw = _http_get(url + ('' if 'api.github.com' in url else (sep + 't=%d' % int(time.time()))))
            body = json.loads(raw.decode('utf-8'))
            if 'api.github.com' in url:   # contents 接口返回的是包了一层 base64 的文件
                body = json.loads(base64.b64decode(body['content']).decode('utf-8'))
            m = body
            if m.get('format') != 'lgmg.pro.update':
                raise ValueError('不是 PRO 的更新清单（format 不是 lgmg.pro.update）')
            if best is None or _ver_key(m.get('version')) > _ver_key(best.get('version')):
                best, base = m, url.rsplit('/', 1)[0] + '/'
        except Exception as e:
            errs.append('%s → %s' % (url.split('/')[2], e))
    if best is None:
        raise ValueError('所有更新源都取不到清单：' + '；'.join(errs))
    return best, base, base + 'manifest.json'


def upd_check():
    lv = upd_version()
    cfg = upd_cfg()
    try:
        m, base, url = _fetch_manifest()
    except Exception as e:
        return {'ok': False, 'msg': '检查更新失败：%s' % e, 'url': cfg.get('manifest_url'),
                'local_ver': lv.get('app_ver'), 'local_schema': lv.get('schema') or DB_SCHEMA}
    loc = lv.get('files') or {}
    rows = []
    for f in (m.get('files') or []):
        p = f.get('path') or ''
        if not upd_allow(p):
            continue
        full = os.path.join(ROOT, p.replace('/', os.sep))
        cur = _sha(full) if os.path.exists(full) else ''
        rec = loc.get(p, '')
        st = '新增' if not cur else ('一致' if cur == f.get('sha256') else '待更新')
        rows.append({'path': p, 'tier': f.get('tier') or ('code' if p.endswith('.py') else 'ui'),
                     'size': f.get('size') or 0, 'state': st,
                     'local_edited': bool(cur and rec and cur != rec)})
    diff = [r for r in rows if r['state'] != '一致']
    rsch = m.get('schema') or 0
    lsch = lv.get('schema') or DB_SCHEMA
    return {'ok': True, 'url': url,
            'local_ver': lv.get('app_ver'), 'local_schema': lsch,
            'remote_ver': m.get('version'), 'notes': m.get('notes') or '', 'at': m.get('at') or '',
            'schema': rsch, 'schema_up': rsch > lsch,
            'needs_restart': m.get('needs_restart', True),
            'files': rows, 'diff': diff, 'n_diff': len(diff),
            'edited': [r['path'] for r in rows if r['local_edited']],
            'up_to_date': (not diff) and (m.get('version') or '') == (lv.get('app_ver') or ''),
            'history': (m.get('history') or [])[:20]}


def _restore(bakdir, replaced, added):
    for p in replaced:
        src = os.path.join(bakdir, p.replace('/', os.sep))
        dst = os.path.join(ROOT, p.replace('/', os.sep))
        if os.path.exists(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    for p in added:
        dst = os.path.join(ROOT, p.replace('/', os.sep))
        if os.path.exists(dst):
            os.remove(dst)
    vf = os.path.join(bakdir, 'version.json')
    if os.path.exists(vf):
        shutil.copy2(vf, VER_FILE)


def _apply(manifest, getter, src):
    """manifest 里的文件逐个取、逐个验、先备份再原子替换；失败自动回滚"""
    lv = upd_version()
    olds = lv.get('files') or {}
    ts = datetime.datetime.now(LIMA).strftime('%Y%m%d_%H%M%S')
    bak = os.path.join(CODEBAK, 'v%s_%s' % ((lv.get('app_ver') or APP_VER).replace('.', '_'), ts))
    replaced, added, failed = [], [], []
    for f in (manifest.get('files') or []):
        p = f.get('path') or ''
        if not upd_allow(p):
            continue
        full = os.path.join(ROOT, p.replace('/', os.sep))
        cur = _sha(full) if os.path.exists(full) else ''
        if cur == f.get('sha256'):
            continue
        try:
            data = getter(p)
            if not data:
                raise ValueError('取到的内容是空的')
            if len(data) != (f.get('size') or len(data)):
                raise ValueError('大小不符（远端 %s，实收 %d）' % (f.get('size'), len(data)))
            if hashlib.sha256(data).hexdigest() != f.get('sha256'):
                raise ValueError('sha256 校验不通过')
            if cur:
                dst = os.path.join(bak, p.replace('/', os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(full, dst)
                replaced.append(p)
            else:
                added.append(p)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            tmp = full + '.new'
            with open(tmp, 'wb') as fh:
                fh.write(data)
            os.replace(tmp, full)
        except Exception as e:
            failed.append({'path': p, 'msg': str(e)})
    # 自检：新 server.py 编译不过就立刻还原，绝不让下次启动崩
    try:
        sp = os.path.join(ROOT, 'server.py')
        compile(open(sp, encoding='utf-8').read(), 'server.py', 'exec')
    except Exception as e:
        _restore(bak, replaced, added)
        return {'ok': False, 'msg': '新 server.py 编译失败，已自动还原：%s' % e, 'rolled_back': True}
    if failed and not (replaced or added):
        return {'ok': False, 'msg': '没有文件更新成功', 'failed': failed}
    if not replaced and not added:
        # 文件都一样、只是版本记录没跟上（比如我直接改过代码再发布）：只对齐记录，不动文件
        if (manifest.get('version') or '') and manifest.get('version') != (lv.get('app_ver') or ''):
            files = dict(olds)
            for f in (manifest.get('files') or []):
                if upd_allow(f.get('path') or ''):
                    files[f['path']] = f['sha256']
            _wj(VER_FILE, {'app_ver': manifest['version'], 'schema': manifest.get('schema') or DB_SCHEMA,
                           'files': files, 'at': manifest.get('at') or now(), 'from': lv.get('app_ver'), 'src': src})
            try:
                c = conn()
                c.execute('INSERT INTO upd_log(ts,ver_from,ver_to,n_files,backup,src,db_backup,note) VALUES(?,?,?,?,?,?,?,?)',
                          (now(), lv.get('app_ver'), manifest['version'], 0, '', src + '（仅对齐版本记录）', '',
                           manifest.get('notes') or ''))
                c.commit()
                c.close()
            except Exception:
                pass
            return {'ok': True, 'n': 0, 'to_ver': manifest['version'], 'ver_synced': True,
                    'msg': '文件已一致，只把版本记录对齐到 v%s' % manifest['version'], 'need_restart': False}
        return {'ok': True, 'n': 0, 'msg': '已经是最新，没有文件需要更新', 'failed': failed}
    os.makedirs(bak, exist_ok=True)
    _wj(os.path.join(bak, 'version.json'), lv)
    _wj(os.path.join(bak, '_meta.json'), {'app_ver': lv.get('app_ver'), 'schema': lv.get('schema') or DB_SCHEMA,
                                          'at': ts, 'added': added, 'replaced': replaced})
    files = dict(olds)
    for f in (manifest.get('files') or []):
        if upd_allow(f.get('path') or ''):
            files[f['path']] = f['sha256']
    newv = {'app_ver': manifest.get('version') or APP_VER, 'schema': manifest.get('schema') or DB_SCHEMA,
            'files': files, 'at': manifest.get('at') or now(), 'from': lv.get('app_ver'), 'src': src}
    _wj(VER_FILE, newv)
    # 库结构要往前走了：先备份库（迁移发生在重启后的 init()）
    db_bak = ''
    if (manifest.get('schema') or 0) > (lv.get('schema') or DB_SCHEMA):
        db_bak = bak()
    try:
        c = conn()
        c.execute('INSERT INTO upd_log(ts,ver_from,ver_to,n_files,backup,src,db_backup,note) VALUES(?,?,?,?,?,?,?,?)',
                  (now(), lv.get('app_ver'), newv['app_ver'], len(replaced) + len(added),
                   os.path.basename(bak), src, db_bak, manifest.get('notes') or ''))
        c.commit()
        c.close()
    except Exception:
        pass
    # 旧备份只留最近 10 份
    try:
        ds = sorted(d for d in os.listdir(CODEBAK) if os.path.isdir(os.path.join(CODEBAK, d)))
        for d in ds[:-10]:
            shutil.rmtree(os.path.join(CODEBAK, d), ignore_errors=True)
    except Exception:
        pass
    return {'ok': True, 'n': len(replaced) + len(added), 'replaced': replaced, 'added': added,
            'failed': failed, 'backup': os.path.basename(bak), 'db_backup': db_bak,
            'to_ver': newv['app_ver'], 'need_restart': manifest.get('needs_restart', True),
            'schema_up': (manifest.get('schema') or 0) > (lv.get('schema') or DB_SCHEMA)}


def upd_apply():
    m, base, url = _fetch_manifest()
    return _apply(m, lambda p: _http_get(base + quote(p)), '在线')


def upd_apply_zip(b64, name=''):
    raw = base64.b64decode(b64 or b'')
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = z.namelist()
    mn = next((n for n in names if n.endswith('manifest.json')), '')
    if not mn:
        return {'ok': False, 'msg': '这个压缩包里没有 manifest.json，不是 PRO 的发布包'}
    prefix = mn[:-len('manifest.json')]
    m = json.loads(z.read(mn).decode('utf-8'))
    if m.get('format') != 'lgmg.pro.update':
        return {'ok': False, 'msg': 'manifest.json 的 format 不对，不是 PRO 的发布包'}
    return _apply(m, lambda p: z.read(prefix + p), '离线包' + (('·' + name) if name else ''))


def upd_backups():
    out = []
    if os.path.isdir(CODEBAK):
        for d in sorted(os.listdir(CODEBAK), reverse=True):
            meta = _rj(os.path.join(CODEBAK, d, '_meta.json'))
            if isinstance(meta, dict):
                out.append({'name': d, 'app_ver': meta.get('app_ver'), 'at': meta.get('at'),
                            'n': len(meta.get('replaced') or []) + len(meta.get('added') or [])})
    return out


def upd_rollback(name=''):
    dirs = upd_backups()
    if not dirs:
        return {'ok': False, 'msg': '没有可回滚的版本（还没在工具内更新过）'}
    name = name or dirs[0]['name']
    d = os.path.join(CODEBAK, name)
    meta = _rj(os.path.join(d, '_meta.json')) or {}
    _restore(d, meta.get('replaced') or [], meta.get('added') or [])
    try:
        compile(open(os.path.join(ROOT, 'server.py'), encoding='utf-8').read(), 'server.py', 'exec')
    except Exception as e:
        return {'ok': False, 'msg': '回滚后的 server.py 编译失败：%s' % e}
    return {'ok': True, 'to_ver': meta.get('app_ver'), 'need_restart': True,
            'n': len(meta.get('replaced') or []) + len(meta.get('added') or [])}


def upd_logs(limit=30):
    try:
        c = conn()
        rows = [dict(r) for r in c.execute('SELECT * FROM upd_log ORDER BY id DESC LIMIT ?', (limit,))]
        c.close()
        return rows
    except Exception:
        return []


def upd_restart():
    def _go():
        try:
            os.environ['PRO_NOBROWSER'] = '1'
            os.execv(sys.executable, [sys.executable, os.path.join(ROOT, 'server.py')])
        except Exception:
            os._exit(1)
    threading.Timer(0.8, _go).start()
    return {'ok': True, 'msg': '服务正在重启，稍等两秒刷新页面'}


# ---------------- 案例（v1.0.0）：一次完整维修事件 = 码的事实 + 人的判断 ----------------
# 设计口径（2026-12-29 用户拍板）：案例留导航顶层，是维修经验积累的主入口；
# 一个案例可以关联多个故障码，排查步骤是有序的，用件/照片挂在案例上；删除进回收站（del=1），不物理删。
PH_DIR = os.path.join(ROOT, 'photos', 'case')
CSE_SYS = ['动力', '电驱', '电控', '液压', '制动', '电气', '结构', '其他']
CSE_STATUS = ['处理中', '待验证', '已闭环', '已取消']
CSE_KIND = ['现场维修', '巡检', '改造', '理赔', '技术支持']
CSE_SEV = ['停车型', '影响作业', '轻微', '观察']
CSE_DDL = [
    '''CREATE TABLE IF NOT EXISTS cse(
        id TEXT PRIMARY KEY, no TEXT, title TEXT DEFAULT '',
        site TEXT DEFAULT '', vin TEXT DEFAULT '', model TEXT DEFAULT '',
        sys TEXT DEFAULT '', kind TEXT DEFAULT '现场维修', status TEXT DEFAULT '处理中', sev TEXT DEFAULT '',
        found_at TEXT DEFAULT '', close_at TEXT DEFAULT '', owner TEXT DEFAULT '',
        symptom TEXT DEFAULT '', cause TEXT DEFAULT '', fix TEXT DEFAULT '', result TEXT DEFAULT '',
        hours REAL, tags TEXT DEFAULT '', note TEXT DEFAULT '',
        src TEXT DEFAULT '', created TEXT DEFAULT '', updated TEXT DEFAULT '', upd_by TEXT DEFAULT '',
        del INTEGER DEFAULT 0)''',
    '''CREATE TABLE IF NOT EXISTS cse_fc(
        cse_id TEXT, fc_id INTEGER, code TEXT, block TEXT, role TEXT DEFAULT '',
        PRIMARY KEY(cse_id, fc_id))''',
    '''CREATE TABLE IF NOT EXISTS cse_step(
        cse_id TEXT, seq INTEGER, kind TEXT, what TEXT, val TEXT, verdict TEXT, note TEXT,
        PRIMARY KEY(cse_id, seq))''',
    '''CREATE TABLE IF NOT EXISTS cse_part(
        cse_id TEXT, seq INTEGER, code TEXT, name TEXT, qty REAL, trace_old TEXT, trace_new TEXT,
        src TEXT, note TEXT, PRIMARY KEY(cse_id, seq))''',
    '''CREATE TABLE IF NOT EXISTS cse_ph(
        cse_id TEXT, seq INTEGER, fname TEXT, cap TEXT, ts TEXT, PRIMARY KEY(cse_id, seq))''',
]


def _cse_no(cur):
    d = datetime.datetime.now(LIMA).strftime('%y%m%d')
    n = cur.execute("SELECT COUNT(*) FROM cse WHERE no LIKE ?", ('C%s%%' % d,)).fetchone()[0]
    return 'C%s-%03d' % (d, n + 1)


def cse_meta():
    c = conn()
    def uniq(sql):
        return [r[0] for r in c.execute(sql) if r[0]]
    d = {'site': uniq("SELECT DISTINCT s.name FROM site s JOIN veh v ON v.site_id=s.id ORDER BY 1"),
         'model': uniq("SELECT name FROM model ORDER BY name"),
         'sys': CSE_SYS, 'status': CSE_STATUS, 'kind': CSE_KIND, 'sev': CSE_SEV,
         'tags': uniq("SELECT DISTINCT tags FROM cse WHERE tags<>'' ORDER BY 1")}
    d['n'] = c.execute("SELECT COUNT(*) FROM cse WHERE del=0").fetchone()[0]
    d['n_open'] = c.execute("SELECT COUNT(*) FROM cse WHERE del=0 AND status IN ('处理中','待验证')").fetchone()[0]
    d['by_status'] = {r[0]: r[1] for r in c.execute("SELECT status,COUNT(*) FROM cse WHERE del=0 GROUP BY status")}
    c.close()
    return d


def cse_list(q='', site='', model='', sys='', status='', tag='', vin='', limit='200', offset='0'):
    c = conn()
    w, a = ['c.del=0'], []
    if q:
        w.append('(c.title LIKE ? OR c.symptom LIKE ? OR c.cause LIKE ? OR c.fix LIKE ? OR c.note LIKE ? OR c.vin LIKE ? OR c.no LIKE ?)')
        a += ['%%%s%%' % q] * 7
    for col, v in (('c.site', site), ('c.model', model), ('c.sys', sys), ('c.status', status), ('c.vin', vin)):
        if v:
            w.append('%s=?' % col); a.append(v)
    if tag:
        w.append("c.tags LIKE ?"); a.append('%' + tag + '%')
    sql = '''SELECT c.*, (SELECT COUNT(*) FROM cse_step s WHERE s.cse_id=c.id) n_step,
        (SELECT COUNT(*) FROM cse_part p WHERE p.cse_id=c.id) n_part,
        (SELECT COUNT(*) FROM cse_ph h WHERE h.cse_id=c.id) n_ph,
        (SELECT GROUP_CONCAT(code,' ') FROM cse_fc f WHERE f.cse_id=c.id) codes,
        (SELECT GROUP_CONCAT(step,'｜') FROM fc_tip t JOIN cse_fc f2 ON f2.fc_id=t.fc_id WHERE f2.cse_id=c.id) has_tip
        FROM cse c WHERE %s ORDER BY COALESCE(NULLIF(c.found_at,''),c.created) DESC, c.id DESC LIMIT ? OFFSET ?''' % ' AND '.join(w)
    rows = [dict(r) for r in c.execute(sql, a + [int(limit or 200), int(offset or 0)])]
    total = c.execute('SELECT COUNT(*) FROM cse c WHERE %s' % ' AND '.join(w), a).fetchone()[0]
    c.close()
    return {'ok': True, 'rows': rows, 'total': total}


def cse_get(cid):
    c = conn()
    r = c.execute('SELECT * FROM cse WHERE id=?', (cid,)).fetchone()
    if not r:
        c.close()
        return {'ok': False, 'msg': '找不到这个案例'}
    d = dict(r)
    d['steps'] = [dict(x) for x in c.execute('SELECT * FROM cse_step WHERE cse_id=? ORDER BY seq', (cid,))]
    d['parts'] = [dict(x) for x in c.execute('SELECT * FROM cse_part WHERE cse_id=? ORDER BY seq', (cid,))]
    d['fcs'] = [dict(x) for x in c.execute('''SELECT f.fc_id,f.code,f.block,f.role,c2.name_cn,c2.panel_msg,c2.level_num,c2.vendor
        FROM cse_fc f LEFT JOIN fc c2 ON c2.id=f.fc_id WHERE f.cse_id=?''', (cid,))]
    d['phs'] = [dict(x) for x in c.execute('SELECT * FROM cse_ph WHERE cse_id=? ORDER BY seq', (cid,))]
    c.close()
    return {'ok': True, 'case': d}


CSE_COLS = ('no,title,site,vin,model,sys,kind,status,sev,found_at,close_at,owner,symptom,cause,fix,'
            'result,hours,tags,note,src,updated,upd_by')


def cse_save(body):
    d = body.get('case') or {}
    cid = (d.get('id') or '').strip()
    c = conn()
    cur = c.cursor()
    t = now()
    try:
        if not cid:
            cid = 'K' + datetime.datetime.now(LIMA).strftime('%y%m%d%H%M%S') + str(int(time.time() * 1000) % 1000)
            no = _cse_no(cur) if not (d.get('no') or '').strip() else d['no'].strip()
            cur.execute('''INSERT INTO cse(id,no,title,site,vin,model,sys,kind,status,sev,found_at,close_at,owner,
                symptom,cause,fix,result,hours,tags,note,src,created,updated,upd_by,del)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)''',
                        (cid, no, d.get('title', ''), d.get('site', ''), d.get('vin', ''), d.get('model', ''),
                         d.get('sys', ''), d.get('kind', '现场维修'), d.get('status', '处理中'), d.get('sev', ''),
                         d.get('found_at', ''), d.get('close_at', ''), d.get('owner', ''),
                         d.get('symptom', ''), d.get('cause', ''), d.get('fix', ''), d.get('result', ''),
                         d.get('hours') or None, d.get('tags', ''), d.get('note', ''),
                         d.get('src') or '手工录入', t, t, ACTOR))
        else:
            no = cur.execute('SELECT no FROM cse WHERE id=?', (cid,)).fetchone()
            no = no[0] if no else d.get('no', '')
            cur.execute('''UPDATE cse SET title=?,site=?,vin=?,model=?,sys=?,kind=?,status=?,sev=?,found_at=?,
                close_at=?,owner=?,symptom=?,cause=?,fix=?,result=?,hours=?,tags=?,note=?,updated=?,upd_by=?
                WHERE id=?''',
                        (d.get('title', ''), d.get('site', ''), d.get('vin', ''), d.get('model', ''),
                         d.get('sys', ''), d.get('kind', '现场维修'), d.get('status', '处理中'), d.get('sev', ''),
                         d.get('found_at', ''), d.get('close_at', ''), d.get('owner', ''),
                         d.get('symptom', ''), d.get('cause', ''), d.get('fix', ''), d.get('result', ''),
                         d.get('hours') or None, d.get('tags', ''), d.get('note', ''), t, ACTOR, cid))
        # 排查步骤 / 用件 / 关联码 整体替换（前端提交的就是全量）
        if 'steps' in body:
            cur.execute('DELETE FROM cse_step WHERE cse_id=?', (cid,))
            for i, s in enumerate(body.get('steps') or [], 1):
                if not (s.get('what') or '').strip():
                    continue
                cur.execute('INSERT INTO cse_step(cse_id,seq,kind,what,val,verdict,note) VALUES(?,?,?,?,?,?,?)',
                            (cid, i, s.get('kind', ''), s.get('what', '').strip(), s.get('val', ''),
                             s.get('verdict', ''), s.get('note', '')))
        if 'parts' in body:
            cur.execute('DELETE FROM cse_part WHERE cse_id=?', (cid,))
            for i, p in enumerate(body.get('parts') or [], 1):
                if not (p.get('code') or p.get('name') or '').strip():
                    continue
                cur.execute('''INSERT INTO cse_part(cse_id,seq,code,name,qty,trace_old,trace_new,src,note)
                    VALUES(?,?,?,?,?,?,?,?,?)''',
                            (cid, i, p.get('code', '').strip(), p.get('name', '').strip(), p.get('qty') or None,
                             p.get('trace_old', ''), p.get('trace_new', ''), p.get('src', ''), p.get('note', '')))
        if 'fcs' in body:
            cur.execute('DELETE FROM cse_fc WHERE cse_id=?', (cid,))
            for f in body.get('fcs') or []:
                fid = f.get('fc_id')
                code = (f.get('code') or '').strip()
                if not fid and code:
                    rr = cur.execute('SELECT id,code,block FROM fc WHERE code=? ORDER BY id LIMIT 1', (code,)).fetchone()
                    if rr:
                        fid, code = rr[0], rr[1]
                        f['block'] = f.get('block') or rr[2]
                if not fid:
                    continue
                cur.execute('INSERT OR IGNORE INTO cse_fc(cse_id,fc_id,code,block,role) VALUES(?,?,?,?,?)',
                            (cid, fid, code, f.get('block', ''), f.get('role', '')))
        c.commit()
    finally:
        c.close()
    return {'ok': True, 'id': cid, 'no': no}


def cse_del(cid):
    c = conn()
    c.execute('UPDATE cse SET del=1, updated=? WHERE id=?', (now(), cid))
    c.commit()
    c.close()
    return {'ok': True, 'msg': '已移入回收站（库里的记录还在，随时可恢复）'}


def cse_tip(cid):
    """把案例结论一键写进每条关联码的现场经验（fc_tip），下次查码就能看到"""
    c = conn()
    k = c.execute('SELECT symptom,cause,fix,no FROM cse WHERE id=?', (cid,)).fetchone()
    if not k:
        c.close()
        return {'ok': False, 'msg': '找不到这个案例'}
    fcs = [r[0] for r in c.execute('SELECT fc_id FROM cse_fc WHERE cse_id=?', (cid,))]
    if not fcs:
        c.close()
        return {'ok': False, 'msg': '这个案例还没关联故障码，先关联一条（比如首现码）再写经验'}
    txt = '【案例%s】现象：%s；原因：%s；措施：%s' % (k['no'] or '', k['symptom'] or '—', k['cause'] or '—', k['fix'] or '—')
    n = 0
    for fid in fcs:
        if not c.execute('SELECT 1 FROM fc WHERE id=?', (fid,)).fetchone():
            continue
        c.execute('''INSERT INTO fc_tip(fc_id,step,parts,author,src,ts,hits,status) VALUES(?,?,?,?,?,?,0,'正常')''',
                  (fid, txt, '', ACTOR, '案例转经验:' + (k['no'] or ''), now()))
        n += 1
    c.commit()
    c.close()
    return {'ok': True, 'n': n, 'msg': '已写入 %d 条故障码经验' % n}


def cse_photo(cid, name, b64):
    raw = base64.b64decode((b64 or '').split(',')[-1])
    if not raw:
        return {'ok': False, 'msg': '照片是空的'}
    if len(raw) > 12 * 1024 * 1024:
        return {'ok': False, 'msg': '单张照片超过 12MB，先压缩再传'}
    d = os.path.join(PH_DIR, cid)
    os.makedirs(d, exist_ok=True)
    ext = os.path.splitext(name or '')[1].lower() or '.jpg'
    if ext not in ('.jpg', '.jpeg', '.png', '.webp'):
        ext = '.jpg'
    fn = '%s_%s%s' % (datetime.datetime.now(LIMA).strftime('%Y%m%d%H%M%S'), int(time.time() * 1000) % 1000, ext)
    open(os.path.join(d, fn), 'wb').write(raw)
    c = conn()
    seq = c.execute('SELECT COALESCE(MAX(seq),0)+1 FROM cse_ph WHERE cse_id=?', (cid,)).fetchone()[0]
    c.execute('INSERT INTO cse_ph(cse_id,seq,fname,cap,ts) VALUES(?,?,?,?,?)', (cid, seq, fn, '', now()))
    c.commit()
    c.close()
    return {'ok': True, 'fname': fn, 'seq': seq, 'url': '/photos/case/%s/%s' % (cid, fn)}


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=WEB, **kw)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == '/api/list':
                return self._json(api_list())
            if u.path == '/api/dict':
                return self._json(api_dict())
            if u.path == '/api/detail':
                return self._json(api_detail(q.get('sid', [''])[0], q.get('mod', ['hist'])[0]))
            if u.path == '/api/ping':
                return self._json({'ok': True, 'db': os.path.basename(DBP)})
            if u.path == '/api/batches':
                return self._json(api_batches())
            if u.path == '/api/stats':
                return self._json(api_stats())
            if u.path == '/api/backfill':
                return self._json(asm_plan(q.get('mode', ['blank'])[0]))
            if u.path == '/api/wstatus':
                return self._json(wst_plan())
            if u.path == '/api/fc/meta':
                return self._json(api_fc_meta(q.get('ctrl', [''])[0]))
            if u.path == '/api/fc/list':
                g = lambda k, d='': q.get(k, [d])[0]
                return self._json(api_fc_list(g('q'), g('sub'), g('ctrl'), g('lv'), g('vendor'), g('only_tip'),
                                              g('limit', '200'), g('offset', '0'), g('codes'),
                                              g('set'), g('grp'), g('gk')))
            if u.path == '/api/fc/history':
                return self._json(fc_hist_list(q.get('limit', ['15'])[0]))
            if u.path == '/api/fc/favs':
                return self._json(fc_fav_list())
            if u.path == '/api/fc/top':
                return self._json(fc_top(q.get('limit', ['10'])[0]))
            if u.path == '/api/fc/detail':
                return self._json(api_fc_detail(int(q.get('id', ['0'])[0])))
            if u.path == '/api/upd/status':
                lv = upd_version()
                return self._json({'ok': True, 'app_ver': lv.get('app_ver') or APP_VER, 'code_ver': APP_VER,
                                   'schema': DB_SCHEMA, 'url': upd_cfg().get('manifest_url'), 'local': lv,
                                   'backups': upd_backups(), 'logs': upd_logs(10),
                                   'writable': True, 'n_files': len(upd_scan())})
            if u.path == '/api/upd/check':
                return self._json(upd_check())
            if u.path == '/api/upd/backups':
                return self._json({'ok': True, 'backups': upd_backups(), 'logs': upd_logs(30)})
            if u.path == '/api/case/meta':
                return self._json(cse_meta())
            if u.path == '/api/case/list':
                g = lambda k, d='': q.get(k, [d])[0]
                return self._json(cse_list(g('q'), g('site'), g('model'), g('sys'), g('status'), g('tag'),
                                            g('vin'), g('limit', '200'), g('offset', '0')))
            if u.path == '/api/case/get':
                return self._json(cse_get(q.get('id', [''])[0]))
            if u.path.startswith('/photos/case/'):
                fp = os.path.join(ROOT, u.path.lstrip('/').replace('/', os.sep))
                if os.path.isfile(fp):
                    ext = os.path.splitext(fp)[1].lower()
                    ctype = {'.png': 'image/png', '.webp': 'image/webp'}.get(ext, 'image/jpeg')
                    b = open(fp, 'rb').read()
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                return self._json({'ok': False, 'msg': '照片不存在'}, 404)
            if u.path.startswith('/api/'):
                return self._json({'ok': False, 'msg': '未知接口'}, 404)
        except Exception as e:
            return self._json({'ok': False, 'msg': str(e)}, 500)
        return super().do_GET()

    def do_POST(self):
        u = urlparse(self.path)
        ln = int(self.headers.get('Content-Length') or 0)
        try:
            body = json.loads(self.rfile.read(ln).decode('utf-8') or '{}')
        except Exception:
            body = {}
        try:
            if u.path == '/api/save':
                return self._json(do_save(body.get('items', []), body.get('note', '')))
            if u.path == '/api/undo':
                return self._json(do_undo(body.get('batch', '')))
            if u.path == '/api/backfill':
                return self._json(asm_apply(body.get('mode', 'blank')))
            if u.path == '/api/wstatus':
                return self._json(wst_apply())
            if u.path == '/api/fc/tip':
                if body.get('act') == 'del':
                    return self._json(fc_tip_del(body.get('id')))
                return self._json(fc_tip_add(body))
            if u.path == '/api/fc/hist':
                return self._json(fc_hist_add(body))
            if u.path == '/api/fc/hist_clear':
                return self._json(fc_hist_clear())
            if u.path == '/api/fc/fav':
                return self._json(fc_fav(body))
            if u.path == '/api/upd/apply':
                return self._json(upd_apply())
            if u.path == '/api/upd/zip':
                return self._json(upd_apply_zip(body.get('b64') or '', body.get('name') or ''))
            if u.path == '/api/upd/rollback':
                return self._json(upd_rollback(body.get('name') or ''))
            if u.path == '/api/upd/restart':
                return self._json(upd_restart())
            if u.path == '/api/upd/cfg':
                url = (body.get('manifest_url') or '').strip()
                if url and not url.lower().startswith('https://') and not url.lower().startswith('http://'):
                    return self._json({'ok': False, 'msg': '更新源地址要以 https:// 或 http:// 开头'})
                cfg = upd_cfg()
                cfg['manifest_url'] = url or DEFAULT_MANIFEST
                _wj(CFG_FILE, cfg)
                return self._json({'ok': True, 'url': cfg['manifest_url']})
            if u.path == '/api/case/save':
                return self._json(cse_save(body))
            if u.path == '/api/case/del':
                return self._json(cse_del(body.get('id') or ''))
            if u.path == '/api/case/tip':
                return self._json(cse_tip(body.get('id') or ''))
            if u.path == '/api/case/photo':
                return self._json(cse_photo(body.get('id') or '', body.get('name') or '', body.get('b64') or ''))
            return self._json({'ok': False, 'msg': '未知接口'}, 404)
        except Exception as e:
            return self._json({'ok': False, 'msg': str(e)}, 500)

    def log_message(self, fmt, *args):
        if '/api/' in (args[0] if args else ''):
            sys.stdout.write('  %s %s\n' % (time.strftime('%H:%M:%S'), fmt % args))


def main():
    if not os.path.exists(DBP):
        print('找不到数据库：' + DBP)
        input('按回车退出')
        return
    print('正在备份当前库…')
    print('  已备份：' + bak())
    init()
    # 第一次启动时把当前代码指纹落成 version.json（之后每次在线更新都会改写它）
    if not os.path.exists(VER_FILE):
        _wj(VER_FILE, {'app_ver': APP_VER, 'schema': DB_SCHEMA, 'at': now(),
                       'files': {p: _sha(os.path.join(ROOT, p.replace('/', os.sep)))
                                 for p in upd_scan() if os.path.exists(os.path.join(ROOT, p.replace('/', os.sep)))}})
        print('  已建立代码指纹：version.json（%d 个文件）' % len(upd_scan()))
    print('  只读快照已刷新：%d 台' % export_pack())
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), H)
    url = 'http://127.0.0.1:%d/' % PORT
    print('临工助手 PRO 测试版已启动：' + url)
    print('版本 v%s · 库结构 %d · 关掉这个黑窗口就等于关掉程序' % (APP_VER, DB_SCHEMA))
    if os.environ.get('PRO_NOBROWSER') != '1':
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('已停止')


if __name__ == '__main__':
    main()
