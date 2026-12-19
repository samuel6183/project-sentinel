"""Read-only sandbox adapters; export minimized, pseudonymous normalized event snapshots.

No real payment actions, no support ticket creation, no raw response persistence.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import tempfile

import httpx
from .engine import canonical

PAYSTACK_URL = "https://api.paystack.co/transaction"
PAGE_SIZE = 50
MAX_PAGES = 20


def digest(key, namespace, value):
    if not isinstance(key, str) or len(key) < 32:
        raise ValueError("SENTINEL_REFERENCE_KEY must be at least 32 characters")
    if not isinstance(value, (str, int)) or isinstance(value, bool) or not str(value).strip() or len(str(value)) > 200:
        raise ValueError("Missing or invalid source identifier")
    data = json.dumps([namespace, str(value)], separators=(",", ":")).encode()
    return hmac.new(key.encode(), data, hashlib.sha256).hexdigest()[:40]


def reference(key, value):
    return "ref-" + digest(key, "paystack-test-reference", value)


def normalize_paystack(row, key):
    if row.get("domain") != "test":
        raise ValueError("Paystack returned a non-test transaction; export refused")
    if row.get("currency") != "KES":
        return None, "non_kes"
    status = {"success":"approved", "failed":"failed"}.get(row.get("status"))
    if not status:
        return None, "non_final_or_unsupported"
    e = canonical({
        "event_id":"pay-" + digest(key, "paystack-test-id", row.get("id")),
        "source":"provider","provider":"PaystackTest","reference":reference(key,row.get("reference")),
        "timestamp":row.get("created_at"),"status":status,"amount_minor":row.get("amount"),"currency":"KES"
    })
    return e, None


def normalize_zendesk(ticket, key, ref_field_id, flag="sentinel_test_payment_complaint"):
    if flag not in (ticket.get("tags") or []):
        return None, "not_tagged_test_complaint"
    fields = [f["value"] for f in ticket.get("custom_fields", []) if f.get("id")==ref_field_id and f.get("value")]
    if len(fields)!=1:
        return None, "missing_or_ambiguous_reference"
    return canonical({
        "event_id":"zd-"+digest(key,"zendesk-test-id",ticket.get("id")),
        "source":"support","provider":"PaystackTest","reference":reference(key,fields[0]),
        "timestamp":ticket.get("created_at"),"status":"complaint","amount_minor":0,"currency":"KES"
    }),None


def normalize_ledger(row, key):
    """Internal authorized fictional export: raw reference is converted consistently."""
    if row.get("currency") != "KES":
        raise ValueError("Ledger snapshot must explicitly identify KES currency")
    return canonical({
        "event_id":"led-"+digest(key,"ledger-test-id",row.get("event_id")),
        "source":"ledger","provider":"PaystackTest","reference":reference(key,row.get("reference")),
        "timestamp":row.get("timestamp"),"status":row.get("status"),"amount_minor":row.get("amount_minor"),
        "currency":"KES"
    })


def get_json(client, url, token, params):
    try:
        response = client.get(url,headers={"Authorization":"Bearer "+token,"Accept":"application/json"},params=params,follow_redirects=False)
    except httpx.HTTPError as exc:
        raise RuntimeError("Sandbox network request failed") from exc
    if response.status_code != 200:
        # Never log response bodies or Authorization, including on errors.
        raise RuntimeError(f"Sandbox API returned HTTP {response.status_code}; no export written")
    try:
        body=response.json()
    except ValueError as exc:
        raise RuntimeError("Sandbox returned invalid JSON") from exc
    if not isinstance(body,dict):
        raise RuntimeError("Unexpected sandbox response shape")
    return body


def pull_paystack(client, token, key, start, end, max_pages=MAX_PAGES):
    if not isinstance(token,str) or not token.startswith("sk_test_"):
        raise ValueError("A Paystack test-mode secret key is required")
    if not 1<=max_pages<=MAX_PAGES:
        raise ValueError("Invalid page limit")
    start_dt=datetime.fromisoformat(start.replace("Z","+00:00"))
    end_dt=datetime.fromisoformat(end.replace("Z","+00:00"))
    if start_dt.tzinfo is None or end_dt.tzinfo is None or not timedelta(0)<end_dt-start_dt<=timedelta(days=31):
        raise ValueError("Use a fixed timezone-aware window of at most 31 days")
    events, skipped = [],Counter()
    for page in range(1,max_pages+1):
        b=get_json(client,PAYSTACK_URL,token,{"page":page,"perPage":PAGE_SIZE,"from":start,"to":end})
        if b.get("status") is not True or not isinstance(b.get("data"),list) or not isinstance(b.get("meta"),dict):
            raise RuntimeError("Unexpected Paystack response")
        for row in b["data"]:
            e,why=normalize_paystack(row,key)
            if e: events.append(e)
            else: skipped[why]+=1
        pages=b["meta"].get("pageCount")
        if type(pages) is not int or pages<0:
            raise RuntimeError("Missing Paystack pagination metadata")
        if page>=pages:return events,dict(skipped)
    raise RuntimeError("Paystack result exceeds page limit; narrow the requested window")


def pull_zendesk(client, subdomain, token, key, ref_field_id, *, confirmed_test=False, max_pages=MAX_PAGES):
    if confirmed_test is not True:
        raise ValueError("An authorized synthetic Zendesk sandbox must be explicitly confirmed")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}",subdomain or ""):
        raise ValueError("Invalid Zendesk subdomain")
    if not token or type(ref_field_id) is not int or ref_field_id<=0 or not 1<=max_pages<=MAX_PAGES:
        raise ValueError("Zendesk test bearer token, field ID and page limit required")
    url=f"https://{subdomain}.zendesk.com/api/v2/tickets.json"
    cursor=None;seen=set();events=[];skipped=Counter()
    for _ in range(max_pages):
        params={"page[size]":PAGE_SIZE}
        if cursor:params["page[after]"]=cursor
        b=get_json(client,url,token,params)
        if not isinstance(b.get("tickets"),list) or not isinstance(b.get("meta"),dict) or type(b["meta"].get("has_more")) is not bool:
            raise RuntimeError("Unexpected Zendesk cursor response")
        for row in b["tickets"]:
            e,why=normalize_zendesk(row,key,ref_field_id)
            if e:events.append(e)
            else:skipped[why]+=1
        if not b["meta"]["has_more"]:return events,dict(skipped)
        cursor=b["meta"].get("after_cursor")
        if not isinstance(cursor,str) or not cursor or cursor in seen:
            raise RuntimeError("Zendesk cursor failed to advance")
        seen.add(cursor)
    raise RuntimeError("Zendesk result exceeds page limit; use a smaller test dataset")


def write_snapshot(output, events):
    path=Path(output)
    if path.suffix!=".jsonl" or path.exists():
        raise ValueError("Use a new .jsonl snapshot path")
    # Do not publish a partial export or overwrite an existing snapshot.
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            temp=Path(f.name)
            for row in events:f.write(json.dumps(canonical(row),sort_keys=True)+"\n")
        os.link(temp,path)
    finally:
        if temp:temp.unlink(missing_ok=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",choices=["paystack","zendesk"])
    p.add_argument("--out",required=True)
    p.add_argument("--from",dest="start")
    p.add_argument("--to",dest="end")
    p.add_argument("--confirm-test",action="store_true")
    a=p.parse_args()
    if not a.confirm_test:p.error("Explicit --confirm-test required; only authorized sandbox accounts")
    key=os.environ.get("SENTINEL_REFERENCE_KEY","")
    if len(key)<32:p.error("Set SENTINEL_REFERENCE_KEY to a strong random secret")
    try:
        with httpx.Client(timeout=20,follow_redirects=False) as client:
            if a.source=="paystack":
                if not a.start or not a.end:p.error("Paystack fixed --from and --to window required")
                events,skipped=pull_paystack(client,os.environ.get("PAYSTACK_TEST_SECRET",""),key,a.start,a.end)
            else:
                events,skipped=pull_zendesk(client,os.environ.get("ZENDESK_TEST_SUBDOMAIN",""),
                    os.environ.get("ZENDESK_TEST_BEARER",""),key,int(os.environ.get("ZENDESK_REFERENCE_FIELD_ID","0")),confirmed_test=True)
        write_snapshot(a.out,events)
        print(json.dumps({"exported":len(events),"skipped":skipped},sort_keys=True))
    except (RuntimeError,ValueError,OSError) as exc:
        # No raw payloads, response body, URLs with credentials, or tokens are printed.
        p.exit(1,f"Snapshot not completed: {exc}\n")


if __name__=="__main__":
    main()
