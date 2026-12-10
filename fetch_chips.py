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
            res = fetch_json(url, timeout=25)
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


def norm_mgn_yi(raw_val):
    v = to_num(raw_val)
    if v <= 0:
        return 0.0
    if v > 1e9:
        return round(v / 1e8, 2)
    if v > 1e5:
        return round(v / 1e5, 2)
    return round(v, 2)


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def calc_pr(series, cur):
    if not series:
        return 50.0
    less = sum(1 for x in series if x < cur)
    eq = sum(1 for x in series if x == cur)
    return round(((less + 0.5 * eq) / len(series)) * 100, 1)


def calc_nd_diffs(series, n=5):
    return [series[i] - series[max(0, i - n)] for i in range(len(series))]


def find_col(headers, must, exc=None):
    exc = exc or []
    for i, h in enumerate(headers):
        hs = str(h).strip()
        if all(k in hs for k in must) and not any(e in hs for e in exc):
            return i
    return -1


def calc_exact_twse_maint(ymd=""):
    q = ("&date=" + ymd) if ymd else ""
    d_iso = norm_date(ymd) if ymd else ""
    margin_total_k = 0.0
    margin_lots = {}

    try:
        url = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=ALL" + q
        mgn = fetch_json(url, timeout=18)
        if mgn.get("date"):
            d_iso = norm_date(mgn["date"])
        for t in mgn.get("tables", []):
            fields = [str(x).strip() for x in t.get("fields", [])]
            rows = t.get("data", [])
            if not rows:
                continue
            for r in rows:
                if r and "融資金額" in str(r[0]):
                    cb_k = to_num(r[5])
                    if cb_k > 0:
                        margin_total_k = cb_k
            code_idx = -1
            for i, f in enumerate(fields):
                if "代號" in f:
                    code_idx = i
                    break
            bal_idx = -1
            for i, f in enumerate(fields):
                if "今日餘額" in f and "限額" not in f:
                    bal_idx = i
                    break
            if code_idx >= 0 and bal_idx >= 0:
                for r in rows:
                    if len(r) > max(code_idx, bal_idx):
                        code = str(r[code_idx]).strip()
                        lots = to_num(r[bal_idx])
                        if code and lots > 0:
                            margin_lots[code] = lots
    except Exception:
        pass

    if (margin_total_k <= 0 or not margin_lots) and d_iso:
        try:
            fm_stocks = finmind_fetch("TaiwanStockMarginPurchaseShortSale", d_iso, d_iso)
            for r in fm_stocks:
                code = str(r.get("stock_id", "")).strip()
                lots = to_num(r.get("MarginPurchaseTodayBalance") or r.get("margin_purchase_today_balance"))
                if code and lots > 0:
                    margin_lots[code] = lots
        except Exception:
            pass

    if margin_total_k <= 0 or not margin_lots:
        return None, "", ""

    close_map = {}
    if not ymd:
        try:
            sd = fetch_json("https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY_ALL?response=json", timeout=18)
            sd_date = norm_date(sd.get("date", ""))
            if not d_iso or not sd_date or d_iso == sd_date:
                flds = sd.get("fields", [])
                ci = find_col(flds, ["證券代號"])
                pi = find_col(flds, ["收盤價"])
                if ci >= 0 and pi >= 0:
                    for r in sd.get("data", []):
                        if len(r) > max(ci, pi):
                            c = str(r[ci]).strip()
                            p = to_num(r[pi])
                            if c and p > 0:
                                close_map[c] = p
        except Exception:
            pass

    if not close_map:
        try:
            url = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?response=json&type=ALLBUT0999" + q
            mi = fetch_json(url, timeout=20)
            for t in mi.get("tables", []):
                flds = t.get("fields", [])
                ci = find_col(flds, ["證券代號"])
                pi = find_col(flds, ["收盤價"])
                if ci >= 0 and pi >= 0:
                    for r in t.get("data", []):
                        if len(r) > max(ci, pi):
                            c = str(r[ci]).strip()
                            p = to_num(r[pi])
                            if c and p > 0:
                                close_map[c] = p
        except Exception:
            pass

    if not close_map and d_iso:
        try:
            px_rows = finmind_fetch("TaiwanStockPrice", d_iso, d_iso)
            for r in px_rows:
                c = str(r.get("stock_id", "")).strip()
                p = to_num(r.get("close"))
                if c and p > 0:
                    close_map[c] = p
        except Exception:
            pass

    if not close_map:
        return None, "", ""

    mv_k = sum(lots * close_map[c] for c, lots in margin_lots.items() if close_map.get(c, 0.0) > 0)
    if mv_k > 0:
        ratio = round((mv_k / margin_total_k) * 100, 2)
        if ratio > 0:
            return ratio, d_iso, "上市個股加權精算"

    return None, "", ""


def get_latest_taiex():
    now = datetime.now(TZ_TW)
    for off in (0, 1):
        y, m = now.year, now.month - off
        while m <= 0:
            m += 12
            y -= 1
        ym = "{:04d}{:02d}01".format(y, m)
        url = "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date=" + ym + "&response=json"
        try:
            res = fetch_json(url)
            valid = [
                (norm_date(r[0]), to_num(r[4]))
                for r in res.get("data", [])
                if norm_date(r[0]) and to_num(r[4]) > 0
            ]
            if valid:
                valid.sort(key=lambda x: x[0])
                return valid[-1]
        except Exception:
            pass
    return "", 0.0


