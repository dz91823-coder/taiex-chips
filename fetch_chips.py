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

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/csv, */*",
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
    "Referer": "https://www.twse.com.tw/"
}


def http_get(url, enc="utf-8", timeout=15):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=timeout) as r:
        return r.read().decode(enc, errors="ignore")


def http_post(url, form, enc="cp950", timeout=18):
    data = urllib.parse.urlencode(form).encode("utf-8")
    h = dict(HEADERS)
    h["Content-Type"] = "application/x-www-form-urlencoded"
    h["Referer"] = "https://www.taifex.com.tw/"
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, data=data, headers=h, method="POST")
            with urllib.request.urlopen(req, context=SSL_CTX, timeout=timeout) as r:
                return r.read().decode(enc, errors="ignore")
        except Exception:
            if attempt == 0:
                time.sleep(1.2)
            else:
                raise


def fetch_json(url, timeout=15):
    return json.loads(http_get(url, "utf-8", timeout))


def finmind_fetch(dataset, start_date, end_date, data_id=""):
    params = {
        "dataset": dataset,
        "start_date": start_date,
        "end_date": end_date,
        "token": FINMIND_TOKEN
    }
    if data_id:
        params["data_id"] = data_id
    url = "https://api.finmindtrade.com/api/v4/data?" + urllib.parse.urlencode(params)
    for attempt in range(2):
        try:
            res = fetch_json(url, timeout=22)
            if res.get("status") == 200 and isinstance(res.get("data"), list):
                return res["data"]
            return []
        except Exception:
            if attempt == 0:
                time.sleep(1.0)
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
    s = str(s).strip().split(" ")[0].replace("-", "/")
    try:
        if "/" in s:
            p = s.split("/")
            if len(p) == 3:
                y = int(p[0]) + (1911 if int(p[0]) < 1911 else 0)
                return "{:04d}-{:02d}-{:02d}".format(y, int(p[1]), int(p[2]))
        d = "".join(c for c in s if c.isdigit())
        if len(d) == 8:
            return d[:4] + "-" + d[4:6] + "-" + d[6:8]
        if len(d) == 7:
            y = int(d[:3]) + 1911
            return "{:04d}-{}-{}".format(y, d[3:5], d[5:7])
    except Exception:
        pass
    return ""


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def calc_pr(series, cur):
    if not series:
        return 50.0
    less = sum(1 for x in series if x < cur)
    eq = sum(1 for x in series if x == cur
