#!/usr/bin/env python3
"""Kavort: check a URL before your server fetches it.

The danger this guards against has a name, server side request forgery,
but the plain version is easier. Your app lets someone paste a link. Your
server fetches it. If that link points at your own private network, your
server just knocked on a door only it can reach, carrying its own trust.

Kavort says yes or no, with a reason, before any request is made. It does
not fetch anything itself. DNS answers are handed in by the caller, so the
check stays testable and honest about what it has verified.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

# Hostnames that mean "this machine" or "inside our walls" wherever they
# appear, no matter what DNS says about them.
INTERNAL_SUFFIXES = (".localhost", ".local", ".internal", ".intranet",
                     ".home", ".corp", ".lan")
INTERNAL_NAMES = {"localhost", "metadata.google.internal"}

# A hostname label: letters, digits, hyphens inside, nothing else.
_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


@dataclass(frozen=True)
class Policy:
    """What a fetch is allowed to look like. Defaults are the strict end."""

    allowed_schemes: tuple = ("https",)
    allowed_ports: tuple = (443,)
    allowed_hosts: tuple = ()          # exact hosts; empty means any public host
    allowed_host_suffixes: tuple = ()  # e.g. (".example.com",)
    max_redirects: int = 5


@dataclass
class Decision:
    allowed: bool
    code: str
    reason: str
    url: str
    host: str = ""
    addresses: tuple = field(default_factory=tuple)

    def report(self) -> str:
        mark = "ALLOW" if self.allowed else "REFUSE"
        return f"{mark} [{self.code}] {self.url}  {self.reason}"

    def as_dict(self) -> dict:
        return {"allowed": self.allowed, "code": self.code,
                "reason": self.reason, "url": self.url, "host": self.host,
                "addresses": list(self.addresses)}


def _refuse(code, reason, url, host="", addresses=()):
    return Decision(False, code, reason, url, host, tuple(addresses))


def _unwrap(ip):
    """An IPv4 address wearing an IPv6 coat is still that IPv4 address."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _address_problem(ip) -> str | None:
    """Name why an address is not a public destination, or None if it is."""
    ip = _unwrap(ip)
    if ip.is_loopback:
        return "loopback, this machine talking to itself"
    if ip.is_link_local:
        return "link local, where cloud metadata services live"
    if ip.is_private:
        return "private network space"
    if ip.is_multicast:
        return "multicast, not a single destination"
    if ip.is_reserved:
        return "reserved space"
    if ip.is_unspecified:
        return "the unspecified address"
    if not ip.is_global:
        return "not globally routable"
    return None


def _obfuscated_ip(host: str):
    """Catch addresses written in disguise, the way some resolvers read them.

    2130706433, 0x7f000001, 0177.0.0.1 and 127.1 can all mean 127.0.0.1
    to the library that finally opens the socket. If a host looks like a
    number in any of those costumes, read it as the address it is.
    Returns an ip object, the string "malformed", or None if not numeric.
    """
    parts = host.split(".")
    if len(parts) > 4:
        return None
    values = []
    for part in parts:
        if not part:
            return None
        try:
            if part.lower().startswith("0x"):
                values.append(int(part, 16))
            elif len(part) > 1 and part.startswith("0") and part.isdigit():
                values.append(int(part, 8))
            elif part.isdigit():
                values.append(int(part, 10))
            else:
                return None
        except ValueError:
            return "malformed"
    # inet_aton packing: the last part fills the remaining bytes.
    if any(v > 255 for v in values[:-1]):
        return "malformed"
    last_bits = 8 * (5 - len(values))
    if values[-1] >= (1 << last_bits):
        return "malformed"
    packed = 0
    for v in values[:-1]:
        packed = (packed << 8) | v
    packed = (packed << last_bits) | values[-1]
    return ipaddress.IPv4Address(packed)


