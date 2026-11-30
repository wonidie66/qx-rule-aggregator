#!/usr/bin/env python3
"""Generate a *separate* Shadowrocket profile from published QX V1.10 lists.

This converter never reads private Quantumult X configurations or node tokens.
It converts known routing types in their original order; unknown syntax fails
rather than silently losing policy decisions.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

TYPE_MAP = {
    "HOST": "DOMAIN",
    "HOST-SUFFIX": "DOMAIN-SUFFIX",
    "HOST-KEYWORD": "DOMAIN-KEYWORD",
    "HOST-WILDCARD": "DOMAIN-WILDCARD",
    "IP-CIDR": "IP-CIDR",
    "IP6-CIDR": "IP-CIDR6",
    "IP-ASN": "IP-ASN",
    "USER-AGENT": "USER-AGENT",
}
RESERVED = {"direct": "DIRECT", "reject": "REJECT"}
REPO = "wonidie66/qx-rule-aggregator"
REMOTE_CONF = f"https://raw.githubusercontent.com/{REPO}/main/shadowrocket/Shadowrocket_V1.10.conf"
AD_URL = ("https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/"
          "rule/Shadowrocket/Advertising/Advertising.list")
TIKTOK_URL = ("https://raw.githubusercontent.com/Semporia/TikTok-Unlock/master/"
              "Shadowrocket/TikTok.list")
CHECK_URL = "http://cp.cloudflare.com/generate_204"
NOTICE_EXCLUDE = (
    "(?i)^(?!.*(?:剩余|重置|到期|套餐|流量|订阅|官网|公告|有效期|客服|"
    "traffic|expire|reset|balance|subscription)).+$"
)
REGIONS = {
    "地区-香港": "(?i)(香港|港|\\bHK\\b|Hong.?Kong|🇭🇰)",
    "地区-台湾": "(?i)(台湾|台|\\bTW\\b|Taiwan|🇹🇼)",
    "地区-日本": "(?i)(日本|东京|大阪|\\bJP\\b|Japan|🇯🇵)",
    "地区-新加坡": "(?i)(新加坡|狮城|\\bSG\\b|Singapore|🇸🇬)",
    "地区-美国": "(?i)(美国|美西|美东|\\bUS\\b|USA|United.?States|🇺🇸)",
    "地区-韩国": "(?i)(韩国|首尔|\\bKR\\b|Korea|🇰🇷)",
}


def parse_rules(path: Path, allowed: set[str]) -> tuple[list[str], Counter]:
    lines: list[str] = []
    types: Counter = Counter()
    for lineno, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        row = raw.strip()
        if not row or row.startswith(("#", ";")):
            continue
        fields = [x.strip() for x in row.split(",")]
        if len(fields) < 3 or len(fields) > 4 or not all(fields[:3]):
            raise ValueError(f"{path}:{lineno} malformed rule: {row[:160]}")
        kind, value, policy = fields[:3]
        if kind not in TYPE_MAP:
            raise ValueError(f"{path}:{lineno} unsupported rule type {kind}")
        if policy not in allowed:
            raise ValueError(f"{path}:{lineno} undefined policy {policy}")
        mapped = RESERVED.get(policy, policy)
        tail = fields[3:]
        if tail and tail != ["no-resolve"]:
            raise ValueError(f"{path}:{lineno} unsupported modifier {tail}")
        if tail and kind not in {"IP-CIDR", "IP6-CIDR", "IP-ASN"}:
            raise ValueError(f"{path}:{lineno} no-resolve not applicable to {kind}")
        lines.append(",".join([TYPE_MAP[kind], value, mapped, *tail]))
        types[kind] += 1
    if not lines:
        raise ValueError(f"{path}: no rules to convert")
    return lines, types


def groups(allowed: set[str]) -> list[str]:
    groups_all = allowed - set(RESERVED)
    expected = set(REGIONS) | {
        "节点-自动优选", "节点-稳定备用", "节点-手动选择"
    }
    services = sorted(groups_all - expected)
    if not expected.issubset(groups_all):
        raise ValueError("missing required node/region groups")
    if not services or not all(x.startswith("分流-") for x in services):
        raise ValueError("unexpected service policy group naming")

    out = [
        "[Proxy Group]",
        "# 节点从 Shadowrocket 首页已有的节点/机场订阅中选择；本文件不包含任何节点凭据。",
        f"节点-自动优选 = url-test,policy-regex-filter={NOTICE_EXCLUDE},"
        f"interval=3600,timeout=5,tolerance=100,url={CHECK_URL}",
        f"节点-稳定备用 = fallback,policy-regex-filter={NOTICE_EXCLUDE},"
        f"interval=3600,timeout=5,url={CHECK_URL}",
        "节点-手动选择 = select,PROXY,节点-自动优选,节点-稳定备用,"
        "policy-regex-filter=.*,select=0",
        "",
    ]
    for region, regexp in REGIONS.items():
        out.append(f"{region} = select,policy-regex-filter={regexp},select=0")
    out.append("")
    route_choices = [
        "节点-自动优选", "节点-稳定备用", "节点-手动选择",
        *REGIONS.keys(), "PROXY",
    ]
    for service in services:
        options = route_choices + (["DIRECT"] if service in {
            "分流-苹果服务", "分流-微软服务", "分流-游戏平台"
        } else [])
        out.append(f"{service} = select,{','.join(options)},select=0")
    out.append("")
    return out


def render(before: Path, after: Path, policy_file: Path) -> tuple[str, dict]:
    data = json.loads(policy_file.read_text(encoding="utf-8"))
    allowed = set(data["allowed_policies"])
    required = set(RESERVED) | set(REGIONS) | {
        "分流-海外通用", "分流-TikTok",
    }
    if not required.issubset(allowed):
        raise ValueError("missing necessary routing policies")
    first, a_types = parse_rules(before, allowed)
    last, b_types = parse_rules(after, allowed)
    group_section = groups(allowed)
    config = [
        "# Shadowrocket 测试版 V1.10（由 QX V1.10 规则自动转换）",
        "# 只含公开规则与策略组，不含节点、机场订阅、MITM证书或私有信息。",
        "# 独立 Shadowrocket 原生广告 / Semporia TikTok 规则仍由原作者提供。",
        "# 注意：仅保留静态规则排列，不保证与 Quantumult X 运行时匹配机制完全一致。",
        "",
        "[General]",
        "bypass-system = true",
        "skip-proxy = localhost, *.local, 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16",
        "dns-server = 223.5.5.5,119.29.29.29",
        "fallback-dns-server = system",
        f"update-url = {REMOTE_CONF}",
        "",
        *group_section,
        "[Rule]",
        "# 0. Shadowrocket 原生广告规则。原 QX Rewrite/MITM 功能未迁移。",
        f"RULE-SET,{AD_URL},REJECT",
        "# 局域网/本地地址避免误代理。",
        "DOMAIN,localhost,DIRECT",
        "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
        "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
        "",
        "# 1. 原 QX 前段：保留原始规则行顺序与每条规则所属策略。",
        *first,
        "",
        "# 2. TikTok 独立使用 Semporia 作者提供的 Shadowrocket 原生规则。",
        f"RULE-SET,{TIKTOK_URL},分流-TikTok",
        "",
        "# 3. 原 QX 后段：保留原始规则行顺序与每条规则所属策略。",
        *last,
        "",
        "# 4. 最终兜底；仍需实际验证 Shadowrocket 对重叠规则的匹配行为。",
        "GEOIP,CN,DIRECT",
        "FINAL,分流-海外通用",
        "",
    ]
    counts = a_types + b_types
    report = {
        "source": "QX V1.10 aggregated public files",
        "count": len(first) + len(last),
        "before": len(first),
        "after": len(last),
        "types": dict(counts),
        "groups": len(allowed) - 2,
        "note": "Converted static rules only. Native advertising and TikTok remain external.",
    }
    return "\n".join(config), report


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--before", type=Path, required=True)
    p.add_argument("--after", type=Path, required=True)
    p.add_argument("--policies", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    args = p.parse_args()
    conf, stats = render(args.before, args.after, args.policies)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(conf, encoding="utf-8")
    args.report.write_text(json.dumps(stats, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Shadowrocket 配置已转换：{stats['count']} 条，{stats['groups']} 个策略组")


if __name__ == "__main__":
    main()
