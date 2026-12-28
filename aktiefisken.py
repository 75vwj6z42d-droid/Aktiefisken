#!/usr/bin/env python3
"""Aktiefisken: utvärderar svenska aktier ungefär som en schackmotor utvärderar drag.

  python aktiefisken.py              analys en gång
  python aktiefisken.py --live 60    uppdatera var 60:e sekund (Ctrl+C avslutar)
  python aktiefisken.py --backtest   testa strategin på historik
  python aktiefisken.py --demo       påhittad data, för test utan internet

Data: Yahoo Finance (inofficiellt API, kan vara fördröjt). Inte finansiell rådgivning.
"""
import argparse, bisect, json, math, random, statistics as st, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

AKTIER = """VOLV-B ERIC-B INVE-B ATCO-A SEB-A SWED-A SHB-A HM-B ASSA-B SAND
HEXA-B ESSITY-B TELIA EVO ABB AZN SAAB-B BOL NIBE-B ALFA""".split()
INDEX = "^OMX"   # OMXS30

def hamta(symbol, period):
    """Returnerar (datum, kurser). Sista kursen är den senaste noteringen."""
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(symbol)}?range={period}&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as svar:
        r = json.load(svar)["chart"]["result"][0]
    meta, ind = r["meta"], r["indicators"]
    priser = (ind.get("adjclose") or [{}])[0].get("adjclose") or ind["quote"][0]["close"]
    offset = meta.get("gmtoffset", 0)
    dag = lambda t: datetime.fromtimestamp(t + offset, timezone.utc).date()
    serie = {dag(t): p for t, p in zip(r["timestamp"], priser) if p}
    if meta.get("regularMarketPrice") and meta.get("regularMarketTime"):
        serie[dag(meta["regularMarketTime"])] = meta["regularMarketPrice"]
    d = sorted(serie)
    return d, [serie[x] for x in d]

def demodata(symbol, period):
    rnd = random.Random(symbol)
    d, p, x, dag = [], [], 100.0, date.today() - timedelta(days=1825)
    drift = rnd.uniform(-0.0003, 0.0008)
    while dag <= date.today():
        if dag.weekday() < 5:
            x *= math.exp(rnd.gauss(drift, 0.016))
            d.append(dag); p.append(x)
        dag += timedelta(days=1)
    return d, p

def rsi(p, n=14):
    diff = [b - a for a, b in zip(p[-n-1:], p[-n:])]
    upp, ner = sum(x for x in diff if x > 0), -sum(x for x in diff if x < 0)
    return 50.0 if upp + ner == 0 else 100 * upp / (upp + ner)

def utvardera(p, ix):
    """Poäng i 'bondeenheter': plus = stark aktie, minus = svag."""
    if len(p) < 201 or len(ix) < 127:
        return None
    nu = p[-1]
    sma50, sma200 = st.fmean(p[-50:]), st.fmean(p[-200:])
    mot_index = (nu / p[-127]) - (ix[-1] / ix[-127])
    avk = [p[i] / p[i-1] - 1 for i in range(len(p) - 60, len(p))]
    vol = st.stdev(avk) * math.sqrt(252)
    r = rsi(p)
    delar = {
        "trend":    max(-1.5, min(1.5, (nu / sma200 - 1) * 8)) + (0.5 if sma50 > sma200 else -0.5),
        "momentum": max(-2.0, min(2.0, (nu / p[-64] - 1) * 6)),
        "mot index": max(-1.5, min(1.5, mot_index * 6)),
        "RSI":      -(r - 70) / 20 if r > 70 else (30 - r) / 40 if r < 30 else 0.0,
        "risk":     -max(0.0, vol - 0.25) * 3,
    }
    return sum(delar.values()), delar, r, vol

def omdome(s):
    if s >= 2.0:  return "KÖPLÄGE !"
    if s >= 0.75: return "fördel"
    if s > -0.75: return "jämnt"
    if s > -2.0:  return "svag"
    return "UNDVIK ??"

