"""实验室证书：一个私有 CA + 若张叶子证书。

这些证书只用于游戏实验环境，浏览器校验由判定器/隔离浏览器显式信任 certs/lab-ca.pem。
第一次启动时自动生成，也可用 `python scripts/gen_certs.py --force` 重新生成。
"""
from __future__ import annotations

import datetime as dt
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

CERT_DIR = Path(__file__).resolve().parent.parent.parent / "certs"
CA_KEY = CERT_DIR / "lab-ca-key.pem"
CA_CERT = CERT_DIR / "lab-ca.pem"

# (文件名, CN, SAN 列表)
LEAVES = [
    ("alpha", "alpha.lab", ["alpha.lab"]),
    ("beta", "beta.lab", ["beta.lab"]),
    ("app", "app.lab", ["app.lab"]),
    ("wildcard", "*.lab.local", ["*.lab.local", "lab.local"]),
    # 已过期证书：用于第 16 关"证书过期"事故
    ("expired", "expired.lab", ["expired.lab"], -30, -1),
]


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _write_key(key: rsa.RSAPrivateKey, path: Path) -> None:
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def ensure_certs(force: bool = False) -> Path:
    """生成 CA 与预置叶子证书，返回证书目录。"""
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    if force or not CA_CERT.exists() or not CA_KEY.exists():
        ca_key = _key()
        now = dt.datetime.now(dt.timezone.utc)
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NetOps Quest Lab CA")]))
            .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NetOps Quest Lab CA")]))
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False,
                                         encipher_only=False, decipher_only=False), critical=True)
            .sign(ca_key, hashes.SHA256())
        )
        _write_key(ca_key, CA_KEY)
        CA_CERT.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
        force = True  # CA 变了，叶子全部重签

    ca_key = serialization.load_pem_private_key(CA_KEY.read_bytes(), password=None)
    ca_cert = x509.load_pem_x509_certificate(CA_CERT.read_bytes())
    for leaf in LEAVES:
        stem, cn, sans = leaf[0], leaf[1], leaf[2]
        offset_before = leaf[3] if len(leaf) > 3 else -1
        offset_after = leaf[4] if len(leaf) > 4 else 825
        cert_path = CERT_DIR / f"{stem}.pem"
        key_path = CERT_DIR / f"{stem}-key.pem"
        if force or not cert_path.exists() or not key_path.exists():
            key = _key()
            now = dt.datetime.now(dt.timezone.utc)
            cert = (
                x509.CertificateBuilder()
                .subject_name(_name(cn))
                .issuer_name(ca_cert.subject)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now + dt.timedelta(days=offset_before))
                .not_valid_after(now + dt.timedelta(days=offset_after))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(s) for s in sans]), critical=False)
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(
                    x509.KeyUsage(digital_signature=True, content_commitment=False,
                                  key_encipherment=True, data_encipherment=False,
                                  key_agreement=False, encipher_only=False, decipher_only=False,
                                  key_cert_sign=False, crl_sign=False),
                    critical=True,
                )
                .sign(ca_key, hashes.SHA256())
            )
            _write_key(key, key_path)
            cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return CERT_DIR


def issue_leaf(cn: str, sans: list[str], out_cert: Path, out_key: Path) -> None:
    """玩家工具：用实验室 CA 重签一张带正确 SAN 的证书。"""
    ca_key = serialization.load_pem_private_key(CA_KEY.read_bytes(), password=None)
    ca_cert = x509.load_pem_x509_certificate(CA_CERT.read_bytes())
    key = _key()
    now = dt.datetime.now(dt.timezone.utc)
    san_names = [x509.DNSName(s) for s in sans]
    for s in sans:
        try:
            san_names.append(x509.IPAddress(ipaddress.ip_address(s)))
        except ValueError:
            pass
    cert = (
        x509.CertificateBuilder()
        .subject_name(_name(cn))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    out_cert.parent.mkdir(parents=True, exist_ok=True)
    _write_key(key, out_key)
    out_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
# 注：部分内容可能由AI生成
