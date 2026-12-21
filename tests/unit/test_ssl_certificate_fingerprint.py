"""SSLCertificate.fingerprint is the 64-character SHA-256 of the DER certificate.

OpenSSL's X509.digest() returns the colon-separated hex digest as ASCII bytes, so
calling .hex() on it encoded those bytes a second time and produced a 190-character
string that never matched a certificate's SHA-256 fingerprint.

No network: socket.create_connection is replaced with a recorder.
"""

import hashlib
import socket

import OpenSSL.crypto
import pytest

from crawl4ai import egress_policy
from crawl4ai.ssl_certificate import SSLCertificate


def _self_signed_der() -> bytes:
    """Build a certificate in memory and return its DER bytes."""
    key = OpenSSL.crypto.PKey()
    key.generate_key(OpenSSL.crypto.TYPE_RSA, 2048)
    cert = OpenSSL.crypto.X509()
    cert.get_subject().CN = "fingerprint.example"
    cert.set_serial_number(1)
    cert.gmtime_adj_notBefore(0)
    cert.gmtime_adj_notAfter(3600)
    cert.set_issuer(cert.get_subject())
    cert.set_pubkey(key)
    cert.sign(key, "sha256")
    return OpenSSL.crypto.dump_certificate(OpenSSL.crypto.FILETYPE_ASN1, cert)


class _FakeSock:
    def __init__(self, der: bytes):
        self._der = der

    def sendall(self, data):
        pass

    def recv(self, n):
        return b""

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _FakeSSLSock(_FakeSock):
    def getpeercert(self, binary_form=False):
        return self._der if binary_form else {}


class _FakeContext:
    def __init__(self, der: bytes):
        self._der = der

    def wrap_socket(self, sock, server_hostname=None):
        return _FakeSSLSock(self._der)


@pytest.fixture
def der():
    return _self_signed_der()


@pytest.fixture
def offline(monkeypatch, der):
    monkeypatch.setattr(
        socket, "create_connection", lambda addr, *a, **kw: _FakeSock(der)
    )
    monkeypatch.setattr(
        "crawl4ai.ssl_certificate.ssl.create_default_context", lambda: _FakeContext(der)
    )
    egress_policy.set_egress_proxy(None)
    yield
    egress_policy.set_egress_proxy(None)


def test_fingerprint_is_the_sha256_of_the_der_certificate(offline, der):
    cert = SSLCertificate.from_url("https://fingerprint.example/")

    assert cert is not None
    assert cert.fingerprint == hashlib.sha256(der).hexdigest()
    assert len(cert.fingerprint) == 64
    assert cert.fingerprint == cert.fingerprint.lower()


def test_fingerprint_survives_json_export(offline, der):
    cert = SSLCertificate.from_url("https://fingerprint.example/")

    assert cert is not None
    assert hashlib.sha256(der).hexdigest() in cert.to_json()


def test_fingerprint_matches_the_exported_der(offline):
    cert = SSLCertificate.from_url("https://fingerprint.example/")

    assert cert is not None
    exported = cert.to_der()
    assert exported is not None
    assert cert.fingerprint == hashlib.sha256(exported).hexdigest()