def ladda(period, demo):
    kalla = demodata if demo else hamta
    def en(namn):
        try:
            return namn, kalla(namn if namn == INDEX else namn + ".ST", period)
        except Exception as e:
            print(f"  ({namn}: kunde inte hämtas, {e})")
            return namn, None
    with ThreadPoolExecutor(5) as pool:
        data = {n: v for n, v in pool.map(en, AKTIER + [INDEX]) if v}
    if INDEX not in data:
        raise SystemExit("Kunde inte hämta OMXS30. Kontrollera internet eller testa --demo.")
    return data

def analys(demo):
    data = ladda("2y", demo)
    ix = data.pop(INDEX)[1]
    rader = []
    for namn, (d, p) in data.items():
        u = utvardera(p, ix)
        if u:
            rader.append((u[0], namn, p[-1], (p[-1] / p[-2] - 1) * 100, u, d[-1]))
    rader.sort(reverse=True)
    if not rader:
        raise SystemExit("Ingen aktie hade tillräckligt med data.")
    print(f"\n{'DEMODATA (påhittad)  ' if demo else ''}AKTIEFISKEN  {datetime.now():%Y-%m-%d %H:%M:%S}")
    print(f"{'Aktie':<9}{'Kurs':>9}{'Idag':>8}{'Eval':>7}  Omdöme")
    for s, namn, kurs, idag, _, dag in rader:
        gammal = "" if dag == max(r[5] for r in rader) else f"  (data från {dag})"
        print(f"{namn:<9}{kurs:>9.2f}{idag:>+7.1f}%{s:>+7.1f}  {omdome(s)}{gammal}")
    s, namn, _, _, (_, delar, r, vol), _ = rader[0]
    print(f"\nBästa 'draget': {namn} ({s:+.1f})")
    print("  " + ", ".join(f"{k} {v:+.1f}" for k, v in delar.items()))
    print(f"  RSI {r:.0f}, volatilitet {vol:.0%}")

def backtest(demo, topp=5, steg=21, avgift=0.002):
    data = ladda("5y", demo)
    idag, ip = data.pop(INDEX)
    bot, alla, index, innehav = 1.0, 1.0, 1.0, set()
    start = None
    for i in range(252, len(idag) - steg, steg):
        nu, sen = idag[i], idag[i + steg]
        kand = []
        for namn, (d, p) in data.items():
            a, b = bisect.bisect_right(d, nu), bisect.bisect_right(d, sen)
            u = utvardera(p[:a], ip[:i + 1])     # bara data som fanns då
            if u:
                kand.append((u[0], namn, p[b - 1] / p[a - 1] - 1))
        if len(kand) < topp:
            continue
        start = start or nu
        kand.sort(reverse=True)
        valda = {k[1] for k in kand[:topp]}
        byte = len(valda - innehav) / topp
        sida = 1 if not innehav else 2          # sälj + köp vid byte
        bot *= (1 + st.fmean(k[2] for k in kand[:topp])) * (1 - avgift * byte * sida)
        alla *= 1 + st.fmean(k[2] for k in kand)
        index *= ip[i + steg] / ip[i]
        innehav, slut = valda, sen
    if not start:
        raise SystemExit("För lite data för backtest.")
    print(f"\n{'DEMODATA (påhittad)  ' if demo else ''}Backtest {start} till {slut}")
    print(f"  Boten (topp {topp}, byte månadsvis): {bot - 1:+.0%}")
    print(f"  Alla aktier lika viktade:      {alla - 1:+.0%}")
    print(f"  OMXS30 (utan utdelningar):     {index - 1:+.0%}")
    print("Obs: listan är dagens storbolag, vilket gör historiken för snäll.")

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--live", type=int, metavar="SEK")
    a.add_argument("--backtest", action="store_true")
    a.add_argument("--demo", action="store_true")
    arg, _ = a.parse_known_args()   # fungerar även i Colab/Jupyter
    if arg.backtest:
        backtest(arg.demo)
    else:
        try:
            while True:
                analys(arg.demo)
                if not arg.live:
                    break
                time.sleep(max(30, arg.live))
        except KeyboardInterrupt:
            print("\nAvslutad.")
