# SS 分流规则

给路由器 Shadowsocks 用的分流规则，由 GitHub Actions 每周自动更新。

## 订阅地址

```
https://raw.githubusercontent.com/Savues/adguard-rules/main/ss/rules/proxy-domains.txt
https://raw.githubusercontent.com/Savues/adguard-rules/main/ss/rules/cn-routes.txt
```

## 目录

```
ss/
├── sources/
│   ├── seed-domains.txt   一次性快照（gfwlist + 早期手工条目，之后不再修改）
│   ├── gfw.txt            自动从 Loyalsoldier/v2ray-rules-dat 拉取
│   ├── manual.txt         手工补充：DNS 被污染但不在上面两个源里的域名
│   ├── dead.txt           已确认不存在的域名（人工复核后定稿，合并时排除）
│   ├── ai-global.txt      AI 服务规则（自动拉取 VPSDance/ai-proxy-rules 的 global 集合）
│   └── chnroutes.txt      自动从 misakaio/chnroutes2 拉取（BGP 聚合，每天更新）
├── rules/
│   ├── proxy-domains.txt  = seed-domains + gfw.txt + manual.txt（去重排序，只增不减）
│   └── cn-routes.txt      = chnroutes（去注释）
└── scripts/
    └── update-rules.sh    路由器侧订阅脚本
```

## 更新机制

`.github/workflows/update-ss-rules.yml`，每周日 03:00 UTC（11:00 CST）：

1. 拉取 `gfw.txt` 和 `chnroutes.txt`
2. 合并 `seed-domains.txt + gfw.txt` → `ss/rules/proxy-domains.txt`（只增不减）
3. 清理 `chnroutes.txt` → `ss/rules/cn-routes.txt`
4. 有变化才提交

手动触发：Actions → Update SS rules → Run workflow。

## 为什么「只增不减」

`seed-domains.txt` 的 7,233 条包含两部分：

- gfwlist 的条目（约 6,224）
- 用户手动添加的条目（约 1,009）

直接用 gfw.txt（4,487 条）替换会丢失 2,746 条。因此采用「seed 保持不变 + gfw.txt 追加」。

**后续优化**：查明 seed 里多出的 1,737 条（gfwlist 独有）来自哪个规则集，再合并该最新列表。

## 路由器侧

部署位置 `/etc/ss/scripts/update-rules.sh`，由 cron 每周一 04:00 触发：

```sh
0 4 * * 1 /etc/ss/scripts/update-rules.sh >> /data/agh/ss-update.log 2>&1
```

脚本逻辑：
1. 下载两个文件
2. 行数校验（proxy-domains >4000，cn-routes >3000）
3. 对比是否有变化（无变化则跳过）
4. 备份 → 替换 → `gen-rules.sh` → `restart.sh`
5. 任何一步失败都回滚

## 上游数据源

| 数据 | 来源 | 更新频率 |
|---|---|---|
| 墙外域名 | [Loyalsoldier/v2ray-rules-dat](https://github.com/Loyalsoldier/v2ray-rules-dat) `gfw.txt` | 不定期 |
| 国内 IP | [misakaio/chnroutes2](https://github.com/misakaio/chnroutes2) | 每天（BGP 数据） |

## 与 AGH 规则的关系

本仓库根目录是 AdGuard Home 的广告拦截规则（`merged.txt`、`aaaa-block.txt`、`ios/`）。
`ss/` 目录是 Shadowsocks 的分流规则，两者用途不同，更新互不影响。

## 已确认不存在的域名（dead.txt）

合并规则：`(seed + gfw + manual + ai-global) − dead`

### AI 服务为什么单独一个源

`gfwlist` / `Loyalsoldier gfw.txt` / `ACL4SSR ProxyGFWlist` / `blackmatrix7 Proxy` 这些主流表
**都不收录**新近的 AI 服务（heygen / pika / ideogram / lumalabs 等）——实测这 4 个源加 12 个
AI 专用规则集，遗漏的 11 个域名里仍有 5 个完全没被任何列表收录。

[VPSDance/ai-proxy-rules](https://github.com/VPSDance/ai-proxy-rules) 是专门做这件事的项目：
每日同步、聚合 v2fly / blackmatrix7 并补全遗漏，分 `global` / `cn` / `coding` / `model` / `media`。
本仓库只取 `global`（海外，322 条域名），覆盖 103 个常用 AI 域名中的 87 个。

上游地址：`rules/surge/global.list`（Clash 风格 DOMAIN-SUFFIX），CI 转成裸域名后参与合并。

`dead.txt` 是**人工复核后**的定稿，CI 里不做探测、不自动增删。判定依据与复活方法写在该文件头部。
本次（2026-12-08）收录 713 条，抽样 45/45 经 Google DoH 确认 NXDOMAIN，且与 AGH 查询日志零交叉。

## 域名审计（只读）

```sh
# 本地或 Actions → Audit SS domains (read-only)
python3 ss/scripts/audit-domains.py --sources ss/sources
```

只做一件事：用 1.1.1.1 与 8.8.8.8 查 A 记录，两边都返回 NXDOMAIN 的列为「疑似不存在」，
输出报告；**不写文件、不提交、不参与合并**。

为什么不自动删除：

| 操作 | 代价 |
|---|---|
| 误删一个**被墙**域名 | 该域名解析回被污染的 IP → 流量进 SS 但目标不可达 → **站点不可用** |
| 保留一个**死**域名 | dnsmasq 每组规则约 112 字节（实测），250–980 条 ≈ 56–220 KB |

风险不对称，所以删除必须人工确认后手动编辑 `sources/seed-domains.txt`。
另外公共解析器（1.1.1.1 / 8.8.8.8）的判断受地域与瞬时抖动影响，
抽样验证过 7 个域名（权威 NS 复核全部 NXDOMAIN），但不足以支撑全量自动删除。
