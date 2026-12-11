# Copyright (c) Microsoft. All rights reserved.

import ipaddress
import socket

import httpx
import pytest

from semantic_kernel.connectors.openapi_plugin.server_url_validator import (
    ServerUrlValidationOptions,
    _normalize_path,
    validate_server_url,
)
from semantic_kernel.exceptions import FunctionExecutionException
from semantic_kernel.utils.public_network_address_validator import try_categorize_non_public_address


@pytest.mark.parametrize(
    ("address", "expected_category"),
    [
        ("127.0.0.1", "loopback"),
        ("127.255.255.254", "loopback"),
        ("169.254.169.254", "link-local"),
        ("169.254.0.1", "link-local"),
        ("10.0.0.1", "private (RFC1918)"),
        ("172.16.0.1", "private (RFC1918)"),
        ("172.31.255.255", "private (RFC1918)"),
        ("192.168.0.1", "private (RFC1918)"),
        ("100.64.0.1", "carrier-grade NAT"),
        ("100.127.255.254", "carrier-grade NAT"),
        ("0.0.0.0", "unspecified"),
        ("224.0.0.1", "multicast"),
        ("239.255.255.255", "multicast"),
        ("240.0.0.1", "reserved"),
        ("255.255.255.255", "reserved"),
        ("198.18.0.1", "benchmarking"),
        ("192.0.2.1", "reserved"),
        ("198.51.100.1", "reserved"),
        ("203.0.113.1", "reserved"),
        ("::1", "loopback"),
        ("::", "unspecified"),
        ("fe80::1", "link-local"),
        ("febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff", "link-local"),
        ("fec0::", "site-local"),
        ("fec0::1", "site-local"),
        ("feff:ffff:ffff:ffff:ffff:ffff:ffff:ffff", "site-local"),
        ("fc00::1", "private (IPv6 ULA)"),
        ("fd00::1", "private (IPv6 ULA)"),
        ("ff00::", "multicast"),
        ("ff02::1", "multicast"),
        ("2001:db8::1", "reserved"),
        ("::ffff:127.0.0.1", "loopback"),
        ("::ffff:169.254.169.254", "link-local"),
        ("64:ff9b::7f00:1", "loopback"),
        ("64:ff9b::a00:1", "private (RFC1918)"),
        ("64:ff9b::a9fe:1", "link-local"),
        ("64:ff9b::", "unspecified"),
        ("64:ff9b:1::808:808", "reserved"),
        ("64:ff9b:1:ffff:ffff:ffff:ffff:ffff", "reserved"),
        ("::7f00:1", "loopback"),
        ("::a00:1", "private (RFC1918)"),
        ("::a9fe:1", "link-local"),
        ("2002:7f00:1::", "loopback"),
        ("2002:a00:1::", "private (RFC1918)"),
        ("2002:a9fe:1::", "link-local"),
        ("2001:0:808:808:0:0:80ff:fffe", "loopback"),
        ("2001:0:808:808:0:0:f5ff:fffe", "private (RFC1918)"),
        ("2001:0:808:808:0:0:5601:fffe", "link-local"),
        ("2001:0:a00:1:0:0:f7f7:f7f7", "private (RFC1918)"),
    ],
)
def test_try_categorize_non_public_address(address: str, expected_category: str):
    blocked, category = try_categorize_non_public_address(address)

    assert blocked is True
    assert category == expected_category


@pytest.mark.parametrize(
    "address",
    [
        "8.8.8.8",
        "1.1.1.1",
        "93.184.216.34",
        "172.15.255.255",
        "172.32.0.1",
        "11.0.0.1",
        "192.169.0.1",
        "100.63.255.255",
        "100.128.0.1",
        "2606:4700:4700::1111",
        "::ffff:8.8.8.8",
        "64:ff9b::808:808",
        "::808:808",
        "2002:808:808::",
        "2001:0:808:808:0:0:f7f7:f7f7",
        "64:ff9b:0:1::1",
        "64:ff9b:2::1",
        "2001:1::1",
    ],
)
def test_try_categorize_non_public_address_allows_public_addresses(address: str):
    blocked, category = try_categorize_non_public_address(address)

    assert blocked is False
    assert category == ""


