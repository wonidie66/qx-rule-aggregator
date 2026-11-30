"""Shadowrocket migration tests: preserve source order and every source policy."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.build_shadowrocket import (
    AD_URL, TIKTOK_URL, parse_rules, render, groups, TYPE_MAP,
)


class ShadowrocketBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.before = root / "BeforeTikTok.list"
        self.after = root / "AfterTikTok.list"
        self.policies = root / "policies.json"
        self.policies.write_text(
            json.dumps({
                "allowed_policies": [
                    "direct", "reject", "分流-AI服务", "分流-海外通用",
                    "分流-TikTok", "节点-自动优选", "节点-稳定备用",
                    "节点-手动选择",
                    "地区-香港", "地区-台湾", "地区-日本", "地区-新加坡",
                    "地区-美国", "地区-韩国",
                ]
            }, ensure_ascii=False), encoding="utf-8")

    def sample(self):
        self.before.write_text(
            "# before\n"
            "HOST-SUFFIX,openai.com,分流-AI服务\n"
            "HOST-SUFFIX,douyin.com,direct\n"
            "IP6-CIDR,2001:db8::/32,direct,no-resolve\n",
            encoding="utf-8")
        self.after.write_text(
            "# after\n"
            "HOST-WILDCARD,*.foo.example,分流-海外通用\n"
            "USER-AGENT,Foo*,分流-海外通用\n"
            "IP-ASN,12345,分流-海外通用\n",
            encoding="utf-8")

    def test_native_conversion_and_priority_boundary(self):
        self.sample()
        conf, stats = render(self.before, self.after, self.policies)
        self.assertEqual(stats["count"], 6)
        self.assertIn("DOMAIN-SUFFIX,openai.com,分流-AI服务", conf)
        self.assertIn("DOMAIN-SUFFIX,douyin.com,DIRECT", conf)
        self.assertIn("IP-CIDR6,2001:db8::/32,DIRECT,no-resolve", conf)
        self.assertIn("DOMAIN-WILDCARD,*.foo.example,分流-海外通用", conf)
        self.assertIn("USER-AGENT,Foo*,分流-海外通用", conf)
        self.assertIn("IP-ASN,12345,分流-海外通用", conf)
        before = conf.index("DOMAIN-SUFFIX,openai.com,分流-AI服务")
        tiktok = conf.index("RULE-SET," + TIKTOK_URL + ",分流-TikTok")
        after = conf.index("DOMAIN-WILDCARD,*.foo.example,分流-海外通用")
        self.assertLess(before, tiktok)
        self.assertLess(tiktok, after)
        self.assertLess(conf.index("RULE-SET," + AD_URL), before)
        self.assertIn("FINAL,分流-海外通用", conf)
        self.assertIn("update-url = https://raw.githubusercontent.com/", conf)
        self.assertNotIn("[mitm]", conf.lower())

    def test_undefined_policy_fails_closed(self):
        self.sample()
        self.before.write_text("HOST,example.com,UNDECLARED\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "undefined policy"):
            render(self.before, self.after, self.policies)

    def test_unknown_rule_fails_closed(self):
        self.sample()
        self.after.write_text("UNSUPPORTED,foo,分流-海外通用\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unsupported rule type"):
            render(self.before, self.after, self.policies)

    def test_bad_modifier_fails_closed(self):
        self.sample()
        self.before.write_text("HOST,a.com,分流-AI服务,unexpected\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unsupported modifier"):
            render(self.before, self.after, self.policies)

    def test_no_empty_policy_groups(self):
        self.sample()
        groups_allowed = set(json.loads(self.policies.read_text(encoding="utf-8"))["allowed_policies"])
        group_data = groups(groups_allowed)
        self.assertTrue(any(s.startswith("节点-自动优选 = url-test") for s in group_data))
        self.assertTrue(any(s.startswith("节点-稳定备用 = fallback") for s in group_data))
        self.assertTrue(any(s.startswith("分流-AI服务 = select") for s in group_data))
        self.assertTrue(any(s.startswith("地区-美国 = select") for s in group_data))

    def test_source_policy_and_rule_type_coverage(self):
        repo = Path(__file__).resolve().parents[1]
        from collections import Counter
        keys = set(TYPE_MAP)
        total = Counter()
        for file in ("BeforeTikTok.list", "AfterTikTok.list"):
            lines, counts = parse_rules(
                repo / "rules/v1.10" / file,
                set(json.loads((repo / "config/policies_v110.json").read_text(encoding="utf-8"))["allowed_policies"]))
            total.update(counts)
            self.assertGreater(len(lines), 100)
        self.assertTrue(set(total).issubset(keys))
        self.assertGreater(sum(total.values()), 20000)


if __name__ == "__main__":
    unittest.main()
