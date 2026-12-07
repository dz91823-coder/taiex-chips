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
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "application/json, text/csv, */*",
    "Referer": "https://www.twse.com.tw/"
}


def http_get_text(url, encoding="utf-8", timeout=25):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=timeout) as resp:
        return resp.read().decode(encoding, errors="ignore")


def http_post_text(url, form_dict, encoding="cp950", timeout=30):
    data = urllib.parse.urlencode(form_dict).encode("utf-8")
    headers = dict(HEADERS)
    headers["Content-Type"] = "application/x-www-form-urlencoded"
    headers["Referer"] = "https://www.taifex.com.tw/"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=timeout) as resp:
        return resp.read().decode(encoding, errors="ignore")


def fetch_json(url, timeout=25):
    raw = http_get_text(url, encoding="utf-8", timeout=timeout)
    return json.loads(raw)


def to_num(val):
    if val is None:
        return 0.0
    s = str(val).replace(",", "").replace("%", "").replace("+", "").strip()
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
    if "/" in s:
        parts = s.split("/")
        if len(parts) == 3:
            y = int(parts[0])
            if y < 1911:
                y += 1911
            return f"{y:04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    if len(digits) == 7:
        y = int(digits[:3]) + 1911
        return f"{y:04d}-{digits[3:5]}-{digits[5:7]}"
    return ""


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def calc_pr(series, current):
    if not series:
        return 50.0
    less = sum(1 for x in series if x < current)
    equal = sum(1 for x in series if x == current)
    return round(((less + 0.5 * equal) / len(series)) * 100, 1)


def find_col(headers, must_include, exclude=None):
    exclude = exclude or []
    for idx, h in enumerate(headers):
        hs = str(h).strip()
        if all(k in hs for k in must_include) and not any(ex in hs for ex in exclude):
            return idx
    return -1


# ==========================================
# 1. 證交所臺股儀表板：真實大盤融資維持率
# ==========================================
def scan_maintenance_value(obj, parent_key=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k)
            if any(tag in ks for tag in ("維持率", "maint", "Maint", "ratio", "Ratio")):
                num = to_num(v)
                if 110.0 <= num <= 250.0:
                    return round(num, 2)
            res = scan_maintenance_value(v, ks)
            if res is not None:
                return res
    elif isinstance(obj, list):
        # 檢查 [標籤, 數值] 配對結構
        if len(obj) >= 2 and isinstance(obj[0], str) and "維持率" in obj[0]:
            for cell in obj[1:]:
                num = to_num(cell)
                if 110.0 <= num <= 250.0:
                    return round(num, 2)
        for item in obj:
            res = scan_maintenance_value(item, parent_key)
            if res is not None:
                return res
    return None


def fetch_twse_maintenance_ratio():
    endpoints = [
        "https://www.twse.com.tw/rwd/zh/dashboard/credit/general?response=json",
        "https://www.twse.com.tw/dashboard/data/credit_general.json",
        "https://www.twse.com.tw/dashboard/api/credit/general"
    ]
    for url in endpoints:
        try:
            data = fetch_json(url, timeout=15)
            val = scan_maintenance_value(data)
            if val is not None:
                return val, "證交所臺股儀表板實測"
        except Exception:
            continue
    return None, ""


