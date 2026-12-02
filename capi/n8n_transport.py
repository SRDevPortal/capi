"""Authenticated N8N HTTPS delivery, pinned to a validated public DNS address."""
import ipaddress
import json
import re
import socket
from urllib.parse import urlsplit

import requests
import urllib3


def configuration(destination):
    url = destination.get_password("n8n_webhook_url", raise_exception=False) or ""
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise ValueError("Use a valid HTTPS N8N production webhook URL") from None
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or port not in (None, 443)
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?", host)
            or "." not in host or host.endswith((".localhost", ".local", ".internal"))
            or not re.fullmatch(r"/webhook/[A-Za-z0-9/_-]+", parsed.path)):
        raise ValueError("Use an HTTPS N8N production /webhook/ URL on port 443 without query parameters")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("Use the public DNS hostname of your N8N server")
    key = destination.get_password("n8n_api_key", raise_exception=False) or ""
    if key and (len(key) > 512 or any(ord(c) < 33 or ord(c) > 126 for c in key)):
        raise ValueError("N8N API key must contain 1-512 printable ASCII characters without spaces")
    return parsed, dict({"Content-Type": "application/json"}, **({"x-capi-key": key} if key else {}))


def public_addresses(host):
    try:
        addresses = list(dict.fromkeys(row[4][0] for row in socket.getaddrinfo(
            host, 443, type=socket.SOCK_STREAM)))
    except OSError:
        raise ValueError("N8N hostname could not be resolved") from None
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError("N8N hostname must resolve only to public internet addresses")
    return addresses


def validate(destination):
    parsed, _ = configuration(destination)
    public_addresses(parsed.hostname)


def send(destination, payload):
    parsed, headers = configuration(destination)
    # Resolve once and connect to that IP. TLS SNI/certificate and HTTP Host retain
    # the configured hostname. No redirects, proxies or automatic POST retries.
    address = public_addresses(parsed.hostname)[0]
    pool = urllib3.HTTPSConnectionPool(
        address, port=443, server_hostname=parsed.hostname,
        assert_hostname=parsed.hostname, cert_reqs="CERT_REQUIRED",
        ca_certs=requests.certs.where())
    try:
        result = pool.urlopen("POST", parsed.path, body=json.dumps(payload).encode("utf-8"),
                              headers=dict(headers, Host=parsed.hostname),
                              timeout=urllib3.Timeout(connect=10, read=70),
                              retries=False, redirect=False)
        response = requests.Response()
        response.status_code = result.status
        response._content = result.data
        response.headers.update(result.headers)
        response.encoding = "utf-8"
        return response
    except (urllib3.exceptions.HTTPError, OSError):
        raise requests.RequestException("N8N delivery failed; outcome may be unknown") from None
    finally:
        pool.close()
