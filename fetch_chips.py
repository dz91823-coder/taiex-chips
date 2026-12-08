import csv, io, json, os, ssl, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

TZ_TW = timezone(timedelta(hours=8))
SSL_CTX = ssl._create_unverified_context()
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "application/json, text/csv, */*",
    "Referer": "https://www.twse.com.tw/"
}


def http_get(url, enc="utf-8", timeout=8):
    req = urllib.request.Request(url, headers=HEADERS)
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


def fetch_json(url, timeout=8):
    return json.loads(http_get(url, "utf-8", timeout))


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


def norm_date(s):
    if not s:
        return ""
    s = str(s).strip().split(" ")[0].replace("-", "/")
    try:
        if "/" in s:
            p = s.split("/")
            if len(p) == 3:
                y = int(p[0]) + (1911 if int(p[0]) < 1911 else 0)
                return f"{y:04d}-{int(p[1]):02d}-{int(p[2]):02d}"
        d = "".join(c for c in s if c.isdigit())
        if len(d) == 8:
            return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
        if len(d) == 7:
            return f"{int(d[:3]) + 1911:04d}-{d[3:5]}-{d[5:7]}"
    except Exception:
        pass
    return ""


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def calc_pr(series, cur):
    if not series:
        return 50.0
    less = sum(1 for x in series if x < cur)
    eq = sum(1 for x in series if x == cur)
    return round(((less + 0.5 * eq) / len(series)) * 100, 1)


def calc_3d_diffs(series):
    return [series[i] - series[max(0, i - 3)] for i in range(len(series))]


def find_col(headers, must, exc=None):
    exc = exc or []
    for i, h in enumerate(headers):
        hs = str(h).strip()
        if all(k in hs for k in must) and not any(e in hs for e in exc):
            return i
    return -1


def find_col_any(headers, groups, exc=None):
    for g in groups:
        idx = find_col(headers, g, exc)
        if idx >= 0:
            return idx
    return -1


