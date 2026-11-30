import sys
import io
import json
import unittest
import urllib.error
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from aggregate import aggregate, parse_source, AggregationError, fetch_text, github_raw_mirror


def mk(tag, policy):
    return {'tag':tag,'url':f'https://cdn.jsdelivr.net/{tag}.list','policy':policy,'segment':'前段'}


class AggregationTests(unittest.TestCase):
    def test_preserves_order_policy_and_flags(self):
        a=mk('A','direct'); b=mk('B','TikTok服务')
        parts, report=aggregate([a,b], lambda url: {
            a['url']:'HOST-SUFFIX,snssdk.com,OLD\nIP-CIDR,10.0.0.0/8,OLD,no-resolve',
            b['url']:'HOST,tiktok.com,old\nHOST-SUFFIX,snssdk.com,old',
        }[url])
        text=parts['前段']
        self.assertIn('HOST-SUFFIX,snssdk.com,direct',text)
        self.assertIn('HOST-SUFFIX,snssdk.com,TikTok服务',text)
        self.assertIn('IP-CIDR,10.0.0.0/8,direct,no-resolve',text)
        self.assertLess(text.find('HOST-SUFFIX,snssdk.com,direct'),text.find('HOST-SUFFIX,snssdk.com,TikTok服务'))
        self.assertEqual(len(report['完全相同条件但策略不同的冲突']),1)

    def test_removes_exact_duplicates_only(self):
        a=mk('A','默认代理');b=mk('B','默认代理')
        parts,report=aggregate([a,b], lambda _: 'HOST-SUFFIX,github.com,old')
        self.assertEqual(parts['前段'].count('HOST-SUFFIX,github.com,默认代理'),1)
        self.assertEqual(report['移除完全重复规则数'],1)
        self.assertEqual(report['输出规则总数'],1)

    def test_splits_before_after_tiktok(self):
        a=mk('Before','direct'); b=mk('After','默认代理')
        b['segment']='后段'
        parts,report=aggregate([a,b],lambda url: 'HOST,tiktok.com,old')
        self.assertIn('HOST,tiktok.com,direct',parts['前段'])
        self.assertIn('HOST,tiktok.com,默认代理',parts['后段'])
        self.assertEqual(len(report['完全相同条件但策略不同的冲突']),1)

    def test_rejects_unapproved_script_or_config(self):
        a=mk('A','direct')
        with self.assertRaises(AggregationError):
            parse_source('URL-REWRITE,^https://x,hi',a)
        with self.assertRaises(AggregationError):
            parse_source('[mitm]\npassphrase = foo',a)
        with self.assertRaises(AggregationError):
            parse_source('# only comments',a)

    def test_fail_closed_if_one_source_fails(self):
        a=mk('A','direct');b=mk('B','默认代理')
        def fetch(url):
            if url == b['url']:
                raise RuntimeError('下载失败')
            return 'HOST,example.org,direct'
        with self.assertRaises(AggregationError):
            aggregate([a,b],fetch)



class FakeResponse(io.BytesIO):
    def __init__(self, url, data):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


class SourceFailoverTests(unittest.TestCase):
    URL = ('https://cdn.jsdelivr.net/gh/blackmatrix7/ios_rule_script@master/'
           'rule/QuantumultX/Netflix/Netflix.list')
    RAW = ('https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/'
           'rule/QuantumultX/Netflix/Netflix.list')

    def test_mirror_url_is_same_repo_and_ref(self):
        self.assertEqual(github_raw_mirror(self.URL), self.RAW)
        self.assertIsNone(github_raw_mirror('https://evil.example/gh/a/b@main/abc.list'))
        self.assertIsNone(github_raw_mirror(
            'https://cdn.jsdelivr.net/gh/a/b@main/../secret.list'))
        self.assertIsNone(github_raw_mirror(
            'https://cdn.jsdelivr.net/gh/a/b@main/abc.list?token=secret'))
        self.assertIsNone(github_raw_mirror(
            'https://cdn.jsdelivr.net/gh/a/b@main/%2e%2e/abc.list'))

    def test_all_declared_v110_sources_have_safely_derived_raw_mirror(self):
        manifest_path = Path(__file__).resolve().parents[1] / 'sources_v110.json'
        sources = json.loads(manifest_path.read_text(encoding='utf-8'))['sources']
        self.assertEqual(len(sources), 105)
        for item in sources:
            with self.subTest(source=item['tag']):
                mirror = github_raw_mirror(item['url'])
                self.assertIsNotNone(mirror)
                self.assertTrue(mirror.startswith('https://raw.githubusercontent.com/'))
                self.assertTrue(mirror.endswith('.list'))

    def test_cdn_success_keeps_original_download(self):
        seen = []
        def http(req, timeout):
            seen.append(req.full_url)
            return FakeResponse(req.full_url, b'HOST-SUFFIX,example.com,PROXY')
        with patch('aggregate.urllib.request.urlopen', side_effect=http):
            value = fetch_text(self.URL)
        self.assertEqual(value, 'HOST-SUFFIX,example.com,PROXY')
        self.assertEqual(seen, [self.URL])

    def test_http_403_switches_to_raw_without_dropping_source(self):
        seen = []
        def http(req, timeout):
            seen.append(req.full_url)
            if req.full_url == self.URL:
                raise urllib.error.HTTPError(req.full_url, 403, 'Forbidden', None, None)
            self.assertEqual(req.full_url, self.RAW)
            return FakeResponse(self.RAW, b'HOST-SUFFIX,example.com,PROXY')
        with patch('aggregate.urllib.request.urlopen', side_effect=http):
            value = fetch_text(self.URL)
        self.assertIn('HOST-SUFFIX,example.com', value)
        self.assertEqual(seen, [self.URL, self.RAW])

    def test_http_503_switches_to_raw(self):
        def http(req, timeout):
            if req.full_url == self.URL:
                raise urllib.error.HTTPError(req.full_url, 503, 'Unavailable', None, None)
            return FakeResponse(self.RAW, b'HOST,example.org,PROXY')
        with patch('aggregate.urllib.request.urlopen', side_effect=http):
            self.assertEqual(fetch_text(self.URL), 'HOST,example.org,PROXY')

    def test_both_mirrors_fail_closed(self):
        seen = []
        def http(req, timeout):
            seen.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 403, 'Forbidden', None, None)
        with patch('aggregate.urllib.request.urlopen', side_effect=http), \
             patch('aggregate.time.sleep') as sleep:
            with self.assertRaisesRegex(AggregationError, 'CDN及同仓库Raw均不可用'):
                fetch_text(self.URL)
        self.assertEqual(seen, [self.URL, self.RAW, self.URL, self.RAW])
        sleep.assert_called_once_with(1)

    def test_disallowed_redirect_is_not_accepted_or_fallen_back(self):
        seen = []
        def http(req, timeout):
            seen.append(req.full_url)
            return FakeResponse('https://evil.example/inject.list',
                                b'HOST-SUFFIX,inject.com,PROXY')
        with patch('aggregate.urllib.request.urlopen', side_effect=http):
            with self.assertRaisesRegex(AggregationError, '未授权主机'):
                fetch_text(self.URL)
        self.assertEqual(seen, [self.URL])

    def test_untrusted_input_never_fetched(self):
        with patch('aggregate.urllib.request.urlopen') as http:
            with self.assertRaisesRegex(AggregationError, '不允许的资源地址'):
                fetch_text('http://cdn.jsdelivr.net/gh/a/b@main/x.list')
        http.assert_not_called()

if __name__=='__main__': unittest.main()
