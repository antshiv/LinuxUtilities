"""CKE ASR on loopback or through a user-owned SSH tunnel."""
import http.client
import json
import time
import uuid


def request(port, path, body=None):
    # Direct connection, no proxy environment, redirects or external URLs.
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=110 if body else 3)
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


def describe(port, model=None):
    from voice_models import NAMES
    info = request(port, "/health")
    caps = info.get("capabilities", {})
    instance = info.get("service_instance_id")
    if not info.get("ready"):
        if info.get("startup_error"):
            raise ValueError("CKE could not load its default model. Check the server log.")
        raise ConnectionError("CKE speech worker is starting")
    if not instance or caps.get("audio", {}).get("max_seconds", 0) < 28:
        raise ValueError("Expected a CKE server supporting 28-second windows")
    schema = caps.get("schema")
    if schema == "cke.asr.capabilities.v1":
        selected = model or info.get("model")
        options = info.get("models", [])
        if not isinstance(options, list) or selected not in options or not valid_key(selected):
            raise ValueError("Model unavailable. Server offers " +
                             ", ".join(k for k in options if valid_key(k)))
        return instance, "CKE " + NAMES.get(selected, selected) + " server", selected
    if schema == "cke.whisper.capabilities.v1" and model in (None, "whisper"):
        return instance, "CKE Whisper server", ""
    if schema == "linuxutilities.cke.asr.v1" and info.get("model") in NAMES and model in (None, info["model"]):
        return instance, "CKE " + NAMES[info["model"]] + " server", ""
    raise ValueError("Incompatible CKE service or unsupported model")


def valid_key(key):
    import re
    return isinstance(key, str) and bool(re.fullmatch(r"[a-z0-9_-]{1,64}", key))


def identity(port):
    return describe(port)[:2]


def health(port):
    return identity(port)[0]


def decode(path, port, instance, model=""):
    if health(port) != instance:
        raise ValueError("ASR service changed")
    if model and not valid_key(model):
        raise ValueError("Invalid model name")
    start = time.monotonic()
    route = "/audio/transcriptions" + (f"?model={model}" if model else "")
    obj = request(port, route, path.read_bytes())
    if (obj.get("service_instance_id") != instance or obj.get("complete") is not True
            or (model and obj.get("model") != model)
            or obj.get("stop") != "eos" or not isinstance(obj.get("text"), str)):
        raise ValueError("Incomplete or mismatched server transcription")
    return ({"model": model or "CKE server", "seconds": round(time.monotonic()-start, 3),
             "worker_generation": obj.get("worker_generation")},
            {"transcript_text": obj["text"], "stop": "eos"})
