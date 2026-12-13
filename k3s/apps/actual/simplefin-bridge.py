"""A private SimpleFIN server for Actual that merges two sources:

- SimpleFIN Bridge: its accounts are passed through untouched.
- One bank linked through Plaid, for when SimpleFIN can't reach it. Its
  account ids get a PLD- prefix, which is how requests are routed.

Actual stores one SimpleFIN login per budget, so a second source has to be
merged here. Stateless: every request reads both sources again.

A source that fails must not take the other down. Its accounts come back empty
with "Connection to <org> may need attention", the string Actual looks for to
flag an account instead of importing anything.

Flux runs variable substitution over this file: no dollar signs.
"""
import base64
import datetime as dt
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PREFIX = "PLD-"
PLAID = "https://production.plaid.com"
PAGE = 500  # Plaid's maximum
TIMEOUT = 45  # Actual gives up on listing accounts after 60s


class SourceError(Exception):
    """Its message is shown to the user and logged: never put a URL or body in it."""


def http_json(url, headers, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            return json.load(res, parse_float=Decimal)
    except urllib.error.HTTPError as e:
        try:
            code = json.load(e).get("error_code")
        except Exception:
            code = None
        raise SourceError(code or f"HTTP {e.code}") from None
    except Exception as e:
        raise SourceError(type(e).__name__) from None


def payee(name, merchant):
    """Match the names the old SimpleFIN link sent, so existing rules still apply."""
    name = " ".join((name or "").split())
    if name.upper().startswith("DIVIDEND"):
        return "Dividend"
    if m := re.fullmatch(r"Check # ?(\d+)", name, re.I):
        return f"Check #{m[1]}"
    # ACH and foreign card lines carry a tail of codes; plain names don't.
    head = re.split(r" type: | date xx | card \d+ #", name, maxsplit=1, flags=re.I)[0]
    if head != name:
        return merchant or (head.title() if head.isupper() else head)
    if merchant and name == f"Payment to {merchant}":
        return merchant
    return name or merchant or "Unknown"


def money(value):
    return f"{Decimal(value or 0):.2f}"


def plaid_accounts(cfg, query, wanted, fetch):
    item = cfg["item"]
    org = {"name": item["name"], "domain": item["domain"], "id": item["domain"]}
    params = dict(query)
    headers = {"Content-Type": "application/json",
               "PLAID-CLIENT-ID": cfg["client_id"], "PLAID-SECRET": cfg["secret"]}
    body = {"access_token": item["access_token"]}
    rows = []
    if params.get("balances-only") == "1":
        res = fetch(PLAID + "/accounts/get", headers, body)
    else:
        def day(key, default):
            value = params.get(key)
            if value is None:
                return default
            return dt.datetime.fromtimestamp(float(value), dt.timezone.utc).date().isoformat()
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        start = max(cfg["since"], day("start-date", cfg["since"]))
        body |= {"start_date": start, "end_date": max(start, day("end-date", today))}
        while True:
            res = fetch(PLAID + "/transactions/get", headers,
                        body | {"options": {"count": PAGE, "offset": len(rows)}})
            rows += res["transactions"]
            if not res["transactions"] or len(rows) >= res["total_transactions"]:
                break

    out = []
    for acct in res["accounts"]:
        if wanted and PREFIX + acct["account_id"] not in wanted:
            continue
        txs = []
        for t in rows:
            # A pending row gets a new id when it posts, which would import twice.
            if t["account_id"] != acct["account_id"] or t["pending"]:
                continue
            # Noon UTC, so the date survives any timezone conversion.
            noon = dt.datetime.fromisoformat(t["date"] + "T12:00:00+00:00")
            txs.append({
                "id": t["transaction_id"],
                "posted": int(noon.timestamp()),
                "amount": money(-t["amount"]),  # Plaid: positive is money out
                "description": t["name"] or "",
                "payee": payee(t["name"], t.get("merchant_name")),
            })
        bal = acct["balances"]
        available = bal["available"] if bal.get("available") is not None else bal["current"]
        out.append({
            "org": org, "id": PREFIX + acct["account_id"], "name": acct["name"],
            "currency": bal.get("iso_currency_code") or "USD",
            "balance": money(bal["current"]), "available-balance": money(available),
            "balance-date": int(time.time()), "transactions": txs,
        })
    return {"accounts": out, "errors": []}


def simplefin_accounts(cfg, query, fetch):
    url = urllib.parse.urlsplit(cfg["simplefin_url"])
    login = f"{urllib.parse.unquote(url.username)}:{urllib.parse.unquote(url.password)}"
    auth = base64.b64encode(login.encode()).decode()
    host = url.netloc.rpartition("@")[2]
    target = f"{url.scheme}://{host}{url.path}/accounts?{urllib.parse.urlencode(query)}"
    res = fetch(target, {"Authorization": f"Basic {auth}", "User-Agent": "simplefin-bridge"})
    return {"accounts": res["accounts"], "errors": res.get("errors") or []}


def account_set(cfg, query, fetch=http_json, log=print):
    wanted = [v for k, v in query if k == "account"]
    plaid_ids = [i for i in wanted if i.startswith(PREFIX)]
    simplefin_ids = [i for i in wanted if not i.startswith(PREFIX)]
    jobs = []
    if simplefin_ids or not wanted:
        own = [(k, v) for k, v in query if k != "account" or not v.startswith(PREFIX)]
        jobs.append(("SimpleFIN", simplefin_ids, lambda: simplefin_accounts(cfg, own, fetch)))
    if plaid_ids or not wanted:
        jobs.append((cfg["item"]["name"], plaid_ids,
                     lambda: plaid_accounts(cfg, query, plaid_ids, fetch)))

    merged, failures = {"errors": [], "accounts": []}, []
    with ThreadPoolExecutor(len(jobs)) as pool:
        futures = [(org, ids, pool.submit(job)) for org, ids, job in jobs]
        for org, ids, future in futures:
            try:
                res = future.result()
                merged["accounts"] += res["accounts"]
                merged["errors"] += res["errors"]
                log(f"{org}: {len(res['accounts'])} accounts, "
                    f"{sum(len(a.get('transactions') or []) for a in res['accounts'])} transactions, "
                    f"{len(res['errors'])} errors")
            except Exception as e:
                reason = str(e) if isinstance(e, SourceError) else type(e).__name__
                failures.append(reason)
                log(f"{org}: FAILED {reason}")
                merged["errors"].append(f"Connection to {org} may need attention ({reason})")
                merged["accounts"] += [{
                    "org": {"name": org}, "id": i, "name": org, "currency": "USD",
                    "balance": "0.00", "balance-date": int(time.time()), "transactions": [],
                } for i in ids]
    if not wanted and len(failures) == len(jobs):
        raise SourceError("; ".join(failures))
    return merged


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # the blackbox probe rejects 1.0
    timeout = 60  # closes idle keep-alive connections
    cfg = None
    auth = None

    def reply(self, status, body, kind="application/json"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/healthz":
            return self.reply(200, "ok", "text/plain")
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), self.auth):
            return self.reply(403, "Forbidden", "text/plain")
        if url.path != "/simplefin/accounts":
            return self.reply(404, "Not found", "text/plain")
        try:
            body = account_set(self.cfg, urllib.parse.parse_qsl(url.query))
        except SourceError as e:
            return self.reply(502, f"No source answered: {e}", "text/plain")
        self.reply(200, json.dumps(body, default=str))

    def log_message(self, *_):
        pass  # the per-source lines say more, and probes would flood this


def main():
    env = os.environ
    Handler.cfg = {
        "simplefin_url": env["SIMPLEFIN_ACCESS_URL"].strip(),
        "client_id": env["PLAID_CLIENT_ID"].strip(), "secret": env["PLAID_SECRET"].strip(),
        "item": json.loads(env["PLAID_ITEM"]),
        "since": dt.date.fromisoformat(env["PLAID_SINCE"]).isoformat(),
    }
    login = base64.b64encode(f"actual:{env['BRIDGE_PASSWORD'].strip()}".encode())
    Handler.auth = b"Basic " + login
    sys.stdout.reconfigure(line_buffering=True)
    print("listening on 8080")
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()


if __name__ == "__main__":
    main()