def get_twse_finmind_bulk(start_dt, end_dt):
    by_d = {}
    s_str = start_dt.strftime("%Y-%m-%d")
    e_str = end_dt.strftime("%Y-%m-%d")

    inst_rows = finmind_fetch("TaiwanStockTotalInstitutionalInvestors", s_str, e_str)
    spot_map = {}
    for r in inst_rows:
        d = norm_date(r.get("date", ""))
        nm = str(r.get("name", "")).strip()
        if d and nm in ("Foreign_Investor", "Foreign_Dealer_Self", "Investment_Trust"):
            diff = (to_num(r.get("buy")) - to_num(r.get("sell"))) / 1e8
            spot_map[d] = spot_map.get(d, 0.0) + diff
    for d, v in spot_map.items():
        by_d.setdefault(d, {})["spot_today"] = round(v, 1)

    mgn_rows = finmind_fetch("TaiwanStockTotalMarginPurchaseShortSale", s_str, e_str)
    mgn_map = {}
    for r in mgn_rows:
        d = norm_date(r.get("date", ""))
        nm = str(r.get("name", "")).strip()
        if d and nm in ("MarginPurchaseMoney", "融資金額"):
            raw_bal = r.get("today_balance")
            if raw_bal is None:
                raw_bal = r.get("TodayBalance")
            if raw_bal is None:
                raw_bal = r.get("margin_purchase_today_balance")
            cb = norm_mgn_yi(raw_bal)
            if cb > 0:
                mgn_map[d] = cb

    sorted_md = sorted(mgn_map.keys())
    for i, d in enumerate(sorted_md):
        rec = by_d.setdefault(d, {})
        rec["margin_bal"] = mgn_map[d]
        rec["mgn_source"] = "FINMIND_TOTAL"
        if i > 0:
            rec["margin_chg_1d"] = round(mgn_map[d] - mgn_map[sorted_md[i - 1]], 2)
    return by_d


def get_twse_daily(ymd="", need_spot=True, need_sbl=True):
    q = ("&date=" + ymd) if ymd else ""
    out = {}
    if need_spot:
        try:
            bfi = fetch_json("https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json" + q)
            fn, itn = 0.0, 0.0
            for r in bfi.get("data", []):
                diff = to_num(r[3]) / 1e8
                if "外資" in str(r[0]):
                    fn += diff
                elif "投信" in str(r[0]):
                    itn += diff
            if bfi.get("data"):
                out["spot_today"] = round(fn + itn, 1)
                if bfi.get("date"):
                    out["date"] = norm_date(bfi["date"])
        except Exception:
            pass

    if need_sbl:
        try:
            sbl = fetch_json("https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?response=json" + q)
            fields, rows = sbl.get("fields", []), sbl.get("data", [])
            if rows:
                last = rows[-1]
                pi = find_col(fields, ["借券賣出", "前日", "餘額"])
                ci = find_col(fields, ["借券賣出", "餘額"], ["前日"])
                if pi == -1 or ci == -1:
                    pi, ci = (8, 12) if len(last) >= 13 else (2, 6)
                ps, cs = to_num(last[pi]) / 1000.0, to_num(last[ci]) / 1000.0
                if cs > 0:
                    out["sbl_bal_k"] = round(cs, 0)
                    out["sbl_change_k"] = round(cs - ps, 0)
        except Exception:
            pass
    return out


def _parse_opt_daily_rows(opt_daily, pcr_map):
    for r in opt_daily:
        d = norm_date(r.get("date", ""))
        if not d:
            continue
        sess = str(r.get("trading_session", "")).strip()
        if sess and sess not in ("position", "一般", "Regular"):
            continue
        cp = str(r.get("call_put", "")).strip().lower()
        oi = to_num(r.get("open_interest"))
        if oi > 0:
            rec = pcr_map.setdefault(d, {"c": 0.0, "p": 0.0})
            if "賣權" in cp or "put" in cp:
                rec["p"] += oi
            elif "買權" in cp or "call" in cp:
                rec["c"] += oi


def _extract_oi_pcr_from_row(r):
    p_oi, c_oi, oi_ratio = 0.0, 0.0, 0.0
    for k, v in r.items():
        kl = str(k).lower()
        if "volume" in kl:
            continue
        if "put" in kl and "open_interest" in kl and "ratio" not in kl:
            p_oi = to_num(v)
        elif "call" in kl and "open_interest" in kl and "ratio" not in kl:
            c_oi = to_num(v)
        elif "open_interest" in kl and "ratio" in kl:
            oi_ratio = to_num(v)
    if p_oi > 0 and c_oi > 0:
        return round((p_oi / c_oi) * 100.0, 2)
    if oi_ratio > 0:
        if oi_ratio < 5.0:
            oi_ratio *= 100.0
        return round(oi_ratio, 2)
    return 0.0


