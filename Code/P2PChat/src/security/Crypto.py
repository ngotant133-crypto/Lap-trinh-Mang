from cryptography.fernet import Fernet


class FernetSessionCrypto:

    def __init__(self, session_key: bytes | None = None):
        self.key = session_key or Fernet.generate_key()
        self.cipher = Fernet(self.key)

    def encrypt_text(self, text: str) -> bytes:
        return self.cipher.encrypt(text.encode("utf-8"))

    def decrypt_text(self, token: bytes) -> str:
        return self.cipher.decrypt(token).decode("utf-8")

    def encrypt_bytes(self, data: bytes) -> bytes:
        return self.cipher.encrypt(data)

    def decrypt_bytes(self, token: bytes) -> bytes:
        return self.cipher.decrypt(token)