def scan_maint(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if any(t in str(k) for t in ("維持率", "maint", "Maint", "ratio", "Ratio")):
                n = to_num(v)
                if 110.0 <= n <= 250.0:
                    return round(n, 2)
            r = scan_maint(v)
            if r is not None:
                return r
    elif isinstance(obj, list):
        if len(obj) >= 2 and isinstance(obj[0], str) and "維持率" in obj[0]:
            for c in obj[1:]:
                n = to_num(c)
                if 110.0 <= n <= 250.0:
                    return round(n, 2)
        for it in obj:
            r = scan_maint(it)
            if r is not None:
                return r
    return None


def get_twse_maint():
    for u in [
        "https://www.twse.com.tw/rwd/zh/dashboard/credit/general?response=json",
        "https://www.twse.com.tw/dashboard/data/credit_general.json"
    ]:
        try:
            v = scan_maint(fetch_json(u, 6))
            if v is not None:
                return v, "證交所臺股儀表板實測"
        except Exception:
            pass
    return None, ""


def get_latest_taiex():
    now = datetime.now(TZ_TW)
    for off in (0, 1):
        y, m = now.year, now.month - off
        while m <= 0:
            m += 12
            y -= 1
        try:
            res = fetch_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={y:04d}{m:02d}01&response=json")
            valid = [(norm_date(r[0]), to_num(r[4])) for r in res.get("data", []) if norm_date(r[0]) and to_num(r[4]) > 0]
            if valid:
                valid.sort(key=lambda x: x[0])
                return valid[-1]
        except Exception:
            pass
    return "", 0.0


def get_twse_daily(ymd=""):
    q = f"&date={ymd}" if ymd else ""
    out = {}
    try:
        bfi = fetch_json(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json{q}")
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

    try:
        mgn = fetch_json(f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=MS{q}")
        for t in mgn.get("tables", []):
            for r in t.get("data", []):
                if "融資金額" in str(r[0]):
                    pb, cb = to_num(r[4]) / 1e5, to_num(r[5]) / 1e5
                    if cb > 0:
                        out["margin_bal"] = round(cb, 1)
                        out["margin_chg_1d"] = round(cb - pb, 1)
    except Exception:
        pass

    try:
        sbl = fetch_json(f"https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?response=json{q}")
        fields, rows = sbl.get("fields", []), sbl.get("data", [])
        if rows:
            last = rows[-1]
            pi = find_col(fields, ["借券賣出", "前日", "餘額"])
            ci = find_col(fields, ["借券賣出", "餘額"], ["前日"])
            if pi == -1 or ci == -1:
                pi, ci = (8, 12) if len(last) >= 13 else (2, 6)
            ps, cs = to_num(last[pi]) / 1000.0, to_num(last[ci]) / 1000.0
            if cs > 0:
                out["sbl_change_k"] = round(cs - ps, 0)
    except Exception:
        pass
    return out


def _fetch_taifex_chunk(start_dt, end_dt, by_d):
    s_str, e_str = start_dt.strftime("%Y/%m/%d"), end_dt.strftime("%Y/%m/%d")
    ed = lambda d: by_d.setdefault(d, {})

    try:
        rd = csv.reader(io.StringIO(http_post("https://www.taifex.com.tw/cht/3/pcRatioDown", {"queryStartDate": s_str, "queryEndDate": e_str})))
        hd = next(rd, [])
        di, pi = find_col(hd, ["日期"]), find_col(hd, ["未平倉", "比率"])
        if di >= 0 and pi >= 0:
            for r in rd:
                if len(r) > max(di, pi):
                    d, v = norm_date(r[di]), to_num(r[pi])
                    if d and v > 0:
                        ed(d)["pc_oi_ratio"] = round(v, 1)
    except Exception:
        pass

    fmap = {}
    try:
        rd = csv.reader(io.StringIO(http_post("https://www.taifex.com.tw/cht/3/futContractsDateDown", {"queryStartDate": s_str, "queryEndDate": e_str, "commodityId": ""})))
        hd = next(rd, [])
        di = find_col(hd, ["日期"])
        ci = find_col_any(hd, [["商品"], ["契約"]])
        ii = find_col_any(hd, [["身份"], ["身分"]])
        ni = find_col_any(hd, [["多空未平倉", "口數", "淨額"], ["多空未平倉", "淨額"], ["未平倉", "淨額"]], ["金額"])
        if ni == -1 and len(hd) >= 14:
            ni = 13
        if min(di, ci, ii, ni) >= 0:
            for r in rd:
                if len(r) <= max(di, ci, ii, ni):
                    continue
                d = norm_date(r[di])
                if not d:
                    continue
                cn, it, net = r[ci].strip(), r[ii].strip(), to_num(r[ni])
                rec = fmap.setdefault(d, {"tx": 0.0, "mtx": 0.0, "tmf": 0.0, "ok": False})
                if cn in ("臺股期貨", "台股期貨", "TX") and "外資" in it:
                    rec["tx"], rec["ok"] = net, True
                elif cn in ("小型臺指期貨", "小型台指期貨", "MTX"):
                    rec["mtx"] += net
                elif cn in ("微型臺指期貨", "微型台指期貨", "TMF"):
                    rec["tmf"] += net
            for d, v in fmap.items():
                if v["ok"]:
                    ed(d)["foreign_fut_oi"] = round(v["tx"], 0)
    except Exception:
        pass

    omap = {}
    for cid, kname in [("MTX", "mtx_oi"), ("TMF", "tmf_oi")]:
        try:
            rd = csv.reader(io.StringIO(http_post("https://www.taifex.com.tw/cht/3/futDataDown", {"down_type": "1", "queryStartDate": s_str, "queryEndDate": e_str, "commodity_id": cid})))
            hd = next(rd, [])
            di, oi_i = find_col(hd, ["日期"]), find_col(hd, ["未沖銷"])
            mi, si = find_col_any(hd, [["到期月份"], ["月份"]]), find_col(hd, ["時段"])
            if di >= 0 and oi_i >= 0:
                for r in rd:
                    if len(r) <= max(di, oi_i):
                        continue
                    if si >= 0 and len(r) > si and r[si].strip() not in ("", "一般", "Regular"):
                        continue
                    if mi >= 0 and len(r) > mi and "/" in r[mi]:
                        continue
                    d, oi = norm_date(r[di]), to_num(r[oi_i])
                    if d and oi > 0:
                        omap.setdefault(d, {"mtx_oi": 0.0, "tmf_oi": 0.0})[kname] += oi
        except Exception:
            pass

    for d, inst in fmap.items():
        mo, to = omap.get(d, {}).get("mtx_oi", 0.0), omap.get(d, {}).get("tmf_oi", 0.0)
        if mo > 0 and to > 0:
            eq_r = (-inst["mtx"] / 4.0) + (-inst["tmf"] / 20.0)
            eq_t = (mo / 4.0) + (to / 20.0)
            ed(d)["retail_ratio"] = round((eq_r / eq_t) * 100, 1)
            ed(d)["mtx_retail_ratio"] = round((-inst["mtx"] / mo) * 100, 1)
            ed(d)["tmf_retail_ratio"] = round((-inst["tmf"] / to) * 100, 1)
        elif mo > 0:
            ed(d)["retail_ratio"] = round((-inst["mtx"] / mo) * 100, 1)
            ed(d)["mtx_retail_ratio"] = round((-inst["mtx"] / mo) * 100, 1)

    try:
        rd = csv.reader(io.StringIO(http_post("https://www.taifex.com.tw/cht/3/callsAndPutsDateDown", {"queryStartDate": s_str, "queryEndDate": e_str, "commodityId": "TXO"})))
        hd = next(rd, [])
        di, cpi = find_col(hd, ["日期"]), find_col(hd, ["權"])
        ii = find_col_any(hd, [["身份"], ["身分"]])
        vi = find_col_any(hd, [["多空未平倉", "金額", "淨額"], ["未平倉", "金額", "淨額"], ["未平倉", "金額"]])
        if vi == -1 and len(hd) >= 16:
            vi = 15
        if min(di, cpi, ii, vi) >= 0:
            osum = {}
            for r in rd:
                if len(r) <= max(di, cpi, ii, vi):
                    continue
                d, it = norm_date(r[di]), r[ii].strip()
                if d and ("外資" in it or "自營商" in it):
                    v = to_num(r[vi])
                    osum[d] = osum.get(d, 0.0) + (v if "買權" in r[cpi] else -v)
            for d, nv in osum.items():
                ed(d)["inst_opt_val"] = round(nv / 1e5, 2)
    except Exception:
        pass

    try:
        rd = csv.reader(io.StringIO(http_post("https://www.taifex.com.tw/cht/3/largeTraderFutDown", {"queryStartDate": s_str, "queryEndDate": e_str, "commodityId": "TX"})))
        hd = next(rd, [])
        di = find_col(hd, ["日期"])
        ti = find_col_any(hd, [["交易人"], ["身份"], ["身分"]])
        mi = find_col_any(hd, [["到期月份"], ["月份"]])
        bi = find_col_any(hd, [["前十大", "買方", "未沖銷"], ["前十大", "買方"]], ["百分比", "%"])
        si = find_col_any(hd, [["前十大", "賣方", "未沖銷"], ["前十大", "賣方"]], ["百分比", "%"])
        if (bi == -1 or si == -1) and len(hd) >= 11:
            bi, si = 8, 10
        if min(di, ti, mi, bi, si) >= 0:
            for r in rd:
                if len(r) <= max(di, ti, mi, bi, si):
                    continue
                d, tv, mv = norm_date(r[di]), r[ti].strip(), r[mi].strip().lower()
                if d and ("特定" in tv or tv == "1") and any(t in mv for t in ("全", "all", "999999")):
                    b, s = to_num(r[bi]), to_num(r[si])
                    if b > 0 or s > 0:
                        ed(d)["top10_spec_oi"] = round(b - s, 0)
    except Exception:
        pass


def get_taifex_bulk(start_dt, end_dt):
    by_d = {}
    cur = start_dt
    while cur <= end_dt:
        nxt = min(end_dt, cur + timedelta(days=27))
        _fetch_taifex_chunk(cur, nxt, by_d)
        cur = nxt + timedelta(days=1)
        if cur <= end_dt:
            time.sleep(0.2)
    return by_d


def backfill_60(emap=None):
    emap = emap or {}
    now = datetime.now(TZ_TW)
    tmap = {}
    for off in range(3, -1, -1):
        y, m = now.year, now.month - off
        while m <= 0:
            m += 12
            y -= 1
        try:
            res = fetch_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={y:04d}{m:02d}01&response=json")
            for r in res.get("data", []):
                d, idx = norm_date(r[0]), to_num(r[4])
                if d and idx > 0:
                    tmap[d] = idx
        except Exception:
            pass

    days = sorted(tmap.keys())[-60:] or [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(60, -1, -1)]
    tf_hist = get_taifex_bulk(datetime.strptime(days[0], "%Y-%m-%d") - timedelta(days=2), datetime.strptime(days[-1], "%Y-%m-%d") + timedelta(days=1))

    tw_hist, fails = {}, 0
    for d in days[-25:]:
        if d in emap and emap[d].get("spot_today", 0) != 0:
            continue
        if fails >= 3:
            break
        it = get_twse_daily(d.replace("-", ""))
        if it:
            tw_hist[d], fails = it, 0
        else:
            fails += 1
        time.sleep(0.15)

    rm, msrc = get_twse_maint()
    anchor = rm if rm is not None else 166.5
    mseries = {days[-1]: anchor}
    for i in range(len(days) - 1, 0, -1):
        ci, pi = tmap.get(days[i], 22000.0), tmap.get(days[i - 1], 22000.0)
        mseries[days[i - 1]] = round(clamp(mseries[days[i]] / ((ci / pi) if pi > 0 else 1.0), 125.0, 210.0), 1)

    carry = {"spot_today": 0.0, "sbl_change_k": 0.0, "margin_bal": 3200.0, "margin_chg_1d": 0.0, "retail_ratio": 0.0, "mtx_retail_ratio": 0.0, "tmf_retail_ratio": 0.0, "foreign_fut_oi": -25000.0, "top10_spec_oi": 0.0, "pc_oi_ratio": 105.0, "inst_opt_val": 0.0}
    tw_keys = ("spot_today", "sbl_change_k", "margin_bal", "margin_chg_1d")
    tf_keys = ("retail_ratio", "mtx_retail_ratio", "tmf_retail_ratio", "foreign_fut_oi", "top10_spec_oi", "pc_oi_ratio", "inst_opt_val")

    recs = []
    for d in days:
        for k in tw_keys:
            if k in emap.get(d, {}):
                carry[k] = emap[d][k]
            elif k in tw_hist.get(d, {}):
                carry[k] = tw_hist[d][k]
        for k in tf_keys:
            if k in tf_hist.get(d, {}):
                carry[k] = tf_hist[d][k]
        rec = dict(carry)
        rec["date"], rec["taiex"] = d, tmap.get(d, 0.0)
        rec["margin_maint"], rec["maint_source"] = mseries.get(d, anchor), msrc or "指數與融資動態推估"
        recs.append(rec)

    for i, rec in enumerate(recs):
        rec["inst_spot_5d"] = round(sum(x.get("spot_today", 0.0) for x in recs[max(0, i - 4): i + 1]), 1)
        bm = recs[max(0, i - 20)].get("margin_bal", rec["margin_bal"])
        rec["margin_chg_20d"] = round(((rec["margin_bal"] - bm) / bm) * 100, 1) if bm > 0 else 0.0
    return recs


def build_narrative(history, latest, metrics):
    spot_1d = latest.get("spot_today", 0.0)
    spot_5d = latest.get("inst_spot_5d", 0.0)
    sbl_1d = int(round(latest.get("sbl_change_k", 0.0)))

    if spot_1d > 0 and spot_5d < 0:
        spot_trend = "今日轉為買超，使近5日累計賣超幅度收斂"
    elif spot_1d < 0 and spot_5d > 0:
        spot_trend = "今日轉為賣超，使近5日累計買超幅度收斂"
    else:
        spot_trend = f"今日延續{'買超' if spot_1d >= 0 else '賣超'}慣性"

    sbl_trend = "法人買回股票還券、實質空方賣壓減輕" if sbl_1d < 0 else "法人持續借券放空、現貨賣壓仍在累積"
    q1_text = f"外資與投信今日現貨 {spot_1d:+.1f} 億元（{spot_trend}），近 5 日累計達 {spot_5d:+.1f} 億元；借券賣出餘額單日{'減少' if sbl_1d < 0 else '增加'} {abs(sbl_1d):,} 張（{sbl_trend}）。"

    cur_maint = metrics["cur_maint"]
    d3_maint = metrics["d3_maint"]
    m_1d = latest.get("margin_chg_1d", 0.0)
    m_20d = latest.get("margin_chg_20d", 0.0)
    maint_trend = "近3日持續下滑、短線殺盤壓縮融資安全墊" if d3_maint <= -1.5 else ("近3日止跌回升、槓桿追繳壓力緩解" if d3_maint >= 1.5 else "近3日維持率水位波動平穩")
    m_trend = "散戶融資仍在進場追價或攤平接刀" if m_20d > 2.0 else ("散戶融資逐步退場減肥、籌碼沉澱" if m_20d < -1.0 else "散戶整體融資水位增減有限")
    q2_text = f"大盤融資維持率為 {cur_maint:.1f}%，近 3 日變動 {d3_maint:+.1f}%（{maint_trend}）；融資餘額近 1 日{'增加' if m_1d >= 0 else '減少'} {abs(m_1d):.1f} 億元，近 20 日累計增速為 {m_20d:+.1f}%（{m_trend}）。"

    ret_now = latest.get("retail_ratio", 0.0)
    d3_ret = round(ret_now - history[max(0, len(history) - 4)].get("retail_ratio", ret_now), 1)
    ffut_now = int(latest.get("foreign_fut_oi", 0))
    d3_ffut = int(metrics["d3_ffut"])
    top10_now = int(latest.get("top10_spec_oi", 0))
    d3_top10 = int(metrics["d3_top10"])
    ret_trend = "散戶空單增加、提供潛在軋空燃料" if d3_ret < -1.5 else ("散戶偏多部位增加、慎防短線洗盤" if d3_ret > 1.5 else "散戶多空水位變動不大")
    q3_text = f"小台與微台合併散戶多空比為 {ret_now:+.1f}%，近 3 日變動 {d3_ret:+.1f}%（{ret_trend}）；外資大台淨未平倉為 {ffut_now:+,} 口，近 3 日{'回補' if d3_ffut > 0 else '加空'} {abs(d3_ffut):,} 口；十大特定法人全月淨部位為 {top10_now:+,} 口，近 3 日變動 {d3_top10:+,} 口。"

    pcr_now = latest.get("pc_oi_ratio", 105.0)
    d1_pcr = round(pcr_now - history[max(0, len(history) - 2)].get("pc_oi_ratio", pcr_now), 1)
    opt_now = latest.get("inst_opt_val", 0.0)
    d3_optv = metrics["d3_optv"]
    pcr_trend = "下檔賣權支撐轉強" if d1_pcr > 0.5 else ("下檔支撐防線略為鬆動" if d1_pcr < -0.5 else "下檔支撐水位持平")
    opt_trend = "法人資金往偏多買權端移動" if d3_optv > 0.3 else ("法人資金往賣權避險端傾斜" if d3_optv < -0.3 else "法人選擇權淨金額變動平穩")
    q4_text = f"選擇權未平倉 P/C 比來到 {pcr_now:.1f}%，較前一日{'上升' if d1_pcr >= 0 else '下滑'} {abs(d1_pcr):.1f}%（{pcr_trend}）；外資與自營商選擇權淨契約金額為 {opt_now:+.2f} 億元，近 3 日變動 {d3_optv:+.2f} 億元（{opt_trend}）。"

    return [
        {"title": "一、現貨大資金變化", "body": q1_text},
        {"title": "二、信用與槓桿變化", "body": q2_text},
        {"title": "三、期貨籌碼變化", "body": q3_text},
        {"title": "四、選擇權籌碼變化", "body": q4_text}
    ]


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

    v_ret = sum(1 for x in history if abs(x.get("retail_ratio", 0)) > 0.01)
    v_fut = sum(1 for x in history if x.get("foreign_fut_oi", -25000) not in (0, -25000))
    v_opt = sum(1 for x in history if abs(x.get("inst_opt_val", 0)) > 0.001)
    v_idx = sum(1 for x in history if x.get("taiex", 0) > 0)
    if len(history) < 55 or v_ret < 20 or v_fut < 20 or v_opt < 20 or v_idx < 20:
        history = backfill_60({x["date"]: x for x in history if "date" in x})

    now = datetime.now(TZ_TW)
    latest = dict(history[-1])
    latest["date"] = now.strftime("%Y-%m-%d")
    latest.update(get_twse_daily(""))

    tx_date, tx_close = get_latest_taiex()
    if tx_close > 0:
        latest["taiex"] = tx_close
        if tx_date > latest["date"]:
            latest["date"] = tx_date

    rm, msrc = get_twse_maint()
    if rm is not None:
        latest["margin_maint"], latest["maint_source"] = rm, msrc

    tf_recent = get_taifex_bulk(now - timedelta(days=7), now + timedelta(days=1))
    if tf_recent:
        ld = max(tf_recent.keys())
        latest.update(tf_recent[ld])
        if ld > latest["date"]:
            latest["date"] = ld

    if history[-1]["date"] == latest["date"]:
        history[-1] = latest
    else:
        history.append(latest)
    history = history[-250:]

    history[-1]["inst_spot_5d"] = round(sum(x.get("spot_today", 0.0) for x in history[-5:]), 1)
    bm = history[max(0, len(history) - 21)].get("margin_bal", history[-1].get("margin_bal", 0.0))
    cb = history[-1].get("margin_bal", 0.0)
    if bm > 0 and cb > 0:
        history[-1]["margin_chg_20d"] = round(((cb - bm) / bm) * 100, 1)

    latest = history[-1]
    sdays = len(history)

    pr_spot = calc_pr([x.get("inst_spot_5d", 0) for x in history], latest.get("inst_spot_5d", 0))
    pr_sbl = calc_pr([x.get("sbl_change_k", 0) for x in history], latest.get("sbl_change_k", 0))
    pr_mchg = calc_pr([x.get("margin_chg_20d", 0) for x in history], latest.get("margin_chg_20d", 0))
    pr_ret = calc_pr([x.get("retail_ratio", 0) for x in history], latest.get("retail_ratio", 0))
    pr_pcr = calc_pr([x.get("pc_oi_ratio", 105) for x in history], latest.get("pc_oi_ratio", 105))

    maint_series = [x.get("margin_maint", 165.0) for x in history]
    maint_diffs = calc_3d_diffs(maint_series)
    d3_maint = round(maint_diffs[-1], 1)
    cur_maint = latest.get("margin_maint", 165.0)
    pr_maint = calc_pr(maint_series, cur_maint)
    pr_d3_maint = calc_pr(maint_diffs, d3_maint)
    maint_lvl_score = clamp(100 - abs(cur_maint - 166.0) * 2.2)
    margin_bull = 0.70 * maint_lvl_score + 0.30 * pr_d3_maint
    if d3_maint <= -4.0:
        margin_bull *= 0.70

    ffut_series = [x.get("foreign_fut_oi", 0.0) for x in history]
    ffut_diffs = calc_3d_diffs(ffut_series)
    d3_ffut = round(ffut_diffs[-1], 0)
    pr_ffut = calc_pr(ffut_series, latest.get("foreign_fut_oi", 0.0))
    pr_d3_ffut = calc_pr(ffut_diffs, d3_ffut)
    ffut_score = round(0.70 * pr_ffut + 0.30 * pr_d3_ffut, 1)

    top10_series = [x.get("top10_spec_oi", 0.0) for x in history]
    top10_diffs = calc_3d_diffs(top10_series)
    d3_top10 = round(top10_diffs[-1], 0)
    pr_top10 = calc_pr(top10_series, latest.get("top10_spec_oi", 0.0))
    pr_d3_top10 = calc_pr(top10_diffs, d3_top10)
    top10_score = round(0.70 * pr_top10 + 0.30 * pr_d3_top10, 1)

    optv_series = [x.get("inst_opt_val", 0.0) for x in history]
    optv_diffs = calc_3d_diffs(optv_series)
    d3_optv = round(optv_diffs[-1], 2)
    pr_optv = calc_pr(optv_series, latest.get("inst_opt_val", 0.0))
    pr_d3_optv = calc_pr(optv_diffs, d3_optv)
    optv_score = round(0.70 * pr_optv + 0.30 * pr_d3_optv, 1)

    spot_score = 0.35 * pr_spot + 0.65 * (100 - pr_sbl)
    if latest.get("spot_today", 0.0) <= -300.0:
        spot_score = min(spot_score, 40.0)

    fut_score = 0.45 * (100 - pr_ret) + 0.35 * ffut_score + 0.20 * top10_score
    opt_score = 0.55 * pr_pcr + 0.45 * optv_score

    bull_score = round(0.15 * spot_score + 0.20 * margin_bull + 0.35 * fut_score + 0.30 * opt_score)
    temp_score = round(clamp(0.40 * pr_maint + 0.35 * pr_ret + 0.25 * pr_mchg))

    valid_taiex = [x["taiex"] for x in history if x.get("taiex", 0) > 0]
    cur_taiex = valid_taiex[-1] if valid_taiex else 0.0
    ma20 = round(sum(valid_taiex[-20:]) / len(valid_taiex[-20:]), 1) if valid_taiex else 0.0
    bias_20ma = round(((cur_taiex - ma20) / ma20) * 100, 1) if ma20 > 0 else 0.0
    below_ma20 = (cur_taiex > 0 and ma20 > 0 and cur_taiex < ma20)
    ma_info = f"加權 {int(round(cur_taiex)):,}（月線 {int(round(ma20)):,}，乖離 {bias_20ma:+.1f}%）" if cur_taiex > 0 and ma20 > 0 else f"近 {sdays} 個真實交易日統計"

    if (bull_score < 52 and temp_score <= 28) or cur_maint < 145:
        status = {
            "key": "freezing",
            "badge": "🔵 恐慌冰點",
            "title": "籌碼極度悲觀，留意賣壓宣洩落底",
            "summary": f"{ma_info}。市場溫度降至冰點區或維持率逼近追繳線，賣壓宣洩中、靜待法人回補止跌。"
        }
    elif bull_score >= 52 and below_ma20:
        status = {
            "key": "rebound",
            "badge": "🟠 跌深醞釀反彈",
            "title": "技術面仍在月線之下，但籌碼出現止跌背離",
            "summary": f"{ma_info}。大盤價格仍處空頭慣性、不宜重壓抄底，但法人空單回補或散戶追空已使籌碼轉強，慎防空單遭急彈軋空。"
        }
    elif bull_score >= 52 and temp_score >= 72:
        status = {
            "key": "overheated",
            "badge": "🟡 高檔過熱",
            "title": "多頭趨勢延續但槓桿溫度偏高",
            "summary": f"{ma_info}。大盤站穩月線但融資熱度或散戶作多進入高檔警戒區，慎防急回洗盤。"
        }
    elif bull_score >= 52:
        status = {
            "key": "tailwind",
            "badge": "🟢 順風健康",
            "title": "大盤站穩月線且籌碼結構偏多",
            "summary": f"{ma_info}。價格趨勢與法人期權籌碼同步偏多支撐，散戶未過度擁擠追價。"
        }
    else:
        status = {
            "key": "headwind",
            "badge": "🔴 逆風偏空",
            "title": "法人籌碼偏空且下檔防線鬆動",
            "summary": f"{ma_info}。法人期權持續偏空調節且短線動能轉弱，防守優先。"
        }

    alerts = []
    if cur_maint < 145:
        alerts.append(f"大盤融資維持率降至 {cur_maint:.1f}%（低於 145% 追繳警戒線）")
    if d3_maint <= -4.0:
        alerts.append(f"大盤融資維持率近 3 日急跌 {d3_maint:+.1f}%（短線殺盤加速度升溫）")
    if latest.get("spot_today", 0.0) <= -300.0:
        alerts.append(f"外資+投信今日現貨大賣 {latest['spot_today']:+.1f} 億元（大資金單日重手提款）")
    if abs(latest.get("tmf_retail_ratio", 0)) >= 30:
        d_txt = "極端作多" if latest["tmf_retail_ratio"] > 0 else "極端作空"
        alerts.append(f"微台散戶多空比達 {latest['tmf_retail_ratio']:+.1f}%（{d_txt}反指標訊號）")
    if latest.get("pc_oi_ratio", 105) < 90:
        alerts.append(f"選擇權未平倉 P/C 比跌破 90%（目前 {latest['pc_oi_ratio']}%，下檔支撐轉弱）")

    narrative = build_narrative(history, latest, {
        "cur_maint": cur_maint,
        "d3_maint": d3_maint,
        "d3_ffut": d3_ffut,
        "d3_top10": d3_top10,
        "d3_optv": d3_optv
    })

    chart_hist = history[-60:]
    span_label = f"{chart_hist[0]['date']} ~ {chart_hist[-1]['date']}（共 {len(chart_hist)} 交易日）"
    light = lambda score, inv=False: "green" if ((100 - score) if inv else score) >= 60 else ("red" if ((100 - score) if inv else score) <= 40 else "yellow")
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
        "narrative": narrative,
        "dimensions": [
            {"name": "一、現貨大資金", "weight": "15%", "items": [
                {
                    "label": "外資+投信近5日累計",
                    "value": f"{latest.get('inst_spot_5d', 0):+.1f} 億",
                    "delta": f"今日 {latest.get('spot_today', 0):+.1f} 億",
                    "light": "red" if latest.get("spot_today", 0) <= -300 else light(pr_spot),
                    "pr": pr_spot,
                    "meaning": "剔除自營商權證與 ETF 被動避險雜訊後，外資與投信近 5 個交易日真金白銀買賣超的累計金額。",
                    "guide": "正值持續擴大代表大資金中期推升動能強；若單日賣超逾 300 億或急轉負值代表法人現貨提款調節。",
                    "series": [x.get("inst_spot_5d", 0) for x in chart_hist]
                },
                {
                    "label": "借券賣出餘額日變動",
                    "value": f"{int(round(latest.get('sbl_change_k', 0))):+,} 張",
                    "delta": "負值代表法人買回還券",
                    "light": light(pr_sbl, True),
                    "pr": round(100 - pr_sbl, 1),
                    "meaning": "外資與機構借股票放空的庫存增減張數（以張數計算可排除股價漲跌造成的市值失真，且無強制回補日限制）。",
                    "guide": "負值（亮綠燈）代表外資花錢買回股票還券，是波段止跌轉強的重要訊號；正值大增代表實質空方賣壓加重。",
                    "series": [x.get("sbl_change_k", 0) for x in chart_hist]
                }
            ]},
            {"name": "二、信用與槓桿", "weight": "20%", "items": [
                {
                    "label": "大盤融資維持率",
                    "value": f"{cur_maint:.1f}%",
                    "delta": f"近3日 {d3_maint:+.1f}%（{latest.get('maint_source', '實測')}）",
                    "light": maint_light,
                    "pr": pr_maint,
                    "meaning": "全市場融資買進股票總市值除以融資總金額，衡量散戶槓桿帳戶的整體安全墊厚度（計分兼看水位與近3日斜率）。",
                    "guide": "155%~178% 且走穩為健康區；近3日急跌逾 4% 代表殺盤加速亮紅燈；跌破 145% 代表大批融資戶面臨斷頭追繳。",
                    "series": [x.get("margin_maint", 165) for x in chart_hist]
                },
                {
                    "label": "融資餘額20日增速",
                    "value": f"{latest.get('margin_chg_20d', 0):+.1f}%",
                    "delta": f"近1日 {latest.get('margin_chg_1d', 0):+.1f} 億",
                    "light": light(pr_mchg, True),
                    "pr": pr_mchg,
                    "meaning": "近 20 個交易日大盤融資餘額的增減百分比，用來觀察散戶進場追價或攤平接刀的速度。",
                    "guide": "指數漲但融資增速緩慢（價漲資減）籌碼最乾淨；若指數跌但融資增速衝高，代表散戶逆勢接刀、上方套牢賣壓沉重。",
                    "series": [x.get("margin_chg_20d", 0) for x in chart_hist]
                }
            ]},
            {"name": "三、期貨籌碼", "weight": "35%", "items": [
                {
                    "label": "小台+微台散戶多空比",
                    "value": f"{latest.get('retail_ratio', 0):+.1f}%",
                    "delta": f"小台 {latest.get('mtx_retail_ratio', 0):+.1f}% / 微台 {latest.get('tmf_retail_ratio', 0):+.1f}%",
                    "light": light(pr_ret, True),
                    "pr": round(100 - pr_ret, 1),
                    "meaning": "將小台（1/4大台）與微台（1/20大台）的散戶未平倉折算合併，衡量散戶在期貨市場偏多或偏空的極端程度（核心反指標）。",
                    "guide": "負值越大（散戶大舉放空，亮綠燈）越容易成為軋空燃料；正值過高（散戶大舉作多，亮紅燈）則慎防下殺洗盤。",
                    "series": [x.get("retail_ratio", 0) for x in chart_hist]
                },
                {
                    "label": "外資大台淨未平倉",
                    "value": f"{int(latest.get('foreign_fut_oi', 0)):
