"""Local Gitea status client. Never mount this configuration in test workers."""
import base64
import configparser
import json
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

F = Path("/data/cke/forge")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def call(endpoint, data=None):
    config = configparser.ConfigParser(interpolation=None)
    config.read_string("[app]\n" + (F / "state/custom/conf/app.ini").read_text())
    url = config["server"]["ROOT_URL"].rstrip("/") + "/api/v1/" + endpoint
    password = (F / "secrets/antshiv").read_text().strip()
    auth = base64.b64encode(("antshiv:" + password).encode()).decode()
    req = Request(url, headers={"Authorization": "Basic " + auth, "Content-Type": "application/json"},
                  data=json.dumps(data).encode() if data is not None else None)
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=30) as response:
        return json.loads(response.read() or b"null")
