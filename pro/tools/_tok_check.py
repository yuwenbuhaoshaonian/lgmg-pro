# -*- coding: utf-8 -*-
"""从旧版 WebView2 的 localStorage 里取 GitHub 令牌，只验证身份，不打印令牌本身"""
import os, re, sys, json, urllib.request, glob

base = r'C:\Users\100280\Doubao'
tb = [d for d in os.listdir(base) if len(d) == 3 and '\u4e00' <= d[0] <= '\u9fa5'][0]
wv = os.path.join(base, tb, '\u5f53\u524d\u684c\u9762\u7248'.encode('unicode_escape').decode()) if False else os.path.join(base, tb, '当前桌面版')
roots = [os.path.join(wv, 'data', 'webview')]

pat = re.compile(rb'(gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})')
found = {}
for r in roots:
    for dp, dn, fn in os.walk(r):
        for f in fn:
            p = os.path.join(dp, f)
            try:
                if os.path.getsize(p) > 30 * 1024 * 1024:
                    continue
                data = open(p, 'rb').read()
            except Exception:
                continue
            for m in pat.finditer(data):
                t = m.group(1).decode('ascii', 'ignore').strip('"')
                found[t[:12] + '...' + t[-4:]] = t

print('找到 %d 个候选令牌' % len(found))
for label, tok in found.items():
    req = urllib.request.Request('https://api.github.com/user', headers={
        'Authorization': 'Bearer ' + tok, 'User-Agent': 'lgmg-check', 'Accept': 'application/vnd.github+json'})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            me = json.loads(r.read().decode())
            scopes = r.headers.get('x-oauth-scopes', '')
        print('  可用：账号 %s  类型 %s  scopes=%s  指纹 %s' % (me.get('login'), me.get('type'), scopes or '(fine-grained)', label))
    except Exception as e:
        print('  不可用：%s  指纹 %s' % (e, label))