async def test_validate_server_url_rejects_literal_link_local_ipv4():
    with pytest.raises(FunctionExecutionException, match="link-local"):
        await validate_server_url("https://169.254.169.254/latest/meta-data/")


async def test_validate_server_url_rejects_literal_loopback_ipv6():
    with pytest.raises(FunctionExecutionException, match="loopback"):
        await validate_server_url("https://[::1]/")


@pytest.mark.parametrize("address", ["fec0::", "fec0::1", "feff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"])
async def test_validate_server_url_rejects_literal_site_local_ipv6(address):
    with pytest.raises(FunctionExecutionException, match="site-local"):
        await validate_server_url(f"https://[{address}]/")


@pytest.mark.parametrize(
    "address",
    [
        "64:ff9b::a00:1",
        "64:ff9b:1::808:808",
        "::a00:1",
        "2002:a00:1::",
        "2001:0:808:808:0:0:f5ff:fffe",
    ],
)
async def test_validate_server_url_rejects_non_public_embedded_addresses(address):
    with pytest.raises(FunctionExecutionException, match="host resolves to"):
        await validate_server_url(f"https://[{address}]/")


async def test_validate_server_url_rejects_http_scheme_by_default():
    with pytest.raises(FunctionExecutionException, match="scheme"):
        await validate_server_url("http://api.example.com/")


async def test_validate_server_url_allows_public_https_literal_by_default():
    await validate_server_url("https://1.1.1.1/")


async def test_validate_server_url_rejects_invalid_uri_with_function_execution_exception():
    with pytest.raises(FunctionExecutionException, match="not a valid absolute URI"):
        await validate_server_url("invalid_url")


async def test_validate_server_url_allows_explicit_base_url_for_private_http_address():
    options = ServerUrlValidationOptions(allowed_base_urls=["http://192.168.1.100/v1"])

    await validate_server_url("http://192.168.1.100/v1/orders", options)


async def test_validate_server_url_preserves_explicit_hostname_allowlist_dns_bypass():
    options = ServerUrlValidationOptions(allowed_base_urls=["http://trusted.example.com/v1"])

    async def unexpected_resolver(host: str):
        raise AssertionError("An explicitly trusted URL should not be resolved.")

    await validate_server_url("http://trusted.example.com/v1/orders", options, dns_resolver=unexpected_resolver)


async def test_validate_server_url_rejects_when_allowed_base_urls_do_not_match():
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/v1"])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url("https://api.example.com/v2/orders", options)


@pytest.mark.parametrize("path", ["/api/safe", "/api/safe/orders"])
async def test_validate_server_url_allows_matching_allowed_base_url_path_case(path):
    options = ServerUrlValidationOptions(allowed_base_urls=["https://API.EXAMPLE.COM:443/api/safe"])

    await validate_server_url(f"https://api.example.com{path}", options)


@pytest.mark.parametrize("path", ["/api/SAFE", "/api/SAFE/orders", "/api/private", "/api/safeX"])
async def test_validate_server_url_rejects_non_matching_allowed_base_url_path(path):
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api/safe"])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url(f"https://api.example.com{path}", options)


@pytest.mark.parametrize("url", ["https://10.0.0.5/", "https://[fec0::1]/"])
async def test_validate_server_url_allows_private_network_access_after_scheme_gate(url):
    options = ServerUrlValidationOptions(allow_private_network_access=True)

    await validate_server_url(url, options)


@pytest.mark.parametrize(
    ("address", "expected_category"),
    [
        ("169.254.169.254", "link-local"),
        ("fec0::", "site-local"),
        ("fec0::1", "site-local"),
        ("feff:ffff:ffff:ffff:ffff:ffff:ffff:ffff", "site-local"),
        ("64:ff9b::7f00:1", "loopback"),
        ("64:ff9b:1::808:808", "reserved"),
        ("::7f00:1", "loopback"),
        ("2002:7f00:1::", "loopback"),
        ("2001:0:808:808:0:0:80ff:fffe", "loopback"),
    ],
)
async def test_validate_server_url_blocks_hostname_resolving_to_non_public_address(address, expected_category):
    async def fake_resolver(host: str):
        assert host == "evil.example.com"
        return [address]

    with pytest.raises(FunctionExecutionException, match=expected_category):
        await validate_server_url("https://evil.example.com/latest/meta-data/", dns_resolver=fake_resolver)


