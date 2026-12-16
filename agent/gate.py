"""
Action gate: asks a PrivateVault decision service before a consequential tool call runs.

Off by default. Set PV_URL (e.g. http://localhost:8000) to turn it on.
Fail-closed: when the gate is on, only an explicit "allow" lets the call run.
"require_approval", "block", a timeout or any error all stop the call.
"""

import ipaddress
import json
import logging
import os
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

log = logging.getLogger("agentloop.gate")

AGENT_ID = os.environ.get("PV_AGENT_ID", "agentloop")
TIMEOUT_S = float(os.environ.get("PV_TIMEOUT_S", "3"))


def enabled() -> bool:
    return bool(os.environ.get("PV_URL"))


def is_private_url(url: str) -> bool:
    """True for non-http(s) URLs and for hosts that resolve to private, loopback or link-local addresses."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return True
        infos = socket.getaddrinfo(parsed.hostname, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return True
        return False
    except Exception:
        return True  # cannot resolve or parse: treat as unsafe


def decide(capability: str, arguments: dict) -> str:
    """Return "allow", "require_approval", "block" or "error". Never raises."""
    base = os.environ.get("PV_URL", "").rstrip("/")
    body = json.dumps(
        {"agent_id": AGENT_ID, "capability": capability, "timestamp": int(time.time()), "arguments": arguments}
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("PV_API_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(base + "/v1/decide", data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:  # 202 and 403 can arrive as HTTP errors
        try:
            data = json.loads(e.read().decode("utf-8"))
        except Exception:
            return "block" if e.code == 403 else "error"
    except Exception as e:
        log.warning("gate unreachable for %s: %s", capability, e)
        return "error"
    verdict = data.get("decision")
    return verdict if verdict in ("allow", "require_approval", "block") else "error"


def permitted(capability: str, arguments: dict) -> bool:
    """True only when the gate is off, or the gate explicitly allows the call."""
    if not enabled():
        return True
    verdict = decide(capability, arguments)
    log.info("gate %s -> %s", capability, verdict)
    return verdict == "allow"