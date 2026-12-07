#!/usr/bin/env python3
"""生成 AdGuard for iOS(Safari) 补充包。

设计原则：只补路由器 DNS 规则做不到的事。
  - 元素隐藏、路径级、$domain 定向、第三方限定 —— DNS 层无法表达，保留
  - 纯 ||domain^ 且已被 merged.txt 覆盖 —— 丢弃（路由器已做）
  - 纯 ||domain^ 但未覆盖 —— 保留（离家/蜂窝兜底）

去重四层：精确匹配 → 语义包含 → iOS 语法过滤 → 路由器覆盖
"""
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

BASELINE_IDS = ['2', '11', '3', '14', '10', '224']
BASELINE_URL = 'https://filters.adtidy.org/ios/filters/{}_optimized.txt'

# 优先级从高到低；同一条规则只保留最先出现的源
SOURCES = [
    ('anti-ad', 'https://anti-ad.net/easylist.txt', 'raw'),
    ('easylist-china', 'https://easylist-downloads.adblockplus.org/easylistchina.txt', 'raw'),
    ('adgk', 'https://raw.githubusercontent.com/banbendalao/ADgk/master/ADgk.txt', 'raw'),
    ('peter-lowe', 'https://pgl.yoyo.org/adservers/serverlist.php?'
                   'hostformat=adblock&showintro=0&mimetype=plaintext', 'peterlowe'),
    ('easylist', 'https://easylist-downloads.adblockplus.org/easylist.txt', 'raw'),
]

OUT_NAME = 'safari-supplement.txt'

COSMETIC = ('##', '#@#', '#?#', '#@?#', '#$#', '#$?#', '#%#', '#@%#')
DROP_COSMETIC = ('##+js', '#%#', '#@%#')          # Safari 无法执行脚本
# 基线没有出现过、AdGuard ExtendedCSS 不支持的 uBO 伪类
DROP_CSS_PSEUDO = (':has-text(', ':style(', ':remove(', ':if(', ':if-not(',
                   ':min-text-length(', ':others(', ':watch-attr(', ':matches-path(')
# 基线 optimized 文件中验证过的修饰符白名单
OK_MOD = set('''domain third-party first-party script image stylesheet object
xmlhttprequest subdocument document font media ping websocket other popup
elemhide generichide genericblock important match-case'''.split())
# 这些修饰符等于"整域封", 与 DNS 等价
DNS_EQUIV = {'all', 'document'}
DROP_MOD = {'redirect', 'redirect-rule', 'removeparam', 'replace', 'csp',
            'webrtc', 'jsonprune', 'hls', 'denyallow', 'dnstype', 'client',
            'ctag', 'empty', 'mp4', 'urltransform', 'permissions', 'cookie'}
PLAIN_DOMAIN = re.compile(r'\|\|([a-zA-Z0-9.\-]+)\^?$')


def download(url, path):
    for attempt in range(4):
        r = subprocess.run(
            ['curl', '-sL', '--fail', '--retry', '3', '--retry-all-errors',
             '-m', '180', '-o', path, url], capture_output=True)
        if r.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 1000:
            return
        print(f'  retry {attempt + 1}: {url}', file=sys.stderr)
    raise SystemExit(f'下载失败: {url}')


def load(path):
    out = []
    seen = set()
    with open(path, encoding='utf-8', errors='ignore') as fh:
        for line in fh:
            s = line.strip()
            if not s or s.startswith('!') or s.startswith('['):
                continue
            if s in seen:
                continue
            seen.add(s)
            out.append(s)
    return out


def conv_peterlowe(rules):
    """*.x.com / x.com → ||x.com^"""
    out = []
    seen = set()
    for r in rules:
        if r.startswith('*.'):
            d = r[2:]
        elif PLAIN_DOMAIN.fullmatch(r) or re.fullmatch(r'[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}', r):
            d = r.lstrip('.')
        else:
            continue
        rule = '||' + d + '^'
        if rule not in seen:
            seen.add(rule)
            out.append(rule)
    return out


def is_cosmetic(rule):
    return any(m in rule for m in COSMETIC)


def split_mods(rule):
    """返回 (pattern, [modifier...]); 规则首字符为 / 时按正则解析"""
    if rule.startswith('/'):
        m = re.match(r'^(/.*?[^\\]/)(?:\$(.*))?$', rule)
        if m:
            mods = [x for x in (m.group(2) or '').split(',') if x]
            return m.group(1), mods
        # 非成对斜杠：按普通子串规则继续解析修饰符
    i = rule.rfind('$')
    if i < 0:
        return rule, []
    mods = [m for m in rule[i + 1:].split(',') if m]
    return rule[:i], mods


def mod_name(m):
    return m.split('=')[0].lstrip('~')


