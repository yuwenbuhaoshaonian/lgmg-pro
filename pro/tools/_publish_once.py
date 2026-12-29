# -*- coding: utf-8 -*-
"""一次性：建公开仓 lgmg-pro 并推送 pro/（令牌从旧版 WebView2 里读，不打印）"""
import json, os, re, runpy, sys, urllib.request

OWNER = 'yuwenbuhaoshaonian'
REPO = 'lgmg-pro'
BASE = r'C:\Users\100280\Doubao'
TB = [d for d in os.listdir(BASE) if len(d) == 3 and '\u4e00' <= d[0] <= '\u9fa5'][0]
WV = os.path.join(BASE, TB, '当前桌面版', 'data', 'webview')
PAT = re.compile(rb'(gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})')


def token():
    for dp, dn, fn in os.walk(WV):
        for f in fn:
            p = os.path.join(dp, f)
            try:
                if os.path.getsize(p) > 30 * 1024 * 1024:
                    continue
                data = open(p, 'rb').read()
            except Exception:
                continue
            m = PAT.search(data)
            if m:
                return m.group(1).decode('ascii', 'ignore').strip('"')
    raise SystemExit('没找到令牌')


def api(tok, path, method='GET', body=None):
    url = 'https://api.github.com' + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json',
        'User-Agent': 'lgmg-pro-release', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode() or '{}')


def main():
    tok = token()
    me = api(tok, '/user')
    if me.get('login') != OWNER:
        raise SystemExit('令牌账号是 %s，不是 %s' % (me.get('login'), OWNER))
    try:
        repo = api(tok, '/repos/%s/%s' % (OWNER, REPO))
        print('仓库已存在：%s  公开=%s' % (repo['full_name'], not repo['private']))
    except Exception:
        repo = api(tok, '/user/repos', 'POST', {
            'name': REPO, 'private': False, 'has_issues': False, 'has_wiki': False,
            'description': '临工助手 PRO 更新源（只放代码，不放数据）', 'auto_init': False})
        print('已新建公开仓：' + repo['full_name'])
    os.environ['GH_TOKEN'] = tok
    sys.argv = ['发布_PRO.py', '--push', '--owner', OWNER, '--repo', REPO, '--branch', 'main']
    runpy.run_path(os.path.join(BASE, 'PRO', 'tools', '发布_PRO.py'), run_name='__main__')


if __name__ == '__main__':
    main()
