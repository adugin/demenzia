"""Test dnspython transformations without requesting a network connection."""

import socket
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu")]
import dnsworker
import dns.message
import dns.flags
import dns.rrset
import dns.rcode
import splitdns


class SplitDNS(unittest.TestCase):
    @staticmethod
    def sample():
        query = dns.message.make_query("selected.example.", "A")
        answer = dns.message.make_response(query)
        answer.flags |= dns.flags.AD
        answer.answer.append(dns.rrset.from_text("selected.example.", 180, "IN", "CNAME", "cdn.example."))
        answer.answer.append(dns.rrset.from_text("cdn.example.", 60, "IN", "A", "8.8.8.8"))
        # Parsing the wire rebuilds dnspython's section index used for chaining.
        return query, dns.message.from_wire(answer.to_wire())

    def test_no_shared_cname_or_dnssec_assertion(self):
        query, reply = self.sample()
        control = Mock()
        control.recv.return_value = b"A"
        pool = dnsworker.Targets(control)
        plain = dnsworker.transform(query, reply, False, pool)
        self.assertIs(plain, reply)
        masked = dnsworker.transform(query, reply, True, pool)
        self.assertEqual(len(masked.answer), 1)
        self.assertEqual(masked.answer[0].name.to_text(), "selected.example.")
        self.assertLessEqual(masked.answer[0].ttl, 10)
        self.assertFalse(masked.flags & dns.flags.AD)
        mapped = masked.answer[0][0].address
        self.assertTrue(mapped.startswith(("198.18.", "198.19.")))
        self.assertEqual(pool.reserve(["8.8.8.8"]), [mapped])
        control.sendall.assert_called_once_with(socket.inet_aton(mapped) + socket.inet_aton("8.8.8.8"))
        self.assertEqual(plain.answer[-1][0].address, "8.8.8.8")

    def test_preserve_shield_and_suppress_alternate_paths(self):
        query, reply = self.sample()
        reply.set_rcode(dns.rcode.NXDOMAIN)
        self.assertIs(dnsworker.transform(query, reply, True, None), reply)
        for qtype in ("HTTPS", "SVCB", "AAAA"):
            q = dns.message.make_query("selected.example.", qtype)
            self.assertFalse(dnsworker.transform(q, dns.message.make_response(q), True, None).answer)

    def test_ack_required_and_packet_boundaries(self):
        control = Mock()
        control.recv.return_value = b""
        pool = dnsworker.Targets(control)
        with self.assertRaises(OSError):
            pool.reserve(["8.8.8.8"])
        self.assertEqual(pool.entries, {})
        for private in ("192.168.2.1", "10.247.1.1", "169.254.169.254", "198.19.0.2", "127.0.0.1"):
            with self.assertRaises(ValueError):
                pool.reserve([private])
        guard = Mock()
        for bad in (b"", b"7", b"\0" * 513):
            control.recv.return_value = bad
            with self.assertRaises(RuntimeError):
                splitdns.handle(control, guard)
        guard.add_targets.assert_not_called()

    def test_no_proxy_for_unrelated_hosts(self):
        local = dnsworker.LocalDNS("10.247.4.2", "1.1.1.1", None, None)
        self.assertFalse(local.local_peer(("1.1.1.1", 30000)))
        self.assertFalse(local.local_peer(("192.168.2.210", 30000)))
        self.assertTrue(local.local_peer(("10.247.4.2", 30000)))


if __name__ == "__main__":
    unittest.main()
