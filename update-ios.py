#!/usr/bin/env python3
"""生成 anti-AD 中文补充包（剔除已订阅 + iOS 不兼容规则）"""
import os
import re
import subprocess
import sys
import tempfile

BASELINE_IDS = ['2', '11', '3', '14', '10', '224']
BASELINE_URL = 'https://filters.adtidy.org/ios/filters/{}_optimized.txt'
ANTIAD_URL = 'https://anti-ad.net/easylist.txt'

BAD_SUBSTR = [
    '#$#', '##+js', '$redirect', '$removeparam', '$csp=', '$replace=',
    '$jsonprune', '$hls=', '$webrtc', '$dnstype', '$denyallow',
    '$client', '$ctag',
]


def download(url, path):
    for attempt in range(4):
        r = subprocess.run(
            ['curl', '-sL', '--fail', '--retry', '3', '--retry-all-errors',
             '-m', '180', '-o', path, url],
            capture_output=True)
        if r.returncode == 0 and os.path.getsize(path) > 1000:
            return
        print(f'  retry {attempt + 1}: {url}', file=sys.stderr)
    raise SystemExit(f'下载失败: {url}')


def load(path):
    out = set()
    with open(path, encoding='utf-8', errors='ignore') as fh:
        for line in fh:
            s = line.strip()
            if s and not s.startswith('!') and not s.startswith('['):
                out.add(s)
    return out


def bad(rule):
    if rule.startswith('/'):
        return True
    if rule.startswith('||*'):
        return True
    if any(p in rule for p in BAD_SUBSTR):
        return True
    if re.search(r'(?:^|[$,])3p(?=[,$]|$)', rule):
        return True
    if re.search(r'(?:^|[$,])xhr(?=[,$]|$)', rule):
        return True
    return False


def main():
    work = tempfile.mkdtemp()
    os.chdir(work)

    print('[1/3] 下载基线 6 个列表...')
    baseline = set()
    for i in BASELINE_IDS:
        p = f'base_{i}.txt'
        download(BASELINE_URL.format(i), p)
        baseline |= load(p)
    print(f'  基线去重: {len(baseline):,}')

    print('[2/3] 下载 anti-AD...')
    download(ANTIAD_URL, 'antiad.txt')
    antiad = load('antiad.txt')
    print(f'  anti-AD: {len(antiad):,}')

    raw = sorted(antiad - baseline)
    clean = [x for x in raw if not bad(x)]
    print(f'  独有: {len(raw):,}  保留: {len(clean):,}  剔除: {len(raw) - len(clean)}')

    print('[3/3] 分 2 份输出...')
    repo = os.environ.get('GITHUB_WORKSPACE', '.')
    n = 2
    size = (len(clean) + n - 1) // n
    for i in range(n):
        chunk = clean[i * size:(i + 1) * size]
        path = os.path.join(repo, 'ios', f'cn-supplement-{i + 1}.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(f'! Title: Chinese Ad Domains Supplement (Part {i + 1}/{n})\n')
            f.write('! Description: anti-AD 中文广告域名，剔除已订阅的 AdGuard 官方列表及 iOS 不兼容规则\n')
            f.write('! Homepage: https://github.com/Savues/mobile-filters\n')
            f.write('! Source: https://anti-ad.net/easylist.txt\n')
            f.write(f'! Rules: {len(chunk)}\n')
            f.write('! Compatible: Safari Content Blocker / AdGuard for iOS\n')
            f.write('!\n')
            f.write('\n'.join(chunk))
            f.write('\n')
        print(f'  cn-supplement-{i + 1}.txt: {len(chunk):,} 条')


if __name__ == '__main__':
    main()