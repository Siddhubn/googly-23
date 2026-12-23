"""Local identity and explicit certificate pin store."""
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime, timedelta, timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

def digest(b):
    return hashlib.sha256(b).hexdigest()

def inspect_cert(pem):
    cert = x509.load_pem_x509_certificate(pem.encode())
    key = cert.public_key()
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("expected P-256 certificate")
    now = datetime.now(timezone.utc)
    before = cert.not_valid_before.replace(tzinfo=timezone.utc)
    after = cert.not_valid_after.replace(tzinfo=timezone.utc)
    if not before <= now <= after:
        raise ValueError("certificate expired or not yet valid")
    spki = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return digest(spki), digest(cert.public_bytes(serialization.Encoding.DER))

def atomic(path, data):
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

class Identity:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and self.directory.stat().st_mode & 0o077:
            raise PermissionError("profile directory must be owner-only")
        self.path = self.directory / "identity.pem"
        if not self.path.exists():
            key = ec.generate_private_key(ec.SECP256R1())
            spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, digest(spki))])
            now = datetime.now(timezone.utc)
            cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.KeyUsage(True,False,False,False,False,False,False,False,False), critical=True)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH, ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                .sign(key, hashes.SHA256()))
            data = cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            # Publish a complete key file without replacing a concurrent creator.
            import tempfile
            fd, tmp = tempfile.mkstemp(dir=self.directory)
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                try:
                    os.link(tmp, self.path)
                except FileExistsError:
                    pass
            finally:
                os.unlink(tmp)
        if os.name == "posix" and self.path.stat().st_mode & 0o077:
            raise PermissionError("identity file must be owner-only")
        self.pem = self.path.read_text()
        end = self.pem.index("-----END CERTIFICATE-----") + len("-----END CERTIFICATE-----")
        self.cert = self.pem[:end] + "\n"
        self.id, self.fingerprint = inspect_cert(self.cert)
        self.store = self.directory / "trust.json"
        self.trust = json.loads(self.store.read_text()) if self.store.exists() else {}

    def invite(self):
        return {"format":"googly-23-pair/1", "peer_id":self.id, "certificate_pem":self.cert,
                "cert_sha256":self.fingerprint}

    def save(self):
        atomic(self.store, json.dumps(self.trust).encode())

    def pair(self, invite, fingerprint, grants=()):
        if invite.get("format") != "googly-23-pair/1":
            raise ValueError("invitation format")
        peer, fp = inspect_cert(invite["certificate_pem"])
        if fp != fingerprint or fp != invite["cert_sha256"] or peer != invite["peer_id"] or peer == self.id:
            raise ValueError("fingerprint mismatch")
        self.trust[peer] = {"certificate_pem":invite["certificate_pem"], "cert_sha256":fp,
                            "grants":list(grants), "blocked":False}
        self.save()
        return peer

    def revoke(self, peer):
        self.trust.pop(peer, None)
        self.save()
