import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kavort import Policy, check_redirect_chain, check_url, demo

PUBLIC = lambda host: ["93.184.216.34"]


def test_public_host_allowed():
    d = check_url("https://example.com/invoice/1042", resolver=PUBLIC)
    assert d.allowed and d.code == "PUBLIC_HOST"


def test_metadata_address_refused():
    d = check_url("https://169.254.169.254/latest/meta-data/")
    assert not d.allowed and d.code == "PRIVATE_ADDRESS"


def test_loopback_and_private_literals_refused():
    for url in ("https://127.0.0.1/admin", "https://10.0.0.7/",
                "https://192.168.1.20/", "https://172.16.0.5/",
                "https://[::1]/", "https://0.0.0.0/"):
        assert not check_url(url).allowed, url


def test_ipv4_mapped_ipv6_unwrapped():
    d = check_url("https://[::ffff:127.0.0.1]/admin")
    assert not d.allowed and d.code == "PRIVATE_ADDRESS"


def test_disguised_addresses_refused():
    for url in ("https://2130706433/admin",      # 127.0.0.1 as one number
                "https://0x7f000001/admin",      # hex
                "https://0177.0.0.1/admin",      # octal first part
                "https://127.1/admin"):          # short form
        d = check_url(url)
        assert not d.allowed, url


def test_public_literal_allowed():
    d = check_url("https://93.184.216.34/")
    assert d.allowed and d.code == "PUBLIC_ADDRESS"


def test_name_resolving_private_refused():
    d = check_url("https://supplier.example.net/price-list",
                  resolver=lambda h: ["10.0.0.7"])
    assert not d.allowed and d.code == "RESOLVES_PRIVATE"


def test_one_private_answer_among_public_refuses():
    d = check_url("https://mixed.example.net/",
                  resolver=lambda h: ["93.184.216.36", "192.168.1.20"])
    assert not d.allowed and d.code == "RESOLVES_PRIVATE"


def test_hostname_without_resolver_refused():
    d = check_url("https://example.com/")
    assert not d.allowed and d.code == "DNS_UNCHECKED"


def test_dns_failure_and_empty_refuse():
    def boom(host):
        raise OSError("nope")
    assert check_url("https://example.com/", resolver=boom).code == "DNS_FAILED"
    assert check_url("https://example.com/",
                     resolver=lambda h: []).code == "DNS_EMPTY"
    assert check_url("https://example.com/",
                     resolver=lambda h: ["not-an-ip"]).code == "DNS_GARBAGE"


def test_internal_names_refused():
    for url in ("https://localhost/admin", "https://db.internal/",
                "https://printer.local/", "https://metadata.google.internal/"):
        d = check_url(url, resolver=PUBLIC)
        assert not d.allowed and d.code == "INTERNAL_NAME", url


def test_scheme_and_port_rules():
    assert check_url("http://example.com/", resolver=PUBLIC).code == \
        "SCHEME_NOT_ALLOWED"
    assert check_url("file:///etc/passwd").code == "SCHEME_NOT_ALLOWED"
    assert check_url("https://example.com:8443/",
                     resolver=PUBLIC).code == "PORT_NOT_ALLOWED"
    assert check_url("https://example.com:443/", resolver=PUBLIC).allowed


def test_credentials_in_url_refused():
    d = check_url("https://example.com@127.0.0.1/admin")
    assert not d.allowed and d.code == "CREDENTIALS_IN_URL"


def test_suspect_hosts_refused():
    for url in ("https://exa_mple.com/", "https://example/",
                "https://-bad.example.com/"):
        assert not check_url(url, resolver=PUBLIC).allowed, url


def test_allow_list():
    policy = Policy(allowed_host_suffixes=(".example.com",))
    assert check_url("https://files.example.com/a.pdf",
                     resolver=PUBLIC, policy=policy).allowed
    assert check_url("https://example.com.evil.net/a.pdf",
                     resolver=PUBLIC, policy=policy).code == "HOST_NOT_ALLOWED"
    exact = Policy(allowed_hosts=("example.com",))
    assert not check_url("https://other.example.com/",
                         resolver=PUBLIC, policy=exact).allowed


def test_trailing_dot_and_case_normalised():
    d = check_url("https://EXAMPLE.com./", resolver=PUBLIC)
    assert d.allowed and d.host == "example.com"


def test_redirect_to_private_refused():
    ok, decisions = check_redirect_chain(
        ["https://example.com/go", "https://10.0.0.7/admin"], resolver=PUBLIC)
    assert not ok and decisions[-1].code == "PRIVATE_ADDRESS"


def test_redirect_chain_public_allowed():
    ok, decisions = check_redirect_chain(
        ["https://example.com/go", "https://news.example.org/story"],
        resolver=PUBLIC)
    assert ok and len(decisions) == 2


def test_too_many_redirects():
    urls = [f"https://example.com/{i}" for i in range(9)]
    ok, decisions = check_redirect_chain(urls, resolver=PUBLIC)
    assert not ok and decisions[0].code == "TOO_MANY_REDIRECTS"


def test_empty_and_control_characters():
    assert check_url("").code == "EMPTY_URL"
    assert check_url("https://example.com/\x01").code == "CONTROL_CHARS"


def test_demo_scenes():
    decisions = demo()
    assert [d.allowed for d in decisions] == \
        [True, False, False, False, False, False]