async def test_validate_server_url_blocks_hostname_resolving_to_loopback():
    async def fake_resolver(host: str):
        assert host == "attacker.example.com"
        return ["127.0.0.1"]

    with pytest.raises(FunctionExecutionException, match="loopback"):
        await validate_server_url("https://attacker.example.com/api", dns_resolver=fake_resolver)


async def test_validate_server_url_blocks_when_any_resolved_address_is_private():
    async def fake_resolver(host: str):
        assert host == "rebind.example.com"
        return ["93.184.216.34", "10.0.0.1"]

    with pytest.raises(FunctionExecutionException, match="private"):
        await validate_server_url("https://rebind.example.com/", dns_resolver=fake_resolver)


async def test_validate_server_url_allows_hostname_resolving_to_public_ip():
    async def fake_resolver(host: str):
        assert host == "api.example.com"
        return ["93.184.216.34"]

    await validate_server_url("https://api.example.com/", dns_resolver=fake_resolver)


async def test_validate_server_url_blocks_dns_resolution_failure():
    async def fake_resolver(host: str):
        assert host == "unreachable.example.com"
        raise socket.gaierror()

    with pytest.raises(FunctionExecutionException, match="DNS resolution"):
        await validate_server_url("https://unreachable.example.com/", dns_resolver=fake_resolver)


async def test_validate_server_url_blocks_empty_dns_response():
    async def fake_resolver(host: str):
        assert host == "empty-dns.example.com"
        return []

    with pytest.raises(FunctionExecutionException, match="returned no addresses"):
        await validate_server_url("https://empty-dns.example.com/", dns_resolver=fake_resolver)


@pytest.mark.parametrize(
    "addresses",
    [
        ["93.184.216.34", "198.41.0.4"],
        ["2606:4700:4700::1111", "93.184.216.34", "2606:4700:4700::1001"],
        ["64:ff9b::808:808", "::808:808", "2002:808:808::", "2001:0:808:808:0:0:f7f7:f7f7"],
    ],
)
async def test_validate_server_url_returns_validated_addresses_for_pinning(addresses):
    async def fake_resolver(host: str):
        assert host == "api.example.com"
        return addresses

    assert await validate_server_url("https://api.example.com/", dns_resolver=fake_resolver) == [
        ipaddress.ip_address(address) for address in addresses
    ]


async def test_validate_server_url_returns_validated_ipv6_address_for_pinning():
    async def fake_resolver(host: str):
        assert host == "api.example.com"
        return ["2606:2800:220:1:248:1893:25c8:1946"]

    assert await validate_server_url("https://api.example.com/", dns_resolver=fake_resolver) == [
        ipaddress.ip_address("2606:2800:220:1:248:1893:25c8:1946")
    ]


@pytest.mark.parametrize("host", ["93.184.216.34", "[2606:4700:4700::1111]"])
async def test_validate_server_url_returns_no_addresses_for_literal_ip_host(host):
    assert await validate_server_url(f"https://{host}/api") == []


async def test_validate_server_url_returns_no_addresses_for_allowed_base_url():
    options = ServerUrlValidationOptions(allowed_base_urls=["http://api.example.com"])
    assert await validate_server_url("http://api.example.com/api", options) == []


async def test_validate_server_url_returns_no_addresses_when_private_access_is_allowed():
    options = ServerUrlValidationOptions(allow_private_network_access=True)
    assert await validate_server_url("https://internal.example/api", options) == []


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/api/../admin",
        "https://api.example.com/api/%2e%2e/admin",
        "https://api.example.com/api/%2E%2E/admin",
        "https://api.example.com/api/foo/../../admin",
        "https://api.example.com/api//../../admin",
        "https://api.example.com/api//%2e%2e/%2E%2E/admin",
        "https://api.example.com/api//.%2e/%2E./admin",
        "https://api.example.com/api///../../../admin",
        "https://api.example.com/api//../../..",
        "https://api.example.com/api/%2f../../admin",
    ],
)
async def test_validate_server_url_rejects_path_prefix_escape(url):
    """Dot-segment escapes must not satisfy an /api allowlist prefix."""
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api"])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url(url, options)


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/api/./users",
        "https://api.example.com/api//users",
        "https://api.example.com/api//../users",
        "https://api.example.com/api//%2e%2e/users",
        "https://api.example.com/api/users",
        "https://api.example.com/api/",
        "https://api.example.com/api",
    ],
)
async def test_validate_server_url_allows_normalized_paths_under_prefix(url):
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api"])

    assert await validate_server_url(url, options) == []


