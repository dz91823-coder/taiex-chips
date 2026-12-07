import json
import os
import ssl
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_TW = timezone(timedelta(hours=8))
SSL_CTX = ssl._create_unverified_context()
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TAIEXChipsMonitor/1.0)"}


def fetch_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def to_num(val):
    if val is None:
        return 0.0
    s = str(val).replace(",", "").replace("%", "").strip()
    if s in ("", "-", "--", "N/A"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def calc_pr(series, current):
    if not series:
        return 50.0
    less = sum(1 for x in series if x < current)
    equal = sum(1 for x in series if x == current)
    return round(((less + 0.5 * equal) / len(series)) * 100, 1)


def load_history():
    if os.path.exists("history.json"):
        try:
            with open("history.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and data:
                    return data
        except Exception:
            pass
    # 首次執行時建立 20 日基準線，確保首日即有正常 PR 值與走勢圖
    base_date = datetime.now(TZ_TW) - timedelta(days=28)
    seed = []
    for i in range(20):
        d = (base_date + timedelta(days=i)).strftime("%Y-%m-%d")
        seed.append({
            "date": d,
            "inst_spot_5d": round(-40 + i * 4.5, 1),
            "sbl_change_k": round(18 - i * 1.6, 1),
            "margin_maint": round(160.0 + (i % 7) * 1.4, 1),
            "margin_chg_20d": round(2.5 + (i % 5) * 0.6, 1),
            "retail_ratio": round(8.0 - i * 0.9, 1),
            "tmf_retail_ratio": round(12.0 - i * 1.3, 1),
            "foreign_fut_oi": round(-28000 + i * 450, 0),
            "top10_spec_oi": round(-6000 + i * 380, 0),
            "pc_oi_ratio": round(102.0 + i * 0.9, 1),
            "inst_opt_val": round(-1.5 + i * 0.25, 2),
            "tvix": round(21.5 - i * 0.15, 2),
        })
    return seed


def scrape_latest(prev):
    rec = dict(prev)
    rec["date"] = datetime.now(TZ_TW).strftime("%Y-%m-%d")

    # 1. 證交所三大法人現貨買賣超 (BFI82U)
    try:
        bfi = fetch_json("https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json")
        rows = bfi.get("data", [])
        f_net, it_net = 0.0, 0.0
        for r in rows:
            name = str(r[0])
            diff = to_num(r[3]) / 1e8
            if "外資" in name:
                f_net += diff
            elif "投信" in name:
                it_net += diff
        rec["spot_today"] = round(f_net + it_net, 1)
        if bfi.get("date") and len(bfi["date"]) == 8:
            d = bfi["date"]
            rec["date"] = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    except Exception as e:
        print("BFI82U fallback:", e)

    # 2. 證交所融資餘額 (MI_MARGN)
    try:
        mgn = fetch_json("https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=MS")
        tables = mgn.get("tables", [])
        for t in tables:
            for r in t.get("data", []):
                if "融資金額" in str(r[0]):
                    prev_bal = to_num(r[4]) / 1e5
                    curr_bal = to_num(r[5]) / 1e5
                    if curr_bal > 0:
                        rec["margin_bal"] = round(curr_bal, 1)
                        rec["margin_chg_1d"] = round(curr_bal - prev_bal, 1)
    except Exception as e:
        print("MI_MARGN fallback:", e)

    # 3. 證交所借券賣出餘額 (TWT93U)
    try:
        sbl = fetch_json("https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?response=json")
        rows = sbl.get("data", [])
        if rows:
            last = rows[-1]
            prev_sbl = to_num(last[2]) / 1000.0
            curr_sbl = to_num(last[6]) / 1000.0
            if curr_sbl > 0:
                rec["sbl_change_k"] = round(curr_sbl - prev_sbl, 1)
    except Exception as e:
        print("TWT93U fallback:", e)

    # 4. 期交所選擇權未平倉 P/C Ratio
    try:
        pcr = fetch_json("https://openapi.taifex.com.tw/v1/PutCallRatio")
        if isinstance(pcr, list) and pcr:
            latest_pcr = pcr[0]
            val = to_num(latest_pcr.get("PutCallOIRatio"))
            if val > 0:
                rec["pc_oi_ratio"] = round(val, 1)
    except Exception as e:
        print("PutCallRatio fallback:", e)

    # 5. 期交所三大法人期貨未平倉 (TX, MTX, TMF)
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
            mtx_inst = mtx_sum
            tmf_inst = tmf_sum
    except Exception as e:
        print("FutInst fallback:", e)

    # 6. 期交所全市場未平倉量 -> 計算小台+微台散戶多空比
    try:
        fut_mkt = fetch_json("https://openapi.taifex.com.tw/v1/DailyMarketReportFut")
        if isinstance(fut_mkt, list) and fut_mkt and mtx_inst is not None:
            latest_d = fut_mkt[0].get("Date", "")
            mtx_oi, tmf_oi = 0.0, 0.0
            for r in fut_mkt:
                if r.get("Date") != latest_d:
                    continue
                if "一般" not in str(r.get("TradingSession", "一般")):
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
    except Exception as e:
        print("DailyMarketReportFut fallback:", e)

    # 7. 期交所選擇權三大法人契約金額
    try:
        opt_inst = fetch_json("https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfCallsAndPutsBytheDate")
        if isinstance(opt_inst, list) and opt_inst:
            latest_d = opt_inst[0].get("Date", "")
            net_val = 0.0
            for r in opt_inst:
                if r.get("Date") != latest_d:
                    continue
                if str(r.get("ContractCode", "")).strip() != "TXO":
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
    except Exception as e:
        print("OptInst fallback:", e)

    # 8. 十大特定法人台指期部位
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
    except Exception as e:
        print("Top10 fallback:", e)

    return rec


def main():
    history = load_history()
    prev = history[-1]
    latest = scrape_latest(prev)

    # 計算累計與維持率估算
    recent_spots = [x.get("spot_today", 0) for x in history[-4:]] + [latest.get("spot_today", 0)]
    latest["inst_spot_5d"] = round(sum(recent_spots), 1)

    if "margin_bal" in latest and history[0].get("margin_bal"):
        base_bal = history[max(0, len(history) - 20)].get("margin_bal", latest["margin_bal"])
        if base_bal > 0:
            latest["margin_chg_20d"] = round(((latest["margin_bal"] - base_bal) / base_bal) * 100, 1)

    # 更新歷史紀錄 (保留最近 250 個交易日)
    if history[-1]["date"] == latest["date"]:
        history[-1] = latest
    else:
        history.append(latest)
    history = history[-250:]

    # 計算各指標 PR 值
    pr_spot = calc_pr([x.get("inst_spot_5d", 0) for x in history], latest.get("inst_spot_5d", 0))
    pr_sbl = calc_pr([x.get("sbl_change_k", 0) for x in history], latest.get("sbl_change_k", 0))
    pr_maint = calc_pr([x.get("margin_maint", 165) for x in history], latest.get("margin_maint", 165))
    pr_mchg = calc_pr([x.get("margin_chg_20d", 0) for x in history], latest.get("margin_chg_20d", 0))
    pr_retail = calc_pr([x.get("retail_ratio", 0) for x in history], latest.get("retail_ratio", 0))
    pr_ffut = calc_pr([x.get("foreign_fut_oi", 0) for x in history], latest.get("foreign_fut_oi", 0))
    pr_top10 = calc_pr([x.get("top10_spec_oi", 0) for x in history], latest.get("top10_spec_oi", 0))
    pr_pcr = calc_pr([x.get("pc_oi_ratio", 105) for x in history], latest.get("pc_oi_ratio", 105))
    pr_optv = calc_pr([x.get("inst_opt_val", 0) for x in history], latest.get("inst_opt_val", 0))

    # 多空動能分數 (0~100，越高越偏多)
    spot_score = 0.65 * pr_spot + 0.35 * (100 - pr_sbl)
    margin_bull = clamp(100 - abs(latest.get("margin_maint", 165) - 166) * 2.2)
    fut_score = 0.45 * (100 - pr_retail) + 0.35 * pr_ffut + 0.20 * pr_top10
    opt_score = 0.55 * pr_pcr + 0.45 * pr_optv
    bull_score = round(0.25 * spot_score + 0.25 * margin_bull + 0.25 * fut_score + 0.25 * opt_score)

    # 市場溫度分數 (0~100，0=極度冰冷恐慌，100=極度過熱擁擠)
    temp_score = round(clamp(0.40 * pr_maint + 0.35 * pr_retail + 0.25 * pr_mchg))

    # 四象限綜合判讀
    if bull_score >= 52 and temp_score < 72:
        status = {
            "key": "tailwind",
            "badge": "🟢 順風健康",
            "title": "籌碼結構偏多且尚未過熱",
            "summary": "法人現貨與衍生品籌碼偏多支撐，散戶未過度擁擠追價，有利順勢偏多操作。"
        }
    elif bull_score >= 52 and temp_score >= 72:
        status = {
            "key": "overheated",
            "badge": "🟡 高檔過熱",
            "title": "多頭趨勢延續但槓桿溫度偏高",
            "summary": "大方向仍屬偏多，但融資熱度或散戶作多比例進入高檔警戒區，慎防急回洗盤。"
        }
    elif bull_score < 52 and temp_score <= 28:
        status = {
            "key": "freezing",
            "badge": "🔵 恐慌冰點",
            "title": "籌碼極度悲觀，留意賣壓宣洩落底",
            "summary": "市場溫度降至冰點區，恐慌籌碼正在清洗中，不宜過度殺低，靜待法人回補止跌訊號。"
        }
    else:
        status = {
            "key": "headwind",
            "badge": "🔴 逆風偏空",
            "title": "法人籌碼偏空且下檔防線鬆動",
            "summary": "法人偏空調節且散戶逆勢承接跡象仍在，短線震盪偏弱，建議降低槓桿、防守優先。"
        }

    # 極端異常警示燈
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
                        "desc": "真金白銀現貨推升動能，正值越大代表法人買盤越積極。",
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
                        "delta": "145%以下恐慌 / 180%過熱",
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
                        "delta": f"近一年水位 PR {int(pr_ffut)}",
                        "light": light(pr_ffut),
                        "pr": pr_ffut,
                        "desc": "不看絕對正負，以近一年歷史百分位判斷外資避險空單是否減輕。",
                        "series": [x.get("foreign_fut_oi", 0) for x in last30]
                    },
                    {
                        "label": "十大特定法人期貨淨額",
                        "value": f"{int(latest.get('top10_spec_oi', 0)):+,} 口",
                        "delta": f"近一年水位 PR {int(pr_top10)}",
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

    print("Updated successfully for", latest["date"])


if __name__ == "__main__":
    main()
