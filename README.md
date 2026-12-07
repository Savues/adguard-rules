# AdGuard Rules

两个产物：**DNS 级规则**（给 AdGuard Home）+ **iOS 中文补充**（给 AdGuard for iOS / Safari）。

## 一、DNS 规则（AdGuard Home）

```
https://raw.githubusercontent.com/Savues/adguard-rules/main/merged.txt
```

**四源合并，335,228 条**（去重 51%）：

| 源 | 规则数 |
|---|---|
| AdGuard DNS filter | 200,555 |
| CHN: AdRules DNS | 221,837 |
| HaGeZi Multi NORMAL | 158,895 |
| anti-AD | 108,784 |

- 更新：GitHub Actions 每天 UTC 04:00（北京 12:00）
- 格式：AdBlock（`\|\|domain^`），适合 AdGuard Home / Pi-hole
- 实测：R1D 路由器上 88.5 MB 内存，加载 9 秒

## 二、iOS 中文补充（AdGuard for iOS）

```
https://raw.githubusercontent.com/Savues/adguard-rules/main/ios/cn-supplement-1.txt
https://raw.githubusercontent.com/Savues/adguard-rules/main/ios/cn-supplement-2.txt
```

| 文件 | 规则数 |
|---|---|
| `ios/cn-supplement-1.txt` | 30,510 |
| `ios/cn-supplement-2.txt` | 30,509 |

**为什么需要**：

AdGuard 官方中文列表（`224_optimized`）只有 10,329 条，而 anti-AD 里有 61,056 条官方没有的中文广告域名。

本包 = **anti-AD 独有部分**，剔除已订阅的 6 个官方列表 + iOS 不兼容规则（37 条）。

**剔除的类型**（Safari 内容拦截器不支持）：

```
正则规则     /^(\S+\.)?(webstats?)\./
scriptlet    ##+js(...)  #$#
重定向       $redirect=noop.js
参数移除     $removeparam=fbclid
CSP 注入     $csp=child-src 'none'
响应替换     $replace=/ad/
DNS 专用     $dnstype=A  $denyallow=
uBlock 别名  $3p  $xhr
通配符域名   ||*mistat*.xiaomi.com^
```

**每个文件都在 iOS 内容拦截器的 50,000 条/扩展限制内。**

- 更新：GitHub Actions 每天 UTC 20:40（北京 04:40）
- 基线：AdGuard 官方 6 个 iOS 列表（ID 2/11/3/14/10/224）

## 目录结构

```
adguard-rules/
├── merged.txt                 DNS 规则（335,228 条）
├── merge.sh                   DNS 合并脚本
├── update-ios.py              iOS 补充包生成脚本
├── ios/
│   ├── cn-supplement-1.txt    30,510 条
│   └── cn-supplement-2.txt    30,509 条
└── .github/workflows/
    ├── merge.yml              DNS 每日合并
    └── update-ios.yml         iOS 补充每日更新
```

## 注意事项

- **DNS 规则**用于 AdGuard Home / Pi-hole（域名级拦截，无元素隐藏）
- **iOS 补充**用于 Safari 内容拦截器（支持元素隐藏）
- 两者规则格式相同，但用途不同，不要互相混用
- iOS 补充包只含 anti-AD 的中文域名，不含 EasyList 等国际规则（你已订阅官方 6 个列表）