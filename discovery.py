import json
import logging
import socket
import threading
import time

from security.jwt_handler import JWTHandler
from config import DISCOVERY_PORT, PEER_TIMEOUT, PRESENCE_INTERVAL

logger = logging.getLogger(__name__)

DISCOVERY = "discovery"
DISCOVERY_RESPONSE = "discovery_response"

class DiscoveryService: 
    _TOKEN_REFRESH_SECS = 600
    def __init__ (sefl, username, listen_port, peer_id, fingerprint, public_key_pem, private_key_pem): 
        self.username = username
        self.listen_port = listen_port 
        self.peer_id = peer_id 
        self.fingerprint = fingerprint 
        self.public_key_pem = public_key_pem 
        self.private_key_pem = private_key_pem 

        self.instance_id = f"{username}-{listen_port}"

        self.running = FALSE 

        self._listen_sock = NONE
        self._socker = NONE 
        self._listen_thread = NONE 
        self._broadcast_thread = NONE 
        self._cached_token = ""
        self._token_created_at = 0.0 
        self._nearby_peers = {}
        self.on_peer_found = NONE 

