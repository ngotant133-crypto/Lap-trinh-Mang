import base64
import json
import logging
import os
import socket
import sqlite3
import threading
import time
from datetime import datetime, timezone

from security.crypto import CryptoHandler
from security.jwt_handler import JWTHandler
from security.rsa_utils import RSAUtils
from identity.identity_manager import IdentityManager, generate_peer_id, generate_fingerprint

from message.protocol import PacketType, ProtocolHandler
from network.discovery import DiscoveryService
from trust.tofu_engine import TOFUEngine
from config import (
    SOCKET_TIMEOUT,
    DEFAULT_LISTEN_PORT,
    MAX_PACKET_SIZE,
    PROTOCOL_VERSION,
    PEER_TIMEOUT,
)

logger = logging.getLogger(__name__)

HANDSHAKE_TIMEOUT = 10 
RECV_TIMEOUT = 45 
PING_INTERVAL = 15 
CONNECT_TRIES = 3
CONNECT_FIRST_DELAY = 1 
RATE_MAX = 30 
MAX_MESSAGE_AGE = 300 
MAX_SEEN_IDS = 4096 
CTL_PREFIX = "\x00CTL:"
RECONNECT_DELAYS = (3, 10, 30) 
REKEY_ENABLED = True
REKEY_INTERVAL = 600        
REKEY_AFTER_MSGS = 500     
FILE_QUIET_SECS = 30       
REKEY_GRACE = 10 
QUEUE_MAX_AGE = 86400 
QUEUE_MAX_PER_PEER = 100 
TYPING_MIN_GAP = 2 
PER_MAX_SHARE = 20 
PER_MAX_KEEP = 50 
PER_WAIT = 30
GROUP_MAX_MEMBERS = 50 
HISTORY_LIMIT = 100 