def get_taifex_finmind(start_dt, end_dt):
    by_d = {}
    s_str = start_dt.strftime("%Y-%m-%d")
    e_str = end_dt.strftime("%Y-%m-%d")
    ed = lambda d: by_d.setdefault(d, {})

    fmap = {}
    for fid, key in [("TX", "tx"), ("MTX", "mtx"), ("TMF", "tmf")]:
        rows = finmind_fetch("TaiwanFuturesInstitutionalInvestors", s_str, e_str, fid)
        for r in rows:
            d = norm_date(r.get("date", ""))
            if not d:
                continue
            inv = str(r.get("institutional_investors", "")).strip()
            l_vol = to_num(r.get("long_open_interest_balance_volume"))
            s_vol = to_num(r.get("short_open_interest_balance_volume"))
            net = l_vol - s_vol
            rec = fmap.setdefault(d, {"tx": 0.0, "mtx": 0.0, "tmf": 0.0, "ok": False})
            if key == "tx":
                if "外資" in inv or "Foreign" in inv:
                    rec["tx"] = net
                    rec["ok"] = True
            else:
                rec[key] += net

    for d, v in fmap.items():
        if v["ok"]:
            ed(d)["foreign_fut_oi"] = round(v["tx"], 0)

    omap = {}
    for fid, kname in [("MTX", "mtx_oi"), ("TMF", "tmf_oi")]:
        rows = finmind_fetch("TaiwanFuturesDaily", s_str, e_str, fid)
        for r in rows:
            d = norm_date(r.get("date", ""))
            if not d:
                continue
            sess = str(r.get("trading_session", "")).strip()
            if sess and sess not in ("position", "一般", "Regular"):
                continue
            cm = str(r.get("contract_date", "")).strip()
            if not (len(cm) == 6 and cm.isdigit()):
                continue
            oi = to_num(r.get("open_interest"))
            if oi > 0:
                omap.setdefault(d, {"mtx_oi": 0.0, "tmf_oi": 0.0})[kname] += oi

    for d, inst in fmap.items():
        mo = omap.get(d, {}).get("mtx_oi", 0.0)
        to = omap.get(d, {}).get("tmf_oi", 0.0)
        if mo > 0 and to > 0:
            eq_r = (-inst["mtx"] / 4.0) + (-inst["tmf"] / 20.0)
            eq_t = (mo / 4.0) + (to / 20.0)
            ed(d)["retail_ratio"] = round((eq_r / eq_t) * 100, 2)
            ed(d)["mtx_retail_ratio"] = round((-inst["mtx"] / mo) * 100, 2)
            ed(d)["mtx_net_retail"] = round(-inst["mtx"], 0)
            ed(d)["mtx_tot_oi"] = round(mo, 0)
            ed(d)["tmf_retail_ratio"] = round((-inst["tmf"] / to) * 100, 2)
            ed(d)["tmf_net_retail"] = round(-inst["tmf"], 0)
            ed(d)["tmf_tot_oi"] = round(to, 0)
        elif mo > 0:
            ed(d)["retail_ratio"] = round((-inst["mtx"] / mo) * 100, 2)
            ed(d)["mtx_retail_ratio"] = round((-inst["mtx"] / mo) * 100, 2)
            ed(d)["mtx_net_retail"] = round(-inst["mtx"], 0)
            ed(d)["mtx_tot_oi"] = round(mo, 0)

    pcr_rows = finmind_fetch("TaiwanOptionPutCallRatio", s_str, e_str)
    if not pcr_rows:
        pcr_rows = finmind_fetch("TaiwanOptionPutCallRatio", s_str, e_str, "TXO")
    for r in pcr_rows:
        d = norm_date(r.get("date", ""))
        if not d:
            continue
        pcr_v = _extract_oi_pcr_from_row(r)
        if pcr_v > 0:
            ed(d)["pc_oi_ratio"] = pcr_v

    missing_pcr_days = [d for d in fmap.keys() if "pc_oi_ratio" not in ed(d)]
    if missing_pcr_days:
        pcr_map = {}
        cur_p = start_dt
        while cur_p <= end_dt:
            nxt_p = min(end_dt, cur_p + timedelta(days=4))
            chunk_rows = finmind_fetch(
                "TaiwanOptionDaily",
                cur_p.strftime("%Y-%m-%d"),
                nxt_p.strftime("%Y-%m-%d"),
                "TXO"
            )
            _parse_opt_daily_rows(chunk_rows, pcr_map)
            cur_p = nxt_p + timedelta(days=1)
        for d, v in pcr_map.items():
            if v["c"] > 0 and v["p"] > 0 and "pc_oi_ratio" not in ed(d):
                val = round((v["p"] / v["c"]) * 100.0, 2)
                if val > 0:
                    ed(d)["pc_oi_ratio"] = val

    return by_d


def _fetch_taifex_pcr_fallback(start_dt, end_dt, by_d):
    cur = start_dt
    while cur <= end_dt:
        nxt = min(end_dt, cur + timedelta(days=27))
        s_str = cur.strftime("%Y/%m/%d")
        e_str = nxt.strftime("%Y/%m/%d")
        try:
            raw = http_post(
                "https://www.taifex.com.tw/cht/3/pcRatioDown",
                {"queryStartDate": s_str, "queryEndDate": e_str}
            )
            rd = csv.reader(io.StringIO(raw))
            hd = next(rd, [])
            di, pi = find_col(hd, ["日期"]), find_col(hd, ["未平倉", "比率"])
            if di >= 0 and pi >= 0:
                for r in rd:
                    if len(r) > max(di, pi):
                        d, v = norm_date(r[di]), to_num(r[pi])
                        if d and v > 0 and "pc_oi_ratio" not in by_d.setdefault(d, {}):
                            by_d[d]["pc_oi_ratio"] = round(v, 2)
        except Exception:
            pass
        cur = nxt + timedelta(days=1)
        if cur <= end_dt:
            time.sleep(0.2)


def get_taifex_bulk(start_dt, end_dt):
    by_d = get_taifex_finmind(start_dt, end_dt)
    _fetch_taifex_pcr_fallback(start_dt, end_dt, by_d)
    return by_d


