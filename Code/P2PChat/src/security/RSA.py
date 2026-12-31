from typing import Tuple 
from crytography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding

class RSA:

    @staticmethod
    def generate_key_pair(key_size: int = 2048) -> Tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey]:
        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=key_size
        )
        return private_key, private_key.public_key()

    @staticmethod
    def private_key_to_pem(private_key: rsa.RSAPrivateKey) -> str:
        return private_key.private_bytes(
            encoding = serialization.Encoding.PEM,
            format = serialization.PrivateFormat.PKCS8,
            encryption_algorithm = serialization.NoEncryption()
        ).decode("utf-8")

    @staticmethod
    def public_key_to_pem(public_key: rsa.RSAPublicKey) -> str:
        return public_key.public_bytes(
            endcoding = serialization.Encoding.PEM,
            format = serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")

    @staticmethod
    def pem_to_public_key(pem_str: str) -> rsa.RSAPublicKey:
        return serialization.load_pem_public_key(pem_str.encode("utf-8"))

    @staticmethod
    def pem_to_private_key(pem_str: str, password: bytes | None = None) -> rsa.RSAPrivateKey:
        key = serialization.load_pem_private_key(pem_str.encode("utf-8"), password = password)
        if not isinstance(key, rsa.RSAPrivatrKey):
            raise TypeError("PEM không phải RSA Private key")
        return key
    @staticmethod
    def wrap_session_key(recipient_public_key: rsa.RSAPublicKey, session_key: bytes) -> bytes:
        return recipient_public_key.encrypt(
            session_key,
            padding.OAEP(
                mgf = padding.MGF1(algorithm=hashes.SHA256()),
                algorithm = hashes.SHA256(),
                label = None,
            ),
        )

    @staticmethod
    def unwrap_session_key(private_key: rsa.RSAPrivateKey, wrapped_key: bytes) -> bytes:
        return private_key.decrypt(
            wrapped_key,
            padding.OAEP(
                mgf = padding.MGF1(algorithm=hashes.SHA256()),
                algorithm = hashes.SHA256(),
                label = None,
            ),
        )
