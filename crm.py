"""Talks to the website and the CRM API. Standard library only, nothing to install."""
import json
import os
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("BELLHAVEN_BASE", "https://analyst-assessment-production.up.railway.app")


def token():
    value = os.environ.get("BELLHAVEN_TOKEN")
    if value:
        return value
    with open(os.path.join(HERE, "token.txt")) as f:
        return f.read().strip()


def request(method, path, body=None, auth=True):
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = "Bearer " + token()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            text = response.read().decode()
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="ignore")[:400]
        raise RuntimeError("%s %s failed (%s): %s" % (method, path, error.code, detail))
    return json.loads(text) if auth else text


def list_all(resource):
    rows, page = [], 1
    while True:
        reply = request("GET", "/api/v1/%s?page=%d&page_size=200" % (resource, page))
        rows += reply["data"]
        if not reply["data"] or len(rows) >= reply.get("total", 0):
            return rows
        page += 1


def get_account(account_id):
    reply = request("GET", "/api/v1/accounts/" + account_id)
    return reply.get("data", reply)


def create_account(fields):
    reply = request("POST", "/api/v1/accounts", fields)
    return reply.get("data", reply)


def update_account(account_id, fields):
    request("PATCH", "/api/v1/accounts/" + account_id, fields)
