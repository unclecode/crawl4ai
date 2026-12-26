"""SSLCertificate.from_url reads certificate extensions on current pyOpenSSL.

pyOpenSSL 26.2.0 removed X509.get_extension(), so from_url returned None for
every certificate that has an extension, which is every real one.

No network: the socket and SSL context are faked.
"""

import datetime
import ipaddress
import socket

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from crawl4ai import egress_policy
from crawl4ai.ssl_certificate import SSLCertificate


def _self_signed_der() -> bytes:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ext.example")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("ext.example"),
                    x509.DNSName("www.ext.example"),
                    x509.IPAddress(ipaddress.ip_address("192.0.2.1")),
                ]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.DER)


class _FakeSock:
    def __init__(self, der: bytes):
        self._der = der

    def getpeercert(self, binary_form=False):
        return self._der if binary_form else {}

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _FakeContext:
    def wrap_socket(self, sock, server_hostname=None):
        return sock


def test_from_url_returns_certificate_with_extensions(monkeypatch):
    der = _self_signed_der()
    monkeypatch.setattr(socket, "create_connection", lambda *a, **kw: _FakeSock(der))
    monkeypatch.setattr(
        "crawl4ai.ssl_certificate.ssl.create_default_context", _FakeContext
    )
    egress_policy.set_egress_proxy(None)

    cert = SSLCertificate.from_url("https://ext.example/")

    assert cert is not None
    extensions = {e["name"]: e["value"] for e in cert["extensions"]}
    assert extensions["subjectAltName"] == (
        "DNS:ext.example, DNS:www.ext.example, IP Address:192.0.2.1"
    )
    assert "ca=False" in extensions["basicConstraints"]
    assert cert.to_json()
