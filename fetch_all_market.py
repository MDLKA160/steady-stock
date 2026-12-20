import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests

try:
    import yfinance as yf
except ImportError:
    yf = None

US_TARGET_CODES = ["VOO", "VT", "QQQ", "SCHD"]
FALLBACK_USD_TO_TWD = 33.09
TWSE_DAY_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TWSE_DIV_URL = "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"
TPEX_DAY_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
HEADERS = {"User-Agent": "SteadyStock-MVP/1.0"}
OUT_DIR = Path("data")

def roc_to_iso(s):
    d = "".join(ch for ch in str(s or "") if ch.isdigit())
    if len(d) == 7:
        return f"{int(d[:3]) + 1911:04d}-{d[3:5]}-{d[5:7]}"
    if len(d) == 8:
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    return str(s or "").strip()

def to_float(v):
    try:
        c = str(v or "").replace(",", "").strip()
        return None if c in ("", "-", "--", "---", "N/A", "null", "None") else float(c)
    except ValueError:
        return None

def fetch_twse():
    rows = requests.get(TWSE_DAY_URL, headers=HEADERS, timeout=25).json()
    out = {}
    for r in rows:
        code = str(r.get("Code", "")).strip()
        close = to_float(r.get("ClosingPrice"))
        if code and close is not None:
            out[code] = {"symbol": code, "name": str(r.get("Name", "")).strip(), "market": "TWSE", "currency": "TWD", "date": roc_to_iso(r.get("Date")), "close": close}
    return out

def fetch_twse_div():
    rows = requests.get(TWSE_DIV_URL, headers=HEADERS, timeout=25).json()
    return [{"symbol": str(r.get("Code", r.get("股票代號", ""))).strip(), "name": str(r.get("Name", r.get("名稱", ""))).strip(), "ex_date": roc_to_iso(r.get("Date", r.get("除權除息日期", ""))), "cash_dividend": to_float(r.get("CashDividend", r.get("現金股利")))} for r in rows]

def fetch_tpex():
    rows = requests.get(TPEX_DAY_URL, headers=HEADERS, timeout=25).json()
    out = {}
    for r in rows:
        code = str(r.get("SecuritiesCompanyCode", r.get("代號", ""))).strip()
        close = to_float(r.get("Close", r.get("收盤")))
        if code and close is not None:
            out[code] = {"symbol": code, "name": str(r.get("CompanyName", r.get("名稱", ""))).strip(), "market": "TPEx", "currency": "TWD", "date": roc_to_iso(r.get("Date")), "close": close}
    return out

def fetch_us():
    if yf is None:
        return {}, FALLBACK_USD_TO_TWD
    fx = FALLBACK_USD_TO_TWD
    try:
        h = yf.Ticker("TWD=X").history(period="5d")
        if not h.empty and not h["Close"].dropna().empty:
            fx = round(float(h["Close"].dropna().iloc[-1]), 4)
    except Exception:
        pass
    out, cutoff = {}, datetime.now(timezone.utc) - timedelta(days=365)
    for code in US_TARGET_CODES:
        try:
            tk = yf.Ticker(code)
            h = tk.history(period="5d").dropna(subset=["Close"])
            if h.empty:
                continue
            last = h.iloc[-1]
            divs, ann = tk.dividends, 0.0
            if divs is not None and not divs.empty:
                idx = divs.index
                rec = divs[idx >= cutoff.replace(tzinfo=None)] if idx.tz is None else divs[idx.tz_convert("UTC") >= cutoff]
                ann = round(float(rec.sum()), 4)
            out[code] = {"symbol": code, "name": code, "market": "US", "currency": "USD", "date": last.name.strftime("%Y-%m-%d"), "close": round(float(last["Close"]), 2), "trailing_annual_div": ann}
        except Exception:
            pass
    return out, fx

def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    twse, tpex, divs = {}, {}, []
    try: twse = fetch_twse()
    except Exception as e: print("TWSE err:", e)
    try: tpex = fetch_tpex()
    except Exception as e: print("TPEx err:", e)
    try: divs = fetch_twse_div()
    except Exception as e: print("Div err:", e)
    us, fx = fetch_us()
    merged = {**twse, **tpex, **us}
    (OUT_DIR / "market_latest.json").write_text(json.dumps({"updated_at": now, "fx": {"USD_TO_TWD": fx}, "prices": merged}, ensure_ascii=False), encoding="utf-8")
    (OUT_DIR / "dividends_upcoming.json").write_text(json.dumps({"updated_at": now, "upcoming": divs}, ensure_ascii=False), encoding="utf-8")
    print(f"OK: {len(merged)} prices, {len(divs)} divs, USD/TWD={fx}")

if __name__ == "__main__":
    main()