def backfill_65(emap=None):
    emap = emap or {}
    now = datetime.now(TZ_TW)
    tmap = {}
    for off in range(4, -1, -1):
        y, m = now.year, now.month - off
        while m <= 0:
            m += 12
            y -= 1
        ym = "{:04d}{:02d}01".format(y, m)
        url = "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date=" + ym + "&response=json"
        try:
            res = fetch_json(url)
            for r in res.get("data", []):
                d, idx = norm_date(r[0]), to_num(r[4])
                if d and idx > 0:
                    tmap[d] = idx
        except Exception:
            pass

    days = sorted(tmap.keys())[-65:]
    if not days:
        days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(65, -1, -1)]

    s_dt = datetime.strptime(days[0], "%Y-%m-%d") - timedelta(days=3)
    e_dt = datetime.strptime(days[-1], "%Y-%m-%d") + timedelta(days=1)

    tf_hist = get_taifex_bulk(s_dt, e_dt)
    fm_tw_hist = get_twse_finmind_bulk(s_dt, e_dt)

    tw_hist = {}
    for d in days:
        old_rec = emap.get(d, {})
        need_sbl = to_num(old_rec.get("sbl_bal_k")) <= 0
        if not need_sbl:
            continue
        it = get_twse_daily(d.replace("-", ""), need_spot=False, need_sbl=True)
        if it:
            tw_hist[d] = it
        time.sleep(0.08)

    exact_m = {}
    for d in days[-5:]:
        old_rec = emap.get(d, {})
        if old_rec.get("maint_source") == "上市個股加權精算" and to_num(old_rec.get("margin_maint")) > 0:
            exact_m[d] = to_num(old_rec["margin_maint"])
            continue
        em, _, _ = calc_exact_twse_maint(d.replace("-", ""))
        if em is not None:
            exact_m[d] = em
        time.sleep(0.15)

    anchor_idx = len(days) - 1
    anchor_val = 160.0
    for idx_i in range(len(days) - 1, -1, -1):
        if days[idx_i] in exact_m:
            anchor_idx = idx_i
            anchor_val = exact_m[days[idx_i]]
            break

    mseries = {days[anchor_idx]: anchor_val}
    for i in range(anchor_idx, 0, -1):
        ci, pi = tmap.get(days[i], 22000.0), tmap.get(days[i - 1], 22000.0)
        ratio = (ci / pi) if pi > 0 else 1.0
        mseries[days[i - 1]] = round(mseries[days[i]] / ratio, 2)
    for i in range(anchor_idx, len(days) - 1):
        ci, ni = tmap.get(days[i], 22000.0), tmap.get(days[i + 1], 22000.0)
        ratio = (ni / ci) if ci > 0 else 1.0
        mseries[days[i + 1]] = round(mseries[days[i]] * ratio, 2)
    for d, em in exact_m.items():
        mseries[d] = em

    first_mgn = 5300.0
    for d in days:
        if to_num(fm_tw_hist.get(d, {}).get("margin_bal")) > 0:
            first_mgn = fm_tw_hist[d]["margin_bal"]
            break

    first_sbl = 17500.0
    for d in days:
        if to_num(tw_hist.get(d, {}).get("sbl_bal_k")) > 0:
            first_sbl = tw_hist[d]["sbl_bal_k"]
            break
        if to_num(emap.get(d, {}).get("sbl_bal_k")) > 0:
            first_sbl = to_num(emap[d]["sbl_bal_k"])
            break

    carry = {
        "spot_today": 0.0,
        "sbl_bal_k": first_sbl,
        "sbl_change_k": 0.0,
        "margin_bal": first_mgn,
        "margin_chg_1d": 0.0,
        "mgn_source": "FINMIND_TOTAL",
        "retail_ratio": 0.0,
        "mtx_retail_ratio": 0.0,
        "mtx_net_retail": 0.0,
        "mtx_tot_oi": 0.0,
        "tmf_retail_ratio": 0.0,
        "tmf_net_retail": 0.0,
        "tmf_tot_oi": 0.0,
        "foreign_fut_oi": -25000.0,
        "pc_oi_ratio": 100.0
    }
    tf_keys = (
        "retail_ratio", "mtx_retail_ratio", "mtx_net_retail", "mtx_tot_oi",
        "tmf_retail_ratio", "tmf_net_retail", "tmf_tot_oi",
        "foreign_fut_oi", "pc_oi_ratio"
    )

    recs = []
    for d in days:
        old_rec = emap.get(d, {})
        if to_num(old_rec.get("sbl_bal_k")) > 0:
            carry["sbl_bal_k"] = to_num(old_rec["sbl_bal_k"])
            carry["sbl_change_k"] = to_num(old_rec.get("sbl_change_k"))
        if to_num(old_rec.get("spot_today")) != 0:
            carry["spot_today"] = to_num(old_rec["spot_today"])
        for k in ("spot_today", "margin_bal", "margin_chg_1d", "mgn_source"):
            if k in fm_tw_hist.get(d, {}):
                carry[k] = fm_tw_hist[d][k]
        for k in ("sbl_bal_k", "sbl_change_k"):
            if k in tw_hist.get(d, {}):
                carry[k] = tw_hist[d][k]
        for k in tf_keys:
            if k in tf_hist.get(d, {}):
                carry[k] = tf_hist[d][k]
        rec = dict(carry)
        rec["date"] = d
        rec["taiex"] = tmap.get(d, 0.0)
        rec["margin_maint"] = mseries.get(d, anchor_val)
        rec["maint_source"] = "上市個股加權精算" if d in exact_m else "指數動態推估"
        recs.append(rec)

    for i, rec in enumerate(recs):
        w5 = recs[max(0, i - 4): i + 1]
        rec["inst_spot_5d"] = round(sum(to_num(x.get("spot_today")) for x in w5), 1)
        bm = to_num(recs[max(0, i - 20)].get("margin_bal")) or rec["margin_bal"]
        rec["margin_chg_20d"] = round(((rec["margin_bal"] - bm) / bm) * 100, 2) if bm > 0 else 0.0
        bs = to_num(recs[max(0, i - 5)].get("sbl_bal_k")) or rec["sbl_bal_k"]
        rec["sbl_chg_5d_pct"] = round(((rec["sbl_bal_k"] - bs) / bs) * 100, 2) if bs > 0 else 0.0
    return recs


