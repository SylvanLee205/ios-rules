#!/usr/bin/env python3
"""Loon 规则 / 插件 / 图标自托管维护脚本。

目标仓库：SylvanLee205/ios-rules 的 my-rules 分支（GitHub Pages 固定直链发布）。
用法示例：
  python3 maintain.py backup-plugins     # 归档 Mac 当前 [Plugin] 全部插件原文并推送
  python3 maintain.py sync-rules        # 镜像 Mac 当前外部 [Remote Rule] 到 collected/rules/
  python3 maintain.py sync-icons        # 镜像 Mac 当前配置 img-url 图标到 icons-used/
  python3 maintain.py push-custom /path/to/my.list my.list
  python3 maintain.py sync-forks        # 同步已有 Fork 上游更新（含 ios-rules main -> my-rules）
  python3 maintain.py fork-remaining    # GitHub 频率冷却解除后慢速补 Fork 剩余上游仓库
  python3 maintain.py all-local         # 依次执行 backup-plugins + sync-rules + sync-icons
"""
import os
import re
import sys
import json
import glob
import time
import shutil
import hashlib
import subprocess
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, 'ios-rules-work')
REPO = 'SylvanLee205/ios-rules'
BRANCH = 'my-rules'
PAGES = f'https://sylvanlee205.github.io/{REPO.split("/")[1]}'
LOON_UA = 'Loon/680 CFNetwork/1568.100.1 Darwin/24.0.0'
LCF_DIR = '/Library/Application Support/com.loon.Loon/config'
CACHE_DIR = '/Library/Application Support/com.loon.Loon/remotePlugin'
CRED_HELPER = '!f() { echo username=x-access-token; echo password=$(gh auth token); }; f'


def run(cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f'command failed: {" ".join(cmd)}\n{r.stderr.strip()}')
    return r


def gh_api(method, endpoint, payload=None):
    args = ['gh', 'api', '-X', method, endpoint]
    data = None
    if payload is not None:
        args += ['--input', '-']
        data = json.dumps(payload).encode('utf-8')
    r = subprocess.run(args, input=data, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f'gh api {method} {endpoint}: {r.stderr.decode("utf-8", "ignore")[:300]}')
    out = r.stdout.decode('utf-8').strip()
    return json.loads(out) if out else {}


def git(*args, check=True):
    return run(['git', *args], cwd=WORK, check=check)


def ensure_work():
    if not os.path.isdir(os.path.join(WORK, '.git')):
        os.makedirs(HERE, exist_ok=True)
        run(['git', '-c', f'credential.helper={CRED_HELPER}', 'clone', '--branch', BRANCH,
             '--single-branch', f'https://github.com/{REPO}.git', WORK])
    git('config', 'credential.helper', CRED_HELPER)
    git('fetch', 'origin', BRANCH)
    git('checkout', BRANCH)
    git('pull', '--ff-only', 'origin', BRANCH)


def commit_push(message):
    git('add', '-A')
    st = git('status', '--porcelain').stdout.strip()
    if not st:
        print('没有变更，跳过提交。')
        return False
    git('-c', 'user.name=SylvanLee205', '-c', 'user.email=SylvanLee205@users.noreply.github.com',
        'commit', '-m', message)
    git('push', 'origin', BRANCH)
    print('已推送到 my-rules:', message)
    return True


def active_lcf():
    files = glob.glob(os.path.join(LCF_DIR, '*_Latest.lcf'))
    if not files:
        files = [p for p in glob.glob(os.path.join(LCF_DIR, '*.lcf')) if not p.endswith('default.lcf')]
    if not files:
        raise FileNotFoundError('找不到 Mac Loon 生效 .lcf 配置')
    return max(files, key=os.path.getmtime)


def parse_section(text, name):
    lines, cur = [], None
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith('[') and s.endswith(']'):
            if cur == name:
                break
            cur = s[1:-1]
            continue
        if cur == name and s and not s.startswith('#') and not s.startswith('//'):
            lines.append(s)
    return lines


