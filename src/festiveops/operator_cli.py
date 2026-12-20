"""IAM-signed operator client for one explicitly selected Mumbai HTTP API."""

import argparse
import json
import re

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest


def main():
    """Read, approve, reject or stop an exact incident, without forwarding redirects."""
    parser = argparse.ArgumentParser()
    parser.add_argument("endpoint")
    parser.add_argument("incident")
    parser.add_argument("action", choices=["show", "events", "approve", "reject", "stop"])
    parser.add_argument("--cursor")
    parser.add_argument("--digest")
    parser.add_argument("--version", type=int)
    args = parser.parse_args()
    if not re.fullmatch(r"https://[a-z0-9]+\.execute-api\.ap-south-1\.amazonaws\.com", args.endpoint):
        parser.error("Expected the Mumbai API endpoint")
    if not re.fullmatch("[0-9a-f]{64}", args.incident):
        parser.error("Expected an incident ID")
    url = f"{args.endpoint}/v1/incidents/{args.incident}"
    method, data = "GET", None
    if args.action in ("approve", "reject"):
        if not args.digest or not args.version:
            parser.error("Supply the reviewed digest and version")
        url += "/approval"
        method = "POST"
        data = json.dumps(dict(digest=args.digest, expected_version=args.version, decision=args.action)).encode()
    elif args.action == "stop":
        method, url = "POST", url + "/stop"
    elif args.action == "events":
        url += "/events"
        if args.cursor:
            from urllib.parse import urlencode
            url += "?" + urlencode({"cursor": args.cursor})
    req = AWSRequest(method=method, url=url, data=data, headers={"Content-Type": "application/json"})
    credentials = boto3.Session().get_credentials().get_frozen_credentials()
    SigV4Auth(credentials, "execute-api", "ap-south-1").add_auth(req)
    from botocore.httpsession import URLLib3Session
    response = URLLib3Session(timeout=10).send(req.prepare())
    print(json.dumps(json.loads(response.content), indent=2))
    if response.status_code >= 400:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
