# AdGuard Rules

两个产物：**DNS 级规则**（给 AdGuard Home）+ **Safari 补充包**（给 AdGuard for iOS）。

## 一、DNS 规则（AdGuard Home）

```
https://raw.githubusercontent.com/Savues/adguard-rules/main/merged.txt
```

**四源合并，309,444 条**（去重约 51%）：

| 源 | 规则数 |
|---|---|
| AdGuard DNS filter | 206,387 |
| CHN: AdRules DNS | 228,293 |
| HaGeZi Light | 91,843 |
| anti-AD | 110,307 |

- 更新：GitHub Actions 每天 UTC 04:00（北京 12:00）
- 格式：AdBlock（`||domain^`），适合 AdGuard Home / Pi-hole
- 实测：R1D 路由器上 88.5 MB 内存，加载 9 秒
- 能力边界：**只能整域封**，无元素隐藏、无路径规则

## 二、Safari 补充包（AdGuard for iOS）

```
https://raw.githubusercontent.com/Savues/adguard-rules/main/ios/safari-supplement.txt
```

**37,358 条**：网络规则 11,783 + 元素隐藏 25,575。

### 设计原则

> 只补路由器 DNS 做不到的事，不把路由器做过的事再做一遍。

| 能力 | DNS 层 | Safari 补充包 |
|---|---|---|
| 元素隐藏（`example.com##.ad`） | ❌ | ✅ 25,575 条 |
| 路径级（`\|\|site.com/showjs?*apids=`） | ❌ 封整站会毁站 | ✅ |
| 定向到某站（`$domain=`） | ❌ 无法全局封 | ✅ |
| 第三方限定（`$third-party`） | ❌ 无法区分 | ✅ 1,833 条 |
| 纯域名（`\|\|doubleclick.net^`） | ✅ 已做 | ⛔ 丢弃 |

### 补充源与保留量

| 源 | 总规则 | 精确重复 | 语义重复 | iOS 不支持 | 路由器已覆盖 | **保留** |
|---|---:|---:|---:|---:|---:|---:|
| anti-AD | 95,088 | 34,032 | 108 | 4 | 60,531 | 413 |
| EasyList China | 17,776 | 8,650 | 2 | 23 | 2,563 | 6,538 |
| ADgk | 9,153 | 2,838 | 34 | 297 | 165 | 5,819 |
| Peter Lowe | 3,579 | 1,693 | 0 | 0 | 1,731 | 155 |
| EasyList | 81,416 | 51,959 | 895 | 304 | 3,825 | 24,433 |

完整审计见 [`ios/stats.md`](ios/stats.md)，每次 CI 运行都会重写。

### 四层去重

1. **精确匹配**：与你已订阅的 6 个 AdGuard iOS 列表逐条比对
2. **语义包含**：`||a.b.com^` 被 `||b.com^` 覆盖；选择器已被通用隐藏规则覆盖
3. **iOS 语法过滤**：正则/scriptlet/`:has-text`/`$redirect`/`$removeparam`/`$replace`/`$csp`/`$app` 等一律剔除
4. **路由器覆盖**：纯 `||domain^` 且域名或父域在 `merged.txt` 中 → 丢弃

### 订阅方法

AdGuard for iOS → 过滤器 → 自定义过滤器 → 添加 URL：

```
https://raw.githubusercontent.com/Savues/adguard-rules/main/ios/safari-supplement.txt
```

> 本文件已取代旧的 `ios/cn-supplement-1.txt` / `cn-supplement-2.txt`（已删除），
> 请删除旧的两个订阅，避免规则重复计数。

## 目录结构

```
adguard-rules/
├── merged.txt                    DNS 规则（309,444 条）
├── update-ios.py                 Safari 补充包生成脚本
├── ios/
│   ├── safari-supplement.txt     37,358 条
│   └── stats.md                  各源贡献审计
└── .github/workflows/
    ├── merge.yml                 DNS 每日合并（UTC 04:00）
    └── update-ios.yml            Safari 补充包每日更新（UTC 20:40）
```

## 注意事项

- **DNS 规则**用于 AdGuard Home / Pi-hole，域名级拦截，无元素隐藏
- **Safari 补充包**用于 Safari 内容拦截器，含元素隐藏
- 两者格式相同但用途不同，不要互相混用
- Safari 每个 content blocker 上限 150,000 条（iOS 15+），当前 37k 无压力
- 手机离开家庭网络后 DNS 规则失效，此时纯域名兜底只剩 anti-AD 的 413 条 —— 这是"严格互补"的代价；
  如需更强离家保护，可在 `update-ios.py` 的 `SOURCES` 里加 EasyPrivacy，或关闭 DNS 覆盖过滤
---

## SS 分流规则（ss/）

给路由器 Shadowsocks 用的分流规则，由 GitHub Actions 每周自动更新。

| 文件 | 用途 | 行数 |
|---|---|---|
| `ss/rules/proxy-domains.txt` | 墙外域名（走代理 DNS） | ~7,500 |
| `ss/rules/cn-routes.txt` | 国内 IP 段（直连） | ~3,870 |

订阅地址：

```
https://raw.githubusercontent.com/Savues/adguard-rules/main/ss/rules/proxy-domains.txt
https://raw.githubusercontent.com/Savues/adguard-rules/main/ss/rules/cn-routes.txt
```

更新机制见 `ss/README.md` 与 workflow `update-ss-rules.yml`。

## 规则使用率实测（2026-12-10）

- 加载 351,195 条，3 天日志内**实际触发 554 条（0.16%）**
- 8 条规则覆盖 50% 拦截，128 条覆盖 90%
- 新增域名 90.5% 来自 HaGeZi multi（该列表每天 release 2 次）
- **换 HaGeZi `light.txt`：实测 0 命中损失**（546 条命中里 multi 覆盖 324、light 321，仅 multi 独有 = 0）
- 2026-12-18 执行：HaGeZi Multi → Light；AGH 规则 356,196 → 309,438 条，RSS 约 100 → 83.5 MB
- 879 条触发规则复测 0 损失；`merge.yml` 已改，workflow commit `58aabcfb`
