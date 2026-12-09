import csv
import io
import json
import os
import ssl
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_TW = timezone(timedelta(hours=8))
SSL_CTX = ssl._create_unverified_context()

FINMIND_TOKEN = os.environ.get(
    "FINMIND_TOKEN",
    "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJ1c2VyX2lkIjoiRFoiLCJlbWFpbCI6ImR6OTE4MjNAZ21haWwuY29tIiwidG9rZW5fdmVyc2lvbiI6MH0.wy3hg5kmKdIz5Cxtpa6pEw4B-APCu3hXD8JO1RAbzns"
)
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/csv, */*",
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
    "Referer": "https://www.twse.com.tw/"
}


def http_get(url, enc="utf-8", timeout=12, extra_headers=None):
    h = dict(HEADERS)
    if extra_headers:
        h.update(extra_headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=timeout) as r:
        return r.read().decode(enc, errors="ignore")


def http_post(url, form, enc="cp950", timeout=15):
    data = urllib.parse.urlencode(form).encode("utf-8")
    h = dict(HEADERS)
    h["Content-Type"] = "application/x-www-form-urlencoded"
    h["Referer"] = "https://www.taifex.com.tw/"
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=timeout) as r:
        return r.read().decode(enc, errors="ignore")


def fetch_json(url, timeout=12, extra_headers=None):
    return json.loads(http_get(url, "utf-8", timeout, extra_headers))


def fetch_finmind(dataset, data_id, start_date, end_date):
    params = {
        "dataset": dataset,
        "data_id": data_id,
        "start_date": start_date,
        "end_date": end_date,
        "token": FINMIND_TOKEN
    }
    url = FINMIND_URL + "?" + urllib.parse.urlencode(params)
    headers = {"Authorization": "Bearer " + FINMIND_TOKEN}
    for attempt in range(3):
        try:
            res = fetch_json(url, timeout=18, extra_headers=headers)
            if isinstance(res, dict) and res.get("status") == 200:
                return res.get("data", [])
        except Exception:
            if attempt < 2:
                time.sleep(1.0 * (attempt + 1))
    return []


def to_num(v):
    if v is None:
        return 0.0
    s = str(v).replace(",", "").replace("%", "").replace("+", "").strip()
    if s in ("", "-", "--", "N/A", "null", "None"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def fmt_s(v, dec=1, unit=""):
    if abs(v) < 1e-9:
        v = 0.0
    sign = "+" if v > 0 else ""
    if dec == 0:
        return sign + "{:,}".format(int(round(v))) + unit
    return sign + ("{:,.%df}" % dec).format(v) + unit


def fmt_p(v, dec=1, unit=""):
    if abs(v) < 1e-9:
        v = 0.0
    if dec == 0:
        return "{:,}".format(int(round(v))) + unit
    return ("{:,.%df}" % dec).format(v) + unit


def norm_date(s):
    if not s:
        return ""
    s = str(s).strip().split(" ")
