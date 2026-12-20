"""Run real checkout, primary and standby on a temporary internal-only Docker network."""

import subprocess
import uuid

_DB = """
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
rows = {}
class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        name = request["TableName"]
        if "Item" in request:
            rows[name] = request["Item"]
            data = {}
        else:
            data = {"Item": rows[name]} if name in rows else {}
        self.send_response(200)
        self.send_header("Content-Type", "application/x-amz-json-1.0")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
"""

_CHECK = """
import requests, time
from lab.load.metrics import checkout
s = requests.Session()
s.trust_env = False
for host in ("primary", "standby", "checkout"):
    for i in range(90):
        try:
            if s.get("http://" + host + ":8080/health", timeout=2).text == "ok":
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("Not ready: " + host)
url = "http://checkout:8080"
assert s.get(url + "/dependencies", timeout=5).json() == {"Primary": False, "Standby": True}
assert not checkout(s, url), "slow primary must time out"
s.post("http://db:8000", json={"TableName": "routing", "Item": {"upstream": {"S": "standby"},
    "generation": {"N": "1"}}}, timeout=5).raise_for_status()
assert checkout(s, url), "checkout must honor standby selection"
print("Slow primary detected, checkout timed out, standby checkout succeeded")
"""


def main():
    """Keep all resources scoped to this invocation, even on assertion failure."""
    network = "festiveops-check-" + uuid.uuid4().hex[:10]
    created = []

    def _start(name, image, *args, env=None):
        command = ["docker", "run", "-d", "--network", network, "--network-alias", name]
        for key, value in (env or {}).items():
            command.extend(["-e", f"{key}={value}"])
        if args:
            command.extend(["--entrypoint", "python"])
        command.extend(["festiveops-local-" + image, *args])
        created.append(subprocess.check_output(command, text=True).strip())

    subprocess.run(["docker", "network", "create", "--internal", network], check=True)
    try:
        _start("db", "control", "-c", _DB)
        for name, delay in (("primary", 1500), ("standby", 0)):
            _start(name, "shop", env=dict(APP_ROLE="payment", PAYMENT_DELAY_MS=delay))
        _start("checkout", "shop", env=dict(APP_ROLE="checkout", ORDERS_TABLE="orders", ROUTING_TABLE="routing",
            PAYMENT_URL="http://primary:8080", STANDBY_URL="http://standby:8080", PAYMENT_TIMEOUT_MS=950,
            CHECKOUT_WORK=1, AWS_REGION="ap-south-1", AWS_ACCESS_KEY_ID="local", AWS_SECRET_ACCESS_KEY="local",
            AWS_ENDPOINT_URL_DYNAMODB="http://db:8000", AWS_EC2_METADATA_DISABLED="true"))
        subprocess.run(["docker", "run", "--rm", "--network", network, "--entrypoint", "python",
                        "festiveops-local-load", "-c", _CHECK], check=True)
    finally:
        for container in reversed(created):
            subprocess.run(["docker", "rm", "-f", container], check=False)
        subprocess.run(["docker", "network", "rm", network], check=True)


if __name__ == "__main__":
    main()
