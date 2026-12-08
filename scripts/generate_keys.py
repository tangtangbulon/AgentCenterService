"""Generate an RSA-2048 key pair and print .env-ready (base64 of PEM) values."""
import base64
import secrets

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def main() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    print("AC_JWT_PRIVATE_KEY=" + base64.b64encode(priv).decode())
    print("AC_JWT_PUBLIC_KEY=" + base64.b64encode(pub).decode())
    print("AC_GATEWAY_SECRET=" + secrets.token_urlsafe(32))
    print("AC_INTERNAL_TOKEN=" + secrets.token_urlsafe(32))


if __name__ == "__main__":
    main()
