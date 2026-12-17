"""Local split-DNS worker. No privileges, route commands or access to private keys."""
import asyncio
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "router")]
import dns.asyncquery
import dns.exception
import dns.flags
import dns.message
import dns.rcode
import dns.rdatatype
import dns.rrset

from policy import Matcher, POOL
from profiles import public_ip


class Targets:
    """Publish a synthetic A record only after the supervisor confirms DNAT."""
    def __init__(self, channel):
        self.channel = channel
        self.entries = {}
        self.cursor = secrets.randbelow(POOL.num_addresses)

    def reserve(self, addresses):
        new = {}
        if len(addresses) > 64:
            raise ValueError("Слишком много адресов в DNS-ответе")
        for target in addresses:
            if target not in self.entries and target not in new:
                if len(self.entries) + len(new) >= 65536:
                    raise ValueError("Исчерпан пул адресов этого подключения")
                public_ip(target)
                self.cursor = self.cursor % (POOL.num_addresses - 2) + 1
                new[target] = str(POOL[self.cursor])
        if new:
            # One SOCK_SEQPACKET frame, addresses only. No user-supplied text.
            frame = b"".join(socket.inet_aton(alias) + socket.inet_aton(real)
                             for real, alias in new.items())
            self.channel.sendall(frame)
            if self.channel.recv(2) != b"A":
                raise OSError("Ошибка установки маршрута")
            self.entries.update(new)
        return [self.entries[ip] for ip in addresses]


def transform(query, reply, selected, targets):
    """Flatten CNAMEs to avoid caching the selected route on a shared canonical name."""
    question = query.question[0]
    if not selected or reply.rcode() != dns.rcode.NOERROR:
        return reply
    if question.rdtype not in (dns.rdatatype.A, dns.rdatatype.AAAA, dns.rdatatype.HTTPS,
                               dns.rdatatype.SVCB, dns.rdatatype.ANY):
        return reply
    result = dns.message.make_response(query)
    result.flags |= dns.flags.RA
    # Do not leave alternative HTTPS/SVCB address hints or v6 paths to a split host.
    if question.rdtype != dns.rdatatype.A:
        return result
    chain = reply.resolve_chaining()
    if not chain.answer:
        return result
    try:
        ips = [public_ip(row.address) for row in chain.answer]
    except ValueError:
        return result
    aliases = targets.reserve(ips)
    result.answer.append(dns.rrset.from_text(question.name, min(chain.minimum_ttl, 10),
                                             "IN", "A", *aliases))
    return result


class LocalDNS(asyncio.DatagramProtocol):
    def __init__(self, address, upstream, matcher, targets):
        self.local = address
        self.upstream = upstream
        self.matcher = matcher
        self.targets = targets
        self.pending = set()
        self.clients = 0

    def local_peer(self, who):
        return who and who[0] in (self.local, "127.0.0.1")

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if self.local_peer(addr) and len(self.pending) < 96 and 12 <= len(data) <= 4096:
            task = asyncio.create_task(self.udp(data, addr))
            self.pending.add(task)
            task.add_done_callback(self.pending.discard)

    async def udp(self, data, who):
        answer = await self.reply(data, False)
        if answer:
            self.transport.sendto(answer, who)

    async def tcp(self, reader, writer):
        self.clients += 1
        try:
            if not self.local_peer(writer.get_extra_info("peername")) or self.clients > 32:
                return
            for _ in range(32):
                async with asyncio.timeout(8):
                    length = int.from_bytes(await reader.readexactly(2), "big")
                    if not 12 <= length <= 4096:
                        return
                    answer = await self.reply(await reader.readexactly(length), True)
                    if not answer:
                        return
                    writer.write(len(answer).to_bytes(2, "big") + answer)
                    await writer.drain()
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            self.clients -= 1
            writer.close()

    async def reply(self, data, tcp):
        try:
            query = dns.message.from_wire(data)
            if query.opcode() or len(query.question) != 1 or query.flags & dns.flags.QR:
                return None
            q = query.question[0]
            if q.rdclass != 1 or q.rdtype in (dns.rdatatype.AXFR, dns.rdatatype.IXFR):
                return None
        except (dns.exception.DNSException, ValueError):
            return None
        try:
            selected = self.matcher.match(q.name.to_text(omit_final_dot=True))
            # Only forward the question. Never pass EDNS Client Subnet upstream.
            request = dns.message.make_query(q.name, q.rdtype, use_edns=0, payload=1232,
                                             want_dnssec=bool(query.ednsflags & dns.flags.DO))
            if tcp:
                answer = await dns.asyncquery.tcp(request, self.upstream, timeout=4)
            else:
                answer, _ = await dns.asyncquery.udp_with_fallback(request, self.upstream, timeout=4)
            answer.id = query.id
            result = transform(query, answer, selected, self.targets)
            limit = 65535 if tcp else min(1232, max(query.payload, 512))
            return result.to_wire(max_size=limit, prefer_truncation=not tcp)
        except (dns.exception.DNSException, OSError, ValueError, TimeoutError):
            result = dns.message.make_response(query)
            result.set_rcode(dns.rcode.SERVFAIL)
            return result.to_wire()


async def serve(channel):
    channel.settimeout(5)
    config = json.loads(channel.recv(65536))
    address = str(ipaddress.IPv4Address(config["bind"]))
    worker = LocalDNS(address, public_ip(config["dns"]), Matcher(config["domains"]), Targets(channel))
    loop = asyncio.get_running_loop()
    closed = asyncio.Event()
    # All control exchanges in reserve() are synchronous on this single loop.
    # Readability between exchanges therefore indicates a supervisor shutdown.
    loop.add_reader(channel, closed.set)
    async with await asyncio.start_server(worker.tcp, address, 0, family=socket.AF_INET) as server:
        port = server.sockets[0].getsockname()[1]
        transport, _ = await loop.create_datagram_endpoint(lambda: worker, local_addr=(address, port))
        try:
            channel.sendall(port.to_bytes(2, "big"))
            await closed.wait()
        finally:
            transport.close()
            loop.remove_reader(channel)


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise PermissionError("DNS должен работать без привилегий")
    with socket.socket(fileno=0) as control:
        asyncio.run(serve(control))
