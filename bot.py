"""Gunluk Istanbul - Ho Chi Minh bilet raporu (SerpApi Google Flights + Telegram)."""
import datetime as dt, itertools, os, requests

# --- AYARLAR ---
FROM, TO = "IST,SAW", "SGN"
ADULTS = 1
CURRENCY = "USD"
STOPS = 2              # 1: aktarmasiz, 2: en fazla 1 aktarma, 3: en fazla 2
MAX_PRICE = None       # or. 900; None = sinir yok
FLEX_DEAL = 0.90       # esnek tarih, ana tarihlerden %10+ ucuzsa gosterilir

def days(a, b):
    return [dt.date(2027, 3, d).isoformat() for d in range(a, b + 1)]

CORE = list(itertools.product(days(3, 5), days(15, 17)))
FLEX = [p for p in itertools.product(days(1, 7), days(13, 19)) if p not in CORE]

def api(out, ret, **extra):
    params = dict(engine="google_flights", departure_id=FROM, arrival_id=TO,
                  outbound_date=out, return_date=ret, adults=ADULTS, stops=STOPS,
                  currency=CURRENCY, hl="tr", api_key=os.environ["SERPAPI_KEY"], **extra)
    r = requests.get("https://serpapi.com/search.json", params=params, timeout=90)
    if r.status_code != 200:          # anahtar loglara yazilmasin
        raise RuntimeError(f"SerpApi HTTP {r.status_code}")
    return r.json()

def cheapest(data):
    items = data.get("best_flights", []) + data.get("other_flights", [])
    items = [f for f in items if f.get("price")]
    return min(items, key=lambda f: f["price"], default=None)

def describe(f):
    legs = f["flights"]
    names = " + ".join(f"{l['airline']} {l['flight_number']}" for l in legs)
    h, m = divmod(f.get("total_duration", 0), 60)
    return f"{names} | {len(legs) - 1} aktarma | {h}s {m}dk"

def details(out, ret, first):
    """Secilen gidis icin donusu ve havayolunun kendi fiyatini getirir (2 arama)."""
    back = cheapest(api(out, ret, departure_token=first["departure_token"]))
    if not back:
        return ["Donus detayi alinamadi."]
    lines = [f"Gidis: {describe(first)}", f"Donus: {describe(back)}",
             f"Toplam: {back['price']} {CURRENCY}"]
    book = api(out, ret, booking_token=back["booking_token"])
    direct = [o["together"] for o in book.get("booking_options", [])
              if o.get("together", {}).get("airline")]
    for o in direct:
        lines.append(f"Havayolunda ({o['book_with']}): {o.get('price', '?')} {CURRENCY}")
    if not direct:
        lines.append("Havayolunun dogrudan satis fiyati listelenmedi.")
    for b in book.get("baggage_prices", {}).get("together", []):
        lines.append(f"Bagaj: {b}")
    lines.append(book.get("search_metadata", {}).get("google_flights_url", ""))
    return lines

def main():
    n = dt.date.today().toordinal()
    # Gunde 5 ana + 1 esnek arama + 2 detay = 8 (ayda en fazla 248)
    pairs = [CORE[(n * 5 + i) % len(CORE)] for i in range(5)] + [FLEX[n % len(FLEX)]]
    found, errors = [], []
    for out, ret in pairs:
        try:
            f = cheapest(api(out, ret))
            if f:
                found.append((f["price"], out, ret, f))
        except Exception as e:
            errors.append(f"{out}/{ret}: {type(e).__name__}")
    core_min = min((x[0] for x in found if (x[1], x[2]) in CORE), default=None)
    found = [x for x in found
             if ((x[1], x[2]) in CORE or core_min is None or x[0] <= core_min * FLEX_DEAL)
             and (MAX_PRICE is None or x[0] <= MAX_PRICE)]
    found.sort(key=lambda x: x[0])

    report = ["Istanbul - Ho Chi Minh raporu"]
    report += [f"{o} > {r}: {p} {CURRENCY}" + ("" if (o, r) in CORE else " (esnek tarih)")
               for p, o, r, _ in found] or ["Sartlara uyan ucus bulunamadi."]
    if found:
        _, out, ret, first = found[0]
        try:
            report += ["", f"EN UCUZ: {out} > {ret}"] + details(out, ret, first)
        except Exception as e:
            errors.append(f"detay: {type(e).__name__}")
    if errors:
        report += ["", "Hatalar: " + ", ".join(errors)]
    text = "\n".join(report)
    r = requests.post(f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage",
                      data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text[:4000]}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"Telegram HTTP {r.status_code}")

if __name__ == "__main__":
    main()