def curl_get(url, max_bytes=16 * 1024 * 1024):
    last_err = ''
    for ua in (LOON_UA, 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'):
        r = subprocess.run(['curl', '--noproxy', '*', '-fL', '-sS', '-A', ua, '--max-time', '30', url],
                           capture_output=True)
        if r.returncode == 0 and 0 < len(r.stdout) <= max_bytes:
            return r.stdout
        last_err = r.stderr.decode('utf-8', 'ignore').strip()[:120]
    # GitHub raw 偶发 Fastly 503 时走 api.github.com（Contents API）兜底
    try:
        owner = repo = branch = path = None
        if url.startswith('https://raw.githubusercontent.com/'):
            parts = url.split('raw.githubusercontent.com/')[1].split('/')
            owner, repo, branch, path = parts[0], parts[1], parts[2], '/'.join(parts[3:])
        elif 'github.com/' in url and '/raw/' in url:
            tail = url.split('github.com/')[1]
            owner, repo = tail.split('/')[:2]
            rest = tail.split('/raw/')[1].split('/')
            branch, path = rest[0], '/'.join(rest[1:])
        if owner:
            import base64
            enc = urllib.parse.quote(path, safe='/')
            obj = gh_api('GET', f'repos/{owner}/{repo}/contents/{enc}?ref={branch}')
            data = base64.b64decode(obj['content'])
            if 0 < len(data) <= max_bytes:
                return data
    except Exception as e:
        last_err += f' | api fallback: {e}'
    raise RuntimeError(f'下载失败: {url} ({last_err})')


def safe_name(s):
    s = re.sub(r'[^A-Za-z0-9._()-]+', '_', s)
    return s[:120].strip('_') or hashlib.md5(s.encode()).hexdigest()[:8]


def cmd_backup_plugins():
    ensure_work()
    txt = open(active_lcf(), encoding='utf-8').read()
    lines = parse_section(txt, 'Plugin')
    entries = []
    pdir = os.path.join(WORK, 'plugins')
    # 清理旧编号文件避免残留
    for old in glob.glob(os.path.join(pdir, '*-*')):
        if os.path.isfile(old) and re.match(r'^\d+-', os.path.basename(old)):
            os.remove(old)
    manifest = []
    for idx, line in enumerate(lines, 1):
        url = line.split(',')[0].strip()
        m = re.search(r'enabled\s*=\s*(\w+)', line)
        enabled = m.group(1) if m else 'true'
        local_cache = os.path.join(CACHE_DIR, hashlib.md5(url.encode()).hexdigest() + '.lpx')
        base = url.split('?')[0].split('/')[-1] or 'plugin.lpx'
        fname = f'{idx:02d}-{safe_name(base)}'
        if os.path.exists(local_cache):
            data = open(local_cache, 'rb').read()
        else:
            try:
                data = curl_get(url)
            except Exception as e:
                print(f'  [跳过] 第 {idx} 个插件下载失败且无缓存: {url} ({e})')
                continue
        open(os.path.join(pdir, fname), 'wb').write(data)
        manifest.append({
            'idx': idx,
            'enabled': enabled,
            'orig_url': url,
            'file': f'plugins/{fname}',
            'line_config': line,
            'self_pages_url': f'{PAGES}/plugins/{fname}',
            'size': len(data),
        })
    json.dump(manifest, open(os.path.join(pdir, 'manifest.json'), 'w'), ensure_ascii=False, indent=2)
    print(f'插件归档完成：{len(manifest)} 个（配置中共 {len(lines)} 行）')
    commit_push(f'Update plugins backup ({len(manifest)} plugins)')


def cmd_sync_rules():
    ensure_work()
    txt = open(active_lcf(), encoding='utf-8').read()
    lines = parse_section(txt, 'Remote Rule')
    tasks = []
    seen = set()
    for line in lines:
        url = line.split(',')[0].strip()
        if not url.startswith('http') or PAGES in url or url in seen:
            continue
        seen.add(url)
        pol = re.search(r'policy\s*=\s*([^,]+)', line)
        tag = re.search(r'tag\s*=\s*([^,]+)', line)
        base = url.split('?')[0]
        name = base.split('/')[-1] or 'rule.list'
        host = urllib.request.urlparse(url).hostname.replace('www.', '')
        if 'github' in host:
            parts = [p for p in url.split('/') if p]
            gi = next((i for i, p in enumerate(parts) if p == 'github.com'), -1)
            sub = f'{parts[gi+1]}-{parts[gi+2]}' if gi >= 0 and len(parts) > gi + 2 else 'github'
        else:
            sub = 'kelee' if 'kelee' in host else host.split('.')[0]
        rel = f'collected/rules/{safe_name(sub)}/{safe_name(name)}'
        tasks.append((url, rel, pol.group(1).strip() if pol else '', tag.group(1).strip() if tag else ''))

    manifest, errors = [], []
    os.makedirs(os.path.join(WORK, 'collected/rules'), exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {}
        for url, rel, pol, tag in tasks:
            def job(u=url, r=rel):
                data = curl_get(u)
                head = data[:120].decode('utf-8', 'ignore').strip().lower()
                if head.startswith('<!doctype') or head.startswith('<html'):
                    raise RuntimeError('返回了 HTML 页面而非规则文本')
                full = os.path.join(WORK, r)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                open(full, 'wb').write(data)
                return {'orig_url': u, 'file': r, 'pages_url': f'{PAGES}/{r}', 'size': len(data), 'policy': pol, 'tag': tag}
            futs[ex.submit(job)] = url
        for f in as_completed(futs):
            try:
                manifest.append(f.result())
            except Exception as e:
                errors.append({'url': futs[f], 'error': str(e)})
    manifest.sort(key=lambda x: x['orig_url'])
    json.dump(manifest, open(os.path.join(WORK, 'collected/manifest.json'), 'w'), ensure_ascii=False, indent=2)
    print(f'远程规则镜像完成：成功 {len(manifest)} / {len(tasks)}')
    for e in errors:
        print('  失败:', e['url'], e['error'])
    commit_push(f'Sync external remote rules mirror ({len(manifest)} files)')


def cmd_sync_icons():
    ensure_work()
    txt = open(active_lcf(), encoding='utf-8').read()
    urls = []
    for m in re.finditer(r'img-url\s*=\s*([^,\s]+)', txt):
        u = m.group(1)
        if u.startswith('http') and u not in urls:
            urls.append(u)
    manifest, errors = [], []
    for url in urls:
        base = url.split('?')[0].split('/')[-1] or 'icon.png'
        rel = f'icons-used/{hashlib.md5(url.encode()).hexdigest()[:6]}-{safe_name(base)}'
        try:
            data = curl_get(url)
            full = os.path.join(WORK, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            open(full, 'wb').write(data)
            manifest.append({'orig_url': url, 'file': rel, 'pages_url': f'{PAGES}/{rel}', 'size': len(data)})
        except Exception as e:
            errors.append({'url': url, 'error': str(e)})
    json.dump(manifest, open(os.path.join(WORK, 'icons-used/manifest.json'), 'w'), ensure_ascii=False, indent=2)
    print(f'图标图片镜像完成：成功 {len(manifest)} / {len(urls)}')
    for e in errors:
        print('  失败:', e['url'], e['error'])
    commit_push(f'Sync icons in use ({len(manifest)} images)')


def cmd_push_custom(local_path, name=None):
    ensure_work()
    name = name or os.path.basename(local_path)
    dst = os.path.join(WORK, 'custom', name)
    shutil.copyfile(local_path, dst)
    print(f'自定义规则已放入 custom/{name}，Pages 地址：{PAGES}/custom/{name}')
    commit_push(f'Update custom rule {name}')


def cmd_sync_forks():
    # 1. 同步 ios-rules main（上游纯镜像）并把 main 合并进 my-rules（自有目录冲突时保留自有版本）
    r = run(['gh', 'api', '-X', 'POST', f'repos/{REPO}/merge-upstream', '-f', 'branch=main'], check=False)
    print('ios-rules main merge-upstream:', r.stdout.strip()[:200] or r.stderr.strip()[:200])
    ensure_work()
    run(['git', 'fetch', 'origin', 'main'], cwd=WORK)
    m = run(['git', 'merge', 'origin/main', '-m', 'Merge upstream main into my-rules'], cwd=WORK, check=False)
    if m.returncode != 0:
        # 自有目录保持 my-rules 版本
        for d in ['custom', 'plugins', 'plugin-scripts', 'collected', 'icons-used', 'icons', 'SELF-HOSTED.md']:
            run(['git', 'checkout', '--ours', d], cwd=WORK, check=False)
        run(['git', 'add', '-A'], cwd=WORK, check=False)
        run(['git', 'commit', '-m', 'Merge upstream main into my-rules (keep self-hosted dirs)'], cwd=WORK, check=False)
    git('push', 'origin', BRANCH)
    print('ios-rules 上游同步合并完成')

    # 2. 其余 Fork 调 merge-upstream（默认分支）
    repos = gh_api('GET', 'user/repos?per_page=100&affiliation=owner')
    forks = [x for x in repos if x.get('fork') and x['name'] != 'ios-rules']
    for f in forks:
        rr = run(['gh', 'api', '-X', 'POST', f"repos/{REPO.split('/')[0]}/{f['name']}/merge-upstream",
                  '-f', f"branch={f['default_branch']}"], check=False)
        print(f"{f['name']}: {rr.stdout.strip()[:100] or rr.stderr.strip()[:80]}")


def cmd_fork_remaining():
    list_path = os.path.join(HERE, 'remaining-repos.json')
    todo = json.load(open(list_path)) if os.path.exists(list_path) else []
    left = []
    for full in todo:
        name = full.split('/')[1]
        # 检查同名是否已在账号下
        chk = run(['gh', 'api', f'repos/SylvanLee205/{name}'], check=False)
        if chk.returncode == 0:
            print(f'已存在，跳过: {name}')
            continue
        print(f'Fork {full} ...')
        r = run(['gh', 'repo', 'fork', full, '--clone=false'], check=False)
        if r.returncode != 0 or 'too quickly' in r.stderr:
            print('仍触发 GitHub 频率限制，停止本批（下次冷却后再跑）：', r.stderr.strip()[:120])
            left = todo[todo.index(full):]
            break
        time.sleep(25)
    else:
        left = []
    json.dump(left, open(list_path, 'w'), ensure_ascii=False, indent=2)



def cmd_sync_ai():
    """从上游 VPSDance 同步拆分 AI 规则到 custom/ai/，剔除 iOS 不支持的 PROCESS 规则与通用监控关键词，并推送 Pages。"""
    ensure_work()
    src_map = [('openai', 'openai'), ('anthropic', 'claude'), ('google-ai', 'gemini'), ('meta-ai', 'muse')]
    outdir = os.path.join(WORK, 'custom/ai')
    os.makedirs(outdir, exist_ok=True)
    for src, dst in src_map:
        url = f'https://cdn.jsdelivr.net/gh/VPSDance/ai-proxy-rules@main/rules/loon/{src}.list'
        data = curl_get(url).decode('utf-8', 'ignore')
        kept = []
        for l in data.splitlines():
            s = l.strip()
            if not s or s.startswith('#'):
                continue
            if s.upper().startswith('PROCESS-NAME') or s.upper().startswith('PROCESS-PATH'):
                continue
            if s.lower() in ('domain-keyword,datadog', 'domain-keyword,sentry'):
                continue
            kept.append(s)
        if not kept:
            raise RuntimeError(f'上游规则为空，中止覆盖: {url}')
        open(os.path.join(outdir, f'{dst}.list'), 'w').write('\n'.join(kept) + '\n')
        print(f'  {dst}.list: {len(kept)} 条规则')
    commit_push('Sync per-service AI rules from VPSDance upstream')



def cmd_sync_icons_lige():
    """下载离歌 lige_icon 最新仓库压缩包，将全套 PNG 与清单同步到 icons-lige/ 并改写为 Pages 自托管地址。"""
    import zipfile, urllib.parse, shutil
    ensure_work()
    zip_path = '/tmp/lige_icon_sync.zip'
    r = subprocess.run(['curl', '-sL', '--max-time', '120', '-A', 'Mozilla/5.0',
                        'https://codeload.github.com/lige47/lige_icon/zip/refs/heads/main', '-o', zip_path], check=True)
    ex_dir = '/tmp/lige_icon_sync_ex'
    shutil.rmtree(ex_dir, ignore_errors=True)
    os.makedirs(ex_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(ex_dir)
    src_root = os.path.join(ex_dir, 'lige_icon-main')
    dst_dir = os.path.join(WORK, 'icons-lige')
    if os.path.exists(os.path.join(dst_dir, 'icon')):
        shutil.rmtree(os.path.join(dst_dir, 'icon'))
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copytree(os.path.join(src_root, 'icon'), os.path.join(dst_dir, 'icon'))

    raw_j = json.load(open(os.path.join(src_root, 'ligeicon.json')))
    local_files = set()
    for dp, _, fn in os.walk(os.path.join(dst_dir, 'icon')):
        for f in fn:
            local_files.add(os.path.relpath(os.path.join(dp, f), os.path.join(dst_dir, 'icon')).replace(os.sep, '/'))

    base_url = f'{PAGES}/icons-lige'
    out_icons = []
    for item in raw_j['icons']:
        it = {'name': item.get('name', '')}
        u = item.get('url') or item.get('img') or ''
        rel_p = urllib.parse.unquote(u.split('/icon/', 1)[1].split('?')[0]) if '/icon/' in u else ''
        target = rel_p if rel_p in local_files else None
        if not target and rel_p:
            bn = os.path.basename(rel_p)
            cands = [x for x in local_files if os.path.basename(x) == bn]
            if cands:
                target = cands[0]
        if target:
            u_final = f'{base_url}/icon/{urllib.parse.quote(target)}'
        else:
            u_final = u
        it['url'] = u_final
        it['img'] = u_final
        out_icons.append(it)

    out = {
        'name': (raw_j.get('name', '离歌图标包') + '（自托管）'),
        'description': raw_j.get('description', '') + ' — 自托管镜像（源 lige47/lige_icon）',
        'icons': out_icons
    }
    json.dump(out, open(os.path.join(dst_dir, 'ligeicon.json'), 'w'), ensure_ascii=False, indent=2)
    print(f'离歌图标同步完成：{len(out_icons)} 个清单图标')
    commit_push(f'Sync lige icon pack ({len(out_icons)} catalog items) self-hosted')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'backup-plugins':
        cmd_backup_plugins()
    elif cmd == 'sync-rules':
        cmd_sync_rules()
    elif cmd == 'sync-ai':
        cmd_sync_ai()
    elif cmd == 'sync-icons-lige':
        cmd_sync_icons_lige()
    elif cmd == 'sync-icons':
        cmd_sync_icons()
    elif cmd == 'push-custom':
        cmd_push_custom(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == 'sync-forks':
        cmd_sync_forks()
    elif cmd == 'fork-remaining':
        cmd_fork_remaining()
    elif cmd == 'all-local':
        cmd_backup_plugins()
        cmd_sync_rules()
        cmd_sync_icons()
    else:
        print(__doc__)
        sys.exit(1)