def parse_cosmetic(rule):
    """拆出 (domain_part, marker, selector)"""
    best = None
    for m in COSMETIC:
        i = rule.find(m)
        if i >= 0 and (best is None or i < best[0]):
            best = (i, m)
    if best is None:
        return None
    i, m = best
    return rule[:i], m, rule[i + len(m):]


class Base:
    def __init__(self, rules):
        self.all = set(rules)
        self.patterns = set()       # 无修饰的网络规则模式
        self.domains = set()        # 纯 ||domain^
        self.generic_css = set()    # 无域名的元素隐藏选择器
        self.css = set()            # 完整 cosmetic 规则
        for r in rules:
            if is_cosmetic(r):
                self.css.add(r)
                p = parse_cosmetic(r)
                if p and p[0] == '':
                    self.generic_css.add((p[1], p[2]))
            else:
                pat, mods = split_mods(r)
                if mods == []:
                    self.patterns.add(pat)
                m = PLAIN_DOMAIN.fullmatch(pat)
                if m and (mods == [] or {mod_name(x) for x in mods} <= DNS_EQUIV):
                    self.domains.add(m.group(1).lower())


def dns_build(path):
    dns = set()
    cur = os.getcwd()
    if not os.path.exists(path):
        print(f'  ! 缺少 {path}，跳过 DNS 覆盖过滤', file=sys.stderr)
        return None
    for r in load(path):
        m = PLAIN_DOMAIN.fullmatch(r)
        if m:
            dns.add(m.group(1).lower())
    print(f'  路由器域名: {len(dns):,}')
    return dns


def dns_covered(domain, dns):
    if dns is None:
        return False
    parts = domain.lower().split('.')
    for i in range(len(parts) - 1):
        if '.'.join(parts[i:]) in dns:
            return True
    return False


def analyze(rule, base, dns):
    """返回 (keep: bool, reason: str)"""
    if is_cosmetic(rule):
        if any(m in rule for m in DROP_COSMETIC):
            return False, 'ios-unsupported'
        if any(m in rule for m in DROP_CSS_PSEUDO):
            return False, 'ios-unsupported'
        p = parse_cosmetic(rule)
        if p:
            dom, marker, sel = p
            if marker in ('##', '#@#') and not dom and (marker, sel) in base.generic_css:
                return False, 'semantic-dup'
            if dom:
                for d in dom.split(','):
                    d = d.strip()
                    if not d:
                        continue
                    if (d[1:] if d.startswith('~') else d) and \
                       (d.lstrip('~') + '##' + sel) in base.css:
                        return False, 'semantic-dup'
        return True, 'cosmetic'

    pat, mods = split_mods(rule)
    if mods is None:
        return False, 'ios-unsupported'
    names = {mod_name(x) for x in mods}
    if not pat:                      # 空模式规则（如 $popup,domain=x）成本高、收益低
        return False, 'ios-unsupported'
    if names & DROP_MOD:
        return False, 'ios-unsupported'
    if names - OK_MOD:
        return False, 'ios-unsupported'
    if 'badfilter' in names:
        return False, 'badfilter'
    # 例外规则：整域放行风险大，只保留带路径或 $domain 限定的
    if rule.startswith('@@') and not names and '/' not in pat[2:] and PLAIN_DOMAIN.fullmatch(pat[2:]):
        return False, 'risky-exception'
    if pat in base.patterns:
        return False, 'semantic-dup'
    m = PLAIN_DOMAIN.fullmatch(pat)
    if m:
        d = m.group(1).lower()
        if not names or names <= DNS_EQUIV:
            if dns_covered(d, dns):
                return False, 'dns-covered'
            for i in range(1, len(d.split('.')) - 1):
                if '.'.join(d.split('.')[i:]) in base.domains:
                    return False, 'semantic-dup'
        return True, 'domain-fallback'
    # 路径级：父域在基线里存在也不是重复（基线只封整域不影响路径规则）
    return True, 'path'


