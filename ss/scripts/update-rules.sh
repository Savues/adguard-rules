#!/bin/sh
# update-rules.sh — 从 ss-rules 仓库订阅最新的分流规则
#
# 部署位置：/etc/ss/scripts/update-rules.sh
# 触发：cron 每周一 04:00
#
# 设计：
#   1. 只下载两个文件（不合并、不处理上游数据）
#   2. 行数校验（防止下载到错误内容）
#   3. 校验通过才替换，失败保留旧文件
#   4. 重新生成 dnsmasq 规则并重启服务

set -e

BASE="https://raw.githubusercontent.com/Savues/ss-rules/main/rules"
CONF="/etc/ss/conf"
TMP="/tmp/ss-update"
LOG="/data/agh/ss-update.log"

log() { echo "[$(date '+%F %T')] $*" >> "$LOG"; }

mkdir -p "$TMP"

log "=== 开始更新规则 ==="

# ---- 1. 下载 proxy-domains ----
if ! wget -q -O "$TMP/proxy-domains.txt" "$BASE/proxy-domains.txt"; then
    log "FAIL: 下载 proxy-domains.txt 失败"
    exit 1
fi
N_DOMAIN=$(wc -l < "$TMP/proxy-domains.txt")
if [ "$N_DOMAIN" -lt 4000 ]; then
    log "FAIL: proxy-domains 只有 $N_DOMAIN 行（预期 >4000）"
    exit 1
fi

# ---- 2. 下载 cn-routes ----
if ! wget -q -O "$TMP/cn-routes.txt" "$BASE/cn-routes.txt"; then
    log "FAIL: 下载 cn-routes.txt 失败"
    exit 1
fi
N_ROUTE=$(wc -l < "$TMP/cn-routes.txt")
if [ "$N_ROUTE" -lt 3000 ]; then
    log "FAIL: cn-routes 只有 $N_ROUTE 行（预期 >3000）"
    exit 1
fi

# ---- 3. 对比是否有变化 ----
CHANGED=0
if ! cmp -s "$TMP/proxy-domains.txt" "$CONF/proxy-domains.txt" 2>/dev/null; then
    CHANGED=1
fi
if ! cmp -s "$TMP/cn-routes.txt" "$CONF/cn-routes.txt" 2>/dev/null; then
    CHANGED=1
fi

if [ "$CHANGED" -eq 0 ]; then
    log "无变化，跳过（$N_DOMAIN 域名 / $N_ROUTE 网段）"
    rm -rf "$TMP"
    exit 0
fi

# ---- 4. 备份并替换 ----
cp "$CONF/proxy-domains.txt" "$CONF/proxy-domains.txt.bak" 2>/dev/null || true
cp "$CONF/cn-routes.txt"     "$CONF/cn-routes.txt.bak"     2>/dev/null || true
mv "$TMP/proxy-domains.txt" "$CONF/proxy-domains.txt"
mv "$TMP/cn-routes.txt"     "$CONF/cn-routes.txt"

log "已替换：$N_DOMAIN 域名 / $N_ROUTE 网段"

# ---- 5. 重新生成规则并重启 ----
if /etc/ss/scripts/gen-rules.sh >> "$LOG" 2>&1; then
    log "gen-rules OK"
else
    log "FAIL: gen-rules 失败，回滚"
    mv "$CONF/proxy-domains.txt.bak" "$CONF/proxy-domains.txt"
    mv "$CONF/cn-routes.txt.bak"     "$CONF/cn-routes.txt"
    exit 1
fi

# ---- 6. 重建 ipset + 重载 dnsmasq ----
if /etc/ss/scripts/restart.sh >> "$LOG" 2>&1; then
    log "restart OK"
else
    log "FAIL: restart 失败"
    exit 1
fi

rm -rf "$TMP"
log "=== 更新完成 ==="
