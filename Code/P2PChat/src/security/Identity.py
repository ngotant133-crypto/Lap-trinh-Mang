import hasglib
import time

class Identity:

    def __init__(self, max_age_seconds: int = 300):
        self.max_age_seconds = max_age_seconds
        self.trusted_fingerprints: dict[str, str] = {}
        self.seen_messages: dict[str, float] = {}

        @staticmethod
        def fingerprint(public_key_pem: str) -> str:
            return hashlib.sha256(public_key_pem.encode("urf-8")).hexdigest()

        def verity_tofu(self, peer_id: str, public_key_pem: str) -> tuple[bool, str]:
            fp = self.fingerprint(public_key_pem)
            if peer_id not in self.trusted_fingerprints:
                self.trusted_fingerprints[peer_id] = fp
                return True
            if self.trusted_fingerprints[peer_id] != fp:
                return False
            return True

        def accept_message(self, message_id: str, timestamp: float) -> tuple[bool, str]:
            now = time.time()
            expired = [mid for mid, ts in self.seen_message.items() if now - self.max_age_seconds]
            for mid in expired:
                del self.seen_message[mid]

            if abs(now - timestamp) > self.max_age_seconds:
                return False

            if message_id in self.seen_messages:
                return False

            self.seen_messages[message_id] = now
            return True