def main():
    history = []
    if os.path.exists("history.json"):
        try:
            with open("history.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    history = data
        except Exception:
            pass

    v_ret = sum(1 for x in history if abs(to_num(x.get("retail_ratio"))) > 0.01)
    v_fut = sum(1 for x in history if to_num(x.get("foreign_fut_oi", -25000)) not in (0, -25000))
    v_idx = sum(1 for x in history if to_num(x.get("taiex")) > 0)
    v_mtx_oi = sum(1 for x in history[-15:] if to_num(x.get("mtx_tot_oi")) > 0)
    v_tmf_oi = sum(1 for x in history[-15:] if to_num(x.get("tmf_tot_oi")) > 0)
    v_sbl_bal = sum(1 for x in history[-15:] if to_num(x.get("sbl_bal_k")) > 0)
    bad_mgn = sum(1 for x in history[-30:] if x.get("mgn_source") != "FINMIND_TOTAL" or to_num(x.get("margin_bal")) <= 0)
    bad_pcr = sum(1 for x in history[-20:] if to_num(x.get("pc_oi_ratio")) <= 0)
    stale_pcr = len(set(round(to_num(x.get("pc_oi_ratio")), 2) for x in history[-5:])) < 4
    v_exact_m = sum(1 for x in history[-4:] if x.get("maint_source") == "上市個股加權精算")

    need_rebuild = (
        len(history) < 60
        or v_ret < 20
        or v_fut < 20
        or v_idx < 20
        or v_mtx_oi < 10
        or v_tmf_oi < 10
        or v_sbl_bal < 10
        or bad_mgn > 0
        or bad_pcr > 0
        or stale_pcr
        or v_exact_m < 2
    )
    if need_rebuild:
        emap = {x["date"]: x for x in history if isinstance(x, dict) and "date" in x}
        history = backfill_65(emap)

    now = datetime.now(TZ_TW)
    latest = dict(history[-1])

    fm_tw_recent = get_twse_finmind_bulk(now - timedelta(days=45), now + timedelta(days=1))
    if fm_tw_recent:
        hmap = {x["date"]: x for x in history if isinstance(x, dict) and "date" in x}
        for d_k, vals in fm_tw_recent.items():
            if d_k in hmap:
                hmap[d_k].update(vals)
        ld_tw = max(fm_tw_recent.keys())
        if ld_tw >= latest["date"]:
            latest.update(fm_tw_recent[ld_tw])
            latest["date"] = ld_tw

    tw_d = get_twse_daily("", need_spot=True, need_sbl=True)
    if tw_d:
        d_tw = tw_d.get("date", "")
        if not d_tw or d_tw >= latest["date"]:
            latest.update(tw_d)
            if d_tw > latest["date"]:
                latest["date"] = d_tw

    tx_date, tx_close = get_latest_taiex()
    if tx_close > 0 and tx_date >= latest["date"]:
        latest["taiex"] = tx_close
        if tx_date > latest["date"]:
            latest["date"] = tx_date

    rm, rm_date, msrc = calc_exact_twse_maint("")
    if rm is not None and (not rm_date or rm_date >= latest["date"]):
        latest["margin_maint"] = rm
        latest["maint_source"] = msrc
        if rm_date and rm_date > latest["date"]:
            latest["date"] = rm_date

    tf_recent = get_taifex_bulk(now - timedelta(days=12), now + timedelta(days=1))
    taifex_fresh = False
    if tf_recent:
        hmap = {x["date"]: x for x in history if isinstance(x, dict) and "date" in x}
        for d_k, vals in tf_recent.items():
            if d_k in hmap:
                hmap[d_k].update(vals)
        ld = max(tf_recent.keys())
        if ld >= latest["date"]:
            if "tmf_retail_ratio" in tf_recent[ld] or "foreign_fut_oi" in tf_recent[ld]:
                taifex_fresh = True
            latest.update(tf_recent[ld])
            latest["date"] = ld

    if history[-1]["date"] == latest["date"]:
        history[-1] = latest
    else:
        history.append(latest)
    history = history[-250:]

    for i in range(max(0, len(history) - 30), len(history)):
        if to_num(history[i].get("sbl_bal_k")) <= 0:
            d_str = history[i]["date"].replace("-", "")
            it = get_twse_daily(d_str, need_spot=False, need_sbl=True)
            if it:
                history[i].update(it)
            time.sleep(0.08)

    for i in range(max(0, len(history) - 4), len(history)):
        if history[i].get("maint_source") != "上市個股加權精算":
            d_str = history[i]["date"].replace("-", "")
            em, _, esrc = calc_exact_twse_maint(d_str)
            if em is not None:
                history[i]["margin_maint"] = em
                history[i]["maint_source"] = esrc
            time.sleep(0.15)

    for i in range(len(history)):
        w5 = history[max(0, i - 4): i + 1]
        history[i]["inst_spot_5d"] = round(sum(to_num(x.get("spot_today")) for x in w5), 1)
        cb_i = to_num(history[i].get("margin_bal"))
        bm_i = to_num(history[max(0, i - 20)].get("margin_bal"))
        if bm_i > 0 and cb_i > 0:
            history[i]["margin_chg_20d"] = round(((cb_i - bm_i) / bm_i) * 100, 2)
        cs_i = to_num(history[i].get("sbl_bal_k"))
        bs_i = to_num(history[max(0, i - 5)].get("sbl_bal_k"))
        if bs_i > 0 and cs_i > 0:
            history[i]["sbl_chg_5d_pct"] = round(((cs_i - bs_i) / bs_i) * 100, 2)

    latest = history[-1]
    sdays = min(60, len(history))

    spot_5d_s = [to_num(x.get("inst_spot_5d")) for x in history]
    sbl_5d_pct_s = [to_num(x.get("sbl_chg_5d_pct")) for x in history]
    mchg_s = [to_num(x.get("margin_chg_20d")) for x in history]
    ret_s = [to_num(x.get("retail_ratio")) for x in history]
    mtx_ret_s = [to_num(x.get("mtx_retail_ratio")) for x in history]
    tmf_ret_s = [to_num(x.get("tmf_retail_ratio")) for x in history]
    pcr_s = [to_num(x.get("pc_oi_ratio")) or 100.0 for x in history]

    pr_spot = calc_pr(spot_5d_s[-60:], spot_5d_s[-1])
    pr_sbl = calc_pr(sbl_5d_pct_s[-60:], sbl_5d_pct_s[-1])
    pr_mchg = calc_pr(mchg_s[-60:], mchg_s[-1])
    pr_ret = calc_pr(ret_s[-60:], ret_s[-1])
    pr_mtx_ret = calc_pr(mtx_ret_s[-60:], mtx_ret_s[-1])
    pr_tmf_ret = calc_pr(tmf_ret_s[-60:], tmf_ret_s[-1])
    pr_pcr = calc_pr(pcr_s[-60:], pcr_s[-1])

    maint_series = [to_num(x.get("margin_maint")) or 160.0 for x in history]
    maint_diffs3 = calc_nd_diffs(maint_series, 3)
    d3_maint = round(maint_diffs3[-1], 2)
    cur_maint = maint_series[-1]
    pr_maint = calc_pr(maint_series[-60:], cur_maint)
    pr_d3_maint = calc_pr(maint_diffs3[-60:], d3_maint)
    maint_lvl = clamp(100 - abs(cur_maint - 166.0) * 2.2)
    margin_bull = (0.70 * maint_lvl + 0.30 * pr_d3_maint) * (0.70 if d3_maint <= -4.0 else 1.0)

    ffut_series = [to_num(x.get("foreign_fut_oi")) for x in history]
    ffut_diffs5 = calc_nd_diffs(ffut_series, 5)
    d5_ffut = round(ffut_diffs5[-1], 0)
    ffut_score = round(0.70 * calc_pr(ffut_series[-60:], ffut_series[-1]) + 0.30 * calc_pr(ffut_diffs5[-60:], d5_ffut), 1)

    spot_today = to_num(latest.get("spot_today"))
    spot_score = 0.50 * pr_spot + 0.50 * (100 - pr_sbl)
    if spot_today <= -300.0:
        spot_score = min(spot_score, 40.0)

    margin_score = 0.65 * margin_bull + 0.35 * (100 - pr_mchg)
    fut_score = 0.30 * (100 - pr_mtx_ret) + 0.25 * (100 - pr_tmf_ret) + 0.45 * ffut_score
    opt_score = pr_pcr

    bull_score = round(0.20 * spot_score + 0.20 * margin_score + 0.35 * fut_score + 0.25 * opt_score)
    temp_score = round(clamp(0.40 * pr_maint + 0.35 * pr_ret + 0.25 * pr_mchg))

    valid_taiex = [to_num(x.get("taiex")) for x in history if to_num(x.get("taiex")) > 0]
    cur_taiex = valid_taiex[-1] if valid_taiex else 0.0
    ma20 = round(sum(valid_taiex[-20:]) / len(valid_taiex[-20:]), 1) if valid_taiex else 0.0
    bias_20ma = round(((cur_taiex - ma20) / ma20) * 100, 1) if ma20 > 0 else 0.0
    below_ma20 = (cur_taiex > 0 and ma20 > 0 and cur_taiex < ma20)

    if cur_taiex > 0 and ma20 > 0:
        ma_info = (
            "加權 " + fmt_p(cur_taiex, 0)
            + "（月線 " + fmt_p(ma20, 0)
            + "，乖離 " + fmt_s(bias_20ma, 1, "%") + "）"
        )
    else:
        ma_info = "近 " + str(sdays) + " 個真實交易日統計"

    if (bull_score < 52 and temp_score <= 28) or cur_maint < 145:
        status = {
            "key": "freezing",
            "badge": "🔵 恐慌冰點",
            "title": "籌碼極度悲觀，留意賣壓宣洩落底",
            "summary": ma_info + "。市場溫度降至冰點區或維持率逼近追繳線，賣壓宣洩中、靜待法人回補止跌。"
        }
    elif bull_score >= 52 and below_ma20:
        status = {
            "key": "rebound",
            "badge": "🟠 跌深醞釀反彈",
            "title": "技術面仍在月線之下，但籌碼出現止跌背離",
            "summary": ma_info + "。大盤價格仍處空頭慣性、不宜重壓抄底，但法人空單回補或散戶追空已使籌碼轉強，慎防空單遭急彈軋空。"
        }
    elif bull_score >= 52 and temp_score >= 72:
        status = {
            "key": "overheated",
            "badge": "🟡 高檔過熱",
            "title": "多頭趨勢延續但槓桿溫度偏高",
            "summary": ma_info + "。大盤站穩月線但融資熱度或散戶作多進入高檔警戒區，慎防急回洗盤。"
        }
    elif bull_score >= 52:
        status = {
            "key": "tailwind",
            "badge": "🟢 順風健康",
            "title": "大盤站穩月線且籌碼結構偏多",
            "summary": ma_info + "。價格趨勢與法人期權籌碼同步偏多支撐，散戶未過度擁擠追價。"
        }
    else:
        status = {
            "key": "headwind",
            "badge": "🔴 逆風偏空",
            "title": "法人籌碼偏空且下檔防線鬆動",
            "summary": ma_info + "。法人期權持續偏空調節且短線動能轉弱，防守優先。"
        }

    mtx_ret = mtx_ret_s[-1]
    mtx_net_r = to_num(latest.get("mtx_net_retail"))
    mtx_oi_tot = to_num(latest.get("mtx_tot_oi"))
    if mtx_oi_tot > 0:
        mtx_detail = "淨 " + fmt_s(mtx_net_r, 0, "口") + " / 總OI " + fmt_p(mtx_oi_tot, 0, "口")
    elif not taifex_fresh:
        mtx_detail = "FinMind 尚未更新今日盤後，沿用前值"
    else:
        mtx_detail = "全月份一般時段未平倉統計"

    tmf_ret = tmf_ret_s[-1]
    tmf_net_r = to_num(latest.get("tmf_net_retail"))
    tmf_oi_tot = to_num(latest.get("tmf_tot_oi"))
    if tmf_oi_tot > 0:
        tmf_detail = "淨 " + fmt_s(tmf_net_r, 0, "口") + " / 總OI " + fmt_p(tmf_oi_tot, 0, "口")
    elif not taifex_fresh:
        tmf_detail = "FinMind 尚未更新今日盤後，沿用前值"
    else:
        tmf_detail = "全月份一般時段未平倉統計"

    cur_mgn = to_num(latest.get("margin_bal"))
    base20_rec = history[max(0, len(history) - 21)]
    base20_mgn = to_num(base20_rec.get("margin_bal"))
    base20_date = base20_rec.get("date", "")[5:]
    mgn_delta_txt = (
        "近1日 " + fmt_s(to_num(latest.get("margin_chg_1d")), 2, " 億")
        + "（現 " + fmt_p(cur_mgn, 2, " 億")
        + " / " + base20_date + " " + fmt_p(base20_mgn, 2, " 億") + "）"
    )

    cur_sbl_k = to_num(latest.get("sbl_bal_k"))
    base5_sbl_k = to_num(history[max(0, len(history) - 6)].get("sbl_bal_k"))
    d5_sbl_k = round(cur_sbl_k - base5_sbl_k, 0) if base5_sbl_k > 0 else 0.0
    sbl_delta_txt = (
        "近5日 " + fmt_s(d5_sbl_k, 0, " 張")
        + "（總餘額 " + fmt_p(cur_sbl_k / 10000.0, 1, " 萬張") + "）"
    )

    prev_pcr = pcr_s[-2] if len(pcr_s) >= 2 else pcr_s[-1]
    d1_pcr = round(pcr_s[-1] - prev_pcr, 2)
    pcr_win = pcr_s[-60:]
    min_pcr = min(pcr_win) if pcr_win else pcr_s[-1]
    max_pcr = max(pcr_win) if pcr_win else pcr_s[-1]
    pcr_pr_series = [calc_pr(pcr_s[max(0, i - 59): i + 1], pcr_s[i]) for i in range(max(0, len(pcr_s) - 60), len(pcr_s))]

    alerts = []
    if cur_maint < 145:
        alerts.append("大盤融資維持率降至 " + fmt_p(cur_maint, 2, "%") + "（低於 145% 追繳警戒線）")
    if d3_maint <= -4.0:
        alerts.append("大盤融資維持率近 3 日急跌 " + fmt_s(d3_maint, 2, "%") + "（短線殺盤加速度升溫）")
    if spot_today <= -300.0:
        alerts.append("外資+投信今日現貨大賣 " + fmt_s(spot_today, 1, " 億元") + "（大資金單日重手提款）")
    if abs(tmf_ret) >= 30:
        d_txt = "極端作多" if tmf_ret > 0 else "極端作空"
        alerts.append("微台散戶多空比達 " + fmt_s(tmf_ret, 2, "%") + "（" + d_txt + "反指標訊號）")
    if pcr_s[-1] < 90:
        alerts.append("選擇權未平倉 P/C 比跌破 90%（目前 " + fmt_p(pcr_s[-1], 2, "%") + "，下檔支撐轉弱）")

    chart_hist = history[-60:]
    span_label = chart_hist[0]["date"] + " ~ " + chart_hist[-1]["date"] + "（共 " + str(len(chart_hist)) + " 交易日）"
    light = lambda sc, inv=False: "green" if ((100 - sc) if inv else sc) >= 60 else ("red" if ((100 - sc) if inv else sc) <= 40 else "yellow")
    maint_light = "red" if (cur_maint < 148 or d3_maint <= -4.0) else ("yellow" if (cur_maint > 178 or d3_maint <= -2.0) else "green")

    output = {
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "trade_date": latest["date"],
        "sample_days": sdays,
        "chart_span": span_label,
        "bull_score": bull_score,
        "temp_score": temp_score,
        "status": status,
        "alerts": alerts,
        "dimensions": [
            {
                "name": "一、現貨大資金",
                "weight": "20%",
                "items": [
                    {
                        "label": "外資＋投信近5日累計買賣超",
                        "value": fmt_s(spot_5d_s[-1], 1, " 億"),
                        "delta": "今日 " + fmt_s(spot_today, 1, " 億"),
                        "light": "red" if spot_today <= -300 else light(pr_spot),
                        "pr": pr_spot,
                        "meaning": "剔除自營商權證與 ETF 被動避險雜訊後，外資與投信近 5 個交易日真金白銀買賣超的累計金額。",
                        "guide": "正值持續擴大代表大資金中期推升動能強；若單日賣超逾 300 億或急轉負值代表法人現貨提款調節。",
                        "series": spot_5d_s[-60:]
                    },
                    {
                        "label": "借券賣出餘額5日變動率",
                        "value": fmt_s(sbl_5d_pct_s[-1], 2, "%"),
                        "delta": sbl_delta_txt,
                        "light": light(pr_sbl, True),
                        "pr": round(100 - pr_sbl, 1),
                        "meaning": "外資與機構借股票放空的庫存餘額近 5 個交易日增減百分比（負值代表法人買回股票還券）。",
                        "guide": "負值擴大（亮綠燈）代表外資持續買回還券、波段止跌轉強；正值大增代表實質空方賣壓加重。",
                        "series": sbl_5d_pct_s[-60:]
                    }
                ]
            },
            {
                "name": "二、信用與槓桿",
                "weight": "20%",
                "items": [
                    {
                        "label": "大盤融資維持率",
                        "value": fmt_p(cur_maint, 2, "%"),
                        "delta": "近3日 " + fmt_s(d3_maint, 2, "%") + "（" + latest.get("maint_source", "上市個股加權精算") + "）",
                        "light": maint_light,
                        "pr": pr_maint,
                        "meaning": "全體上市融資個股（今日餘額張數 × 收盤價）總市值除以融資總金額，衡量散戶槓桿帳戶的整體安全墊厚度。",
                        "guide": "155%~178% 且走穩為健康區；近3日急跌逾 4% 代表殺盤加速亮紅燈；跌破 145% 代表大批融資戶面臨追繳。",
                        "series": maint_series[-60:]
                    },
                    {
                        "label": "融資餘額20日增速",
                        "value": fmt_s(mchg_s[-1], 2, "%"),
                        "delta": mgn_delta_txt,
                        "light": light(pr_mchg, True),
                        "pr": round(100 - pr_mchg, 1),
                        "meaning": "不含當日往前推算第 20 個交易日的大盤（上市＋上櫃合計）融資餘額增減百分比，用來觀察散戶進場追價或攤平接刀的速度。",
                        "guide": "指數漲但融資增速緩慢（價漲資減）籌碼最乾淨；若指數跌但融資增速衝高，代表散戶逆勢接刀、上方賣壓沉重。",
                        "series": mchg_s[-60:]
                    }
                ]
            },
            {
                "name": "三、期貨籌碼",
                "weight": "35%",
                "items": [
                    {
                        "label": "小台散戶多空比",
                        "value": fmt_s(mtx_ret, 2, "%"),
                        "delta": mtx_detail,
                        "light": light(pr_mtx_ret, True),
                        "pr": round(100 - pr_mtx_ret, 1),
                        "meaning": "小型臺指期貨（MTX）全月份一般交易時段「散戶淨未平倉口數 ÷ 全市場總未平倉口數」百分比（核心反指標）。",
                        "guide": "負值越大（散戶放空小台，亮綠燈）越具備軋空支撐；正值過高（散戶追多小台，亮紅燈）則慎防下殺洗盤。",
                        "series": mtx_ret_s[-60:]
                    },
                    {
                        "label": "微台散戶多空比",
                        "value": fmt_s(tmf_ret, 2, "%"),
                        "delta": tmf_detail,
                        "light": light(pr_tmf_ret, True),
                        "pr": round(100 - pr_tmf_ret, 1),
                        "meaning": "微型臺指期貨（TMF）全月份一般交易時段「散戶淨未平倉口數 ÷ 全市場總未平倉口數」百分比，直接反映小額散戶多空傾向。",
                        "guide": "負值擴大（散戶放空微台，亮綠燈）有助支撐反彈；正值過高（散戶重倉作多微台，亮紅燈）代表短線散戶過熱。",
                        "series": tmf_ret_s[-60:]
                    },
                    {
                        "label": "外資大台淨未平倉及5日變化",
                        "value": fmt_s(ffut_series[-1], 0, " 口"),
                        "delta": "近5日 " + fmt_s(d5_ffut, 0, " 口") + " / 綜合PR " + str(int(ffut_score)),
                        "light": light(ffut_score),
                        "pr": ffut_score,
                        "meaning": "外資在臺股期貨（TX）留倉的淨多空口數，採 70% 近60日水位與 30% 近5日增減變化綜合評分。",
                        "guide": "綜合 PR 升高且近5日空單回補減輕代表外資偏多護盤；若近5日空單急增則分數下修，提防波段修正。",
                        "series": ffut_series[-60:]
                    }
                ]
            },
            {
                "name": "四、選擇權籌碼",
                "weight": "25%",
                "items": [
                    {
                        "label": "選擇權未平倉 P/C 比",
                        "value": fmt_p(pcr_s[-1], 2, "%"),
                        "delta": "較前日 " + fmt_s(d1_pcr, 2, "%") + "（大於 110% 支撐偏強）",
                        "light": light(pr_pcr),
                        "pr": pr_pcr,
                        "meaning": "臺指選擇權全市場「賣權未平倉量 ÷ 買權未平倉量」的百分比。因莊家多以賣方收租為主，Put 越多代表下方支撐防線越厚。",
                        "guide": "大於 110%~120% 代表下檔支撐強勁、盤勢偏多；跌破 90%~100% 代表下檔防線鬆動、上方壓力轉重。",
                        "series": pcr_s[-60:]
                    },
                    {
                        "label": "未平倉 P/C 比歷史百分位",
                        "value": "PR " + fmt_p(pr_pcr, 1),
                        "delta": "近60日區間 " + fmt_p(min_pcr, 2, "%") + " ~ " + fmt_p(max_pcr, 2, "%"),
                        "light": light(pr_pcr),
                        "pr": pr_pcr,
                        "meaning": "當日未平倉 P/C 比在近 60 個交易日歷史序列中所處的相對位置百分位（PR 越高代表支撐越強、越低代表防線越弱）。",
                        "guide": "PR 大於 70 代表下檔賣權支撐處於近一季強勢區；PR 跌破 30 代表賣權防線退守至近一季低檔警戒區。",
                        "series": pcr_pr_series
                    }
                ]
            }
        ]
    }

    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("Done:", latest["date"], "days=", sdays, "TAIEX=", cur_taiex, "Maint=", cur_maint, "Mgn20d=", mchg_s[-1], "PCR=", pcr_s[-1])


if __name__ == "__main__":
    main()
