"""CKE Whisper on loopback or through a user-owned SSH tunnel."""
import http.client
import json
import time
import uuid


def request(port, path, body=None):
    # Direct connection, no proxy environment, redirects or external URLs.
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=15 if body else 3)
    try:
        ident = uuid.uuid4().hex
        conn.request("POST" if body else "GET", path, body,
                     {"Content-Type": "audio/wav", "X-CKE-Request-ID": ident})
        reply = conn.getresponse()
        if reply.status != 200 or (body and reply.getheader("X-CKE-Request-ID") != ident):
            raise ValueError(f"Unexpected CKE response ({reply.status})")
        return json.loads(reply.read(65536))
    finally:
        conn.close()


def health(port):
    info = request(port, "/health")
    caps = info.get("capabilities", {})
    if (not info.get("ready") or not info.get("service_instance_id")
            or caps.get("schema") != "cke.whisper.capabilities.v1"
            or caps.get("audio", {}).get("max_seconds", 0) < 28):
        raise ValueError("Expected a ready CKE Whisper server supporting 28-second windows")
    return info["service_instance_id"]


def decode(path, port, instance):
    if health(port) != instance:
        raise ValueError("Whisper service changed")
    start = time.monotonic()
    obj = request(port, "/audio/transcriptions", path.read_bytes())
    if (obj.get("service_instance_id") != instance or obj.get("complete") is not True
            or obj.get("stop") != "eos" or not isinstance(obj.get("text"), str)):
        raise ValueError("Incomplete or mismatched server transcription")
    return ({"model": "CKE Whisper server", "seconds": round(time.monotonic()-start, 3)},
            {"transcript_text": obj["text"], "stop": "eos"})