def check_url(url, resolver=None, policy: Policy = Policy()) -> Decision:
    """Decide whether fetching `url` is allowed.

    `resolver` is a callable taking a hostname and returning an iterable of
    address strings, the way DNS would answer. For a hostname (not an IP
    literal) a resolver is required: without one Kavort refuses, because
    a name it has not resolved is a name it has not checked. Every address
    the name resolves to must be public. One private answer among public
    ones still refuses, since the socket may pick that one.
    """
    if not isinstance(url, str) or not url.strip():
        return _refuse("EMPTY_URL", "There is no URL to check.", str(url))
    if any(ord(c) < 0x20 or ord(c) == 0x7f for c in url):
        return _refuse("CONTROL_CHARS",
                       "The URL contains control characters.", url)
    try:
        parsed = urlparse(url.strip())
        port = parsed.port
    except ValueError:
        return _refuse("MALFORMED_URL", "The URL does not parse.", url)

    scheme = parsed.scheme.lower()
    if scheme not in policy.allowed_schemes:
        return _refuse("SCHEME_NOT_ALLOWED",
                       f"Scheme '{scheme or 'none'}' is not allowed. "
                       f"Allowed: {', '.join(policy.allowed_schemes)}.", url)
    if parsed.username or parsed.password:
        return _refuse("CREDENTIALS_IN_URL",
                       "The URL carries a username or password. That is "
                       "how a link hides where it really goes.", url)
    host = parsed.hostname
    if not host:
        return _refuse("NO_HOST", "The URL has no host.", url)
    host = host.rstrip(".").lower()
    if "%" in host or "_" in host or " " in host:
        return _refuse("SUSPECT_HOST",
                       f"Host '{host}' contains characters a real "
                       "hostname does not use.", url, host)

    effective_port = port if port is not None else (443 if scheme == "https" else 80)
    if effective_port not in policy.allowed_ports:
        return _refuse("PORT_NOT_ALLOWED",
                       f"Port {effective_port} is not allowed. "
                       f"Allowed: {', '.join(map(str, policy.allowed_ports))}.",
                       url, host)

    if policy.allowed_hosts and host not in policy.allowed_hosts:
        return _refuse("HOST_NOT_ALLOWED",
                       f"Host '{host}' is not on the allow list.", url, host)
    if policy.allowed_host_suffixes and not any(
            host == s.lstrip(".") or host.endswith(s)
            for s in policy.allowed_host_suffixes):
        return _refuse("HOST_NOT_ALLOWED",
                       f"Host '{host}' is outside the allowed domains.",
                       url, host)

    if host in INTERNAL_NAMES or host.endswith(INTERNAL_SUFFIXES):
        return _refuse("INTERNAL_NAME",
                       f"'{host}' is an internal name. It points inside "
                       "your own walls by definition.", url, host)

    # IP literal, plain or disguised.
    literal = None
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        disguised = _obfuscated_ip(host)
        if disguised == "malformed":
            return _refuse("MALFORMED_ADDRESS",
                           f"'{host}' looks like a disguised address and "
                           "does not read cleanly.", url, host)
        literal = disguised
    if literal is not None:
        problem = _address_problem(literal)
        if problem:
            return _refuse("PRIVATE_ADDRESS",
                           f"{host} is {problem}. Your server would be "
                           "fetching from inside its own network.",
                           url, host, (str(_unwrap(literal)),))
        return Decision(True, "PUBLIC_ADDRESS",
                        f"{host} is a public address on an allowed scheme "
                        "and port.", url, host, (str(_unwrap(literal)),))

    # A hostname. Check its shape, then what it resolves to.
    labels = host.split(".")
    if len(labels) < 2 or any(not _LABEL.match(l) for l in labels):
        return _refuse("SUSPECT_HOST",
                       f"'{host}' is not shaped like a public hostname.",
                       url, host)
    if resolver is None:
        return _refuse("DNS_UNCHECKED",
                       f"'{host}' has not been resolved, so where it "
                       "points is unverified. Resolve it and check every "
                       "answer before fetching.", url, host)
    try:
        answers = list(resolver(host))
    except Exception as exc:  # a resolver that fails is a refusal, not a pass
        return _refuse("DNS_FAILED",
                       f"Resolving '{host}' failed ({exc}). Refusing "
                       "rather than guessing.", url, host)
    if not answers:
        return _refuse("DNS_EMPTY",
                       f"'{host}' resolved to nothing.", url, host)
    checked = []
    for answer in answers:
        try:
            ip = ipaddress.ip_address(str(answer))
        except ValueError:
            return _refuse("DNS_GARBAGE",
                           f"DNS answered '{answer}' for '{host}', which "
                           "is not an address.", url, host)
        checked.append(str(_unwrap(ip)))
        problem = _address_problem(ip)
        if problem:
            return _refuse("RESOLVES_PRIVATE",
                           f"'{host}' resolves to {answer}, which is "
                           f"{problem}. The name looks public. The "
                           "destination is not.", url, host, checked)
    return Decision(True, "PUBLIC_HOST",
                    f"'{host}' resolves only to public addresses: "
                    f"{', '.join(checked)}.", url, host, tuple(checked))


def check_redirect_chain(urls, resolver=None, policy: Policy = Policy()):
    """Check a redirect chain hop by hop. Returns (allowed, decisions).

    A public link that redirects to a private address is a private fetch
    wearing a public first step, so every hop gets the full check. A hop
    that drops from https to http is refused too: the second request would
    travel in the open.
    """
    urls = list(urls)
    decisions = []
    if len(urls) - 1 > policy.max_redirects:
        return False, [_refuse("TOO_MANY_REDIRECTS",
                               f"{len(urls) - 1} redirects is over the "
                               f"limit of {policy.max_redirects}.",
                               urls[0] if urls else "")]
    previous_scheme = None
    for url in urls:
        decision = check_url(url, resolver=resolver, policy=policy)
        decisions.append(decision)
        if not decision.allowed:
            return False, decisions
        scheme = urlparse(url).scheme.lower()
        if previous_scheme == "https" and scheme != "https":
            decisions.append(_refuse(
                "DOWNGRADE",
                "A redirect dropped from https to a plainer scheme.", url))
            return False, decisions
        previous_scheme = scheme
    return True, decisions


# A tiny stand-in for DNS so the demo runs offline and says so.
_DEMO_DNS = {
    "example.com": ["93.184.216.34"],
    "news.example.org": ["93.184.216.35"],
    "supplier.example.net": ["10.0.0.7"],
    "mixed.example.net": ["93.184.216.36", "192.168.1.20"],
}


def demo():
    def resolver(host):
        return _DEMO_DNS.get(host, [])

    cases = [
        "https://example.com/invoice/1042",
        "https://169.254.169.254/latest/meta-data/",
        "https://supplier.example.net/price-list",
        "https://mixed.example.net/catalogue",
        "https://2130706433/admin",
        "https://example.com:8443/internal",
    ]
    return [check_url(u, resolver=resolver) for u in cases]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", nargs="?", help="URL to check")
    parser.add_argument("--resolve", action="append", default=[],
                        metavar="IP", help="address the host resolves to "
                        "(repeatable); stands in for a DNS answer")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.url:
        resolver = (lambda host: list(args.resolve)) if args.resolve else None
        decisions = [check_url(args.url, resolver=resolver)]
    else:
        decisions = demo()
        if not args.json:
            print("Demo with stand-in DNS answers. No network is touched.\n")
    if args.json:
        print(json.dumps([d.as_dict() for d in decisions], indent=2))
    else:
        for d in decisions:
            print(d.report())


if __name__ == "__main__":
    main()
