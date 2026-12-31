# NetProxy 手机配置

由桌面 `Clash配置.yaml`（2027-01-01）映射生成的 NetProxy（sing-box）配置，供已 root 的 Android 手机使用。

## 使用

1. 在 NetProxy「资源」页添加订阅：SublinkPro 的 mihomo 订阅（`client=mihomo`），只导入节点。
2. 「设置 → 高级配置 → 内核配置 → 完整配置」导入本目录 `config.json` 并保存。
3. 仪表盘启动服务；默认出站模式为 `Rule`（规则分流），需要全局代理时可在仪表盘切到 `Proxy`。

## 映射说明

- 手机 19 个 Mihomo 策略组映射为 19 个 sing-box outbounds：
  - `节点选择` → `Proxy`
  - `广告` 组不单独建，广告规则直接 `reject`
  - 手机 `故障转移`（Mihomo fallback）和 `Auto` 组已去掉；相关默认项和成员改为指向 `Proxy`（`Proxy` 组自身默认 `甲骨文自动选择`）；默认出站模式保持 `Rule`（规则分流）
  - 其余 select / url-test 对应 `selector` / `urltest`，`filter` → `include`，`exclude-filter` → `exclude`
- 手机 46 条规则映射为 51 条 `route.rules`（含 NetProxy 必需的模式、sniff、DNS 劫持、resolve 规则；`MATCH` → `route.final = 漏网之鱼`）
- DNS 使用 NetProxy 默认的 `dns-direct` / `dns-proxy`，`strategy` 设为 `prefer_ipv4`（对应手机 `ipv6: true`）
- DNS 规则只引用纯域名规则集（`sing/dns-*.json`）；sing-box 1.15 不再允许 DNS 规则引用含 `ip_cidr` 的混合规则集，广告 DNS 拦截使用纯域名的 `geosite/category-ads-all`
- `http_clients` 的 `s-download` 不设 `detour`，规则集下载走直连（gh-proxy 镜像），避免启动时依赖尚未就绪的代理出站
- `Zod自动选择` / `Zod美国自动选择` 的 `include` 用 `(^|/)zod` 兼容 NetProxy 节点名前面的订阅前缀
- 所有选择组都包含 5 个自动选择组：`甲骨文自动选择`、`免费自动选择`、`2元自动选择`、`Zod自动选择`、`Zod美国自动选择`

## 注意

- 手机 WiFi 若在 NetProxy「WiFi 绕过/黑名单」里，运行时会是 `Direct`（绕过代理），即使配置模式是 `Rule`；需要走代理时换网络或把该 WiFi 移出绕过名单
- 首次启动会下载规则集，若某个规则集更新失败会保留已有缓存，稍后自动重试

## 规则集来源

现成 sing-box 版本（不自己转）：

- MetaCubeX `meta-rules-dat` sing 分支 geosite SRS：pixiv、telegram、twitter、discord、github、tiktok、google、youtube、bing、microsoft、steam、category-cryptocurrency（替代 blackmatrix7 加密货币）、whatsapp、google-play、private、oracle、gfw、cn、apple、icloud、apple@cn、steam@cn、category-game-platforms-download、category-ai-!cn、google-cn、category-ads-all、googlefcm
- MetaCubeX geoip SRS：geoip/cn
- AWAvenue 官方 `AWAvenue-Ads-Rule-Singbox.json`（替代秋风广告规则）

guizhe 自有规则（`sing/` 由 Actions 自动转换）：

- `sing/hasuki.json`、`sing/custom-direct.json`、`sing/custom-proxy.json`、`sing/custom-proxy-premium.json`
- `sing/ai.json`：由 `rule/AI.yaml` 转换，sing-box 不支持 `IP-ASN`，跳过 1 条（`IP-ASN,20473`），保留 50 条
- `sing/ehgallery.json`：EXhentai 没有现成 geosite，由 blackmatrix7 `EHGallery.yaml` 转换生成
- `sing/dns-*.json`：由 `scripts/clash2sing.py --domains-only` 生成的纯域名版本（hasuki、custom-direct、custom-proxy、custom-proxy-premium、ai、ehgallery），供 DNS 规则引用
