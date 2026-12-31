import time
import jwt 

class JWT:

    def __init__(self, secret: str, ttl_seconds: int = 30):
        self.secret = secret
        self.ttl_seconds = ttl_seconds

    def create_token(self, peer_id: str, key_fingerprint: str) -> str:
        now = int(time.time())
        payload = {
            "peer_id": peer_id,
            "key_fingerprint": key_fingerprint,
            "iat": now,
            "exp": now + self.ttl_seconds,
        } 
        return jwt.encode(payload, self.secret, algorithm="HS256")

    def verify_token(self, token: str) -> dict | None:
        try:
            return jwt.decode(token, self.secret, algorithms=["HS256"]) 
        except jwt.PyJWTError:
            return None