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
        # Health describes the configured default, even while another model is resident.
        default = info.get("model")
        options = info.get("models")
        if (not isinstance(options, list) or not all(valid_key(k) for k in options)
                or default not in options):
            raise ValueError("Invalid CKE ASR catalog")
        advertised = info.get("model_family")
        if default in NAMES:
            if advertised != family(default):
                raise ValueError("CKE ASR model family mismatch")
        elif advertised != "whisper":
            raise ValueError("Unknown CKE ASR model")
        selected = default if model is None else model
        if selected not in options:
            raise ValueError("Model unavailable. Server offers " +
                             ", ".join(options))
        label = "Whisper" if selected == default and advertised == "whisper" else NAMES.get(selected, selected)
        return instance, "CKE " + label + " server", selected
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


def family(key):
    from voice_models import V2
    if key in V2:
        return "cohere_asr_v2"
    return {"cohere": "cohere_transcribe", "parakeet": "parakeet_tdt"}[key]


def serve(port, key):
    """Compatibility entry point for older single-model launchers."""
    from pathlib import Path
    import tempfile
    import threading
    import uvicorn
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from server.whisper_http import create_app
    import voice_models

    if (Path.cwd() / "server/asr_http.py").is_file():
        from server.asr_http import create_asr_app
        spec = {"family": family(key), "directory": str(voice_models.HOME/"engines"/key)}
        app = create_asr_app({"default": key, "models": {key: spec}})
        uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
        return

    # Keep existing installations working until their CKE checkout is upgraded.
    class Backend:
        def __init__(self):
            stamp = json.loads((voice_models.HOME/"engines"/key/"ready.json").read_text())
            self.identity = dict(model=key, source=stamp["source"], cke=stamp["cke"])
            self.cancelled = threading.Event()

        def run(self, wav):
            with tempfile.TemporaryDirectory() as d:
                path = Path(d)/"clip.wav"
                path.write_bytes(wav)
                enc, dec = voice_models.decode(path, key, self.cancelled)
            return dict(text=dec["transcript_text"], stop=dec["stop"], complete=True,
                        inference_seconds=enc["seconds"])

        def abort(self):
            self.cancelled.set()

        close = abort

    app = create_app(Backend, preload=True, max_seconds=28, worker_timeout_seconds=100)

    # CKE currently hardcodes Whisper in discovery even with a custom factory.
    @app.middleware("http")
    async def describe(request: Request, call_next):
        response = await call_next(request)
        if response.status_code != 200 or request.url.path not in ("/health", "/audio/discovery"):
            return response
        info = json.loads(b"".join([chunk async for chunk in response.body_iterator]))
        if request.url.path == "/health":
            info["model"] = key
            info["capabilities"] = dict(schema="linuxutilities.cke.asr.v1",
                                        audio=info["capabilities"]["audio"], resident=False)
        else:
            info["http_endpoints"][0].update(model_family=key, model=voice_models.NAMES[key])
        return JSONResponse(info)

    uvicorn.run(app, host="127.0.0.1", port=port)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path.cwd()))
    serve(int(sys.argv[1]), sys.argv[2])