async def test_validate_server_url_still_rejects_path_that_only_shares_prefix_chars():
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api"])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url("https://api.example.com/apiusers", options)


async def test_validate_server_url_rejects_path_that_only_matches_after_decoding():
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api"])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url("https://api.example.com/admin/%2e%2e/api", options)


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/api/.",
        "https://api.example.com/api/users/..",
        "https://api.example.com/api//..",
    ],
)
async def test_validate_server_url_rejects_terminal_dot_segments_under_trailing_slash_allowlist(url):
    """httpx sends terminal dot segments as bare paths, so an /api/ allowlist must reject them."""
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api/"])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url(url, options)


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/api//.",
        "https://api.example.com/api//../",
    ],
)
async def test_validate_server_url_allows_terminal_dot_segments_normalizing_to_trailing_slash(url):
    """httpx sends /api//. and /api//../ as /api/, matching an /api/ allowlist."""
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api/"])

    assert await validate_server_url(url, options) == []


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/api/.",
        "https://api.example.com/api/users/..",
        "https://api.example.com/api//.",
        "https://api.example.com/api//..",
    ],
)
async def test_validate_server_url_allows_terminal_dot_segments_under_bare_allowlist(url):
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api"])

    assert await validate_server_url(url, options) == []


async def test_validate_server_url_rejects_terminal_dot_segment_under_double_slash_allowlist():
    """httpx sends /api//. as /api/, so an /api// allowlist must reject it."""
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api//"])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url("https://api.example.com/api//.", options)


@pytest.mark.parametrize(
    "allowed_base_url",
    [
        "https://api.example.com/api/",
        "https://api.example.com/api//.",
    ],
)
async def test_validate_server_url_trailing_slash_allowlist_does_not_allow_bare_path(allowed_base_url):
    options = ServerUrlValidationOptions(allowed_base_urls=[allowed_base_url])

    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url("https://api.example.com/api", options)


async def test_validate_server_url_terminal_dot_allowlist_allows_bare_path():
    """An allowlist ending in /api/. normalizes to bare /api in httpx, so it allows bare /api."""
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api/."])

    assert await validate_server_url("https://api.example.com/api", options) == []


@pytest.mark.parametrize("decode_percent_encoded", [False, True])
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api//../../admin", "/admin"),
        ("/api///../../../admin", "/admin"),
        ("/api//..", "/api"),
        ("/api//../", "/api/"),
        ("/api//.", "/api/"),
        ("/api/.", "/api"),
        ("/api/users/..", "/api"),
        ("/api//users", "/api//users"),
        ("/api///users/", "/api///users/"),
        ("/api//../../..", "/"),
        ("//../..", "/"),
        ("/../../admin", "/admin"),
    ],
)
def test_normalize_path_pops_internal_empty_segments_but_preserves_root(path, expected, decode_percent_encoded):
    assert _normalize_path(path, decode_percent_encoded) == expected


@pytest.mark.parametrize(
    "path",
    [
        "/api/.",
        "/api/users/..",
        "/api//.",
        "/api//..",
        "/api//../",
        "/api//users",
        "/api///users/",
        "/api//../../admin",
        "/api///../../../admin",
        "/api/../admin",
        "/api/./users",
        "/..",
        "/../..",
        "//../..",
        "/api//../../..",
    ],
)
def test_normalize_path_matches_httpx_wire_path(path):
    httpx_wire_path = httpx.URL(f"https://api.example.com{path}").raw_path.decode("ascii").partition("?")[0]
    assert _normalize_path(path, decode_percent_encoded=False) == httpx_wire_path


async def test_validate_server_url_preserves_empty_segment_in_allowlist():
    options = ServerUrlValidationOptions(allowed_base_urls=["https://api.example.com/api//"])

    assert await validate_server_url("https://api.example.com/api//users", options) == []
    with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
        await validate_server_url("https://api.example.com/api/users", options)


