/* 文案层：界面文字集中在这里，壳里不写死中文。
   西语（es）只留键位，本期不填，切换按钮先灰。 */
(function () {
  const zh = {
    app: '助手 PRO · 设备管理',
    export: '导出当前列表',
    nav_device: '设备', nav_case: '案例', nav_fault: '故障码', nav_doc: '资料', nav_set: '设置',
    nav_off: '未启用',
    search_ph: '搜 VIN / 自编码 / 机型 / 项目 / 客户',
    f_proj: '全部项目', f_pl: '全部产品线', f_ws: '全部保修状态', reset: '清空',
    unit: '台', loading: '正在加载数据…', no_result: '没有符合条件的设备',
    back: '← 返回设备列表', copy_vin: '复制 VIN', copied: '已复制',
    tab_overview: '概览', tab_proj: '项目履历', tab_sw: '软件版本', tab_pa: '配件清单',
    k_code: '自编码', k_vin: 'VIN', k_model: '机型', k_pl: '产品线', k_cfg: '配置号', k_order: '订货号',
    k_proj: '项目', k_org: '客户', k_site: '服务网点', k_country: '国家', k_region: '区域',
    k_wst: '保修状态', k_wm: '保修期(月)', k_wh: '质保工作量(H)',
    k_dws: '起保日期', k_dwe: '整车出保日期', k_dwl: '最后出保日期',
    k_dbuy: '购车日期', k_darr: '到货日期', k_dasm: '装配日期', k_dleave: '离港日期', k_dship: '发货时间',
    k_rm: '备注', k_sid: '系统ID',
    nf: '未填', lin: '临', tag_cur: '当前',
    pa_search_ph: '搜配件编码 / 名称 / 唯一件编号'
  };
  const es = {}; // 预留：ES 切换时用，键名与 zh 一一对应
  const lang = 'zh';
  const dict = lang === 'zh' ? zh : Object.assign({}, zh, es);
  window.PRO = window.PRO || {};
  window.PRO.t = k => (dict[k] != null ? dict[k] : k);
  window.PRO.i18n = { lang, zh: Object.keys(zh), es: Object.keys(es) };
  window.PRO.applyI18n = root => {
    (root || document).querySelectorAll('[data-i18n]').forEach(el => {
      el.textContent = window.PRO.t(el.dataset.i18n);
    });
  };
})();
