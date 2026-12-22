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


def identity(port):
    from voice_models import NAMES
    info = request(port, "/health")
    caps = info.get("capabilities", {})
    if (not info.get("ready") or not info.get("service_instance_id")
            or not (caps.get("schema") == "cke.whisper.capabilities.v1" or
                    (caps.get("schema") == "linuxutilities.cke.asr.v1" and info.get("model") in NAMES))
            or caps.get("audio", {}).get("max_seconds", 0) < 28):
        raise ValueError("Expected a ready CKE server supporting 28-second windows")
    label = NAMES[info["model"]] if caps["schema"] == "linuxutilities.cke.asr.v1" else "Whisper"
    return info["service_instance_id"], "CKE " + label + " server"


def health(port):
    return identity(port)[0]


def decode(path, port, instance):
    if health(port) != instance:
        raise ValueError("ASR service changed")
    start = time.monotonic()
    obj = request(port, "/audio/transcriptions", path.read_bytes())
    if (obj.get("service_instance_id") != instance or obj.get("complete") is not True
            or obj.get("stop") != "eos" or not isinstance(obj.get("text"), str)):
        raise ValueError("Incomplete or mismatched server transcription")
    return ({"model": "CKE server", "seconds": round(time.monotonic()-start, 3)},
            {"transcript_text": obj["text"], "stop": "eos"})


def serve(port, key):
    """Called inside CKE's environment. Share its HTTP queue and WAV validation."""
    from pathlib import Path
    import tempfile
    import threading
    import uvicorn
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from server.whisper_http import create_app
    import voice_models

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
