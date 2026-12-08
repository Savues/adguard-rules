#!/usr/bin/env python3
"""audit-domains.py — 只读审计：找出「疑似已不存在」的域名，仅输出报告

⚠️ 本脚本不写任何规则文件、不参与合并、不产生提交。
   删除域名必须由人工判断后手动编辑 sources/*.txt —— 因为误删被墙域名的代价
   是「该站点直接不可用」，而保留死域名的代价只有约 112 字节/行，风险不对称。

判定：A 记录在多个公共解析器上均返回 NXDOMAIN（任一超时/异常 → 不下结论）

用法：
  python3 audit-domains.py --sources ss/sources --limit 0
"""

import argparse
import os
import random
import socket
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

RCODE_NXDOMAIN = 3
RESOLVERS = ("1.1.1.1", "8.8.8.8")
TIMEOUT = 4.0
RETRIES = 2


def build_query(name, qid):
    header = struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    question = b"".join(
        bytes([len(p)]) + p.encode("ascii") for p in name.split(".") if p
    ) + b"\x00"
    return header + question + struct.pack("!HH", 1, 1)


def parse_flags(data):
    if len(data) < 12:
        return None, None
    _qid, flags, _qd, an, _ns, _ar = struct.unpack("!HHHHHH", data[:12])
    return flags & 0x000F, bool(flags & 0x0200)


def udp_query(server, name, qid):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(TIMEOUT)
    try:
        s.sendto(build_query(name, qid), (server, 53))
        return s.recvfrom(2048)[0]
    finally:
        s.close()


def tcp_query(server, name, qid):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(TIMEOUT)
    try:
        s.connect((server, 53))
        q = build_query(name, qid)
        s.sendall(struct.pack("!H", len(q)) + q)
        head = s.recv(2)
        if len(head) < 2:
            return b""
        n = struct.unpack("!H", head)[0]
        buf = b""
        while len(buf) < n:
            chunk = s.recv(n - len(buf))
            if not chunk:
                break
            buf += chunk
        return buf
    finally:
        s.close()


def query(server, name):
    """返回 'nxdomain' | 'exists' | 'error'"""
    for _ in range(RETRIES):
        qid = random.randint(0, 0xFFFF)
        try:
            data = udp_query(server, name, qid)
            rcode, tc = parse_flags(data)
            if tc:
                data = tcp_query(server, name, qid)
                rcode, tc = parse_flags(data)
            if rcode is None:
                return "error"
            return "nxdomain" if rcode == RCODE_NXDOMAIN else "exists"
        except socket.timeout:
            continue
        except OSError:
            return "error"
    return "error"


def load_domains(path):
    out = []
    if not os.path.exists(path):
        return out
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.split("#")[0].strip().lower()
        if line:
            out.append(line)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default="ss/sources")
    ap.add_argument("--limit", type=int, default=0, help="0 = 全量")
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()

    doms = []
    for fn in ("seed-domains.txt", "manual.txt", "gfw.txt"):
        doms += load_domains(os.path.join(args.sources, fn))
    doms = sorted(set(doms))
    if args.limit:
        doms = doms[: args.limit]

    print(f"审计 {len(doms)} 个域名（只读，不修改任何文件）")

    def check(name):
        votes = {r: query(r, name) for r in RESOLVERS}
        if all(v == "nxdomain" for v in votes.values()):
            return name, "suspected-dead", votes
        return name, "ok", votes

    suspects = []
    errors = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, (name, state, votes) in enumerate(ex.map(check, doms), 1):
            if state == "suspected-dead":
                suspects.append(name)
            if any(v == "error" for v in votes.values()):
                errors += 1
            if i % 1000 == 0:
                print(f"  ...{i}/{len(doms)}", file=sys.stderr)

    print()
    print(f"疑似不存在：{len(suspects)} 个（占比 {100*len(suspects)/max(len(doms),1):.2f}%）")
    print(f"查询异常（未计入）：{errors} 个")
    print()
    print("【人工复核建议】下列域名疑似已删除，确认后请手工从 sources/seed-domains.txt 移除：")
    for n in suspects:
        print(f"  {n}")
    print()
    print("注意：本报告不作为自动删除依据。被墙域名若被错误删除，会导致该站点不可用。")


if __name__ == "__main__":
    main()
