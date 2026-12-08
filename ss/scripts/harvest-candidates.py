#!/usr/bin/env python3
"""harvest-candidates.py — 从热门规则源中筛出「真正被墙」的域名

只读：只输出报告，不修改任何规则文件。

原理：同时向「国内解析器」和「境外解析器」发 DoH 查询（HTTPS，不可被中间人污染），
对比 A 记录：

  Google DoH = NXDOMAIN                    → 域名不存在（跳过）
  AliDNS 与 Google 结果一致                → 可直接解析，不需要代理解析
  AliDNS 结果落在已知污染段 / 与 Google 不同 → 疑似被墙，值得加入

已知污染段（GFW 惯用的「借用地址」，实测多次命中）：
  69.171/16 199.16/15 202.160/16 199.59/16 199.96/16 108.160/16 128.242/16
  31.13/16 157.240/16（Facebook）  59.24/16 203.98/16 243.185/16 4.36/16

用法：
  python3 harvest-candidates.py --ours ss/rules/proxy-domains.txt \
      --dead ss/sources/dead.txt --sources acl,bm7 --limit 0
"""

import argparse
import json
import os
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

POISON_PREFIXES = (
    "69.171.", "199.16.", "202.160.", "199.59.", "199.96.", "108.160.",
    "128.242.", "31.13.", "157.240.", "59.24.", "203.98.", "243.185.", "4.36.",
)

SOURCES = {
    "acl": "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/ProxyGFWlist.list",
    "bm7": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Proxy/Proxy.list",
    "ai":  "https://raw.githubusercontent.com/VPSDance/ai-proxy-rules/main/rules/surge/global.list",
    "loyal": "https://raw.githubusercontent.com/Loyalsoldier/clash-rules/release/proxy.txt",
}

TIMEOUT = 8.0


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "harvest/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def parse(style, text):
    out = set()
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        if style == "clash":
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 2 and parts[0] in ("DOMAIN-SUFFIX", "DOMAIN"):
                out.add(parts[1].lower().strip("'\"."))
        elif style == "provider":
            if not line.startswith("-"):
                continue
            v = line[1:].strip().strip("'\"").lstrip("+").lstrip(".")
            if v and " " not in v:
                out.add(v.lower())
    return out


def doh(host, name):
    """返回 (rcode, [ip...])"""
    url = f"https://{host}/resolve?name={urllib.parse.quote(name)}&type=A"
    req = urllib.request.Request(url, headers={"Accept": "application/dns-json",
                                               "User-Agent": "harvest/1.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        d = json.loads(r.read().decode())
    ips = [a["data"] for a in d.get("Answer", []) if a.get("type") == 1]
    return d.get("Status"), ips


def classify(name):
    try:
        g_status, g_ips = doh("dns.google", name)
    except Exception:
        return name, "error", "", ""
    if g_status == 3:
        return name, "dead", "", ""
    if g_status != 0 or not g_ips:
        return name, "error", "", ""

    try:
        a_status, a_ips = doh("dns.alidns.com", name)
    except Exception:
        return name, "error", g_ips[0], ""

    if a_status == 3 or not a_ips:
        return name, "suspect", g_ips[0], "ali-nxdomain"

    if a_ips[0].startswith(POISON_PREFIXES):
        return name, "suspect", g_ips[0], f"poison:{a_ips[0]}"

    if a_ips[0] != g_ips[0]:
        return name, "differs", g_ips[0], a_ips[0]

    return name, "same", g_ips[0], a_ips[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ours", default="ss/rules/proxy-domains.txt")
    ap.add_argument("--dead", default="ss/sources/dead.txt")
    ap.add_argument("--sources", default="acl,bm7,ai,loyal")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()

    ours = {l.strip().lower() for l in open(args.ours, encoding="utf-8", errors="replace") if l.strip()}
    dead = set()
    if os.path.exists(args.dead):
        dead = {l.split("#")[0].strip().lower() for l in open(args.dead, encoding="utf-8", errors="replace")}
        dead.discard("")

    cand = set()
    for key in args.sources.split(","):
        url = SOURCES[key]
        style = "provider" if key == "loyal" else "clash"
        s = parse(style, fetch(url))
        print(f"  {key}: {len(s)} 条")
        cand |= s

    cand -= ours
    cand -= dead
    cand = sorted(cand)
    if args.limit:
        cand = cand[: args.limit]
    print(f"候选（已扣除现有清单与 dead.txt）: {len(cand)}")

    stats, suspects = {}, []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, (name, cls, gip, aip) in enumerate(ex.map(classify, cand), 1):
            stats[cls] = stats.get(cls, 0) + 1
            if cls == "suspect":
                suspects.append((name, gip, aip))
            if i % 500 == 0:
                print(f"  ...{i}/{len(cand)}", flush=True)

    print("\n分类统计:")
    for k, v in sorted(stats.items(), key=lambda x: -x[1]):
        print(f"  {k:<10}{v:>7}")

    print(f"\n【建议加入】疑似被墙 {len(suspects)} 条：")
    for n, g, a in suspects[:200]:
        print(f"  {n:<40} google={g:<16} 国内={a}")
    if len(suspects) > 200:
        print(f"  ... 其余 {len(suspects)-200} 条略")


if __name__ == "__main__":
    main()
