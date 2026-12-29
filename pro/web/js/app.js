/* 界面外壳逻辑 v0.4：列表 / 批量维护（多字段同屏）/ 详情
   壳里不写死任何业务数据，字段清单来自 meta。 */
(function () {
  const t = window.PRO.t;
  const $ = id => document.getElementById(id);
  const esc = s => (s == null ? '' : String(s)).replace(/[&<>"]/g, c => ({'&': '&amp;','<': '&lt;','>': '&gt;','"': '&quot;'}[c]));
  const nf = () => `<i class="nf">${t('nf')}</i>`;
  const dash = v => (v ? esc(v) : nf());
  const codeOf = v => (v.f.code ? v.f.code : v.vin.slice(-6));
  const isLin = v => !v.f.code;

  const S = {
    veh: [], pending: {}, meta: { fields: [], required: [], labels: {} }, dict: {}, stats: {},
    q: '', proj: '', pl: '', ws: '', onlyMiss: false,
    view: 'list', cur: null, tab: 'overview', paq: '',
    bq: '', bproj: '', bcols: ['proj', 'site'], bfilter: 'all', dirty: new Map(), checked: new Set(),
    bval: '', blast: null,
    pview: false, praw: '', pcols: null, pmap: [], prows: null,
    bmode: 'blank', bplan: null,
    f: { meta: null, q: '', sub: '', set: 'v119', grp: '', gk: '', ctrl: '', lv: '', vendor: '', onlyTip: false,
         rows: [], total: 0, sel: null, detail: null, loading: false, tipBusy: false,
         hist: [], favs: [], top: [], aux: false, multi: false, asked: [], missing: [] },
    set: { st: null, chk: null, busy: false, msg: '', backups: null, zipName: '' },
    c: { meta: null, q: '', site: '', model: '', sys: '', status: '', tag: '', rows: [], total: 0, loading: false }
  };

  /* 页面代码版本：发版时跟 server.py 的 APP_VER 一起改。
     用来识别"服务已经是新版、浏览器还在跑旧页面"，直接在设置页提示刷新。 */
  const PAGE_VER = '1.2.1';

  /* 导航：设备 → 案例 → 故障码 → 资料 → 设置，放在顶部横排（v1.2.0 按原版布局观改）。
     批量维护不是常用动作（用户 2026-12-29 定），从导航撤下放进设置页，避免误触。 */
  const NAV = [
    { key: 'device', label: '设备' },
    { key: 'case', label: '案例' },
    { key: 'fault', label: '故障码' },
    { key: 'doc', label: '资料' },
    { key: 'set', label: '设置' }
  ];
  function renderNav() {
    $('nav').innerHTML = NAV.map(m => {
      const on = ['device', 'case', 'fault', 'set'].includes(m.key);
      const act = (m.key === 'device' && S.view === 'list')
        || (m.key === 'case' && S.view === 'case')
        || (m.key === 'fault' && S.view === 'fault') || (m.key === 'set' && S.view === 'set');
      const n = m.key === 'device' ? S.veh.length
        : m.key === 'case' ? (S.c.meta ? S.c.meta.n : '')
        : m.key === 'fault' ? (S.f.meta ? S.f.meta.n_total : '')
        : m.key === 'set' ? (S.set.st ? 'v' + S.set.st.app_ver : '')
        : '未启用';
      return `<div class="nav-i ${act ? 'on' : ''} ${on ? '' : 'dis'}" data-nav="${m.key}">${esc(m.label)}<span class="n">${n}</span></div>`;
    }).join('');
  }
  $('nav').addEventListener('click', e => {
    const d = e.target.closest('[data-nav]'); if (!d) return;
    if (d.dataset.nav === 'device') showList();
    if (d.dataset.nav === 'case') showCase();
    if (d.dataset.nav === 'fault') showFault();
    if (d.dataset.nav === 'set') showSet();
  });

  const fields = () => (S.meta.fields || []);
  const fdef = k => fields().find(x => x.key === k) || { key: k, label: k, type: 'text' };

  function filtered() {
    const q = S.q.trim().toLowerCase();
    return S.veh.filter(v => {
      if (S.proj && v.f.proj !== S.proj) return false;
      if (S.pl && v.f.pl !== S.pl) return false;
      const wsv = v.wstc || v.f.wst || '';
      if (S.ws === '__empty') { if (wsv) return false; }
      else if (S.ws && wsv !== S.ws) return false;
      if (S.onlyMiss && !(S.pending[v.sid] > 0)) return false;
      if (!q) return true;
      return [v.vin, v.f.code, v.model, v.f.proj, v.org, v.f.site].join(' ').toLowerCase().includes(q);
    });
  }

  function showList() {
    S.view = 'list';
    $('listView').style.display = 'block'; $('batchView').style.display = 'none'; $('detailView').style.display = 'none';
    $('faultView').style.display = 'none'; $('setView').style.display = 'none'; $('caseView').style.display = 'none';
    renderNav(); renderList();
  }

  /* 保修状态：按日期派生值优先显示；与库存值不一致时带小标记，鼠标悬停看原值 */
  function wstCell(v) {
    const calc = v.wstc || '';
    const store = v.f.wst || '';
    const show = calc || store;
    const diff = calc && store && calc !== store;
    const t = diff ? ` title="库存值：${esc(store)}（与按日期派生不一致，可用「按日期刷新保修状态」写回）"` : '';
    return `<span class="ws ${esc(show || 'empty')}"${t}>${show ? esc(show) : '未填'}</span>`
      + (diff ? `<span class="mut" style="font-size:11px"> 改</span>` : '');
  }

  function renderList() {
    const rows = filtered();
    $('cnt').textContent = rows.length;
    $('tb').innerHTML = rows.length ? rows.map(v => {
      const miss = S.pending[v.sid] || 0;
      return `<tr class="vrow" data-sid="${v.sid}">
      <td><span class="code">${esc(codeOf(v))}</span>${isLin(v) ? `<span class="tag lin">临</span>` : ''}</td>
      <td class="vin">${esc(v.vin)}</td>
      <td class="hide-s">${v.model ? esc(v.model) : nf()}</td>
      <td class="hide-s">${esc(v.f.pl)}</td>
      <td>${v.f.proj ? esc(v.f.proj) : nf()}</td>
      <td class="hide-s">${v.org ? esc(v.org) : nf()}</td>
      <td class="hide-s">${wstCell(v)}</td>
      <td class="hide-s">${v.f.dws ? esc(v.f.dws) : nf()}</td>
      <td class="hide-s">${miss ? `<span class="ws miss">待补 ${miss}</span>` : `<span class="ok">齐</span>`}</td>
    </tr>`; }).join('') : `<tr><td colspan="9" class="empty">没有符合条件的设备</td></tr>`;
  }

  /* ---------------- 批量维护 ---------------- */
  function showBatch() {
    if (!PRO.data.writable) toast('当前是只读快照模式。双击 启动.bat 打开才能改数据。', 'warn');
    S.view = 'batch';
    $('listView').style.display = 'none'; $('detailView').style.display = 'none'; $('batchView').style.display = 'block';
    $('faultView').style.display = 'none'; $('setView').style.display = 'none'; $('caseView').style.display = 'none';
    S.dirty.clear(); S.checked.clear();
    S.pview = false;
    renderNav(); loadBatchMeta().then(renderBatch);
  }

  async function loadBatchMeta() {
    if (PRO.data.writable) {
      try {
        const bs = await PRO.data.batches();
        S.blast = (bs || []).filter(x => !x.undone)[0] || null;
        S.stats = await PRO.data.stats();
      } catch (e) { /* 忽略 */ }
    }
  }

  function bRows() {
    const q = S.bq.trim().toLowerCase();
    return S.veh.filter(v => {
      if (S.bproj && v.f.proj !== S.bproj) return false;
      if (S.bfilter === 'miss' && !(S.pending[v.sid] > 0)) return false;
      if (S.bfilter === 'fieldempty' && S.bcols.every(k => v.f[k])) return false;
      if (!q) return true;
      return [v.vin, v.f.code, v.model, v.f.proj].join(' ').toLowerCase().includes(q);
    });
  }

  function fieldSelect(id, cur) {
    return `<select id="${id}">${fields().map(x =>
      `<option value="${x.key}" ${x.key === cur ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select>`;
  }

  function renderBatch() {
    if (S.pview === 'paste') return renderPaste();
    if (S.pview === 'asm') return renderAsm();
    const rows = bRows();
    const cols = S.bcols;
    const total = Object.values(S.pending).filter(x => x > 0).length;
    $('batchView').innerHTML = `
    <div class="tools">
      <span class="lbl">维护字段</span>
      <div class="colset">
        ${cols.map((k, i) => `<span class="colsel">${fieldSelect('bc' + i, k)}
          ${cols.length > 1 ? `<button class="x" data-del="${i}" title="去掉这一列">×</button>` : ''}</span>`).join('')}
        ${cols.length < 3 ? `<button class="btn" id="bAdd" title="最多同时维护 3 个字段">＋ 加一列</button>` : ''}
      </div>
      <button class="btn" id="bPaste">从表格粘贴批量填</button>
      <button class="btn" id="bAsm">装配日期回填…</button>
      <button class="btn" id="bWst" title="按起保/出保日期自动判定 保内/出保/未起保，并写回库存值">按日期刷新保修状态</button>
    </div>
    <div class="tools">
      <select id="bfilter">
        <option value="all" ${S.bfilter === 'all' ? 'selected' : ''}>全部车辆</option>
        <option value="miss" ${S.bfilter === 'miss' ? 'selected' : ''}>仅有待补的（${total} 台）</option>
        <option value="fieldempty" ${S.bfilter === 'fieldempty' ? 'selected' : ''}>仅所选字段有空值的</option>
      </select>
      <select id="bproj"><option value="">全部项目</option>${(S.dict.proj || []).map(p => `<option ${p === S.bproj ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select>
      <input id="bq" placeholder="搜 VIN / 自编码" value="${esc(S.bq)}" style="width:170px">
      <button class="btn" id="bAll">全选 ${rows.length}</button>
      <button class="btn" id="bNone">清空勾选</button>
      <button class="btn pri" id="bSave" ${PRO.data.writable ? '' : 'disabled'}>保存修改（${S.dirty.size}）</button>
      <div class="count">共 <b>${rows.length}</b> 台 · 已勾 <b id="bchk">${S.checked.size}</b></div>
    </div>
    <div class="tools" style="margin-top:-4px">
      <span class="lbl">整列赋值</span>
      ${fieldSelect('bvalf', S.bvalf || S.bcols[0])}
      <input id="bval" list="dl-bval" placeholder="给勾选的车统一填…" value="${esc(S.bval)}" style="width:240px">
      <datalist id="dl-bval">${((S.dict[S.bvalf || S.bcols[0]]) || []).map(o => `<option value="${esc(o)}">`).join('')}</datalist>
      <button class="btn" id="bApply">应用到已勾选</button>
      <span class="mut">同值不写日志；改了记一条，带批次号</span>
      ${S.blast ? `<span class="undo">上一批：${esc(S.blast.time || '')} 改 ${S.blast.n} 项<button class="btn mini" id="bUndo">撤销</button></span>` : ''}
    </div>
    <div class="card">
      <table>
        <thead><tr>
          <th style="width:36px"><input type="checkbox" id="bHead"></th>
          <th style="width:106px">自编码</th><th style="width:178px">VIN</th>
          <th class="hide-s" style="width:80px">机型</th>
          ${cols.map(k => `<th>${esc(fdef(k).label)}</th>`).join('')}
          <th class="hide-s" style="width:64px">待补</th>
        </tr></thead>
        <tbody>${rows.length ? rows.map(v => `<tr data-sid="${v.sid}">
          <td><input type="checkbox" class="bchk" ${S.checked.has(v.sid) ? 'checked' : ''}></td>
          <td><span class="code">${esc(codeOf(v))}</span>${isLin(v) ? `<span class="tag lin">临</span>` : ''}</td>
          <td class="vin">${esc(v.vin)}</td>
          <td class="hide-s mut">${esc(v.model || '—')}</td>
          ${cols.map(k => {
            const cur = v.f[k] == null ? '' : v.f[k];
            const dirty = S.dirty.has(v.sid + '|' + k);
            const st = (v.st || {})[k] || {};
            const isRef = fdef(k).type === 'ref';
            const opts = isRef && S.dict[k] ? `list="dl-${k}-all"` : '';
            return `<td><input class="bv" ${opts} value="${esc(cur)}" data-k="${k}" ${dirty ? 'data-dirty="1"' : ''}
              title="${esc(st.src || '')}${st.st ? ' · ' + esc(st.st) : ''}"></td>`;
          }).join('')}
          <td class="hide-s">${S.pending[v.sid] ? `<span class="ws miss">${S.pending[v.sid]}</span>` : '<span class="ok">齐</span>'}</td>
        </tr>`).join('') : `<tr><td colspan="${5 + cols.length}" class="empty">没有符合条件的设备</td></tr>`}</tbody>
      </table>
    </div>
    ${cols.filter(k => fdef(k).type === 'ref' && S.dict[k]).map(k =>
      `<datalist id="dl-${k}-all">${S.dict[k].map(o => `<option value="${esc(o)}">`).join('')}</datalist>`).join('')}
    <div class="note" style="margin-top:12px">
      一行可同时改 ${cols.length} 个字段，改完一次保存。红框=改动未保存。<br>
      「确认无」= 人工判定这车确实没有这个值（会清空当前值），要点确认，保存后可撤销。
    </div>
    <div class="tools" style="margin-top:8px">
      <span class="lbl">标记状态</span>
      <select id="bstf">
        <option value="__all">全部已开列（${cols.length} 个）</option>
        ${fields().map(x => `<option value="${x.key}" ${x.key === S.bcols[0] ? '' : ''}>${esc(x.label)}</option>`).join('')}
      </select>
      <button class="btn" data-state="有值">有值</button>
      <button class="btn" data-state="未填">未填</button>
      <button class="btn danger" data-state="确认无">确认无</button>
      <button class="btn" data-state="不适用">不适用</button>
      <span class="mut">对已勾选的车生效</span>
    </div>`;

    cols.forEach((k, i) => {
      const el = $('bc' + i);
      if (el) el.onchange = e => { S.bcols[i] = e.target.value; renderBatch(); };
    });
    const add = $('bAdd');
    if (add) add.onclick = () => {
      const next = fields().map(x => x.key).find(k => !S.bcols.includes(k));
      if (next) { S.bcols.push(next); renderBatch(); }
    };
    document.querySelectorAll('[data-del]').forEach(b => b.onclick = e => {
      S.bcols.splice(+e.target.dataset.del, 1); renderBatch();
    });
    $('bPaste').onclick = () => { S.pview = 'paste'; S.prows = null; S.pcols = null; renderBatch(); };
    $('bAsm').onclick = () => { S.pview = 'asm'; S.bplan = null; renderBatch(); };
    const bw = $('bWst');
    if (bw) bw.onclick = refreshWst;
    $('bfilter').onchange = e => { S.bfilter = e.target.value; renderBatch(); };
    $('bproj').onchange = e => { S.bproj = e.target.value; renderBatch(); };
    $('bq').oninput = e => { S.bq = e.target.value; const p = e.target.selectionStart; renderBatch(); const n = $('bq'); if (n) { n.focus(); n.setSelectionRange(p, p); } };
    $('bAll').onclick = () => { bRows().forEach(v => S.checked.add(v.sid)); renderBatch(); };
    $('bNone').onclick = () => { S.checked.clear(); renderBatch(); };
    $('bHead').onclick = e => { e.target.checked ? bRows().forEach(v => S.checked.add(v.sid)) : S.checked.clear(); renderBatch(); };
    $('bvalf').onchange = e => { S.bvalf = e.target.value; renderBatch(); };
    $('bval').oninput = e => { S.bval = e.target.value; };
    $('bApply').onclick = () => {
      const fk = ($('bvalf') || {}).value || S.bcols[0];
      const val = $('bval').value;
      if (!S.checked.size) return toast('先勾选车辆', 'warn');
      S.checked.forEach(sid => S.dirty.set(sid + '|' + fk, val));
      if (!S.bcols.includes(fk)) S.bcols[S.bcols.length - 1] = fk;
      renderBatch();
      toast(`已把 ${S.checked.size} 台的「${fdef(fk).label}」设为「${val || '空'}」，还没保存`, 'ok');
    };
    document.querySelectorAll('.bchk').forEach(cb => cb.onchange = e => {
      const sid = e.target.closest('tr').dataset.sid;
      e.target.checked ? S.checked.add(sid) : S.checked.delete(sid);
      $('bchk').textContent = S.checked.size;
    });
    document.querySelectorAll('.bv').forEach(inp => inp.onchange = e => {
      const sid = e.target.closest('tr').dataset.sid;
      S.dirty.set(sid + '|' + e.target.dataset.k, e.target.value);
      $('bSave').textContent = `保存修改（${S.dirty.size}）`;
      e.target.dataset.dirty = '1';
    });
    document.querySelectorAll('[data-state]').forEach(b => b.onclick = () => markState(b.dataset.state));
    $('bSave').onclick = saveBatch;
    const bu = $('bUndo');
    if (bu) bu.onclick = undoLast;
  }

  async function markState(state) {
    if (!S.checked.size) return toast('先勾选车辆', 'warn');
    const sel = ($('bstf') || {}).value || S.bcols[0];
    const fks = sel === '__all' ? S.bcols.slice() : [sel];
    const names = fks.map(k => fdef(k).label).join('、');
    let tip = `把已勾选的 ${S.checked.size} 台的「${names}」标记为「${state}」？`;
    if (state === '确认无') {
      const withVal = [...S.checked].reduce((n, sid) => {
        const v = S.veh.find(x => x.sid === sid);
        return n + (v ? fks.filter(k => (v.f[k] || '') !== '').length : 0);
      }, 0);
      tip += `\n\n注意：这会把已有的值清空（共 ${withVal} 处当前有值）。\n保存后可在「撤销」里回退。\n确定继续？`;
      if (!confirm(tip)) return;
    }
    const items = [];
    [...S.checked].forEach(sid => fks.forEach(k => items.push({ sid, field: k, state })));
    const r = await PRO.data.save(items, '人工标注状态');
    if (r.ok) { toast(`已标记 ${r.changed} 项为「${state}」`, 'ok'); await reload(); await loadBatchMeta(); renderBatch(); }
    else toast(r.msg || '标记失败', 'warn');
  }

  /* ---------- 从表格粘贴批量填（系统导不出的字段，最省事的入口） ---------- */
  function splitLine(line) {
    let parts;
    if (line.includes('\t')) parts = line.split('\t');
    else if (/[,;，；]/.test(line)) parts = line.split(/[,;，；]/);
    else if (/\s{2,}/.test(line)) parts = line.split(/\s{2,}/);
    else parts = line.split(/\s+/);
    return parts.map(x => x.trim());
  }

  function matchVeh(key) {
    const K = key.toUpperCase().replace(/\s/g, '');
    if (!S._ic) {
      const ic = new Map(), iv = new Map(), i6 = new Map();
      S.veh.forEach(v => {
        if (v.f.code) ic.set(String(v.f.code).toUpperCase(), v);
        iv.set(v.vin.toUpperCase(), v);
        const s6 = v.vin.slice(-6).toUpperCase();
        if (!i6.has(s6)) i6.set(s6, []); i6.get(s6).push(v);
      });
      S._ic = { ic, iv, i6 };
    }
    const { ic, iv, i6 } = S._ic;
    if (ic.has(K)) return { v: ic.get(K), how: '自编码' };
    if (iv.has(K)) return { v: iv.get(K), how: 'VIN' };
    if (i6.has(K) && i6.get(K).length === 1) return { v: i6.get(K)[0], how: 'VIN 后 6 位' };
    return null;
  }

  /* 粘贴批量填（多列）：第 1 列 = 标识（自编码 / VIN），其余每列各自映射一个字段 */
  function parsePaste() {
    S.pcols = [];
    S.praw.split(/\r?\n/).forEach((raw, i) => {
      const line = raw.trim();
      if (!line) return;
      const parts = splitLine(line);
      S.pcols.push({ n: i + 1, key: parts[0] || '', vals: parts.slice(1) });
    });
    let ncol = 0;
    S.pcols.forEach(p => { ncol = Math.max(ncol, p.vals.length); });
    const back = ['contract', 'dws', 'site', 'rm', 'code'];
    S.pmap = [];
    for (let i = 0; i < ncol; i++) S.pmap.push(back[i] || 'rm');
    buildRows();
    renderBatch();
  }

  function buildRows() {
    const seen = new Map();
    S.prows = (S.pcols || []).map(p => {
      const m = matchVeh(p.key);
      const cells = (p.vals || []).map((v, i) => {
        const fk = S.pmap[i] || '';
        if (!fk) return { k: '', old: '', val: '', chg: false, skip: '已忽略' };
        const val = (v || '').trim();
        const nowv = m ? (m.v.f[fk] == null ? '' : String(m.v.f[fk])) : '';
        const chg = !!m && val !== '' && val !== nowv;
        return { k: fk, old: nowv, val, chg, skip: val === '' ? '空值' : (val === nowv ? '同值' : '') };
      });
      const chgN = cells.filter(c => c.chg).length;
      const rec = { n: p.n, key: p.key, vals: p.vals || [], cells, hit: m ? m.v : null,
                    how: m ? m.how : '', chgN, act: m ? (chgN ? '将修改' : '无变化') : '找不到这台车',
                    sid: m ? m.v.sid : '' };
      if (m) {
        if (seen.has(m.v.sid)) seen.get(m.v.sid).act = '重复行·被后面覆盖（不写）';
        seen.set(m.v.sid, rec);
      }
      return rec;
    });
    S.prows.forEach(r => { if (r.act.indexOf('重复行') === 0) r.chgN = 0; });
  }

  function pasteItems() {
    const items = [];
    (S.prows || []).filter(r => r.act === '将修改').forEach(r =>
      r.cells.forEach(c => { if (c.chg) items.push({ sid: r.sid, field: c.k, value: c.val }); }));
    return items;
  }

  async function applyPaste() {
    const items = pasteItems();
    if (!items.length) return toast('没有可写入的改动', 'warn');
    const cars = new Set(items.map(x => x.sid)).size;
    if (!confirm(`写入 ${items.length} 处改动（${cars} 台车）？\n同值、空值、找不到车的都不写；写入后可整批撤销。`)) return;
    const r = await PRO.data.save(items, '粘贴批量填');
    if (r.ok) {
      toast(`已写入 ${r.changed} 项，跳过 ${r.skipped} 项。批次 ${r.batch}`, 'ok');
      S.prows = null; S.pcols = null; S.praw = ''; S._ic = null; S.pview = false;
      await reload(); await loadBatchMeta(); renderBatch(); renderFoot();
    } else toast(r.msg || '写入失败', 'warn');
  }

  function mapSelect(id, cur) {
    const opts = ['<option value="">（忽略这列）</option>'].concat(fields().map(x =>
      `<option value="${x.key}" ${x.key === cur ? 'selected' : ''}>${esc(x.label)}</option>`));
    return `<select id="${id}">${opts.join('')}</select>`;
  }

  function renderPaste() {
    const rows = S.prows || [];
    const cols = S.pmap || [];
    const cnt = { '将修改': 0, '无变化': 0, '找不到这台车': 0, '重复行·被后面覆盖（不写）': 0 };
    rows.forEach(r => { cnt[r.act] = (cnt[r.act] || 0) + 1; });
    const nitems = pasteItems().length;
    $('batchView').innerHTML = `
    <div class="tools">
      <button class="btn" id="pBack">← 回到批量维护</button>
      <span class="lbl">粘贴批量填（可多列）</span>
      <span class="mut">从 Excel 复制「标识列 + 一个或多个值列」粘进框；第 1 列当标识（自编码/VIN/VIN 后 6 位），后面每列在下拉里指定是什么字段</span>
    </div>
    <textarea id="praw" class="paste" placeholder="例（从 Excel 直接复制三列粘进来）：&#10;EX010&#9;HYBLCG-202609-01&#9;2025-05-12&#10;LWJMEH00CS0760248&#9;HYBLCG-202609-02&#9;2025-06-01">${esc(S.praw)}</textarea>
    <div class="tools">
      <button class="btn pri" id="pParse">解析预览</button>
      <button class="btn" id="pApply" ${PRO.data.writable ? '' : 'disabled'}>写入 ${nitems} 处</button>
      <button class="btn" id="pClear">清空</button>
      ${rows.length ? `<span class="mut">共 ${rows.length} 行 · 将改 <b>${cnt['将修改']}</b> 台/${nitems} 处 · 无变化 ${cnt['无变化']} · 找不到车 ${cnt['找不到这台车']} · 重复被覆盖 ${cnt['重复行·被后面覆盖（不写）']}</span>` : '<span class="mut">解析后先列出来给你看，确认了才写入</span>'}
    </div>
    ${rows.length ? `<div class="tools" style="margin-top:-4px">
      <span class="lbl">列对应字段</span>
      <span class="mut">第 1 列 = 标识（固定）</span>
      ${cols.map((k, i) => `<span class="colsel">第 ${i + 2} 列 ${mapSelect('pm' + i, k)}</span>`).join('')}
    </div>` : ''}
    ${rows.length ? `<div class="card"><table><thead><tr>
      <th style="width:44px">#</th><th style="width:150px">标识</th><th style="width:186px">命中</th>
      ${cols.map(k => `<th>${esc(k ? fdef(k).label : '（忽略）')}</th>`).join('')}
      <th style="width:56px">改动</th><th style="width:150px">判定</th></tr></thead>
      <tbody>${rows.map(r => `<tr>
        <td class="mut">${r.n}</td><td class="vin">${esc(r.key)}</td>
        <td>${r.hit ? `<span class="code">${esc(codeOf(r.hit))}</span> ${esc(r.hit.vin)}<div class="mut">${esc(r.how)}</div>` : '<span class="ws miss">未匹配</span>'}</td>
        ${r.cells.map(c => `<td>${!r.hit ? '<span class="mut">—</span>'
          : (c.skip === '已忽略' ? '<span class="mut">—</span>'
          : (c.chg ? `<span class="mut">${esc(c.old || '空')}</span> <b>⇒ ${esc(c.val)}</b>`
                   : `<span class="mut">${esc(c.old || '空')}</span> <span class="mut">(${esc(c.skip)})</span>`))}</td>`).join('')}
        <td>${r.chgN ? `<span class="ok">${r.chgN}</span>` : '—'}</td>
        <td>${r.act === '将修改' ? '<span class="ok">将修改</span>' : `<span class="mut">${esc(r.act)}</span>`}</td>
      </tr>`).join('')}</tbody></table></div>` : ''}
    <div class="note" style="margin-top:12px">空值和同值不写；同一台车出现多行只认最后一条；写入是一批一个批次号，可在「撤销」里整批回退。<br>
      要清空某字段请回批量维护页用「确认无」，这里不做清空。</div>`;
    $('praw').oninput = e => { S.praw = e.target.value; };
    $('pParse').onclick = () => { S.praw = $('praw').value; parsePaste(); };
    $('pApply').onclick = applyPaste;
    $('pClear').onclick = () => { S.praw = ''; S.prows = null; S.pcols = null; renderBatch(); };
    $('pBack').onclick = () => { S.pview = false; renderBatch(); };
    cols.forEach((k, i) => {
      const el = $('pm' + i);
      if (el) el.onchange = e => { S.pmap[i] = e.target.value; buildRows(); renderBatch(); };
    });
  }

  /* ---------- 装配日期回填（预览 → 执行） ---------- */
  async function loadAsmPlan() {
    if (!PRO.data.writable) return toast('只读模式不能回填', 'warn');
    S.bplan = await PRO.data.backfill(S.bmode || 'blank');
    renderBatch();
  }

  async function runAsmApply() {
    const p = S.bplan || {};
    if (!p.n) return toast('没有需要回填的车', 'warn');
    const guide = (S.bmode === 'all')
      ? `这是「全部按出场日期刷」：${p.n} 台会写入（补空 ${p.fill} / 覆盖 ${p.conflict}），其中取自出场日期 ${p.from_ship || 0} 台、取自装配表 ${p.from_asm || 0} 台。`
      : `这是「只补空」：${p.n} 台档案为空的会被填上，${p.conflict} 台档案有值但和口径不同的不动。`;
    if (!confirm(guide + `\n\n写库前会自动备份，每台写一条日志（批次 回填-时间），之后可在「撤销」整批回退。\n确定执行？`)) return;
    const r = await PRO.data.backfillApply(S.bmode || 'blank');
    if (r.ok) {
      toast(`回填完成：${r.n} 台（补空 ${r.fill} / 覆盖 ${r.conflict}），批次 ${r.batch}`, 'ok');
      S.bplan = null;
      await reload(); await loadBatchMeta(); renderBatch(); renderFoot();
    } else toast(r.msg || '回填失败', 'warn');
  }

  /* 保修状态按日期一键刷新（派生 -> 写回），可整批撤销 */
  async function refreshWst() {
    if (!PRO.data.writable) return toast('只读模式不能刷新', 'warn');
    const p = await PRO.data.wstatus();
    if (!p.n) return toast(`不用刷新：${p.same} 台已一致，${p.none} 台日期为空跳过`, 'ok');
    if (!confirm(`按日期派生保修状态：将改 ${p.n} 台（已一致 ${p.same} 台、日期为空 ${p.none} 台跳过）。\n判据：起保日期未到=未起保；已过整车出保日期=出保；其余=保内。\n写前自动备份，可整批撤销。确定执行？`)) return;
    const r = await PRO.data.wstatusApply();
    if (r.ok) {
      toast(`保修状态已刷新 ${r.n} 台，批次 ${r.batch}`, 'ok');
      await reload(); await loadBatchMeta(); renderBatch(); renderFoot();
    } else toast(r.msg || '刷新失败', 'warn');
  }

  function renderAsm() {
    const p = S.bplan || null;
    const rows = p ? p.plan : [];
    $('batchView').innerHTML = `
    <div class="tools">
      <button class="btn" id="aBack">← 回到批量维护</button>
      <span class="lbl">装配日期回填</span>
      <select id="amode">
        <option value="blank" ${S.bmode !== 'all' ? 'selected' : ''}>只补档案为空的</option>
        <option value="all" ${S.bmode === 'all' ? 'selected' : ''}>全部按口径刷（含覆盖档案里 53 台旧值）</option>
      </select>
      <button class="btn pri" id="aPlan">预览</button>
      <button class="btn" id="aApply" ${PRO.data.writable ? '' : 'disabled'}>执行回填 ${p ? p.n : 0} 台</button>
      <span class="mut">口径（你 12-29 定）：出场日期即装配日期 —— 先取发货时间/出场日期，没有的取装配表该车零件装配日期；写前自动备份</span>
    </div>
    ${p ? `<div class="note">本次计划：要写 <b>${p.n}</b> 台（补空 ${p.fill} · 覆盖不一致 ${p.conflict}），取自出场日期 <b>${p.from_ship || 0}</b> 台、取自装配表 <b>${p.from_asm || 0}</b> 台；另有 ${p.same} 台已一致不用动${p.none ? `、${p.none} 台两个来源都没有日期` : ''}。下面列前 ${Math.min(rows.length, 60)} 条。</div>
      <div class="card"><table><thead><tr>
        <th style="width:104px">自编码</th><th style="width:180px">VIN</th><th class="hide-s" style="width:84px">机型</th>
        <th style="width:120px">原装配日期</th><th style="width:120px">回填值</th><th style="width:90px">来源</th><th style="width:110px">类型</th></tr></thead>
        <tbody>${rows.slice(0, 60).map(r => `<tr><td><span class="code">${esc(r.code)}</span></td>
          <td class="vin">${esc(r.vin)}</td><td class="hide-s mut">${esc(r.model || '—')}</td>
          <td class="mut">${esc(r.old || '空')}</td><td><b>${esc(r.new)}</b></td>
          <td class="mut">${esc(r.src || '')}</td>
          <td>${r.kind === '补空' ? '<span class="ok">补空</span>' : '<span class="ws miss">覆盖不一致</span>'}</td></tr>`).join('')}</tbody></table></div>`
      : '<div class="note">选口径后点「预览」，会先把要改的台数、原值、回填值、来源列出来；确认后再点「执行回填」。预览不写库。</div>'}`;
    $('aBack').onclick = () => { S.bplan = null; S.pview = false; renderBatch(); };
    $('amode').onchange = e => { S.bmode = e.target.value; S.bplan = null; renderBatch(); };
    $('aPlan').onclick = loadAsmPlan;
    $('aApply').onclick = runAsmApply;
  }

  async function saveBatch() {
    if (!S.dirty.size) return toast('没有改动', 'warn');
    const items = [...S.dirty.entries()].map(([k, v]) => {
      const i = k.indexOf('|');
      return { sid: k.slice(0, i), field: k.slice(i + 1), value: v };
    });
    $('bSave').textContent = '保存中…';
    const r = await PRO.data.save(items, '批量维护页修改');
    if (r.ok) {
      S.dirty.clear(); S.checked.clear();
      await reload(); await loadBatchMeta(); renderBatch(); renderFoot();
      toast(`已保存 ${r.changed} 项，跳过 ${r.skipped} 项（值没变）。批次 ${r.batch}`, 'ok');
    } else {
      toast(r.msg || '保存失败', 'warn');
      $('bSave').textContent = `保存修改（${S.dirty.size}）`;
    }
  }

  async function undoLast() {
    if (!S.blast) return;
    if (!confirm(`撤销批次 ${S.blast.batch}？\n共 ${S.blast.n} 项改动，会逐字段回到改之前的值。\n（撤销本身也记日志，不会删历史）`)) return;
    const r = await PRO.data.undo(S.blast.batch);
    if (r.ok) {
      toast(`已撤销 ${r.changed} 项，回到批次 ${r.src} 之前`, 'ok');
      await reload(); await loadBatchMeta(); renderBatch(); renderFoot();
    } else toast(r.msg || '撤销失败', 'warn');
  }

  /* ---------------- 详情 ---------------- */
  function openDetail(sid) {
    S.cur = S.veh.find(v => v.sid === sid);
    S.tab = 'overview'; S.paq = ''; S.view = 'detail';
    $('listView').style.display = 'none'; $('batchView').style.display = 'none'; $('detailView').style.display = 'block';
    $('faultView').style.display = 'none'; $('setView').style.display = 'none'; $('caseView').style.display = 'none';
    renderNav(); renderDetail(); window.scrollTo(0, 0);
  }

  function renderDetail() {
    const v = S.cur, f = v.f;
    const tabs = [['overview', t('tab_overview')], ['proj', t('tab_proj')], ['sw', t('tab_sw')], ['pa', t('tab_pa')]];
    if (PRO.data.writable) tabs.push(['log', '修改记录']);
    $('detailView').innerHTML = `
    <div class="back"><a id="bk">${t('back')}</a><span class="mut">${esc(f.pl)} · ${esc(v.model || t('nf'))}</span></div>
    <div class="dhead">
      <div class="dvin"><span class="big">${esc(v.vin)}</span>
        <button class="btn" id="cpVin">${t('copy_vin')}</button>
        <span class="chip">${t('k_code')} <b>${esc(codeOf(v))}</b>${isLin(v) ? ` <span class="tag lin">临</span>` : ''}</span></div>
      <div class="chips">
        <span class="chip">项目 <b>${f.proj ? esc(f.proj) : '未填'}</b></span>
        <span class="chip">保修 <b>${f.wst ? esc(f.wst) : '未填'}</b></span>
        <span class="chip">客户 <b>${v.org ? esc(v.org) : '未填'}</b></span>
        <span class="chip">系统ID <b>${esc(v.sid)}</b></span>
        <span class="chip">修订号 <b>${v.rev}</b></span>
      </div>
    </div>
    <div class="tabs">${tabs.map(x => `<div class="tab ${S.tab === x[0] ? 'on' : ''}" data-tab="${x[0]}">${esc(x[1])}</div>`).join('')}</div>
    <div class="pane" id="pane"><div class="empty">${t('loading')}</div></div>`;
    $('bk').onclick = showList;
    $('cpVin').onclick = e => copyText(v.vin, e.target);
    $('detailView').querySelectorAll('.tab').forEach(el => el.onclick = () => { S.tab = el.dataset.tab; renderDetail(); });
    renderPane();
  }

  async function renderPane() {
    const v = S.cur, pane = $('pane'), f = v.f;
    if (!pane) return;
    if (S.tab === 'overview') {
      const kv = [
        ['自编码', f.code ? esc(f.code) : '<i class="nf">未填（无客户码，显示 VIN 后 6 位并标「临」）</i>'],
        ['VIN', esc(v.vin)], ['机型', dash(v.model)], ['产品线', esc(f.pl)],
        ['配置号', dash(f.cfg)], ['订货号', dash(f.order)], ['合同号', dash(f.contract)],
        ['项目', dash(f.proj)], ['客户', dash(v.org)], ['服务网点', dash(f.site)],
        ['国家', dash(f.country)], ['区域', dash(f.region)],
        ['保修状态', f.wst ? `<span class="ws ${esc(f.wst)}">${esc(f.wst)}</span>` : nf()],
        ['保修期(月)', f.wm === '' ? nf() : esc(f.wm)], ['质保工作量(H)', f.wh === '' ? nf() : esc(f.wh)],
        ['起保日期', dash(f.dws)], ['整车出保日期', dash(f.dwe)], ['最后出保日期', dash(f.dwl)],
        ['购车日期', dash(f.dbuy)], ['到货日期', dash(f.darr)], ['装配日期', dash(f.dasm)],
        ['离港日期', dash(f.dleave)], ['发货时间', dash(f.dship)], ['备注', f.rm ? esc(f.rm) : nf()]
      ];
      pane.innerHTML = `<div class="kv">${kv.map(k => `<div class="row"><div class="k">${k[0]}</div><div class="v">${k[1]}</div></div>`).join('')}</div>`;
      return;
    }
    if (S.tab === 'log') {
      const rows = await PRO.data.detail(v.sid, 'log');
      pane.innerHTML = rows.length ? `<div style="max-height:60vh;overflow:auto"><table><thead><tr>
        <th style="width:100px">字段</th><th style="width:160px">原值</th><th style="width:160px">新值</th>
        <th style="width:150px">时间</th><th style="width:70px">人</th><th>批次</th></tr></thead>
        <tbody>${rows.map(r => `<tr><td>${esc((S.meta.labels || {})[r.field] || r.field)}</td>
        <td class="mut">${esc(r.old_v || '—')}</td><td>${esc(r.new_v || '—')}</td>
        <td class="mut">${esc(r.sys_time)}</td><td>${esc(r.actor || '')}</td><td class="mut">${esc(r.batch || '')}</td></tr>`).join('')}</tbody></table></div>`
        : '<div class="empty">这台车还没有人工修改记录</div>';
      return;
    }
    if (S.tab === 'proj') {
      const list = await PRO.data.detail(v.sid, 'hist');
      const norm = (list || []).map(x => Array.isArray(x)
        ? { proj: x[0], from: x[1], src: x[3], memo: x[4] }
        : { proj: x.name || x.proj, from: x.from_date, src: x.src, memo: x.memo });
      pane.innerHTML = `<div class="note">项目是服务商属性，一台车同一时间只在一个项目；调换按次记，只追加不改。</div>
        <div class="tl">${norm.length ? norm.map((p, i) => `<div class="tli"><div class="t1">${esc(p.proj || '（空）')}${i === 0 ? ' <span class="tag lin">当前</span>' : ''}</div>
        <div class="t2">${p.from ? '起 ' + esc(p.from) : '起始日期未填'} · 来源：${esc(p.src || '—')}${p.memo ? ' · ' + esc(p.memo) : ''}</div></div>`).join('') : '<div class="empty">该车无项目履历</div>'}</div>`;
      return;
    }
    if (S.tab === 'sw') {
      const list = await PRO.data.detail(v.sid, 'sw');
      const rows = (list || []).map(x => Array.isArray(x) ? { m: x[0], v: x[1], sm: x[2], ct: x[3] } : { m: x.module, v: x.ver, sm: x.sw_model, ct: x.coll_time });
      if (!rows.length) { pane.innerHTML = '<div class="empty">该车无软件版本记录</div>'; return; }
      pane.innerHTML = `<div class="note">软件系统型号：<b>${esc(rows[0].sm || '未填')}</b> · 采集时间 ${esc(rows[0].ct || '未填')} · 共 ${rows.length} 项</div>
        <div class="kv">${rows.map(r => `<div class="row"><div class="k">${esc(r.m)}</div><div class="v">${esc(r.v)}</div></div>`).join('')}</div>`;
      return;
    }
    if (S.tab === 'pa') {
      const list = await PRO.data.detail(v.sid, 'parts');
      const all = (list || []).map(x => Array.isArray(x) ? { c: x[0], n: x[1], sn: x[2], s: x[3], k: x[4], d: x[5] }
        : { c: x.part_code, n: x.part_name, sn: x.part_sn, s: x.supplier, k: x.is_key, d: x.asm_date });
      const q = S.paq.trim().toLowerCase();
      const rows = q ? all.filter(r => [r.c, r.n, r.sn, r.s].join(' ').toLowerCase().includes(q)) : all;
      pane.innerHTML = `<div class="pa-search"><input id="pq" placeholder="搜配件编码 / 名称 / 唯一件编号" value="${esc(S.paq)}">
        <span class="mut">${rows.length} / ${all.length} 条</span></div>
        <div style="max-height:60vh;overflow:auto"><table><thead><tr>
        <th style="width:104px">配件编码</th><th>配件名称</th><th class="hide-s" style="width:190px">唯一件编号</th>
        <th class="hide-s" style="width:66px">供应商</th><th class="hide-s" style="width:60px">关键件</th><th class="hide-s" style="width:90px">装配日期</th>
        </tr></thead><tbody>${rows.map(r => `<tr><td class="vin">${esc(r.c)}</td><td>${esc(r.n)}</td>
        <td class="hide-s mut">${esc(r.sn || '—')}</td><td class="hide-s">${esc(r.s || '—')}</td>
        <td class="hide-s">${esc(r.k || '—')}</td><td class="hide-s">${esc(r.d || '—')}</td></tr>`).join('')}</tbody></table></div>`;
      $('pq').oninput = e => {
        S.paq = e.target.value; const p = e.target.selectionStart; renderPane();
        setTimeout(() => { const n = $('pq'); if (n) { n.focus(); n.setSelectionRange(p, p); } }, 0);
      };
    }
  }

  function copyText(text, btn) {
    const done = () => { const o = btn.textContent; btn.textContent = t('copied'); setTimeout(() => btn.textContent = o, 1200); };
    const fb = () => {
      const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = 0;
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy') ? done() : alert('浏览器禁止自动复制，请手动抄写：\n' + text); }
      catch (e) { alert('浏览器禁止自动复制，请手动抄写：\n' + text); }
      document.body.removeChild(ta);
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done).catch(fb); else fb();
  }

  let toastTimer = null;
  function toast(msg, kind) {
    let el = $('toast');
    if (!el) { el = document.createElement('div'); el.id = 'toast'; document.body.appendChild(el); }
    el.className = 'toast ' + (kind || '');
    el.textContent = msg;
    el.style.opacity = '1'; el.style.transform = 'translateY(0)';
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateY(8px)'; }, 4200);
  }

  function exportCsv() {
    const rows = filtered();
    const head = ['自编码', '标记', 'VIN', '机型', '产品线', '配置号', '订货号', '合同号', '项目', '客户', '保修状态', '起保日期', '整车出保日期', '待补字段数'];
    const csv = [head.join(',')].concat(rows.map(v => [codeOf(v), isLin(v) ? '临' : '', v.vin, v.model, v.f.pl, v.f.cfg, v.f.order, v.f.contract, v.f.proj, v.org, v.f.wst, v.f.dws, v.f.dwe, S.pending[v.sid] || 0]
      .map(x => `"${String(x == null ? '' : x).replace(/"/g, '""')}"`).join(','))).join('\r\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
    a.download = '设备列表_' + rows.length + '台.csv'; a.click();
  }

  /* ---------------- 故障码（v1.1）----------------
     核心：部位 = 故障码所在区块小标题（同码不同区块代表不同部件坏了）。
     v1.1 布局（借第一代的长处，用户 2026-12-29 指）：
       顶部一个大搜索框（支持一次贴多个码）→ 查询历史 / 最常查 / 常用码 三行chips
       → 左侧模块栏（按系统大类分组、组内按最小码排序）→ 中间列表 → 右侧详情（厂家事实 + 现场经验）
     和案例页刻意做成两种样子：案例是卡片流，故障码是"左栏+表"。 */
  const lvName = n => (n === 1 ? '一级' : n === 2 ? '二级' : n === 3 ? '三级' : '');
  const isCodeTok = s => /^[A-Za-z]{0,3}\d{1,6}([-.]\d{1,3})?$/.test(s);

  async function showFault() {
    S.view = 'fault';
    $('listView').style.display = 'none'; $('batchView').style.display = 'none';
    $('detailView').style.display = 'none'; $('setView').style.display = 'none';
    $('caseView').style.display = 'none';
    $('faultView').style.display = 'block';
    if (!S.f.meta) {
      try { S.f.meta = await PRO.data.fcMeta(S.f.ctrl); }
      catch (e) { S.f.meta = { subs: [], groups: [], ctrl: [], vendors: [], levels: [], n_total: 0 }; toast('故障码口径加载失败：' + e.message, 'warn'); }
    }
    if (!S.f.aux) await loadFcAux();
    // 深链带 ?code=xxxx 时，先把搜索框填成这个码，否则它排在第 200 条之外就不显示
    if (S.f.pickCode && !S.f.q) S.f.q = S.f.pickCode;
    renderNav();
    await loadFault(0);
  }

  async function loadFcAux() {
    const f = S.f;
    try {
      const [h, v, t] = await Promise.all([PRO.data.fcHistory(12), PRO.data.fcFavs(), PRO.data.fcTop(8)]);
      f.hist = (h.rows || []); f.favs = (v.rows || []); f.top = (t.rows || []);
    } catch (e) { f.hist = []; f.favs = []; f.top = []; }
    f.aux = true;
  }

  function fTok() { return (S.f.q || '').split(/[\s,;，；、]+/).filter(Boolean); }

  async function loadFault(offset) {
    const f = S.f;
    const toks = fTok();
    const multi = toks.length > 1 && toks.every(isCodeTok);
    f.multi = multi;
    const kw = (f.q || '').trim();
    // 有关键字/码时跨全部码源查；左侧选了码源或码段才按它过滤（这样查码不会被当前栏挡住）
    const useSet = !multi && !kw;
    f.loading = true; renderFault();
    let r;
    try {
      r = multi
        ? await PRO.data.fcList({ codes: toks.join(' '), limit: 500 })
        : await PRO.data.fcList({ q: f.q, set: useSet ? f.set : '', grp: useSet ? f.grp : '',
            gk: f.gk, ctrl: f.ctrl, lv: f.lv, vendor: f.vendor,
            only_tip: f.onlyTip ? 1 : '', limit: 200, offset: offset || 0 });
    } catch (e) { f.loading = false; toast('故障码查询失败：' + e.message, 'warn'); return; }
    f.loading = false;
    if (offset) f.rows = f.rows.concat(r.rows || []); else f.rows = r.rows || [];
    f.total = r.total || 0;
    f.asked = r.asked || []; f.missing = r.missing || [];
    if (f.sel && !f.rows.find(x => x.id === f.sel.id)) { f.sel = null; f.detail = null; }
    renderFault();
    renderNav();
    if (f.pickCode) {
      const t = f.rows.find(x => String(x.code) === String(f.pickCode));
      f.pickCode = '';
      if (t) await selectFault(t.id);
    }
    // 只在"主动查了码"时记历史，纯关键字搜索不进榜（历史是码的回溯，不是搜索日志）
    if (!offset && (multi || isCodeTok((f.q || '').trim()))) {
      logHist((f.q || '').trim(), multi ? '多码' : '单码', f.total);
    }
  }

  async function logHist(q, kind, n) {
    if (!q) return;
    try {
      await PRO.data.fcHist({ q, kind, n_hit: n || 0 });
      const h = await PRO.data.fcHistory(12);
      S.f.hist = h.rows || [];
      const t = await PRO.data.fcTop(8);
      S.f.top = t.rows || [];
      renderFault();
    } catch (e) { /* 历史写失败不影响查询 */ }
  }

  async function selectFault(id) {
    const row = S.f.rows.find(x => x.id === id);
    if (!row) return;
    S.f.sel = row; S.f.detail = null;
    renderFault();
    try {
      const d = await PRO.data.fcDetail(id);
      if (S.f.sel && S.f.sel.id === id) { S.f.detail = d.ok === false ? null : d; renderFault(); }
    } catch (e) { toast('明细加载失败：' + e.message, 'warn'); }
  }

  /* 左栏：码源内的"码段块"卡片（一块一行、右侧条数），五合一 V1.19 里再按动力/电驱/电控分组 */
  function frailHtml() {
    const f = S.f, m = f.meta || {};
    const sets = m.sets || [];
    if (!sets.length) return `<div class="frail-hd">码段模块</div><div class="mut" style="padding:10px">没有故障码数据</div>`;
    const row = g => `<div class="gcard ${f.grp === g.gid && f.set ? 'on' : ''}" data-grp="${esc(g.gid)}"
        title="${esc((g.full || g.name) + (g.range ? '｜' + g.range : '') + (g.note ? '｜' + g.note : ''))}">
      <div class="gr"><span class="arw">▸</span><span class="gt">${esc(g.name)}</span><span class="gn">${g.n}</span></div>
      ${(g.panel || g.range || g.note) ? `<div class="gs">${esc(g.panel || '')}${g.panel && (g.range || g.note) ? ' · ' : ''}${esc(g.range || g.note || '')}</div>` : ''}
    </div>`;
    const range = g => g.range || '';
    sets.forEach(s => (s.grps || []).forEach(g => { g.range = range(g); }));
    const cats = ['动力', '电驱', '电控', '其他'];
    let hd, body;
    if (f.set === '') {                       // 全部：按码源分段列
      const tot = sets.reduce((a, s) => a + s.n, 0);
      hd = `全部码源 <span class="mut">${sets.length} 个来源</span>`;
      body = `<div class="gcard all ${!f.grp ? 'on' : ''}" data-grp=""><div class="gr"><span class="arw">▸</span><span class="gt">全部故障码</span><span class="gn">${tot}</span></div></div>`
        + sets.map(s => `<div class="fcat"><span>${esc(s.name)}</span><b>${s.n}</b></div>` + (s.grps || []).map(row).join('')).join('');
    } else {
      const cur = sets.find(s => s.key === f.set) || sets[0];
      hd = `${esc(cur.name)} <span class="mut">${cur.grps.length} 个码段块</span>`;
      const all = `<div class="gcard all ${!f.grp ? 'on' : ''}" data-grp=""><div class="gr"><span class="arw">▸</span><span class="gt">全部</span><span class="gn">${cur.n}</span></div></div>`;
      body = all + (cur.key === 'v119'
        ? cats.map(cat => {
            const gs = (cur.grps || []).filter(g => (g.cat || '其他') === cat);
            if (!gs.length) return '';
            return `<div class="fcat"><span>${cat}</span><b>${gs.reduce((a, b) => a + (b.n || 0), 0)}</b></div>` + gs.map(row).join('');
          }).join('')
        : (cur.grps || []).map(row).join(''));
    }
    const note = (f.q || '').trim() && !f.multi
      ? '<div class="frail-note">正在全码源搜索，左栏选择暂不生效</div>' : '';
    return `<div class="frail-hd">${hd}</div>${note}<div class="frail-scroll">${body}</div>`;
  }

  function renderFault() {
    const f = S.f, m = f.meta || { subs: [], groups: [], ctrl: [], vendors: [], levels: [], n_total: 0 };
    const rows = f.rows || [];
    const selId = f.sel ? f.sel.id : 0;
    const chip = (q, label, kind) => `<span class="fchip2" data-q="${esc(q)}" title="${esc(label || q)}">${esc(q)}${kind ? `<i>${esc(kind)}</i>` : ''}</span>`;
    const histRow = (f.hist || []).slice(0, 10).map(h => chip(h.q, (h.ts || '').slice(5, 16) + (h.times > 1 ? ` · 查过 ${h.times} 次` : ''), h.kind === '多码' ? '多' : '')).join('')
      || '<span class="mut">查一次码就记一条</span>';
    const topRow = (f.top || []).filter(x => x.n > 1).slice(0, 8).map(x => chip(x.q, '查过 ' + x.n + ' 次', '×' + x.n)).join('')
      || '<span class="mut">还不够，多查几次才有</span>';
    const favRow = (f.favs || []).map(x => `<span class="fchip2 fav" data-q="${esc(x.code)}" data-unfav="${esc(x.code)}" title="点一下查，右侧 × 取消常用">${esc(x.code)}<i class="unfav" data-unfav="${esc(x.code)}">×</i></span>`).join('')
      || '<span class="mut">在右侧详情里点「☆ 设为常用」</span>';
    // 码源横排（对齐第一代：导航下一行直接选"哪个来源的码"，五合一 V1.19 排最前、默认选中）
    const setsRow = (m.sets || []).map(s => `<span class="fs ${f.set === s.key ? 'on' : ''}" data-set="${esc(s.key)}"
        title="${esc(s.name + ' ' + s.n + ' 条' + (s.grps ? '｜' + s.grps.length + ' 个码段块' : ''))}">${esc(s.name)}<b>${s.n}</b></span>`).join('')
      + `<span class="fs ${f.set === '' ? 'on' : ''}" data-set="">全部<b>${m.n_total || 0}</b></span>`;

    const mb = f.multi ? `<div class="panelmsg"><b>多码查询：要了 ${f.asked.length} 条，找到 ${rows.length} 条</b>
      ${f.missing.length ? `<span class="ws miss">查不到：${esc(f.missing.join('、'))}</span>` : ''}
      <div class="mut">同一部位（区块）里的多个码往往指向同一套回路，先按部位归堆看根因</div></div>` : '';

    $('faultView').innerHTML = `
    <div class="fsets">${setsRow}</div>
    <div class="fhead">
      <div class="fsearch">
        <input id="fq" class="fq" value="${esc(f.q)}" placeholder="贴故障码，可一次贴多个（空格/逗号/换行分隔）；也可搜名称、DBC 变量、部位　例：3322　21-0 27-1　放电电流">
        <button class="btn pri" id="fqGo">查询</button>
        ${f.q ? '<button class="btn" id="fqClear">清空</button>' : ''}
      </div>
      <div class="frow2"><span class="tag">查询历史</span>${histRow}
        ${(f.hist || []).length ? '<button class="btn mini" id="fHistClear">清历史</button>' : ''}</div>
      <div class="frow2"><span class="tag">最常查</span>${topRow}</div>
      <div class="frow2"><span class="tag">常用码</span>${favRow}</div>
    </div>
    <div class="ftools2">
      <select id="fctrl"><option value="">全部控制器</option>${(m.ctrl || []).map(c =>
        `<option value="${esc(c.id)}" ${f.ctrl === c.id ? 'selected' : ''}>${esc(c.id)}（${c.n}）</option>`).join('')}</select>
      <select id="flv"><option value="">全部等级</option>
        ${(m.levels || []).map(l => `<option value="${l.v}" ${f.lv === l.v ? 'selected' : ''}>${lvName(+l.v)}（${l.n}）</option>`).join('')}
        <option value="0" ${f.lv === '0' ? 'selected' : ''}>等级未解析（${m.n_nolv || 0}）</option></select>
      <select id="fvendor"><option value="">全部供应商</option>${(m.vendors || []).filter(v => v).map(v =>
        `<option ${f.vendor === v ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>
      <label class="chk"><input type="checkbox" id="ftip" ${f.onlyTip ? 'checked' : ''}> 只看有现场经验的</label>
      <button class="btn" id="fReset">清空条件</button>
      <div class="count">共 <b>${f.total}</b> 条 · 已列 <b>${rows.length}</b>${f.loading ? ' · 查询中…' : ''}</div>
    </div>
    ${mb}
    <div class="fmain">
      <aside class="frail">${frailHtml()}</aside>
      <section class="flist card">
        <table>
          <thead><tr>
            <th style="width:64px">码</th><th>故障名称 / 部位</th>
            <th style="width:62px">等级</th><th style="width:56px">整车</th>
            <th class="hide-s" style="width:96px">供应商</th><th style="width:44px">经验</th>
          </tr></thead>
          <tbody>${rows.length ? rows.map(r => `<tr class="frow ${r.id === selId ? 'on' : ''}" data-id="${r.id}">
            <td><span class="code">${esc(r.code)}</span></td>
            <td>${esc(r.name_cn)}<div class="mut fsub">${esc(r.subsys || '未分部位')}</div></td>
            <td>${r.level_num ? `<span class="lv l${r.level_num}">${lvName(r.level_num)}</span>` : `<span class="mut">${esc(r.level_raw || '—')}</span>`}</td>
            <td>${r.veh_lv ? esc(r.veh_lv) : '<span class="mut">—</span>'}</td>
            <td class="mut hide-s">${esc(r.vendor || '—')}</td>
            <td>${r.ntip ? `<span class="ok">${r.ntip}</span>` : '<span class="mut">—</span>'}</td>
          </tr>`).join('') : `<tr><td colspan="6" class="empty">${f.loading ? '查询中…' : '没有符合条件的故障码'}</td></tr>`}</tbody>
        </table>
        ${rows.length < f.total ? `<div class="fmore"><button class="btn" id="fMore">加载更多（还有 ${f.total - rows.length} 条）</button></div>` : ''}
      </section>
      <aside class="fside" id="fside">${sideHtml()}</aside>
    </div>`;

    const go = () => loadFault(0);
    const q = $('fq');
    q.oninput = e => {
      S.f.q = e.target.value;
      clearTimeout(S.f._t);
      // 一个码时边打边查；贴了多个码就等回车/点查询，免得半截码乱查
      if (fTok().length > 1) return;
      S.f._t = setTimeout(() => loadFault(0).then(() => { const n = $('fq'); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }), 300);
    };
    q.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); go(); } };
    $('fqGo').onclick = go;
    const qc = $('fqClear');
    if (qc) qc.onclick = () => { S.f.q = ''; S.f.sel = null; S.f.detail = null; go(); };
    $('faultView').querySelectorAll('.fchip2').forEach(c => {
      c.onclick = ev => {
        if (ev.target.classList.contains('unfav')) return;
        S.f.q = c.dataset.q; S.f.grp = ''; S.f.sel = null; S.f.detail = null; go();
      };
    });
    $('faultView').querySelectorAll('.unfav').forEach(x => {
      x.onclick = async ev => {
        ev.stopPropagation();
        const r = await PRO.data.fcFav({ act: 'del', code: x.dataset.unfav });
        if (r.ok) { toast('已从常用码移除', 'ok'); await loadFcAux(); renderFault(); }
      };
    });
    const hc = $('fHistClear');
    if (hc) hc.onclick = async () => {
      if (!confirm('清空查询历史？（只是查过的记录，不影响码和案例）')) return;
      const r = await PRO.data.fcHistClear();
      if (r.ok) { S.f.hist = []; S.f.top = []; renderFault(); toast('历史已清空', 'ok'); }
    };
    $('fctrl').onchange = async e => {
      S.f.ctrl = e.target.value; S.f.grp = ''; S.f.sel = null; S.f.detail = null;
      try { S.f.meta = await PRO.data.fcMeta(S.f.ctrl); } catch (err) {}
      loadFault(0);
    };
    $('flv').onchange = e => { S.f.lv = e.target.value; loadFault(0); };
    $('fvendor').onchange = e => { S.f.vendor = e.target.value; loadFault(0); };
    $('ftip').onchange = e => { S.f.onlyTip = e.target.checked; loadFault(0); };
    $('fReset').onclick = () => {
      S.f.q = S.f.sub = S.f.ctrl = S.f.lv = S.f.vendor = ''; S.f.onlyTip = false;
      S.f.set = 'v119'; S.f.grp = ''; S.f.sel = null; S.f.detail = null;
      loadFault(0);
    };
    $('faultView').querySelectorAll('[data-set]').forEach(c => c.onclick = () => {
      S.f.set = c.dataset.set; S.f.grp = ''; S.f.sel = null; S.f.detail = null;
      S.f.q = ''; loadFault(0);
    });
    $('faultView').querySelectorAll('.gcard').forEach(c => c.onclick = () => {
      if (!S.f.set) { toast('先在上面选一个码源，再点码段块', 'warn'); return; }
      S.f.grp = c.dataset.grp || ''; S.f.sel = null; S.f.detail = null; S.f.q = '';
      S.f.gk = S.f.set === 'v119' ? 'block' : 'sheet';
      loadFault(0);
    });
    $('faultView').querySelectorAll('.frow').forEach(tr => tr.onclick = () => selectFault(+tr.dataset.id));
    const mo = $('fMore');
    if (mo) mo.onclick = () => loadFault(S.f.rows.length);
    bindSide();
  }

  function sideHtml() {
    const f = S.f;
    if (!f.sel) return `<div class="card fdet"><div class="empty">左边点一条故障码，这里显示：<br>①厂家给的事实（只读）　②现场经验（可多条）</div></div>`;
    const d = f.detail;
    if (!d) return `<div class="card fdet"><div class="empty">正在读取 ${esc(f.sel.code)} 的明细…</div></div>`;
    const r = f.sel;
    const dict = d.block_dic || {};
    const kv = [
      ['故障码', `<b>${esc(d.code)}</b>`],
      ['规范名称', esc(d.name_cn)],
      ['部位（子系统）', `<b>${esc(d.subsys || dict.subsys || '未分部位')}</b>`],
      ['区块原文', esc(d.block || '—')],
      ['汇川故障码', d.ext && d.ext.err ? `<span class="vin">${esc(d.ext.err)}</span>` : nf()],
      ['DBC 名称', esc(d.dbc_var || (d.ext || {}).dbc || '—')],
      ['汇川等级', d.level_raw ? esc(d.level_raw) : nf()],
      ['整车等级', d.veh_lv ? `<b>${esc(d.veh_lv)} 级</b>` : nf()],
      ['供应商', esc(d.vendor || '—')],
      ['适用', (d.apply || []).map(a => a.target_kind + (a.note ? '（' + a.note + '）' : '')).join('、') || '通用'],
      ['来源', `${esc(d.src_sheet || '—')} 第 ${esc(d.src_row || '—')} 行 · ${esc(d.src_ver || '—')}`],
      ['备注', d.remark ? esc(d.remark) : nf()]
    ];
    const same = (d.same_code || []).filter(x => x.id !== d.id);
    const tips = d.tips || [];
    const isFav = (S.f.favs || []).some(x => String(x.code).toUpperCase() === String(d.code).toUpperCase());
    return `
    <div class="card fdet">
      <div class="fdet-head">
        <div class="fdet-t"><span class="code big">${esc(d.code)}</span> ${esc(d.name_cn)}</div>
        <div class="favline">
          <span class="mut">${esc(d.subsys || '未分部位')} · 供应商 ${esc(d.vendor || '—')}</span>
          <button class="btn mini" data-fav="${esc(d.code)}" data-on="${isFav ? 1 : 0}">${isFav ? '★ 已常用' : '☆ 设为常用'}</button>
        </div>
      </div>
      ${d.panel_msg ? `<div class="panelmsg"><b>仪表提示：${esc(d.panel_msg)}</b><div class="mut">照这个提示跟客户/司机对表，能确认他报的就是这条码</div></div>` : ''}
      ${dict.note ? `<div class="dict-note">字典备注：${esc(dict.note)}</div>` : ''}
      ${same.length ? `<div class="dict-note">同码在别的部位也有：${same.map(x => `<a class="lnk" data-jump="${x.id}">${esc(x.block)}（${esc(x.name_cn)}）</a>`).join('、')} —— 别混，部位不同就是不同部件</div>` : ''}
      <div class="sect">① 厂家给的事实（只读）</div>
      <div class="kv fkv">${kv.map(x => `<div class="row"><div class="k">${x[0]}</div><div class="v">${x[1]}</div></div>`).join('')}</div>
      <div class="sect">② 现场经验（${tips.length} 条 · 攒下来的才是自己的）</div>
      ${tips.length ? `<div class="tiplist">${tips.map((t, i) => `<div class="tip">
        <div class="t1"><span class="tipno">${i + 1}</span>${esc(t.step)}</div>
        <div class="t2">${t.parts ? '部位/件号：' + esc(t.parts) + ' · ' : ''}${esc(t.author || '')} ${esc((t.ts || '').slice(0, 10))} · ${esc(t.src || '')}
          <button class="btn mini" data-deltip="${t.id}">删</button></div></div>`).join('')}</div>`
        : '<div class="empty" style="padding:14px">这条码还没有现场经验（矿车段大部分是空的，只能靠现场攒）</div>'}
      ${PRO.data.writable ? `<div class="tipadd">
        <textarea id="tipStep" placeholder="现场怎么查、怎么处理的，一步一条（例：先量转向泵电机三相绝缘，都在 11G 以上，说明电机没问题，再查泵负载）"></textarea>
        <div class="tipline"><input id="tipParts" placeholder="涉及部位 / 配件编码（可空）">
          <button class="btn pri" id="tipSave" ${f.tipBusy ? 'disabled' : ''}>记一条经验</button></div>
      </div>` : '<div class="mut" style="margin-top:8px">只读快照模式不能记经验，双击 启动.bat 打开后可写</div>'}
    </div>`;
  }

  function bindSide() {
    const side = $('fside');
    if (!side) return;
    side.querySelectorAll('[data-jump]').forEach(a => a.onclick = () => selectFault(+a.dataset.jump));
    side.querySelectorAll('[data-fav]').forEach(b => b.onclick = async () => {
      const code = b.dataset.fav, on = b.dataset.on === '1';
      const r = await PRO.data.fcFav({ act: on ? 'del' : 'add', code });
      if (r.ok) {
        toast(on ? '已取消常用' : '已设为常用（下次在顶部常用码里直接点）', 'ok');
        await loadFcAux(); renderFault();
      } else toast(r.msg || '操作失败', 'warn');
    });
    side.querySelectorAll('[data-deltip]').forEach(b => b.onclick = async () => {
      if (!confirm('删掉这条现场经验？（只停用，不物理删除，可追溯）')) return;
      const r = await PRO.data.fcTip({ act: 'del', id: +b.dataset.deltip });
      if (r.ok) { toast('已删除这条经验', 'ok'); await selectFault(S.f.sel.id); await loadFault(0); }
      else toast(r.msg || '删除失败', 'warn');
    });
    const sv = $('tipSave');
    if (sv) sv.onclick = saveTip;
  }

  async function saveTip() {
    const step = (($('tipStep') || {}).value || '').trim();
    const parts = (($('tipParts') || {}).value || '').trim();
    if (!step) return toast('先把经验内容写上', 'warn');
    if (!S.f.sel) return;
    S.f.tipBusy = true;
    const r = await PRO.data.fcTip({ fc_id: S.f.sel.id, step, parts });
    S.f.tipBusy = false;
    if (r.ok) {
      toast('经验已记入库', 'ok');
      await selectFault(S.f.sel.id);
      await loadFault(0);
    } else toast(r.msg || '保存失败', 'warn');
  }

  /* ---------------- 设置 · 在线更新（v0.9） ----------------
     思路：git 当发布源，工具内自己更新。只换代码，不碰库（db / 源数据 / 截图 / runtime / web\data 永不覆盖）。
     分档：界面(web/*)刷新即生效；代码(server.py/tools/*)要重启；库结构(schema)先备份再迁移。 */
  const tierName = t => t === 'code' ? '代码' : t === 'ui' ? '界面' : t === 'doc' ? '说明' : t;
  const kb = n => n >= 1024 ? (n / 1024).toFixed(1) + ' KB' : (n || 0) + ' B';

  /* ================= 案例（v1.0.0） ================= */
  async function showCase() {
    S.view = 'case';
    $('listView').style.display = 'none'; $('batchView').style.display = 'none';
    $('detailView').style.display = 'none'; $('faultView').style.display = 'none'; $('caseView').style.display = 'none'; $('setView').style.display = 'none'; $('caseView').style.display = 'none';
    $('caseView').style.display = 'block';
    if (!S.c.meta) {
      try { S.c.meta = await PRO.data.caseMeta(); }
      catch (e) { S.c.meta = { site: [], model: [], sys: [], status: [], kind: [], sev: [], tags: [], n: 0, n_open: 0 }; toast('案例口径加载失败：' + e.message, 'warn'); }
    }
    renderNav();
    await loadCases();
  }

  async function loadCases() {
    const c = S.c;
    c.loading = true; renderCase();
    try {
      const r = await PRO.data.caseList({ q: c.q, site: c.site, model: c.model, sys: c.sys, status: c.status, tag: c.tag });
      c.rows = r.rows || []; c.total = r.total || 0;
    } catch (e) { c.rows = []; c.total = 0; toast('案例查询失败：' + e.message, 'warn'); }
    c.loading = false; renderCase();
  }

  const cStCls = s => s === '已闭环' ? 'ok' : s === '处理中' ? 'miss' : '';
  function renderCase() {
    const c = S.c, m = c.meta || {};
    const opt = (arr, cur) => (arr || []).map(x => `<option value="${esc(x)}"${x === cur ? ' selected' : ''}>${esc(x)}</option>`).join('');
    $('caseView').innerHTML = `
    <div class="casehead">
      <div class="ch-l"><b>故障案例</b><span class="mut">一次维修 = 一条案例 · 这里攒的是人的经验，故障码页存的是码的事实</span></div>
      <div class="ch-r">共 <b>${c.total}</b> 条${m.n_open ? ` · 未闭环 <b>${m.n_open}</b>` : ''}
        <button class="btn pri" id="cNew" style="margin-left:12px">＋ 新建案例</button></div>
    </div>
    <div class="tools">
      <input id="cq" placeholder="搜标题 / 现象 / 原因 / 措施 / VIN / 编号" value="${esc(c.q)}">
      <select id="cSite"><option value="">全部矿区</option>${opt(m.site, c.site)}</select>
      <select id="cModel"><option value="">全部机型</option>${opt(m.model, c.model)}</select>
      <select id="cSys"><option value="">全部系统</option>${opt(m.sys, c.sys)}</select>
      <select id="cStatus"><option value="">全部状态</option>${opt(m.status, c.status)}</select>
      <button class="btn" id="cReset">清空</button>
      <div class="count">${c.loading ? '读取中…' : '按发生日期倒序'}</div>
    </div>
    ${c.loading ? '<div class="card"><div class="empty">正在读案例…</div></div>' : (c.rows.length ? c.rows.map(r => `
      <div class="card czc" data-case="${esc(r.id)}">
        <div class="czc-h"><span class="czno">${esc(r.no || '')}</span>
          <span class="czt">${esc(r.title || '（未填标题）')}</span>
          <span class="ws ${cStCls(r.status)}">${esc(r.status || '')}</span></div>
        <div class="czc-m">
          ${r.sys ? `<span class="czb">${esc(r.sys)}</span>` : ''}${r.kind ? `<span class="mut">${esc(r.kind)}</span>` : ''}
          ${r.site ? `<span class="mut">${esc(r.site)}</span>` : ''}${r.model ? `<span class="mut">${esc(r.model)}</span>` : ''}
          ${r.vin ? `<span class="mut vin">${esc(r.vin)}</span>` : ''}
          <span class="mut">${esc(r.found_at || (r.created || '').slice(0, 10))}</span>
        </div>
        ${r.symptom ? `<div class="czc-s">${esc((r.symptom || '').slice(0, 120))}</div>` : ''}
        <div class="czc-f">
          ${(r.codes || '').split(' ').filter(Boolean).slice(0, 6).map(x => `<span class="czcode">${esc(x)}</span>`).join('')}
          <span class="mut">步骤 ${r.n_step || 0} · 用件 ${r.n_part || 0} · 照片 ${r.n_ph || 0}</span>
          ${r.has_tip ? '<span class="ok" title="已有故障码经验">已攒经验</span>' : ''}
        </div>
      </div>`).join('') : '<div class="card"><div class="empty">还没有案例。点右上「＋ 新建案例」，或在故障码详情里「以此码建案例」。</div></div>')}`;

    const bind = (id, k) => { const el = $(id); if (el) el.onchange = () => { S.c[k] = el.value; loadCases(); }; };
    bind('cSite', 'site'); bind('cModel', 'model'); bind('cSys', 'sys'); bind('cStatus', 'status');
    const q = $('cq');
    if (q) { q.oninput = () => { S.c.q = q.value; }; q.onkeydown = e => { if (e.key === 'Enter') loadCases(); }; }
    const rs = $('cReset');
    if (rs) rs.onclick = () => { Object.assign(S.c, { q: '', site: '', model: '', sys: '', status: '', tag: '' }); loadCases(); };
    const nw = $('cNew');
    if (nw) nw.onclick = () => openCaseForm(null);
    $('caseView').querySelectorAll('[data-case]').forEach(el => {
      el.onclick = () => openCase(el.dataset.case);
    });
  }

  async function openCase(id) {
    let r;
    try { r = await PRO.data.caseGet(id); } catch (e) { toast('读取案例失败：' + e.message, 'warn'); return; }
    if (!r.ok) { toast(r.msg || '读取失败', 'warn'); return; }
    const k = r.case;
    const row = (a, b) => `<div class="row"><div class="k">${a}</div><div class="v">${b}</div></div>`;
    $('caseView').innerHTML = `
    <div class="tools">
      <button class="btn" id="cBack">← 返回列表</button>
      <div class="count"><span class="czno">${esc(k.no || '')}</span> <b>${esc(k.title || '（未填标题）')}</b></div>
      <button class="btn" id="cEdit">编辑</button>
      <button class="btn" id="cTip">一键写进故障码经验</button>
      <button class="btn" id="cDel">移入回收站</button>
    </div>
    <div class="card" style="padding:14px 16px">
      <div class="kv fkv">
        ${row('状态', `<span class="ws ${cStCls(k.status)}">${esc(k.status || '')}</span>${k.sev ? ' · ' + esc(k.sev) : ''}`)}
        ${row('矿区 / 机型', `${esc(k.site || '—')} / ${esc(k.model || '—')}`)}
        ${row('VIN', k.vin ? `<span class="vin">${esc(k.vin)}</span>` : nf())}
        ${row('系统 / 类型', `${esc(k.sys || '—')} / ${esc(k.kind || '—')}`)}
        ${row('发生 / 闭环', `${esc(k.found_at || '—')} / ${esc(k.close_at || '—')}`)}
        ${row('责任人 / 工时', `${esc(k.owner || '—')} / ${k.hours ? esc(k.hours) + ' h' : '—'}`)}
      </div>
    </div>
    <div class="card" style="padding:14px 16px">
      <div class="sect">现象</div><div class="czp">${esc(k.symptom || '—')}</div>
      <div class="sect">原因判断</div><div class="czp">${esc(k.cause || '—')}</div>
      <div class="sect">处理措施</div><div class="czp">${esc(k.fix || '—')}</div>
      <div class="sect">结果</div><div class="czp">${esc(k.result || '—')}</div>
      ${k.note ? `<div class="sect">备注</div><div class="czp mut">${esc(k.note)}</div>` : ''}
    </div>
    ${(k.fcs || []).length ? `<div class="card" style="padding:14px 16px">
      <div class="sect">关联故障码（${k.fcs.length}）</div>
      ${k.fcs.map(f => `<div class="czfc"><span class="czcode">${esc(f.code)}</span>
        ${f.block ? `<span class="mut">${esc(f.block)}</span>` : ''}
        <span>${esc(f.name_cn || '')}</span>
        ${f.panel_msg ? `<span class="mut">仪表：${esc(f.panel_msg)}</span>` : ''}</div>`).join('')}
    </div>` : ''}
    <div class="card" style="padding:14px 16px">
      <div class="sect">排查过程（${(k.steps || []).length} 步）</div>
      ${(k.steps || []).length ? `<div class="cztl">${k.steps.map(s => `<div class="czstep">
        <div class="czsn">${s.seq}</div>
        <div class="czsb"><b>${esc(s.what || '')}</b>${s.kind ? `<span class="mut"> · ${esc(s.kind)}</span>` : ''}
          ${s.val ? `<div class="mut">测得/看到：${esc(s.val)}</div>` : ''}
          ${s.verdict ? `<div><span class="ws ${s.verdict === '异常' ? 'miss' : s.verdict === '正常' ? 'ok' : ''}">${esc(s.verdict)}</span></div>` : ''}
          ${s.note ? `<div class="mut">${esc(s.note)}</div>` : ''}</div></div>`).join('')}</div>`
      : '<div class="mut">还没记录排查步骤。编辑里可以一步步加。</div>'}
    </div>
    ${(k.parts || []).length ? `<div class="card" style="padding:14px 16px">
      <div class="sect">用件（${k.parts.length}）</div>
      <table><thead><tr><th style="width:120px">件号</th><th>名称</th><th style="width:60px">数量</th>
        <th style="width:150px">旧件追溯</th><th style="width:150px">新件追溯</th><th style="width:90px">来源</th></tr></thead>
      <tbody>${k.parts.map(p => `<tr><td>${esc(p.code || '')}</td><td>${esc(p.name || '')}</td>
        <td>${p.qty || ''}</td><td class="mut">${esc(p.trace_old || '')}</td><td class="mut">${esc(p.trace_new || '')}</td>
        <td class="mut">${esc(p.src || '')}</td></tr>`).join('')}</tbody></table>
    </div>` : ''}
    ${(k.phs || []).length ? `<div class="card" style="padding:14px 16px">
      <div class="sect">照片（${k.phs.length}）</div>
      <div class="czph">${k.phs.map(p => `<figure><img src="/photos/case/${esc(k.id)}/${esc(p.fname)}" alt="${esc(p.cap || '')}">
        ${p.cap ? `<figcaption>${esc(p.cap)}</figcaption>` : ''}</figure>`).join('')}</div>
    </div>` : ''}
    <div class="mut" style="padding:2px 4px 10px">最后修改 ${esc(k.updated || '')} · ${esc(k.upd_by || '')}${k.src ? ' · 来源：' + esc(k.src) : ''}</div>`;

    $('cBack').onclick = () => loadCases();
    $('cEdit').onclick = () => openCaseForm(k);
    $('cTip').onclick = async () => {
      if (!confirm('把这个案例的现象/原因/措施写成关联故障码的现场经验？（下次查这个码就能看到）')) return;
      const t2 = await PRO.data.caseTip(k.id);
      toast(t2.ok ? t2.msg : (t2.msg || '写入失败'), t2.ok ? 'ok' : 'warn');
    };
    $('cDel').onclick = async () => {
      if (!confirm('移入回收站？库里的记录和照片都还在，之后可以恢复。')) return;
      const t2 = await PRO.data.caseDel(k.id);
      toast(t2.msg || '已删除', 'ok');
      loadCases();
    };
  }

  async function openCaseForm(k) {
    const m = S.c.meta || {};
    const c0 = k || {};
    const opt = (arr, cur) => (arr || []).map(x => `<option value="${esc(x)}"${x === cur ? ' selected' : ''}>${esc(x)}</option>`).join('');
    const fld = (lab, id, val, ph) => `<div class="f"><label>${lab}</label><input id="${id}" value="${esc(val || '')}" placeholder="${esc(ph || '')}"></div>`;
    const ta = (lab, id, val, ph) => `<div class="f"><label>${lab}</label><textarea id="${id}" placeholder="${esc(ph || '')}">${esc(val || '')}</textarea></div>`;
    $('caseView').innerHTML = `
    <div class="tools">
      <button class="btn" id="cfBack">← 取消</button>
      <div class="count"><b>${k ? '编辑案例 ' + esc(k.no || '') : '新建案例'}</b></div>
      <button class="btn pri" id="cfSave">保存</button>
    </div>
    <div class="card" style="padding:14px 16px">
      ${fld('标题（一句话说清是什么故障）', 'cfTitle', c0.title, '例：RTH100 下坡缓速器高温，电池 45℃ 限制回收电流')}
      <div class="frow2">
        ${fld('矿区/网点', 'cfSite', c0.site, '如 首钢')}
        ${fld('机型', 'cfModel', c0.model, '如 RTH100')}
      </div>
      <div class="frow2">
        <div class="f"><label>系统</label><select id="cfSys"><option value="">—</option>${opt(m.sys, c0.sys)}</select></div>
        <div class="f"><label>类型</label><select id="cfKind"><option value="">—</option>${opt(m.kind, c0.kind || '现场维修')}</select></div>
      </div>
      <div class="frow2">
        <div class="f"><label>状态</label><select id="cfStatus"><option value="">—</option>${opt(m.status, c0.status || '处理中')}</select></div>
        <div class="f"><label>严重度</label><select id="cfSev"><option value="">—</option>${opt(m.sev, c0.sev)}</select></div>
      </div>
      <div class="frow2">
        ${fld('VIN', 'cfVin', c0.vin, '17 位，可只填后 6 位搜')}
        ${fld('责任人', 'cfOwner', c0.owner || '黄兼顺')}
      </div>
      <div class="frow2">
        ${fld('发生日期', 'cfFound', c0.found_at || (new Date().toISOString().slice(0, 10)), 'YYYY-MM-DD')}
        ${fld('闭环日期', 'cfClose', c0.close_at, '未闭环留空')}
      </div>
      ${fld('工时（h）', 'cfHours', c0.hours, '可空')}
      ${fld('标签（逗号分隔）', 'cfTags', c0.tags, '如 高温,缓速器,电池')}
    </div>
    <div class="card" style="padding:14px 16px">
      ${ta('现象（客户怎么说、仪表显示什么、什么工况出现）', 'cfSym', c0.symptom)}
      ${ta('原因判断（拆到什么程度才确认）', 'cfCause', c0.cause)}
      ${ta('处理措施（做了什么、换了什么、结果如何）', 'cfFix', c0.fix)}
      ${ta('结果（已闭环写清验证方式）', 'cfRes', c0.result)}
      ${ta('备注', 'cfNote', c0.note)}
    </div>
    <div class="card" style="padding:14px 16px">
      <div class="sect" style="margin-top:0">排查步骤（按顺序，一步一行）</div>
      <div id="cfSteps"></div>
      <button class="btn" id="cfAddStep" style="margin-top:8px">＋ 加一步</button>
    </div>
    <div class="card" style="padding:14px 16px">
      <div class="sect" style="margin-top:0">关联故障码（可多条；「首现码」写最先跳出来的那个）</div>
      <div id="cfFcs"></div>
      <div class="frow2" style="margin-top:8px;align-items:flex-end">
        <div class="f" style="flex:1"><label>故障码</label><input id="cfFcCode" placeholder="如 3322 / 5701"></div>
        <div class="f" style="flex:1"><label>角色</label><input id="cfFcRole" placeholder="首现码 / 伴随码"></div>
        <button class="btn" id="cfAddFc">＋ 关联</button>
      </div>
    </div>
    <div class="card" style="padding:14px 16px">
      <div class="sect" style="margin-top:0">用件</div>
      <div id="cfParts"></div>
      <button class="btn" id="cfAddPart" style="margin-top:8px">＋ 加一件</button>
    </div>
    ${k ? `<div class="card" style="padding:14px 16px">
      <div class="sect" style="margin-top:0">照片</div>
      <div class="czph" id="cfPhs">${(c0.phs || []).map(p => `<figure><img src="/photos/case/${esc(c0.id)}/${esc(p.fname)}" alt=""></figure>`).join('')}</div>
      <input type="file" id="cfPhoto" accept="image/*" multiple style="margin-top:8px">
      <div class="mut">照片会存到工具目录 photos/case 下，跟着案例走；单张别超过 12MB。</div>
    </div>` : '<div class="mut" style="padding:0 4px 10px">照片在保存后再加（先保存，再进编辑传图）。</div>'}`;

    const steps = (c0.steps || []).map(s => ({ ...s }));
    const parts = (c0.parts || []).map(p => ({ ...p }));
    const fcs = (c0.fcs || []).map(f => ({ ...f }));
    const drawSteps = () => {
      $('cfSteps').innerHTML = steps.map((s, i) => `
        <div class="czrow">
          <span class="czrn">${i + 1}</span>
          <input class="sKind" value="${esc(s.kind || '')}" placeholder="检查/测量/更换/验证" style="width:110px">
          <input class="sWhat" value="${esc(s.what || '')}" placeholder="做了什么">
          <input class="sVal" value="${esc(s.val || '')}" placeholder="测得值/看到什么" style="width:150px">
          <select class="sVerdict" style="width:82px"><option value="">—</option>
            <option value="正常"${s.verdict === '正常' ? ' selected' : ''}>正常</option>
            <option value="异常"${s.verdict === '异常' ? ' selected' : ''}>异常</option></select>
          <button class="btn del" data-i="${i}">✕</button>
        </div>`).join('') || '<div class="mut">还没有步骤</div>';
      $('cfSteps').querySelectorAll('.del').forEach(b => b.onclick = () => {
        steps.splice(+b.dataset.i, 1); drawSteps();
      });
    };
    const drawParts = () => {
      $('cfParts').innerHTML = parts.map((p, i) => `
        <div class="czrow">
          <input class="pCode" value="${esc(p.code || '')}" placeholder="件号" style="width:130px">
          <input class="pName" value="${esc(p.name || '')}" placeholder="名称">
          <input class="pQty" value="${esc(p.qty || '')}" placeholder="数量" style="width:70px">
          <input class="pOld" value="${esc(p.trace_old || '')}" placeholder="旧件追溯号" style="width:150px">
          <input class="pNew" value="${esc(p.trace_new || '')}" placeholder="新件追溯号" style="width:150px">
          <button class="btn del" data-i="${i}">✕</button>
        </div>`).join('') || '<div class="mut">还没有用件</div>';
      $('cfParts').querySelectorAll('.del').forEach(b => b.onclick = () => { parts.splice(+b.dataset.i, 1); drawParts(); });
    };
    const drawFcs = () => {
      $('cfFcs').innerHTML = fcs.map((f, i) => `<div class="czrow">
        <span class="czcode">${esc(f.code || '')}</span>
        <span class="mut">${esc(f.block || '')} ${esc(f.name_cn || '')}</span>
        <span class="mut">${esc(f.role || '')}</span>
        <button class="btn del" data-i="${i}">✕</button></div>`).join('') || '<div class="mut">还没关联码</div>';
      $('cfFcs').querySelectorAll('.del').forEach(b => b.onclick = () => { fcs.splice(+b.dataset.i, 1); drawFcs(); });
    };
    drawSteps(); drawParts(); drawFcs();

    $('cfAddStep').onclick = () => {
      const rows = $('cfSteps').querySelectorAll('.czrow');
      rows.forEach((r, i) => { if (!steps[i]) return;
        steps[i].what = r.querySelector('.sWhat').value; steps[i].val = r.querySelector('.sVal').value;
        steps[i].kind = r.querySelector('.sKind').value; steps[i].verdict = r.querySelector('.sVerdict').value; });
      steps.push({ kind: '', what: '', val: '', verdict: '' }); drawSteps();
    };
    $('cfAddPart').onclick = () => {
      const rows = $('cfParts').querySelectorAll('.czrow');
      rows.forEach((r, i) => { if (!parts[i]) return;
        parts[i].code = r.querySelector('.pCode').value; parts[i].name = r.querySelector('.pName').value;
        parts[i].qty = r.querySelector('.pQty').value; parts[i].trace_old = r.querySelector('.pOld').value;
        parts[i].trace_new = r.querySelector('.pNew').value; });
      parts.push({}); drawParts();
    };
    $('cfAddFc').onclick = () => {
      const code = ($('cfFcCode').value || '').trim();
      if (!code) return;
      fcs.push({ code, role: ($('cfFcRole').value || '').trim() });
      $('cfFcCode').value = ''; $('cfFcRole').value = ''; drawFcs();
    };
    $('cfBack').onclick = () => { if (k) openCase(k.id); else loadCases(); };
    $('cfSave').onclick = async () => {
      const g = id => { const el = $(id); return el ? el.value.trim() : ''; };
      // 把行内输入收回来
      $('cfSteps').querySelectorAll('.czrow').forEach((r, i) => { if (!steps[i]) return;
        steps[i].what = r.querySelector('.sWhat').value; steps[i].val = r.querySelector('.sVal').value;
        steps[i].kind = r.querySelector('.sKind').value; steps[i].verdict = r.querySelector('.sVerdict').value; });
      $('cfParts').querySelectorAll('.czrow').forEach((r, i) => { if (!parts[i]) return;
        parts[i].code = r.querySelector('.pCode').value; parts[i].name = r.querySelector('.pName').value;
        parts[i].qty = r.querySelector('.pQty').value; parts[i].trace_old = r.querySelector('.pOld').value;
        parts[i].trace_new = r.querySelector('.pNew').value; });
      const payload = {
        case: {
          id: k ? k.id : '', no: k ? k.no : '', title: g('cfTitle'), site: g('cfSite'), model: g('cfModel'),
          sys: g('cfSys'), kind: g('cfKind'), status: g('cfStatus'), sev: g('cfSev'),
          vin: g('cfVin'), owner: g('cfOwner'), found_at: g('cfFound'), close_at: g('cfClose'),
          hours: g('cfHours'), tags: g('cfTags'), symptom: g('cfSym'), cause: g('cfCause'),
          fix: g('cfFix'), result: g('cfRes'), note: g('cfNote'), src: k ? (k.src || '') : '手工录入'
        },
        steps: steps.filter(s => (s.what || '').trim()), parts: parts.filter(p => (p.code || p.name || '').trim()), fcs
      };
      if (!payload.case.title) { toast('标题不能为空', 'warn'); return; }
      const r = await PRO.data.caseSave(payload);
      if (!r.ok) { toast(r.msg || '保存失败', 'warn'); return; }
      toast('已保存 ' + (r.no || ''), 'ok');
      S.c.meta = null;
      openCase(r.id);
    };
    const ph = $('cfPhoto');
    if (ph) ph.onchange = async e => {
      const files = [...(e.target.files || [])];
      for (const f of files) {
        if (f.size > 12 * 1024 * 1024) { toast(f.name + ' 超过 12MB，跳过', 'warn'); continue; }
        const b64 = await new Promise(res => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsDataURL(f); });
        const rr = await PRO.data.casePhoto(c0.id, f.name, b64);
        toast(rr.ok ? '照片已加：' + f.name : (rr.msg || '照片上传失败'), rr.ok ? 'ok' : 'warn');
      }
      const rr2 = await PRO.data.caseGet(c0.id);
      if (rr2.ok) openCaseForm(rr2.case);
    };
  }

  async function showSet() {
    S.view = 'set';
    $('listView').style.display = 'none'; $('batchView').style.display = 'none';
    $('detailView').style.display = 'none'; $('faultView').style.display = 'none'; $('caseView').style.display = 'none';
    $('setView').style.display = 'block';
    renderNav();
    if (!S.set.st) {
      try { S.set.st = await PRO.data.updStatus(); } catch (e) { S.set.msg = '读取版本信息失败：' + e.message; }
      if (S.set.st && S.set.st.app_ver) { const vt = $('verTag'); if (vt) vt.textContent = 'v' + S.set.st.app_ver; }
    }
    renderSet();
    // 支持 ?upd=check#set 直接打开并自动检查（方便收藏、开会演示）
    try {
      if (new URLSearchParams(location.search).get('upd') === 'check' && !S.set.chk && !S.set.busy) {
        setBusy(async () => {
          S.set.chk = await PRO.data.updCheck();
          S.set.msg = S.set.chk.ok ? '' : (S.set.chk.msg || '检查失败');
        }, '正在连更新源…');
      }
    } catch (e) {}
  }

  async function setBusy(fn, label) {
    if (S.set.busy) return;
    S.set.busy = true; S.set.msg = label || '处理中…'; renderSet();
    try { await fn(); } catch (e) { S.set.msg = '出错：' + e.message; }
    S.set.busy = false; renderSet(); renderNav();
  }

  function renderSet() {
    const st = S.set.st || {};
    const c = S.set.chk;
    const lv = (st.local || {}).app_ver || '—';
    const rowsHtml = c && c.ok ? (c.diff.length ? c.diff.map(r => `
      <tr><td>${esc(r.path)}${r.local_edited ? ' <span class="ws miss" title="这个文件你在本地改过，更新会覆盖它">手改</span>' : ''}</td>
        <td class="mut">${tierName(r.tier)}</td><td class="mut">${kb(r.size)}</td>
        <td>${r.state === '新增' ? '<span class="ok">新增</span>' : '<span class="ws miss">待更新</span>'}</td></tr>`).join('')
      : `<tr><td colspan="4" class="empty">本地已是最新，没有文件需要更新</td></tr>`) : '';
    const logs = (st.logs || []);
    const baks = (st.backups || []);
    const loc = st.local || {};
    const canApply = !!(c && c.ok && (c.n_diff || (c.remote_ver && c.remote_ver !== c.local_ver)));
    // 服务端已是新版、你看到的还是旧页面（浏览器留了旧标签页）→ 直接给刷新入口
    const stale = !!lv && lv !== '—' && lv !== PAGE_VER;

    $('setView').innerHTML = `
    <div class="tools">
      <div class="count">当前版本 <b>v${esc(lv)}</b> · 库结构 <b>${esc(loc.schema || '—')}</b> · 可更新文件 <b>${st.n_files || '—'}</b> 个
        ${loc.at ? ` · 上次更新 <b>${esc(loc.at)}</b>${loc.from ? `（v${esc(loc.from)} → v${esc(loc.app_ver)}）` : ''}` : ''}</div>
      <button class="btn" id="pgReload" title="重新向本地服务要一次页面，换成最新界面">刷新页面</button>
      <button class="btn pri" id="updCheck" ${S.set.busy ? 'disabled' : ''}>检查更新</button>
      <button class="btn" id="updApply" ${(!canApply || S.set.busy) ? 'disabled' : ''}>${canApply
        ? (c.n_diff ? '更新到 v' + esc(c.remote_ver) : '对齐版本记录到 v' + esc(c.remote_ver)) : '更新到最新'}</button>
    </div>
    ${stale ? `<div class="panelmsg"><b>你这个标签页还是旧界面（页面代码 v${esc(PAGE_VER)}，服务已是 v${esc(lv)}）</b>
      <div class="mut">文件已经换好了，点右上「刷新页面」就能看到新版；也可以直接按 Ctrl+F5。</div></div>` : ''}
    ${S.set.msg ? `<div class="panelmsg"><b>${esc(S.set.msg)}</b></div>` : ''}

    <div class="card" style="padding:14px 16px;margin-bottom:12px">
      <div class="sect" style="margin-top:0">批量维护（不常用，放这里避免误触）</div>
      <div class="mut">多字段同屏改一列车；只改选中的格，改完可整批撤销。进页面后点左上「设备」或下面的按钮回来。</div>
      <div style="margin-top:8px"><button class="btn" id="goBatch">打开批量维护
        ${[...Object.values(S.pending)].filter(x => x > 0).length ? `（还有 ${[...Object.values(S.pending)].filter(x => x > 0).length} 台有缺项）` : ''}</button></div>
    </div>

    <div class="card" style="padding:14px 16px;margin-bottom:12px">
      <div class="sect" style="margin-top:0">更新源（manifest.json 的地址）</div>
      <div style="display:flex;gap:8px;align-items:center">
        <input id="updUrl" style="flex:1" value="${esc(st.url || '')}" placeholder="https://raw.githubusercontent.com/账号/仓库/分支/pro/manifest.json">
        <button class="btn" id="updUrlSave" ${S.set.busy ? 'disabled' : ''}>保存地址</button>
        <button class="btn" id="updUrlReset" ${S.set.busy ? 'disabled' : ''}>恢复默认</button>
      </div>
      <div class="mut" style="margin-top:6px">只在换仓库/换分支时才需要改。仓库里的 pro/ 目录由发布脚本生成，只放代码不放数据。
        默认一次查三个源（jsDelivr / GitHub raw / api.github.com）、取版本号最高的那份：jsDelivr 与 raw 的 CDN
        会缓存旧清单，api 那条不走缓存，所以新发的版本总能被看到。</div>
    </div>

    ${c ? (c.ok ? `
    <div class="card" style="padding:14px 16px;margin-bottom:12px">
      <div class="sect" style="margin-top:0">远端最新：v${esc(c.remote_ver)} · ${esc((c.at || '').slice(0, 16))}
        ${c.up_to_date ? '<span class="ok">✓ 已是最新</span>' : ''}</div>
      ${c.notes ? `<div class="dict-note">本次说明：${esc(c.notes)}</div>` : ''}
      <div class="kv fkv" style="margin-top:8px">
        <div class="row"><div class="k">本地版本</div><div class="v">v${esc(c.local_ver)}</div></div>
        <div class="row"><div class="k">待更新文件</div><div class="v"><b>${c.n_diff}</b> 个${c.up_to_date ? '（已是最新）' : ''}</div></div>
        <div class="row"><div class="k">生效方式</div><div class="v">${c.n_diff ? (c.needs_restart ? '需重启服务（工具内自动重启）' : '刷新页面即生效') : '无需重启（没有文件要换）'}</div></div>
        <div class="row"><div class="k">库结构</div><div class="v">${c.schema_up ? '<b>要升级</b>：更新前自动备份库，重启后迁移' : '不需要改库'}</div></div>
      </div>
      ${(c.edited || []).length ? `<div class="panelmsg"><b>注意：${c.edited.length} 个文件你在本地改过，更新会覆盖</b>
        <div class="mut">${esc(c.edited.join('、'))}</div></div>` : ''}
      ${(c.history || []).length > 1 ? `<details class="updhis"><summary>历次版本说明（${(c.history || []).length} 条，来自 git 提交）</summary>
        ${(c.history || []).map(h => `<div class="hisrow"><b>v${esc(h.ver)}</b> <span class="mut">${esc(h.at || '')}</span>
          <div class="mut">${esc(h.notes || '')}</div></div>`).join('')}</details>` : ''}
    </div>
    <div class="card">
      <table><thead><tr><th>文件</th><th style="width:80px">档</th><th style="width:96px">大小</th><th style="width:96px">状态</th></tr></thead>
      <tbody>${rowsHtml}</tbody></table>
    </div>` : `<div class="card"><div class="empty">${esc(c.msg || '检查失败')}</div></div>`) : ''}

    <div class="card" style="padding:14px 16px;margin-top:12px">
      <div class="sect" style="margin-top:0">离线包更新（现场没网时用）</div>
      <div style="display:flex;gap:8px;align-items:center">
        <input type="file" id="zipFile" accept=".zip">
        <span class="mut">选发布脚本生成的 PRO_更新_vX.zip，同样只换代码、不碰库</span>
      </div>
    </div>

    <div class="card" style="padding:14px 16px;margin-top:12px">
      <div class="sect" style="margin-top:0">代码回滚（换版前旧代码都在 _code_bak 里）</div>
      ${baks.length ? `<div style="display:flex;gap:8px;align-items:center">
        <select id="bakSel">${baks.map(b => `<option value="${esc(b.name)}">${esc(b.name)} · v${esc(b.app_ver || '')} · ${b.n} 个文件</option>`).join('')}</select>
        <button class="btn" id="updRollback" ${S.set.busy ? 'disabled' : ''}>回滚到这一版</button>
      </div>` : '<div class="mut">还没在工具内更新过，没有可回滚的版本。手动换过代码的话，_code_bak 里放的东西也能用。</div>'}
    </div>

    <div class="card" style="margin-top:12px">
      <div class="sect" style="margin:14px 16px 6px;padding:0">更新记录</div>
      <table><thead><tr><th style="width:150px">时间(Lima)</th><th style="width:120px">版本</th>
        <th style="width:70px">文件</th><th style="width:120px">来源</th><th>说明</th></tr></thead>
      <tbody>${logs.length ? logs.map(l => `<tr><td class="mut">${esc(l.ts || '')}</td>
        <td>v${esc(l.ver_from || '')} → <b>v${esc(l.ver_to || '')}</b></td>
        <td>${l.n_files || 0}</td><td class="mut">${esc(l.src || '')}${l.db_backup ? ' · 备份' + esc(l.db_backup) : ''}</td>
        <td class="mut">${esc(l.note || '')}</td></tr>`).join('') : '<tr><td colspan="5" class="empty">还没有更新记录</td></tr>'}</tbody></table>
    </div>`;

    const ck = $('updCheck');
    const pg = $('pgReload');
    if (pg) pg.onclick = () => { location.href = location.pathname + '#set'; location.reload(); };
    const gb = $('goBatch');
    if (gb) gb.onclick = () => showBatch();
    if (ck) ck.onclick = () => setBusy(async () => {
      S.set.chk = await PRO.data.updCheck();
      S.set.msg = S.set.chk.ok ? '' : (S.set.chk.msg || '检查失败');
    }, '正在连更新源…');
    const ap = $('updApply');
    if (ap) ap.onclick = doApply;
    const su = $('updUrlSave');
    if (su) su.onclick = () => setBusy(async () => {
      const r = await PRO.data.updCfg($('updUrl').value.trim());
      S.set.msg = r.ok ? '更新源已保存：' + r.url : (r.msg || '保存失败');
      S.set.st = await PRO.data.updStatus();
    }, '正在保存更新源…');
    const rs = $('updUrlReset');
    if (rs) rs.onclick = () => setBusy(async () => {
      const r = await PRO.data.updCfg('');
      S.set.msg = r.ok ? '已恢复默认（多源）：' + r.url : (r.msg || '恢复失败');
      S.set.st = await PRO.data.updStatus();
    }, '正在恢复默认更新源…');
    const rb = $('updRollback');
    if (rb) rb.onclick = () => doRollback();
    const zf = $('zipFile');
    if (zf) zf.onchange = e => { const f = e.target.files[0]; if (f) doZip(f); };
  }

  async function doApply() {
    const c = S.set.chk;
    if (!c || !c.ok) return;
    if (!c.n_diff && c.remote_ver === c.local_ver) return;
    let w = c.n_diff ? `将更新 ${c.n_diff} 个文件到 v${c.remote_ver}。`
      : `文件已一致，只把版本记录对齐到 v${c.remote_ver}（不改任何文件）。`;
    if (c.schema_up) w += '\n库结构会升级：更新前先备份数据库，重启后自动迁移。';
    if ((c.edited || []).length) w += `\n\n注意：这些文件你在本地改过，更新会覆盖它们：\n${c.edited.join('、')}`;
    if (!confirm(w + '\n\n继续？')) return;
    await setBusy(async () => {
      const r = await PRO.data.updApply();
      if (!r.ok) { S.set.msg = r.msg || '更新失败'; return; }
      S.set.msg = r.ver_synced ? `版本记录已对齐到 v${r.to_ver}（文件没有变化）`
        : `已更新 ${r.n} 个文件 → v${r.to_ver}；旧代码备份在 _code_bak\\${r.backup}` + (r.db_backup ? `；库已备份 ${r.db_backup}` : '');
      S.set.chk = null; S.set.st = null;
      if (r.failed && r.failed.length) S.set.msg += `（有 ${r.failed.length} 个文件没更新成功）`;
      if (r.need_restart) setTimeout(restartNow, 600);
      else if (!r.failed || !r.failed.length) {
        // 不用重启的更新：直接换页面，省得你以为没生效
        setTimeout(() => { location.href = location.pathname + '#set'; location.reload(); }, 1500);
      }
    }, '正在下载并替换文件…');
  }

  async function doRollback() {
    const sel = $('bakSel');
    const name = sel ? sel.value : '';
    if (!name) return;
    if (!confirm('把代码回滚到 ' + name + '？\n数据库不会跟着回滚（数据只往前走，库有单独备份）。')) return;
    await setBusy(async () => {
      const r = await PRO.data.updRollback(name);
      S.set.msg = r.ok ? `代码已回滚到 v${r.to_ver}（${r.n} 个文件），马上重启` : (r.msg || '回滚失败');
      S.set.st = null; S.set.chk = null;
      if (r.ok) setTimeout(restartNow, 600);
    }, '正在回滚…');
  }

  async function doZip(f) {
    if (!confirm('用这个离线包更新？\n' + f.name + '\n同样只换代码、不碰库。')) return;
    await setBusy(async () => {
      const b64 = await new Promise((res, rej) => {
        const fr = new FileReader();
        fr.onload = () => res(String(fr.result).split(',')[1] || '');
        fr.onerror = () => rej(new Error('读文件失败'));
        fr.readAsDataURL(f);
      });
      const r = await PRO.data.updZip(f.name, b64);
      if (!r.ok) { S.set.msg = r.msg || '离线包更新失败'; return; }
      S.set.msg = `离线包已应用：${r.n} 个文件 → v${r.to_ver}` + (r.db_backup ? `；库已备份 ${r.db_backup}` : '');
      S.set.st = null; S.set.chk = null;
      if (r.need_restart) setTimeout(restartNow, 600);
    }, '正在应用离线包…');
  }

  async function restartNow() {
    S.set.msg = '服务正在重启，两秒后页面自动刷新…'; renderSet();
    try { await PRO.data.updRestart(); } catch (e) {}
    setTimeout(() => { location.href = location.pathname + '#set'; location.reload(); }, 3200);
  }

  function renderFoot() {
    const st = S.stats || {};
    const line = PRO.data.writable
      ? `人工填写 ${st.manual != null ? st.manual : '–'} 处 · 日志 ${st.log != null ? st.log : '–'} 条 · 库 ${st.db_size != null ? st.db_size + ' MB' : '–'} · 最近改动 ${st.last || '无'}`
      : '只读快照：双击 启动.bat 才能改';
    const sl = $('statline');
    if (sl) sl.textContent = line;
    $('foot').innerHTML = `<span>车辆 ${S.veh.length} 台 · 数据源：${esc(PRO.source)}</span>
      <span>${esc(line)}</span><span>界面中文，西语预留</span>`;
  }

  let firstLoad = true;
  async function reload() {
    const d = await PRO.data.list();
    S.veh = d.veh; S.pending = d.pending || {};
    S._ic = null;
    S.meta = Object.assign(S.meta || {}, d.meta || {});
    if (firstLoad) {
      S.dict = await PRO.data.dict();
      const projs = (S.dict.proj || []);
      $('fProj').innerHTML = '<option value="">全部项目</option>' + projs.map(p => `<option>${esc(p)}</option>`).join('');
      const pls = [...new Set(S.veh.map(v => v.f.pl).filter(Boolean))];
      $('fPl').innerHTML = '<option value="">全部产品线</option>' + pls.map(p => `<option>${esc(p)}</option>`).join('');
      firstLoad = false;
    }
    {
      // 保修状态筛选项按「按日期派生」口径重建，保证和列表显示一致
      const wsts = [...new Set(S.veh.map(v => v.wstc || v.f.wst).filter(Boolean))];
      const nEmpty = S.veh.filter(v => !(v.wstc || v.f.wst)).length;
      const cur = $('fWs').value;
      $('fWs').innerHTML = '<option value="">全部保修状态</option>' + wsts.map(p => `<option>${esc(p)}</option>`).join('')
        + (nEmpty ? `<option value="__empty">未填（${nEmpty} 台）</option>` : '');
      if (cur) $('fWs').value = cur;
    }
    if (PRO.data.writable) { try { S.stats = await PRO.data.stats(); } catch (e) {} }
    $('cnt').textContent = filtered().length;
    const mb = $('mode');
    if (mb) { mb.textContent = PRO.data.writable ? '已连库 · 可修改' : '只读快照'; mb.className = 'mode' + (PRO.data.writable ? ' live' : ''); }
    renderFoot();
  }

  async function boot() {
    if (PRO.applyI18n) PRO.applyI18n(document);
    // 支持带条件打开：?set=码源&grp=码段块&ctrl=控制器&q=关键词&code=故障码（便于收藏/发链接）
    try {
      const sp = new URLSearchParams(location.search);
      if (sp.get('set')) S.f.set = sp.get('set');
      if (sp.get('grp')) { S.f.grp = sp.get('grp'); S.f.gk = sp.get('gk') || 'sheet'; }
      if (sp.get('sub')) S.f.sub = sp.get('sub');
      if (sp.get('ctrl')) S.f.ctrl = sp.get('ctrl');
      if (sp.get('q')) S.f.q = sp.get('q');
      if (sp.get('code')) S.f.pickCode = sp.get('code');
    } catch (e) {}
    renderNav();
    try { await reload(); } catch (e) {
      $('tb').innerHTML = `<tr><td colspan="9" class="empty">${esc(e.message)}</td></tr>`; return;
    }
    renderNav();
    if (location.hash === '#batch') { showBatch(); }
    else if (location.hash === '#fault') { showFault(); }
    else if (location.hash === '#set') { showSet(); }
    else if (location.hash === '#case') { showCase(); }
    else if (location.hash.startsWith('#case=')) {
      const cid = location.hash.slice(6);
      await showCase();
      if (cid === 'new') openCaseForm(null); else openCase(cid);
    }
    else { renderList(); }
    try {
      const s = await PRO.data.updStatus();
      if (s && s.app_ver) { const vt = $('verTag'); if (vt) vt.textContent = 'v' + s.app_ver; S.set.st = s; renderNav(); }
    } catch (e) {}
    try { S.f.meta = await PRO.data.fcMeta(''); renderNav(); } catch (e) {}
    try { S.c.meta = await PRO.data.caseMeta(); renderNav(); } catch (e) {}
    $('tb').addEventListener('click', e => { const tr = e.target.closest('.vrow'); if (tr) openDetail(tr.dataset.sid); });
    $('q').addEventListener('input', e => { S.q = e.target.value; renderList(); });
    $('fProj').addEventListener('change', e => { S.proj = e.target.value; renderList(); });
    $('fPl').addEventListener('change', e => { S.pl = e.target.value; renderList(); });
    $('fWs').addEventListener('change', e => { S.ws = e.target.value; renderList(); });
    $('fMiss').addEventListener('change', e => { S.onlyMiss = e.target.checked; renderList(); });
    $('btnReset').addEventListener('click', () => {
      S.q = S.proj = S.pl = S.ws = ''; S.onlyMiss = false;
      $('q').value = ''; $('fProj').value = ''; $('fPl').value = ''; $('fWs').value = ''; $('fMiss').checked = false;
      renderList();
    });
    $('btnExp').addEventListener('click', exportCsv);
  }

  document.addEventListener('DOMContentLoaded', boot);
})();