def main():
    work = tempfile.mkdtemp()
    src_dir = os.getcwd()
    os.chdir(work)

    print('[1/4] 下载基线 6 个列表...')
    base_rules, base_stats = [], []
    for i in BASELINE_IDS:
        p = f'base_{i}.txt'
        download(BASELINE_URL.format(i), p)
        rules = load(p)
        base_stats.append((i, rules[0] if rules else '', len(rules)))
        print(f'   {i}: {len(rules):,}')
        base_rules.extend(rules)
    base = Base(base_rules)
    print(f'   基线去重: {len(base.all):,} | 纯域名: {len(base.domains):,} | 元素隐藏: {len(base.css):,}')

    print('[2/4] 路由器规则...')
    dns = dns_build(os.path.join(src_dir, 'merged.txt'))

    print('[3/4] 下载补充源并去重...')
    stats, kept, seen = [], [], set(base.all)
    for name, url, fmt in SOURCES:
        p = f'{name}.txt'
        download(url, p)
        rules = load(p)
        if fmt == 'peterlowe':
            rules = conv_peterlowe(rules)
        cnt = {'total': len(rules), 'exact': 0, 'unsupported': 0,
               'semantic': 0, 'dns': 0, 'keep': 0}
        out = []
        for r in rules:
            if r in seen:
                cnt['exact'] += 1
                continue
            ok, why = analyze(r, base, dns)
            if ok:
                out.append(r)
                cnt['keep'] += 1
            elif why == 'ios-unsupported':
                cnt['unsupported'] += 1
            elif why == 'dns-covered':
                cnt['dns'] += 1
            elif why in ('semantic-dup', 'badfilter', 'risky-exception'):
                cnt['semantic'] += 1
        seen.update(rules)
        kept.extend(out)
        stats.append((name, cnt))
        print(f'   {name:14s} 总 {cnt["total"]:7,} | 精确重复 {cnt["exact"]:7,} '
              f'| 语义重复 {cnt["semantic"]:6,} | iOS不支持 {cnt["unsupported"]:5,} '
              f'| 路由器已覆盖 {cnt["dns"]:6,} | 保留 {cnt["keep"]:6,}')

    print(f'[4/4] 输出 {OUT_NAME} ...')
    kept = list(dict.fromkeys(kept))
    net = [r for r in kept if not is_cosmetic(r)]
    css = [r for r in kept if is_cosmetic(r)]
    net.sort()
    css.sort()
    out_rules = net + css
    assert len(set(out_rules)) == len(out_rules), '输出存在重复规则'
    assert not (set(out_rules) & base.all), '输出与已订阅基线重复'
    if not out_rules:
        raise SystemExit('输出为空，检查上游或过滤逻辑')
    dst = os.path.join(src_dir, 'ios', OUT_NAME)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, 'w', encoding='utf-8') as f:
        f.write('! Title: AdGuard for iOS Safari Supplement\n')
        f.write('! Description: 与已订阅的 6 个 AdGuard iOS 列表及路由器 DNS 规则互补，'
                '仅补充 DNS 层无法实现的规则\n')
        f.write('! Homepage: https://github.com/Savues/adguard-rules\n')
        f.write(f'! Rules: {len(out_rules)}\n')
        f.write(f'! Updated: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}\n')
        f.write('! Compatible: AdGuard for iOS / Safari Content Blocker\n')
        f.write(f'! Breakdown: network {len(net)}, cosmetic {len(css)}\n')
        f.write('!\n')
        f.write('\n'.join(out_rules))
        f.write('\n')
    print(f'   写入 {dst}: {len(out_rules):,} 条 (网络 {len(net)}, 元素隐藏 {len(css)})')

    write_stats(os.path.join(src_dir, 'ios', 'stats.md'), stats, base, net, css, base_stats, out_rules)


def write_stats(path, stats, base, net, css, base_stats, out_rules):
    lines = ['# iOS 补充包统计', '',
             f'生成时间：{datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}', '',
             f'- 基线（已订阅 6 个列表）去重：**{len(base.all):,}** 条',
             f'- 输出 `{OUT_NAME}`：**{len(out_rules):,}** 条（网络 {len(net):,} / 元素隐藏 {len(css):,}）',
             '', '## 各源贡献', '',
             '| 源 | 总规则 | 精确重复 | 语义重复 | iOS 不支持 | 路由器已覆盖 | 保留 |',
             '|---|---:|---:|---:|---:|---:|---:|']
    for name, c in stats:
        lines.append(f'| {name} | {c["total"]:,} | {c["exact"]:,} | {c["semantic"]:,} '
                     f'| {c["unsupported"]:,} | {c["dns"]:,} | {c["keep"]:,} |')
    lines += ['', '## 基线明细', '', '| ID | 规则数 |', '|---|---:|']
    for i, _, n in base_stats:
        lines.append(f'| {i} | {n:,} |')
    lines += ['', '## 口径', '',
              '- **精确重复**：与基线或前面优先级更高的源完全相同的规则',
              '- **语义重复**：父域已被基线覆盖，或选择器已被基线的通用隐藏规则覆盖',
              '- **iOS 不支持**：正则、scriptlet、`$redirect`/`$removeparam`/`$replace`/`$csp` 等',
              '- **路由器已覆盖**：纯 `||domain^` 且域名或父域在 `merged.txt` 中',
              '- 源优先级：anti-ad > easylist-china > adgk > peter-lowe > easylist']
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()