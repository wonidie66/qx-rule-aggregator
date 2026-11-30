# Shadowrocket V1.10 分流兼容测试版

> **状态：测试候选。** 已确认 Shadowrocket 支持 DOMAIN/DOMAIN-SUFFIX/DOMAIN-KEYWORD、IP-CIDR、IP-CIDR6、IP-ASN、USER-AGENT、RULE-SET、策略组等语法。仍需在 iPhone 的 Shadowrocket 中确认实际兼容性，不能宣称与 Quantumult X 分流行为完全等价。

## 设计

- GitHub 每次生成 Quantumult X V1.10 两份规则后，使用 `scripts/build_shadowrocket.py` 读取规则并另行输出 `shadowrocket/Shadowrocket_V1.10.conf`。
- 仅转换**已识别的8种静态规则类型**。例如 `HOST-SUFFIX` → `DOMAIN-SUFFIX`，`IP6-CIDR` → `IP-CIDR6`，`direct` → `DIRECT`。不识别的类型直接报错，不静默丢弃。
- 逐条保留原始策略分组和前后顺序，使用 Shadowrocket `[Proxy Group]` 提供24个节点/业务策略分组。
- 广告位于规则前端：直接引用 blackmatrix7 的 Shadowrocket 原生 [Advertising.list](https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Shadowrocket/Advertising/Advertising.list)，**不复制发布它的原始文件**。
- TikTok 位于 QX 前段与后段之间：直接引用 [Semporia 的 Shadowrocket 规则](https://raw.githubusercontent.com/Semporia/TikTok-Unlock/master/Shadowrocket/TikTok.list)，与原有 QX TikTok 规则不保证逐条等价。
- 不包含任何机场节点密码、订阅 URL、MITM 证书；用户的机场节点必须**在 Shadowrocket 首页单独添加/订阅**。
- 生成 Shadowrocket 版本失败不会跳过 QX 的既有安全审计，也不会自动删减 QX 规则。两者保持不同文件路径。

## 配置文件入口（合并并发布成功后才能打开）

```text
https://raw.githubusercontent.com/wonidie66/qx-rule-aggregator/main/shadowrocket/Shadowrocket_V1.10.conf
```

如果本文件不存在，说明还没有合并或运行成功，不能将此 URL 当成已发布文件。

## iPhone 使用方法

1. 在 Shadowrocket 首页先导入/更新机场节点订阅，选择一个可以连通的节点。
2. 进入 **配置（Config）→ 右上角 + → 输入上面的 .conf 远程地址**，下载并选择该配置作为当前配置。各版本 UI 位置可能略有不同。
3. 在首页将 **全局路由（Global Routing）** 设为 **配置（Config）**，而不是代理（Proxy）/直连（Direct）。
4. 在 Shadowrocket 的策略组选项中检查 `节点-自动优选`、`节点-稳定备用`、`节点-手动选择`、`分流-AI服务`、`分流-TikTok` 等是否出现，并选择实际可用的节点。部分区域无节点时可能显示为空。
5. 测试微信、支付宝、拼多多、小程序、国内抖音、ChatGPT、Gemini、YouTube、GitHub、TikTok、广告拦截；出现无法访问时先检查 Shadowrocket 的请求日志是否匹配到预期策略。
6. 之后机场**节点订阅**与这份**规则配置**分别更新。GitHub 的规则更新不会修改你设备中的私有订阅；需要根据客户端设置更新配置文件，不能以更新节点订阅替代更新规则配置。

## 与 QX 的重要区别

- 本文件把约2.2万条静态分流规则**内嵌于 Shadowrocket .conf**，不在每个业务域名上创建额外的几十个远程 RULE-SET。文件较大，解析性能仍需真机验证。
- Shadowrocket 的规则优先级和域名/IP 解析机制与 QX 不必然一致；保留源文件顺序不代表最终命中结果完全一致。
- 独立 Shadowrocket Advertising.list 含少量 URL-REGEX，可能需 HTTPS 解密才能在相关请求上生效；本文**不自动启用 MITM**，也没有迁移 QX 的 Rewrite 脚本。
- USER-AGENT 匹配要求客户端有相应可用数据；部分加密连接可能无法观察到。
- TikTok 是否能解锁取决于代理出口 IP 是否受支持；**仅加入分流规则不能保证换区或免拔卡**。
- 订阅源中的“官网”“流量”“到期”等信息节点会尽量被自动组过滤，但这是名称正则而非严格多维成本/原生住宅 IP 分级算法。
- 如果自动策略出现空列表或缺少节点，先使用手动选择与首页代理节点核实；请不要把实际机场订阅 URL 发到 GitHub。

## 回退

始终保留原先 Shadowrocket 配置作为备份；如测试发生异常，切回原配置。Quantumult X 的两份已验收规则文件完全不受本测试版影响。

## 2026-11-30：用户自定义 General 参数替换

- 已将用户指定的 `proxy-dns-server`、`skip-proxy`、`dns-server`、`fallback-dns-server`、`direct-dns-server`、`ipv6`、`prefer-ipv6`、`dns-direct-system`、`private-ip-answer`、`icmp-auto-reply`、`hijack-dns`、`udp-policy-not-supported-behaviour`、`block-quic` 完整写入 `scripts/build_shadowrocket.py`，保证每次 GitHub 定期转换都会再次使用该段，而非被旧默认值覆盖。
- **额外保留** `update-url` 指向本仓库的 Shadowrocket 配置，以维持客户端远程更新；此项未出现在用户提供的片段中，但为现有维护设计所需。
- **配置原值优先**：用户注释声称“开启 IPv6”，而 `ipv6 = false` 实际表示关闭。当前不擅自把 `false` 改成 `true`，请以后以参数为准。
- **待真机核验**：`hijack-dns = any:53` 的可接受性尚未由本仓库的测试确证；部分社区配置使用 `:53` 或明确 `IP:53`。如 Shadowrocket 加载配置时提示格式错误，应优先排查此项，再根据客户端实际支持语法调整。自动测试仅验证文本生成，并不能证明客户端语义和性能。
- `private-ip-answer = false` 可能使某些返回私有地址的域名被判为 DNS 劫持并代理，局域网和内部服务需要进行实际访问测试。
- `block-quic = always-allow` 是不主动屏蔽 QUIC，而非对特定代理协议连接必然可用的承诺。