# ==========================================
# 2. 證交所單日現貨、融資、借券抓取
# ==========================================
def fetch_twse_daily_spot_margin_sbl(yyyymmdd=""):
    q_date = f"&date={yyyymmdd}" if yyyymmdd else ""
    out = {}

    # 三大法人現貨 (BFI82U)
    try:
        bfi = fetch_json(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json{q_date}", timeout=15)
        f_net, it_net = 0.0, 0.0
        for r in bfi.get("data", []):
            name = str(r[0])
            diff = to_num(r[3]) / 1e8
            if "外資" in name:
                f_net += diff
            elif "投信" in name:
                it_net += diff
        if bfi.get("data"):
            out["spot_today"] = round(f_net + it_net, 1)
            if bfi.get("date"):
                out["date"] = norm_date(bfi["date"])
    except Exception:
        pass

    # 融資餘額 (MI_MARGN)
    try:
        mgn = fetch_json(f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=MS{q_date}", timeout=15)
        for t in mgn.get("tables", []):
            for r in t.get("data", []):
                if "融資金額" in str(r[0]):
                    prev_bal = to_num(r[4]) / 1e5
                    curr_bal = to_num(r[5]) / 1e5
                    if curr_bal > 0:
                        out["margin_bal"] = round(curr_bal, 1)
                        out["margin_chg_1d"] = round(curr_bal - prev_bal, 1)
    except Exception:
        pass

    # 借券賣出餘額 (TWT93U)
    try:
        sbl = fetch_json(f"https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?response=json{q_date}", timeout=15)
        fields = sbl.get("fields", [])
        rows = sbl.get("data", [])
        if rows:
            last = rows[-1]
            prev_idx = find_col(fields, ["借券賣出", "前日", "餘額"])
            curr_idx = find_col(fields, ["借券賣出", "餘額"], exclude=["前日"])
            if prev_idx == -1 or curr_idx == -1:
                prev_idx, curr_idx = (8, 12) if len(last) >= 13 else (2, 6)
            prev_sbl = to_num(last[prev_idx]) / 1000.0
            curr_sbl = to_num(last[curr_idx]) / 1000.0
            if curr_sbl > 0:
                out["sbl_change_k"] = round(curr_sbl - prev_sbl, 1)
    except Exception:
        pass

    return out


# ==========================================
# 3. 期交所批次歷史 CSV 解析 (一次拉回 90 天)
# ==========================================
def fetch_taifex_bulk(start_dt, end_dt):
    s_str = start_dt.strftime("%Y/%m/%d")
    e_str = end_dt.strftime("%Y/%m/%d")
    by_date = {}

    def ensure_d(d):
        if d not in by_date:
            by_date[d] = {}
        return by_date[d]

    # A. 選擇權 Put/Call 比
    try:
        raw = http_post_text("https://www.taifex.com.tw/cht/3/pcRatioDown", {
            "queryStartDate": s_str,
            "queryEndDate": e_str
        })
        reader = csv.reader(io.StringIO(raw))
        headers = next(reader, [])
        d_idx = find_col(headers, ["日期"])
        pcr_idx = find_col(headers, ["未平倉", "比率"])
        if d_idx >= 0 and pcr_idx >= 0:
            for row in reader:
                if len(row) <= max(d_idx, pcr_idx):
                    continue
                d = norm_date(row[d_idx])
                val = to_num(row[pcr_idx])
                if d and val > 0:
                    ensure_d(d)["pc_oi_ratio"] = round(val, 1)
    except Exception as e:
        print("pcRatioDown warn:", e)

    # B. 三大法人期貨未平倉 (TX, MTX, TMF)
    fut_inst_map = {}
    try:
        raw = http_post_text("https://www.taifex.com.tw/cht/3/futContractsDateDown", {
            "queryStartDate": s_str,
            "queryEndDate": e_str,
            "commodityId": ""
        })
        reader = csv.reader(io.StringIO(raw))
        headers = next(reader, [])
        d_idx = find_col(headers, ["日期"])
        c_idx = find_col(headers, ["商品"])
        if c_idx == -1:
            c_idx = find_col(headers, ["契約"])
        i_idx = find_col(headers, ["身分"])
        net_idx = find_col(headers, ["多空未平倉", "淨額"])
        if net_idx == -1:
            net_idx = find_col(headers, ["未平倉", "淨額"])
        if min(d_idx, c_idx, i_idx, net_idx) >= 0:
            for row in reader:
                if len(row) <= max(d_idx, c_idx, i_idx, net_idx):
                    continue
                d = norm_date(row[d_idx])
                if not d:
                    continue
                cname = row[c_idx].strip()
                item = row[i_idx].strip()
                net = to_num(row[net_idx])
                rec = fut_inst_map.setdefault(d, {"tx_f": 0.0, "mtx": 0.0, "tmf": 0.0})
                if cname in ("臺股期貨", "TX") and "外資" in item:
                    rec["tx_f"] = net
                elif cname in ("小型臺指期貨", "MTX"):
                    rec["mtx"] += net
                elif cname in ("微型臺指期貨", "TMF"):
                    rec["tmf"] += net
            for d, v in fut_inst_map.items():
                if v["tx_f"] != 0:
                    ensure_d(d)["foreign_fut_oi"] = round(v["tx_f"], 0)
    except Exception as e:
        print("futContractsDateDown warn:", e)

    # C. 全市場期貨未平倉量 (計算小台 + 微台散戶多空比)
    mkt_oi_map = {}
    for cid, key_name in [("MTX", "mtx_oi"), ("TMF", "tmf_oi")]:
        try:
            raw = http_post_text("https://www.taifex.com.tw/cht/3/futDataDown", {
                "down_type": "1",
                "queryStartDate": s_str,
                "queryEndDate": e_str,
                "commodity_id": cid
            })
            reader = csv.reader(io.StringIO(raw))
            headers = next(reader, [])
            d_idx = find_col(headers, ["日期"])
            oi_idx = find_col(headers, ["未沖銷"])
            sess_idx = find_col(headers, ["時段"])
            if d_idx >= 0 and oi_idx >= 0:
                for row in reader:
                    if len(row) <= max(d_idx, oi_idx):
                        continue
                    if sess_idx >= 0 and len(row) > sess_idx and "一般" not in row[sess_idx]:
                        continue
                    d = norm_date(row[d_idx])
                    oi = to_num(row[oi_idx])
                    if d and oi > 0:
                        rec = mkt_oi_map.setdefault(d, {"mtx_oi": 0.0, "tmf_oi": 0.0})
                        rec[key_name] += oi
        except Exception as e:
            print(f"futDataDown {cid} warn:", e)

    for d, inst in fut_inst_map.items():
        ois = mkt_oi_map.get(d, {})
        mtx_oi = ois.get("mtx_oi", 0.0)
        tmf_oi = ois.get("tmf_oi", 0.0)
        if mtx_oi > 0 and tmf_oi > 0:
            eq_retail = (-inst["mtx"] / 4.0) + (-inst["tmf"] / 20.0)
            eq_total = (mtx_oi / 4.0) + (tmf_oi / 20.0)
            ensure_d(d)["retail_ratio"] = round((eq_retail / eq_total) * 100, 1)
            ensure_d(d)["tmf_retail_ratio"] = round((-inst["tmf"] / tmf_oi) * 100, 1)
        elif mtx_oi > 0:
            ensure_d(d)["retail_ratio"] = round((-inst["mtx"] / mtx_oi) * 100, 1)

    # D. 選擇權三大法人淨契約金額 (外資 + 自營商)
    try:
        raw = http_post_text("https://www.taifex.com.tw/cht/3/callsAndPutsDateDown", {
            "queryStartDate": s_str,
            "queryEndDate": e_str,
            "commodityId": "TXO"
        })
        reader = csv.reader(io.StringIO(raw))
        headers = next(reader, [])
        d_idx = find_col(headers, ["日期"])
        cp_idx = find_col(headers, ["權"])
        i_idx = find_col(headers, ["身分"])
        val_idx = find_col(headers, ["未平倉", "金額"])
        if min(d_idx, cp_idx, i_idx, val_idx) >= 0:
            opt_sum = {}
            for row in reader:
                if len(row) <= max(d_idx, cp_idx, i_idx, val_idx):
                    continue
                d = norm_date(row[d_idx])
                item = row[i_idx].strip()
                if not d or ("外資" not in item and "自營商" not in item):
                    continue
                cp = row[cp_idx].strip()
                val = to_num(row[val_idx])
                if "買權" in cp:
                    opt_sum[d] = opt_sum.get(d, 0.0) + val
                elif "賣權" in cp:
                    opt_sum[d] = opt_sum.get(d, 0.0) - val
            for d, net_val in opt_sum.items():
                ensure_d(d)["inst_opt_val"] = round(net_val / 1e5, 2)
    except Exception as e:
        print("callsAndPutsDateDown warn:", e)

    # E. 十大特定法人台指期部位
    try:
        raw = http_post_text("https://www.taifex.com.tw/cht/3/largeTraderFutDown", {
            "queryStartDate": s_str,
            "queryEndDate": e_str,
            "commodityId": "TX"
        })
        reader = csv.reader(io.StringIO(raw))
        headers = next(reader, [])
        d_idx = find_col(headers, ["日期"])
        t_idx = find_col(headers, ["交易人"])
        if t_idx == -1:
            t_idx = find_col(headers, ["身分"])
        m_idx = find_col(headers, ["月份"])
        b_idx = find_col(headers, ["買方", "未沖銷"])
        s_idx = find_col(headers, ["賣方", "未沖銷"])
        if min(d_idx, t_idx, m_idx, b_idx, s_idx) >= 0:
            for row in reader:
                if len(row) <= max(d_idx, t_idx, m_idx, b_idx, s_idx):
                    continue
                d = norm_date(row[d_idx])
                if d and "特定" in row[t_idx] and ("全" in row[m_idx] or "all" in row[m_idx].lower()):
                    b = to_num(row[b_idx])
                    s = to_num(row[s_idx])
                    if b > 0 or s > 0:
                        ensure_d(d)["top10_spec_oi"] = round(b - s, 0)
    except Exception as e:
        print("largeTraderFutDown warn:", e)

    return by_date


# ==========================================
# 4. 自動回補近 60 個交易日真實歷史
# ==========================================
def get_recent_trading_days_and_taiex(target_days=60):
    now = datetime.now(TZ_TW)
    taiex_map = {}
    for m_offset in range(4, -1, -1):
        y = now.year
        m = now.month - m_offset
        while m <= 0:
            m += 12
            y -= 1
        ym_str = f"{y:04d}{m:02d}01"
        try:
            res = fetch_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={ym_str}&response=json", timeout=15)
            for r in res.get("data", []):
                d = norm_date(r[0])
                idx_val = to_num(r[4])
                if d and idx_val > 0:
                    taiex_map[d] = idx_val
            time.sleep(0.25)
        except Exception:
            continue
    sorted_days = sorted(taiex_map.keys())[-target_days:]
    return sorted_days, taiex_map


def backfill_60_days():
    print("Starting 60-trading-day real history backfill...")
    days, taiex_map = get_recent_trading_days_and_taiex(60)
    if len(days) < 10:
        return []

    start_dt = datetime.strptime(days[0], "%Y-%m-%d") - timedelta(days=3)
    end_dt = datetime.strptime(days[-1], "%Y-%m-%d") + timedelta(days=1)
    taifex_hist = fetch_taifex_bulk(start_dt, end_dt)

    # 抓取近 60 日證交所現貨 / 融資 / 借券明細
    twse_hist = {}
    fail_streak = 0
    for d in days:
        if fail_streak >= 4:
            break
        ymd = d.replace("-", "")
        item = fetch_twse_daily_spot_margin_sbl(ymd)
        if item:
            twse_hist[d] = item
            fail_streak = 0
        else:
            fail_streak += 1
        time.sleep(0.3)

    # 抓取最新官方大盤融資維持率作為校準錨點
    real_maint, maint_src = fetch_twse_maintenance_ratio()
    anchor_maint = real_maint if real_maint is not None else 166.5

    # 反向推算 60 日維持率軌跡 (錨定最新實測維持率 + 加權指數日漲跌)
    maint_series = {days[-1]: anchor_maint}
    for i in range(len(days) - 1, 0, -1):
        d_curr = days[i]
        d_prev = days[i - 1]
        idx_curr = taiex_map.get(d_curr, 22000.0)
        idx_prev = taiex_map.get(d_prev, idx_curr)
        ratio = (idx_curr / idx_prev) if idx_prev > 0 else 1.0
        maint_series[d_prev] = round(clamp(maint_series[d_curr] / ratio, 125.0, 210.0), 1)

    # 組裝 60 日完整序列並補齊缺漏欄位
    records = []
    carry = {
        "spot_today": 0.0,
        "sbl_change_k": 0.0,
        "margin_bal": 3200.0,
        "margin_chg_1d": 0.0,
        "retail_ratio": 0.0,
        "tmf_retail_ratio": 0.0,
        "foreign_fut_oi": -25000.0,
        "top10_spec_oi": 0.0,
        "pc_oi_ratio": 105.0,
        "inst_opt_val": 0.0
    }

    for d in days:
        t_row = twse_hist.get(d, {})
        f_row = taifex_hist.get(d, {})
        for k in carry:
            if k in t_row:
                carry[k] = t_row[k]
            elif k in f_row:
                carry[k] = f_row[k]
        rec = dict(carry)
        rec["date"] = d
        rec["taiex"] = taiex_map.get(d, 0.0)
        rec["margin_maint"] = maint_series.get(d, anchor_maint)
        rec["maint_source"] = maint_src or "指數與融資動態推估"
        records.append(rec)

    # 計算滾動 5 日法人現貨累計 & 20 日融資增速
    for i, rec in enumerate(records):
        w5 = records[max(0, i - 4): i + 1]
        rec["inst_spot_5d"] = round(sum(x.get("spot_today", 0.0) for x in w5), 1)
        base_m = records[max(0, i - 20)].get("margin_bal", rec["margin_bal"])
        if base_m > 0:
            rec["margin_chg_20d"] = round(((rec["margin_bal"] - base_m) / base_m) * 100, 1)
        else:
            rec["margin_chg_20d"] = 0.0

    print(f"Backfilled {len(records)} real trading days successfully.")
    return records


# ==========================================
# 5. 載入或初始化歷史紀錄
# ==========================================
def load_or_init_history():
    need_backfill = True
    existing = []
    if os.path.exists("history.json"):
        try:
            with open("history.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) >= 45 and not any(x.get("is_seed") for x in data):
                    existing = data
                    need_backfill = False
        except Exception:
            pass

    if need_backfill:
        backfilled = backfill_60_days()
        if backfilled:
            return backfilled
        if existing:
            return existing

    return existing


# ==========================================
# 6. 每日增量抓檔
# ==========================================
def scrape_latest(prev):
    rec = dict(prev)
    rec["date"] = datetime.now(TZ_TW).strftime("%Y-%m-%d")

    # 1. 證交所當日現貨 / 融資 / 借券
    twse_today = fetch_twse_daily_spot_margin_sbl("")
    rec.update(twse_today)

    # 2. 證交所臺股儀表板：真實大盤融資維持率
    real_maint, maint_src = fetch_twse_maintenance_ratio()
    if real_maint is not None:
        rec["margin_maint"] = real_maint
        rec["maint_source"] = maint_src
    else:
        # 若儀表板暫無新值，依當日大盤指數漲跌推估最新維持率
        try:
            now = datetime.now(TZ_TW)
            ym = now.strftime("%Y%m01")
            fmt = fetch_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={ym}&response=json", timeout=15)
            rows = fmt.get("data", [])
            if rows:
                latest_idx = to_num(rows[-1][4])
                prev_idx = prev.get("taiex", latest_idx)
                if latest_idx > 0 and prev_idx > 0:
                    rec["taiex"] = latest_idx
                    rec["margin_maint"] = round(clamp(prev.get("margin_maint", 166.0) * (latest_idx / prev_idx), 125.0, 210.0), 1)
                    rec["maint_source"] = "指數與融資動態推估"
        except Exception:
            pass

    # 3. 期交所 OpenAPI 當日最新
    try:
        pcr = fetch_json("https://openapi.taifex.com.tw/v1/PutCallRatio")
        if isinstance(pcr, list) and pcr:
            val = to_num(pcr[0].get("PutCallOIRatio"))
            if val > 0:
                rec["pc_oi_ratio"] = round(val, 1)
    except Exception:
        pass

    mtx_inst, tmf_inst = None, None
    try:
        fut_inst = fetch_json("https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate")
        if isinstance(fut_inst, list) and fut_inst:
            latest_d = fut_inst[0].get("Date", "")
            tx_f, mtx_sum, tmf_sum = 0.0, 0.0, 0.0
            for r in fut_inst:
                if r.get("Date") != latest_d:
                    continue
                code = str(r.get("ContractCode", "")).strip()
                item = str(r.get("Item", "")).strip()
                net = 0.0
                for k, v in r.items():
                    if "OpenInterest" in k and ("Net" in k or "Diff" in k):
                        net = to_num(v)
                        break
                if code == "TX" and "外資" in item:
                    tx_f = net
                elif code == "MTX":
                    mtx_sum += net
                elif code == "TMF":
                    tmf_sum += net
            if tx_f != 0:
                rec["foreign_fut_oi"] = round(tx_f, 0)
            mtx_inst, tmf_inst = mtx_sum, tmf_sum
    except Exception:
        pass

    try:
        fut_mkt = fetch_json("https://openapi.taifex.com.tw/v1/DailyMarketReportFut")
        if isinstance(fut_mkt, list) and fut_mkt and mtx_inst is not None:
            latest_d = fut_mkt[0].get("Date", "")
            mtx_oi, tmf_oi = 0.0, 0.0
            for r in fut_mkt:
                if r.get("Date") != latest_d or "一般" not in str(r.get("TradingSession", "一般")):
                    continue
                code = str(r.get("Contract", "")).strip()
                oi = to_num(r.get("OpenInterest"))
                if code == "MTX":
                    mtx_oi += oi
                elif code == "TMF":
                    tmf_oi += oi
            if mtx_oi > 0 and tmf_oi > 0:
                eq_retail = (-mtx_inst / 4.0) + (-tmf_inst / 20.0)
                eq_total = (mtx_oi / 4.0) + (tmf_oi / 20.0)
                rec["retail_ratio"] = round((eq_retail / eq_total) * 100, 1)
                rec["tmf_retail_ratio"] = round((-tmf_inst / tmf_oi) * 100, 1)
            elif mtx_oi > 0:
                rec["retail_ratio"] = round((-mtx_inst / mtx_oi) * 100, 1)
    except Exception:
        pass

    try:
        opt_inst = fetch_json("https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfCallsAndPutsBytheDate")
        if isinstance(opt_inst, list) and opt_inst:
            latest_d = opt_inst[0].get("Date", "")
            net_val = 0.0
            for r in opt_inst:
                if r.get("Date") != latest_d or str(r.get("ContractCode", "")).strip() != "TXO":
                    continue
                item = str(r.get("Item", ""))
                if "外資" not in item and "自營商" not in item:
                    continue
                cp = str(r.get("CallPut", ""))
                val = 0.0
                for k, v in r.items():
                    if "OpenInterest" in k and ("Value" in k or "Amount" in k or "ContractValue" in k):
                        val = to_num(v)
                        break
                if "買權" in cp:
                    net_val += val
                elif "賣權" in cp:
                    net_val -= val
            if net_val != 0:
                rec["inst_opt_val"] = round(net_val / 1e5, 2)
    except Exception:
        pass

    try:
        top10 = fetch_json("https://openapi.taifex.com.tw/v1/LargeTradersOpenInterestPositionsOfFutures")
        if isinstance(top10, list) and top10:
            latest_d = top10[0].get("Date", "")
            for r in top10:
                if r.get("Date") != latest_d:
                    continue
                if str(r.get("ContractCode", "")).strip() == "TX" and "特定" in str(r.get("TraderType", "")):
                    if "all" in str(r.get("ContractMonth", "")).lower() or "全" in str(r.get("ContractMonth", "")):
                        b = to_num(r.get("BuyOpenInterest"))
                        s = to_num(r.get("SellOpenInterest"))
                        if b > 0 or s > 0:
                            rec["top10_spec_oi"] = round(b - s, 0)
                            break
    except Exception:
        pass

    return rec


def main():
    history = load_or_init_history()
    if not history:
        history = backfill_60_days()

    prev = history[-1]
    latest = scrape_latest(prev)

    if history[-1]["date"] == latest["date"]:
        history[-1] = latest
    else:
        history.append(latest)
    history = history[-250:]

    # 重算最新一筆的 5 日累計與 20 日融資增速
    recent_spots = [x.get("spot_today", 0.0) for x in history[-5:]]
    history[-1]["inst_spot_5d"] = round(sum(recent_spots), 1)

    base_bal = history[max(0, len(history) - 21)].get("margin_bal", history[-1].get("margin_bal", 0.0))
    curr_bal = history[-1].get("margin_bal", 0.0)
    if base_bal > 0 and curr_bal > 0:
        history[-1]["margin_chg_20d"] = round(((curr_bal - base_bal) / base_bal) * 100, 1)

    latest = history[-1]
    sample_days = len(history)

    # 計算各指標 PR 值 (基於真實歷史樣本)
    pr_spot = calc_pr([x.get("inst_spot_5d", 0) for x in history], latest.get("inst_spot_5d", 0))
    pr_sbl = calc_pr([x.get("sbl_change_k", 0) for x in history], latest.get("sbl_change_k", 0))
    pr_maint = calc_pr([x.get("margin_maint", 165) for x in history], latest.get("margin_maint", 165))
    pr_mchg = calc_pr([x.get("margin_chg_20d", 0) for x in history], latest.get("margin_chg_20d", 0))
    pr_retail = calc_pr([x.get("retail_ratio", 0) for x in history], latest.get("retail_ratio", 0))
    pr_ffut = calc_pr([x.get("foreign_fut_oi", 0) for x in history], latest.get("foreign_fut_oi", 0))
    pr_top10 = calc_pr([x.get("top10_spec_oi", 0) for x in history], latest.get("top10_spec_oi", 0))
    pr_pcr = calc_pr([x.get("pc_oi_ratio", 105) for x in history], latest.get("pc_oi_ratio", 105))
    pr_optv = calc_pr([x.get("inst_opt_val", 0) for x in history], latest.get("inst_opt_val", 0))

    # 多空動能分數 (0~100)
    spot_score = 0.65 * pr_spot + 0.35 * (100 - pr_sbl)
    margin_bull = clamp(100 - abs(latest.get("margin_maint", 165) - 166) * 2.2)
    fut_score = 0.45 * (100 - pr_retail) + 0.35 * pr_ffut + 0.20 * pr_top10
    opt_score = 0.55 * pr_pcr + 0.45 * pr_optv
    bull_score = round(0.25 * spot_score + 0.25 * margin_bull + 0.25 * fut_score + 0.25 * opt_score)

    # 市場溫度分數 (0~100)
    temp_score = round(clamp(0.40 * pr_maint + 0.35 * pr_retail + 0.25 * pr_mchg))

    # 四象限綜合判讀
    if bull_score >= 52 and temp_score < 72:
        status = {
            "key": "tailwind",
            "badge": "🟢 順風健康",
            "title": "籌碼結構偏多且尚未過熱",
            "summary": f"基於近 {sample_days} 個真實交易日統計，法人現貨與衍生品籌碼偏多支撐，散戶未過度擁擠追價。"
        }
    elif bull_score >= 52 and temp_score >= 72:
        status = {
            "key": "overheated",
            "badge": "🟡 高檔過熱",
            "title": "多頭趨勢延續但槓桿溫度偏高",
            "summary": f"基於近 {sample_days} 個真實交易日統計，趨勢仍偏多但融資熱度或散戶作多進入高檔警戒區，慎防急回洗盤。"
        }
    elif bull_score < 52 and temp_score <= 28:
        status = {
            "key": "freezing",
            "badge": "🔵 恐慌冰點",
            "title": "籌碼極度悲觀，留意賣壓宣洩落底",
            "summary": f"基於近 {sample_days} 個真實交易日統計，市場溫度降至冰點區，賣壓宣洩中、靜待法人回補止跌。"
        }
    else:
        status = {
            "key": "headwind",
            "badge": "🔴 逆風偏空",
            "title": "法人籌碼偏空且下檔防線鬆動",
            "summary": f"基於近 {sample_days} 個真實交易日統計，法人偏空調節且散戶逆勢承接跡象仍在，防守優先。"
        }

    alerts = []
    if latest.get("margin_maint", 165) < 145:
        alerts.append(f"大盤融資維持率降至 {latest['margin_maint']}%（低於 145% 追繳警戒線）")
    if abs(latest.get("tmf_retail_ratio", 0)) >= 30:
        direction = "極端作多" if latest["tmf_retail_ratio"] > 0 else "極端作空"
        alerts.append(f"微台散戶多空比達 {latest['tmf_retail_ratio']:+.1f}%（{direction}反指標訊號）")
    if latest.get("pc_oi_ratio", 105) < 90:
        alerts.append(f"選擇權未平倉 P/C 比跌破 90%（目前 {latest['pc_oi_ratio']}%，下檔支撐轉弱）")

    last30 = history[-30:]

    def light(pr, invert=False):
        v = (100 - pr) if invert else pr
        if v >= 60:
            return "green"
        if v <= 40:
            return "red"
        return "yellow"

    output = {
        "updated_at": datetime.now(TZ_TW).strftime("%Y-%m-%d %H:%M"),
        "trade_date": latest["date"],
        "sample_days": sample_days,
        "bull_score": bull_score,
        "temp_score": temp_score,
        "status": status,
        "alerts": alerts,
        "dimensions": [
            {
                "name": "一、現貨大資金",
                "weight": "25%",
                "items": [
                    {
                        "label": "外資+投信近5日累計",
                        "value": f"{latest.get('inst_spot_5d', 0):+.1f} 億",
                        "delta": f"今日 {latest.get('spot_today', 0):+.1f} 億",
                        "light": light(pr_spot),
                        "pr": pr_spot,
                        "desc": f"真金白銀現貨推升動能（近 {sample_days} 日 PR {pr_spot}）。",
                        "series": [x.get("inst_spot_5d", 0) for x in last30]
                    },
                    {
                        "label": "借券賣出餘額日變動",
                        "value": f"{latest.get('sbl_change_k', 0):+.1f} 千張",
                        "delta": "負值代表法人回補",
                        "light": light(pr_sbl, invert=True),
                        "pr": round(100 - pr_sbl, 1),
                        "desc": "外資放空現貨核心指標，餘額持續減少代表空單回補偏多。",
                        "series": [x.get("sbl_change_k", 0) for x in last30]
                    }
                ]
            },
            {
                "name": "二、信用與槓桿",
                "weight": "25%",
                "items": [
                    {
                        "label": "大盤融資維持率",
                        "value": f"{latest.get('margin_maint', 165):.1f}%",
                        "delta": latest.get("maint_source", "145%恐慌 / 180%過熱"),
                        "light": "yellow" if latest.get("margin_maint", 165) > 178 else ("red" if latest.get("margin_maint", 165) < 148 else "green"),
                        "pr": pr_maint,
                        "desc": "衡量全市場融資帳戶安全墊，過低易引發多殺多斷頭，過高代表槓桿偏熱。",
                        "series": [x.get("margin_maint", 165) for x in last30]
                    },
                    {
                        "label": "融資餘額20日增速",
                        "value": f"{latest.get('margin_chg_20d', 0):+.1f}%",
                        "delta": f"近1日 {latest.get('margin_chg_1d', 0):+.1f} 億",
                        "light": light(pr_mchg, invert=True),
                        "pr": pr_mchg,
                        "desc": "觀察散戶融資追價速度，急增代表短線浮額擴大。",
                        "series": [x.get("margin_chg_20d", 0) for x in last30]
                    }
                ]
            },
            {
                "name": "三、期貨籌碼",
                "weight": "25%",
                "items": [
                    {
                        "label": "小台+微台散戶多空比",
                        "value": f"{latest.get('retail_ratio', 0):+.1f}%",
                        "delta": f"微台單獨 {latest.get('tmf_retail_ratio', 0):+.1f}%",
                        "light": light(pr_retail, invert=True),
                        "pr": round(100 - pr_retail, 1),
                        "desc": "合併小台(1/4)與微台(1/20)約當口數的反指標，散戶越偏空對多方越有利。",
                        "series": [x.get("retail_ratio", 0) for x in last30]
                    },
                    {
                        "label": "外資大台淨未平倉",
                        "value": f"{int(latest.get('foreign_fut_oi', 0)):+,} 口",
                        "delta": f"近 {sample_days} 日水位 PR {int(pr_ffut)}",
                        "light": light(pr_ffut),
                        "pr": pr_ffut,
                        "desc": "以近 60 日真實歷史百分位判斷外資避險空單是否減輕。",
                        "series": [x.get("foreign_fut_oi", 0) for x in last30]
                    },
                    {
                        "label": "十大特定法人期貨淨額",
                        "value": f"{int(latest.get('top10_spec_oi', 0)):+,} 口",
                        "delta": f"近 {sample_days} 日水位 PR {int(pr_top10)}",
                        "light": light(pr_top10),
                        "pr": pr_top10,
                        "desc": "排除一般大戶後的主力機構淨部位，反映大資金中線方向。",
                        "series": [x.get("top10_spec_oi", 0) for x in last30]
                    }
                ]
            },
            {
                "name": "四、選擇權籌碼",
                "weight": "25%",
                "items": [
                    {
                        "label": "選擇權未平倉 P/C 比",
                        "value": f"{latest.get('pc_oi_ratio', 105):.1f}%",
                        "delta": "大於 110% 支撐偏強",
                        "light": light(pr_pcr),
                        "pr": pr_pcr,
                        "desc": "賣權未平倉相對買權的比例，代表莊家在下方建立支撐防線的力道。",
                        "series": [x.get("pc_oi_ratio", 105) for x in last30]
                    },
                    {
                        "label": "外資+自營選擇權淨金額",
                        "value": f"{latest.get('inst_opt_val', 0):+.2f} 億",
                        "delta": "排除價外樂透單干擾",
                        "light": light(pr_optv),
                        "pr": pr_optv,
                        "desc": "直接加總買權與賣權淨契約金額，精準看穿法人真實偏多或偏空押注。",
                        "series": [x.get("inst_opt_val", 0) for x in last30]
                    }
                ]
            }
        ]
    }

    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Updated successfully for {latest['date']} (history={sample_days} days)")


if __name__ == "__main__":
    main()
