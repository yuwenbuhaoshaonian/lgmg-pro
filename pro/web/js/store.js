/* 数据访问层：界面只认这一层。
   两种模式自动切换：
   · http(s) 打开（双击 启动.bat）→ 走本地服务，可读写、实时落库
   · file:// 双击 index.html → 读 data/*.js 只读快照（服务每次启动会刷新它） */
(function () {
  const CAN_API = /^https?:$/.test(location.protocol);
  const BASE = 'data/';
  const loaded = {};
  const keys = ['code','proj','site','country','region','contract','order','cfg','wst',
                'dbuy','dws','dwe','dwl','darr','dasm','dleave','dship','wm','wh','va','rm'];

  function loadScript(f) {
    return new Promise((res, rej) => {
      if (loaded[f]) return res();
      const s = document.createElement('script');
      s.src = BASE + f;
      s.onload = () => { loaded[f] = true; res(); };
      s.onerror = () => rej(new Error('数据包加载失败：' + BASE + f));
      document.head.appendChild(s);
    });
  }
  /* v1.2.1：浏览器只说 Failed to fetch，现场看不懂。统一翻成"服务没响应"，
     并提示去把启动窗口开回来。 */
  const NO_SERVER = () => new Error('连不上本地服务（那个黑色的启动窗口可能被关了）。双击桌面「临工助手PRO」重开，再刷新本页面。');
  const jget = async u => {
    let r;
    try { r = await fetch(u, { cache: 'no-store' }); } catch (e) { throw NO_SERVER(); }
    try { return await r.json(); } catch (e) { throw new Error('服务返回的不是数据（状态 ' + r.status + '），可能启动窗口刚被关或正在重启。'); }
  };
  const jpost = async (u, b) => {
    let r;
    try {
      r = await fetch(u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b), cache: 'no-store' });
    } catch (e) { throw NO_SERVER(); }
    try { return await r.json(); } catch (e) { throw new Error('服务返回的不是数据（状态 ' + r.status + '），可能启动窗口刚被关或正在重启。'); }
  };

  function normApi(v) {
    const f = {};
    keys.forEach(k => f[k] = v[k] == null ? '' : v[k]);
    f.order = v.order_no || ''; f.contract = v.contract_no || '';
    return { sid: v.sysid, vin: v.vin, model: v.model || '', pl: v.pl || '', org: v.org || '',
             rev: v.rev, st: v.st || {}, f };
  }
  function normPack(v) {
    const f = {};
    keys.forEach(k => f[k] = v[k] == null ? '' : v[k]);
    f.contract = v.contract || '';
    return { sid: v.sid, vin: v.vin, model: v.model || '', pl: v.pl || '', org: v.org || '',
             rev: v.rev || 1, st: {}, f };
  }

  const api = {
    mode: 'api',
    writable: true,
    async list() {
      const d = await jget('/api/list');
      return { veh: d.veh.map(normApi), pending: d.pending || {}, meta: d.meta || {} };
    },
    async dict() { return jget('/api/dict'); },
    async detail(sid, mod) { return jget('/api/detail?sid=' + encodeURIComponent(sid) + '&mod=' + mod); },
    async save(items, note) { return jpost('/api/save', { items, note: note || '' }); },
    async undo(batch) { return jpost('/api/undo', { batch }); },
    async batches() { return jget('/api/batches'); },
    async stats() { return jget('/api/stats'); },
    async backfill(mode) { return jget('/api/backfill?mode=' + encodeURIComponent(mode || 'blank')); },
    async backfillApply(mode) { return jpost('/api/backfill', { mode }); },
    async wstatus() { return jget('/api/wstatus'); },
    async wstatusApply() { return jpost('/api/wstatus', {}); },
    async fcMeta(ctrl) { return jget('/api/fc/meta' + (ctrl ? '?ctrl=' + encodeURIComponent(ctrl) : '')); },
    async fcList(p) {
      const qs = Object.keys(p || {}).filter(k => p[k] !== '' && p[k] != null)
        .map(k => k + '=' + encodeURIComponent(p[k])).join('&');
      return jget('/api/fc/list?' + qs);
    },
    async fcDetail(id) { return jget('/api/fc/detail?id=' + encodeURIComponent(id)); },
    async fcTip(body) { return jpost('/api/fc/tip', body); },
    async fcHistory(limit) { return jget('/api/fc/history?limit=' + (limit || 12)); },
    async fcTop(limit) { return jget('/api/fc/top?limit=' + (limit || 8)); },
    async fcFavs() { return jget('/api/fc/favs'); },
    async fcFav(body) { return jpost('/api/fc/fav', body); },
    async fcHist(body) { return jpost('/api/fc/hist', body); },
    async fcHistClear() { return jpost('/api/fc/hist_clear', {}); },
    async updStatus() { return jget('/api/upd/status'); },
    async updCheck() { return jget('/api/upd/check'); },
    async updBackups() { return jget('/api/upd/backups'); },
    async updApply() { return jpost('/api/upd/apply', {}); },
    async updZip(name, b64) { return jpost('/api/upd/zip', { name, b64 }); },
    async updRollback(name) { return jpost('/api/upd/rollback', { name: name || '' }); },
    async updRestart() { return jpost('/api/upd/restart', {}); },
    async updCfg(url) { return jpost('/api/upd/cfg', { manifest_url: url }); },
    async caseMeta() { return jget('/api/case/meta'); },
    async caseList(p) {
      const qs = Object.keys(p || {}).filter(k => p[k] !== '' && p[k] != null)
        .map(k => k + '=' + encodeURIComponent(p[k])).join('&');
      return jget('/api/case/list?' + qs);
    },
    async caseGet(id) { return jget('/api/case/get?id=' + encodeURIComponent(id)); },
    async caseSave(payload) { return jpost('/api/case/save', payload); },
    async caseDel(id) { return jpost('/api/case/del', { id }); },
    async caseTip(id) { return jpost('/api/case/tip', { id }); },
    async casePhoto(id, name, b64) { return jpost('/api/case/photo', { id, name, b64 }); }
  };

  const pack = {
    mode: 'pack',
    writable: false,
    async list() {
      await loadScript('vehicles.js');
      return { veh: (window.PRO_DATA_VEH || []).map(normPack), pending: {}, meta: window.PRO_DATA_META || {} };
    },
    async dict() {
      await loadScript('vehicles.js');
      const vs = (window.PRO_DATA_VEH || []);
      const uniq = k => [...new Set(vs.map(v => v[k]).filter(Boolean))].sort();
      return { proj: uniq('proj'), site: uniq('site'), cfg: uniq('cfg'), pl: uniq('pl'),
               wst: ['未起保', '保内', '出保'], contract: [] };
    },
    async detail(sid, mod) {
      const map = { hist: 'proj_hist.js', sw: 'sw.js', parts: 'parts.js' };
      if (mod === 'log') return [];
      const file = map[mod];
      if (!file) return [];
      await loadScript(file);
      const D = mod === 'hist' ? window.PRO_DATA_PH : mod === 'sw' ? window.PRO_DATA_SW : window.PRO_DATA_PA;
      return (D || {})[sid] || [];
    },
    async save() { return { ok: false, msg: '当前是只读快照模式，请双击 启动.bat 后再改' }; },
    async undo() { return { ok: false, msg: '只读模式不能撤销' }; },
    async batches() { return []; },
    async stats() { return {}; },
    async backfill() { return { plan: [], n: 0 }; },
    async backfillApply() { return { ok: false, msg: '只读模式不能回填' }; },
    async wstatus() { return { plan: [], n: 0 }; },
    async wstatusApply() { return { ok: false, msg: '只读模式不能刷新保修状态' }; },
    async fcMeta() { return { subs: [], ctrl: [], vendors: [], levels: [], n_total: 0, n_tip: 0, n_tipcode: 0 }; },
    async fcList() { return { rows: [], total: 0 }; },
    async fcDetail() { return { ok: false, msg: '只读快照模式不加载故障码明细，请双击 启动.bat' }; },
    async fcTip() { return { ok: false, msg: '只读模式不能记录现场经验' }; },
    async fcHistory() { return { rows: [] }; },
    async fcTop() { return { rows: [] }; },
    async fcFavs() { return { rows: [] }; },
    async fcFav() { return { ok: false, msg: '只读模式不能改常用码' }; },
    async fcHist() { return { ok: false, msg: '只读模式不记查询历史' }; },
    async fcHistClear() { return { ok: false, msg: '只读模式不能清历史' }; },
    async updStatus() { return { ok: false, msg: '只读快照模式不做在线更新，请双击 启动.bat' }; },
    async updCheck() { return { ok: false, msg: '只读快照模式不做在线更新，请双击 启动.bat' }; },
    async updBackups() { return { ok: true, backups: [], logs: [] }; },
    async updApply() { return { ok: false, msg: '只读快照模式不能更新' }; },
    async updZip() { return { ok: false, msg: '只读快照模式不能更新' }; },
    async updRollback() { return { ok: false, msg: '只读快照模式不能回滚' }; },
    async updRestart() { return { ok: false, msg: '只读快照模式不能重启' }; },
    async updCfg() { return { ok: false, msg: '只读快照模式不能改更新源' }; },
    async caseMeta() { return { site: [], model: [], sys: [], status: [], kind: [], sev: [], tags: [], n: 0, n_open: 0, by_status: {} }; },
    async caseList() { return { ok: true, rows: [], total: 0 }; },
    async caseGet() { return { ok: false, msg: '只读快照模式不加载案例，请双击 启动.bat' }; },
    async caseSave() { return { ok: false, msg: '只读快照模式不能写案例' }; },
    async caseDel() { return { ok: false, msg: '只读快照模式不能删除' }; },
    async caseTip() { return { ok: false, msg: '只读快照模式不能写经验' }; },
    async casePhoto() { return { ok: false, msg: '只读快照模式不能传照片' }; }
  };

  window.PRO = window.PRO || {};
  window.PRO.data = CAN_API ? api : pack;
  window.PRO.source = CAN_API ? '本地服务（实时读库）' : '只读快照（data 目录）';
})();
