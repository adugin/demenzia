"""No network. Pure rule parsing, route selection and precedence."""

import json
import unittest

import policy


class Routes(unittest.TestCase):
    def test_normalize_and_block_injection(self):
        self.assertEqual(policy.rule("DomAin:EXAMPLE.org."), "example.org")
        self.assertEqual(policy.rule("1.2.3.4/32"), "1.2.3.4")
        self.assertEqual(policy.rule("GEOSITE:ru"), "geosite:category-ru")
        for invalid in (
            None,
            True,
            "1.2.3.4/24",
            "::1",
            "555.4.3.2",
            "198.19.0.2",
            "http://test.org",
            "localhost",
            "*.org/**",
            "a..b",
            "r.*",
            "geosite:",
            "regexp:.*",
            "example.com\nflush ruleset",
            "1.2.3.4;",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                policy.rule(invalid)

    def test_masks_and_groups(self):
        group = {"video": ["domain:movie.org", "full:ads.movie.net:@mobile,@ads"]}
        m = policy.Matcher(["*.example.org", "full:exact.net", "a?.books.net", "geosite:video"], group)
        for name in [
            "media.exAmple.org",
            "a.b.example.org",
            "a5.books.net",
            "exact.net",
            "MOVIE.ORG.",
            "video.movie.org",
            "ads.movie.net",
        ]:
            self.assertTrue(m.match(name), name)
        for name in [
            "example.org",
            "example.org.evil.org",
            "ab5.books.net",
            "x.exact.net",
            "notmovie.org",
            "www.ads.movie.net",
        ]:
            self.assertFalse(m.match(name), name)
        m = policy.Matcher(["geosite:video@ads"], group)
        self.assertFalse(m.match("movie.org"))
        self.assertEqual(m.match("ads.movie.net"), "geosite:video@ads")
        for missing in ("geosite:missing", "geosite:video@missing"):
            with self.assertRaises(ValueError):
                policy.Matcher([missing], group)

    def test_import_host_list_and_amnezia(self):
        self.assertEqual(
            policy.parse_list("! comment\nExample.ORG\nexample.org # same\n*.abc.net\n"),
            ["example.org", "*.abc.net"],
        )
        raw = [
            {"hostname": "demo.org", "ips": ["8.8.8.8"]},
            {"hostname": "", "ips": ["1.1.1.1", "9.9.9.9"]},
            {"ip": "2.2.2.2"},
        ]
        self.assertEqual(policy.parse_list(json.dumps(raw)), ["demo.org", "1.1.1.1", "9.9.9.9", "2.2.2.2"])
        with self.assertRaises(ValueError):
            policy.parse_list("demo.org\n*invalid*")

    def test_inversion_and_management_network(self):
        for mode, selected, other in [
            ("all", True, True),
            ("include", True, False),
            ("exclude", False, True),
        ]:
            policy_data = {"mode": mode, "rules": ["1.2.3.0/24", "demo.org", "192.168.2.0/24"]}
            for query in ["1.2.3.45", "a.demo.org"]:
                self.assertEqual(policy.explain(policy_data, query)["vpn"], selected)
            for query in ["1.2.2.1", "a.org"]:
                self.assertEqual(policy.explain(policy_data, query)["vpn"], other)
            self.assertFalse(policy.explain(policy_data, "192.168.2.200", "192.168.2.0/24")["vpn"])
        for raw in (
            None,
            {},
            {"mode": "include", "rules": []},
            {"mode": "exclude", "rules": ["a.org"] * 2049},
        ):
            with self.assertRaises(ValueError):
                policy.validate(raw)
