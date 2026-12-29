# -*- coding: utf-8 -*-
r"""临工助手 PRO · 发布脚本（生成可提交到 git 的更新源，或直接打包成离线 zip）

用法（在 PRO 目录下）：
  runtime\python.exe tools\发布_PRO.py                     # 生成 发布\pro\ 镜像（默认版本取 server.py 里的 APP_VER）
  runtime\python.exe tools\发布_PRO.py --ver 0.9.2 --notes "故障码：加部位筛选合计"
  runtime\python.exe tools\发布_PRO.py --zip               # 顺手打成 PRO_更新_v0.9.2.zip（离线包，设置页可直接选）
  runtime\python.exe tools\发布_PRO.py --push              # 需要环境变量 GH_TOKEN（新账号 yuwenbuhaoshaonian 的令牌）

发布源结构（放进公开仓的 pro/ 目录即可，客户端读 pro/manifest.json）：
  pro/manifest.json
  pro/server.py
  pro/web/...  pro/tools/...  说明.txt 启动.bat 备份.bat

只发代码，绝不含：db\  runtime\  源数据\  截图\  _code_bak\  web\data\  。数据永远不上仓。
"""
import argparse, hashlib, json, os, re, shutil, sys, zipfile, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, '发布')
FIXED = ('server.py', '说明.txt', '启动.bat', '备份.bat')


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()


def allow(p):
    p = p.replace('\\', '/').strip('/')
    if p in FIXED:
        return True
    if p.startswith('web/') and not p.startswith('web/data/'):
        return True
    if p.startswith('tools/') and p.endswith('.py') and not os.path.basename(p).startswith('_'):
        return True
    return False


def scan():
    out = list(FIXED)
    skip = os.path.join(ROOT, 'web', 'data')
    for sub in ('web', 'tools'):
        for dp, dn, fn in os.walk(os.path.join(ROOT, sub)):
            if dp == skip or dp.startswith(skip + os.sep):
                continue
            for f in fn:
                rp = os.path.relpath(os.path.join(dp, f), ROOT).replace('\\', '/')
                if allow(rp):
                    out.append(rp)
    return sorted(set(out))


def read_consts():
    src = open(os.path.join(ROOT, 'server.py'), encoding='utf-8').read()
    ver = re.search(r"^APP_VER\s*=\s*'([^']+)'", src, re.M)
    schema = re.search(r"^DB_SCHEMA\s*=\s*(\d+)", src, re.M)
    return (ver.group(1) if ver else '0.0.0'), int(schema.group(1)) if schema else 0


def tier_of(p):
    if p.endswith('.py'):
        return 'code'
    if p.startswith('web/'):
        return 'ui'
    return 'doc'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ver', default='')
    ap.add_argument('--notes', default='')
    ap.add_argument('--schema', type=int, default=0)
    ap.add_argument('--zip', action='store_true')
    ap.add_argument('--push', action='store_true')
    ap.add_argument('--owner', default='yuwenbuhaoshaonian')
    ap.add_argument('--repo', default='lgmg-pro')
    ap.add_argument('--branch', default='main')
    a = ap.parse_args()

    app_ver, schema = read_consts()
    ver = a.ver or app_ver
    if a.schema:
        schema = a.schema
    notes = a.notes or 'v%s' % ver

    pro = os.path.join(OUT, 'pro')
    if os.path.isdir(pro):
        shutil.rmtree(pro)
    os.makedirs(pro)
    files = []
    for rp in scan():
        src = os.path.join(ROOT, rp.replace('/', os.sep))
        dst = os.path.join(pro, rp.replace('/', os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        files.append({'path': rp, 'sha256': sha(dst), 'size': os.path.getsize(dst), 'tier': tier_of(rp)})

    # 历史说明：每次发版往 history 里追加一条，客户端设置页能看到历次改了什么
    hist = []
    hp = os.path.join(OUT, 'history.json')
    if os.path.exists(hp):
        try:
            hist = json.load(open(hp, encoding='utf-8'))
        except Exception:
            hist = []
    at = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))).strftime('%Y-%m-%d %H:%M')
    hist = [h for h in hist if h.get('ver') != ver]
    hist.insert(0, {'ver': ver, 'at': at, 'notes': notes})
    hist = hist[:30]
    json.dump(hist, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    m = {'format': 'lgmg.pro.update', 'formatVersion': 1, 'channel': 'pro',
         'version': ver, 'at': at, 'notes': notes, 'schema': schema,
         'needs_restart': any(f['tier'] == 'code' for f in files),
         'files': files, 'history': hist}
    mp = os.path.join(pro, 'manifest.json')
    json.dump(m, open(mp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print('版本 %s · 库结构 %d · 文件 %d 个 · 合计 %.1f KB'
          % (ver, schema, len(files), sum(f['size'] for f in files) / 1024.0))
    for f in files:
        print('  %-28s %-5s %8d B' % (f['path'], f['tier'], f['size']))
    print('清单：' + mp)

    if a.zip:
        zp = os.path.join(OUT, 'PRO_更新_v%s.zip' % ver)
        with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
            for f in files:
                z.write(os.path.join(pro, f['path'].replace('/', os.sep)), 'pro/' + f['path'])
            z.write(mp, 'pro/manifest.json')
        print('离线包：' + zp + '（%.1f KB）' % (os.path.getsize(zp) / 1024.0))

    print('\n提交到 git（只含代码，不含数据）：把 发布\\pro\\ 整个目录按原路径提交到公开仓的 pro/ 下')
    print('  仓地址示例：https://github.com/%s/%s   分支 %s' % (a.owner, a.repo, a.branch))
    print('  客户端更新源：https://raw.githubusercontent.com/%s/%s/%s/pro/manifest.json' % (a.owner, a.repo, a.branch))

    if a.push:
        tok = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
        if not tok:
            print('\n没找到 GH_TOKEN / GITHUB_TOKEN，跳过推送。设置好令牌再跑 --push')
            return
        push(tok, a.owner, a.repo, a.branch, pro, files, m)


def push(tok, owner, repo, branch, pro, files, manifest):
    import base64 as b64
    import urllib.request
    import urllib.parse

    def api(path, method='GET', body=None):
        url = 'https://api.github.com/repos/%s/%s%s' % (owner, repo, path)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json',
            'User-Agent': 'lgmg-pro-release', 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode() or '{}')

    targets = [(f['path'], os.path.join(pro, f['path'].replace('/', os.sep))) for f in files]
    targets.append(('manifest.json', os.path.join(pro, 'manifest.json')))
    ok = 0
    for rel, local in targets:
        remote = 'pro/' + rel
        content = b64.b64encode(open(local, 'rb').read()).decode()
        body = {'message': 'PRO %s: %s' % (manifest['version'], rel), 'content': content, 'branch': branch}
        try:
            cur = api('/contents/' + urllib.parse.quote(remote) + '?ref=' + branch)
            body['sha'] = cur['sha']
        except Exception:
            pass
        try:
            api('/contents/' + urllib.parse.quote(remote), 'PUT', body)
            ok += 1
            print('  已推 ' + remote)
        except Exception as e:
            print('  推送失败 %s：%s' % (remote, e))
    print('推送完成 %d/%d' % (ok, len(targets)))


if __name__ == '__main__':
    main()