def _wrap_ipv4(form: str, target: str) -> ipaddress.IPv6Address:
    """Carry an IPv4 address inside an IPv6 one using the encoding named by `form`."""
    packed = ipaddress.IPv4Address(target).packed
    if form == "mapped":  # RFC 4291
        return ipaddress.IPv6Address(b"\x00" * 10 + b"\xff\xff" + packed)
    if form == "nat64":  # RFC 6052, well-known prefix 64:ff9b::/96
        return ipaddress.IPv6Address(b"\x00\x64\xff\x9b" + b"\x00" * 8 + packed)
    if form == "6to4":  # RFC 3056, the IPv4 address is bits 16-47
        return ipaddress.IPv6Address(b"\x20\x02" + packed + b"\x00" * 10)
    if form == "teredo":  # RFC 4380, the client IPv4 is stored with its bits inverted
        return ipaddress.IPv6Address(b"\x20\x01\x00\x00" + b"\x00" * 8 + bytes(byte ^ 0xFF for byte in packed))
    raise ValueError(form)


IPV6_WRAPPER_FORMS = ["mapped", "nat64", "6to4", "teredo"]


def test_azure_wireserver_is_blocked():
    """168.63.129.16 is publicly routable, so no range check reaches it."""
    assert try_categorize_non_public_address("168.63.129.16") == (True, "cloud metadata (Azure WireServer)")


@pytest.mark.parametrize("form", IPV6_WRAPPER_FORMS)
@pytest.mark.parametrize(
    "target",
    ["169.254.169.254", "168.63.129.16", "100.100.100.200", "192.0.0.192", "10.0.0.5", "127.0.0.1"],
)
def test_ipv6_wrapper_carrying_a_blocked_ipv4_is_blocked(form: str, target: str):
    blocked, _ = try_categorize_non_public_address(_wrap_ipv4(form, target))

    assert blocked is True


@pytest.mark.parametrize("form", IPV6_WRAPPER_FORMS)
@pytest.mark.parametrize("target", ["1.1.1.1", "8.8.8.8", "93.184.216.34"])
def test_ipv6_wrapper_carrying_a_public_ipv4_is_allowed(form: str, target: str):
    assert try_categorize_non_public_address(_wrap_ipv4(form, target)) == (False, "")


def _nat64_local_use(prefix_length: int, target: str) -> ipaddress.IPv6Address:
    """Embed an IPv4 address in the RFC 8215 local-use prefix at one of RFC 6052's lengths."""
    packed = ipaddress.IPv4Address(target).packed
    address = bytearray(16)
    address[0:6] = b"\x00\x64\xff\x9b\x00\x01"
    if prefix_length == 96:
        address[12:16] = packed
    elif prefix_length == 64:
        address[9:13] = packed
    elif prefix_length == 56:
        address[7] = packed[0]
        address[9:12] = packed[1:4]
    elif prefix_length == 48:
        address[6:8] = packed[0:2]
        address[9:11] = packed[2:4]
    return ipaddress.IPv6Address(bytes(address))


@pytest.mark.parametrize("prefix_length", [96, 64, 56, 48])
@pytest.mark.parametrize("target", ["1.1.1.1", "169.254.169.254"])
def test_nat64_local_use_prefix_is_blocked_at_every_embedding_length(prefix_length: int, target: str):
    """The translator's prefix length is configuration, so the whole prefix is refused, not decoded."""
    blocked, category = try_categorize_non_public_address(_nat64_local_use(prefix_length, target))

    assert (blocked, category) == (True, "NAT64 local-use prefix")


@pytest.mark.parametrize(
    "address",
    [
        "https://168.63.129.16/machine/",
        "https://[::ffff:168.63.129.16]/machine/",
        "https://[64:ff9b::169.254.169.254]/latest/meta-data/",
        "https://[2002:a9fe:a9fe::]/latest/meta-data/",
        "https://[2001:0:4136:e378:8000:63bf:3fff:fdd2]/",
    ],
)
async def test_validate_server_url_rejects_metadata_forms(address: str):
    with pytest.raises(FunctionExecutionException):
        await validate_server_url(address)
