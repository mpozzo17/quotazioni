#!/usr/bin/env python3
"""
Aggiorna quotes.json con l'ultimo NAV dei fondi del portafoglio.

Fonti (pagine pubbliche del singolo fondo, una richiesta al giorno ciascuna):
  - FondiOnline.it  -> testo "Prezzo/Nav al GG/MM/AAAA: 93,46 EUR"
  - quefondos.com   -> testo "Valor liquidativo: 100,1889 EUR ... Fecha: 11/12/2026"
  - finanzen.net    -> campi "Kurs" e "Kursdatum" (blocca i server GitHub con 403: solo riserva)

Solo libreria standard. Uso:
  python update_quotes.py            # aggiorna quotes.json
  python update_quotes.py --selftest # verifica i parser su testi di esempio

Se una fonte non risponde o il valore non e' plausibile, il vecchio dato resta
nel file, l'istrumento riceve status "error" e lo script termina con codice 1
(cosi' GitHub Actions segnala il problema invece di fallire in silenzio).
"""
import datetime as dt
import html
import json
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT / "quotes.json"
UA = "Mozilla/5.0 (compatible; personal-portfolio-tracker/1.0; una richiesta al giorno per pagina)"
MAX_JUMP = 0.15          # scarto massimo rispetto all'ultimo NAV noto (15%)
MAX_HISTORY = 900        # punti storici conservati per strumento

INSTRUMENTS = [
    {
        "isin": "IE0003XHPXV5",
        "name": "JPMorgan Target Obbligazionario 2031 A EUR Dis",
        "sources": [
            {
                "type": "fondionline",
                "url": "https://www.fondionline.it/elenco-fondi/obbligazionari-a-scadenza/"
                       "jp-morgan-target-obblgznr-2031-a-eur-dis-IE0003XHPXV5.html",
            },
        ],
    },
    {
        "isin": "LU0587553974",
        "name": "Schroder ISF Global Convertible Bond B EUR Hedged Dis",
        "sources": [
            {
                "type": "quefondos",
                "url": "https://www.quefondos.com/es/fondos/ficha/index.html?isin=LU0587553974",
            },
            {
                "type": "finanzen",
                "url": "https://www.finanzen.net/fonds/"
                       "schroder-international-selection-fund-global-convertible-bond-b-q-lu0587553974",
            },
        ],
    },
]


# --------------------------------------------------------------------------- utilita'
def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it,en;q=0.8,de;q=0.6"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, errors="replace")


def to_text(page):
    """HTML -> testo semplice, con uno spazio al posto di ogni tag."""
    page = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<[^>]+>", " ", page)
    page = html.unescape(page).replace("\xa0", " ")
    return re.sub(r"\s+", " ", page).strip()


def to_number(raw):
    """'1.234,56' -> 1234.56 ; '93,46' -> 93.46 ; '100.61' -> 100.61"""
    s = re.sub(r"[^\d,.\-]", "", raw)
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def iso_from_it(d, m, y):
    y = ("20" + y) if len(y) == 2 else y
    return f"{y}-{m}-{d}"


# --------------------------------------------------------------------------- parser
def parse_fondionline(text):
    m = re.search(r"Prezzo\s*/\s*Nav\s+al\s+(\d{2})/(\d{2})/(\d{4})\s*:?\s*([\d.]+,\d{2,4})\s*EUR", text, re.I)
    if not m:
        return None
    return {"date": iso_from_it(m.group(1), m.group(2), m.group(3)), "price": to_number(m.group(4))}


def parse_finanzen(text):
    # forma 1: "Kurs | 100,61 EUR Kursdatum | 14.12.2026"
    m = re.search(r"\bKurs\s*\|?\s*([\d.]+,\d{2,4})\s*EUR\s*\|?\s*Kursdatum\s*\|?\s*(\d{2})\.(\d{2})\.(\d{4})", text)
    if m:
        return {"date": iso_from_it(m.group(2), m.group(3), m.group(4)), "price": to_number(m.group(1))}
    # forma 2 (intestazione): "100,61 EUR +0,42 EUR +0,42 % 14.12.26 NAV"
    m = re.search(
        r"([\d.]+,\d{2,4})\s*EUR\s*[+\-−±]?\s*[\d.,]+\s*EUR\s*[+\-−±]?\s*[\d.,]+\s*%\s*"
        r"(\d{2})\.(\d{2})\.(\d{2,4})\s*NAV",
        text,
    )
    if m:
        return {"date": iso_from_it(m.group(2), m.group(3), m.group(4)), "price": to_number(m.group(1))}
    return None


def parse_quefondos(text):
    m = re.search(
        r"Valor\s+liquidativo\s*:?\s*([\d.]+,\d{2,6})\s*EUR.{0,200}?Fecha\s*:?\s*(\d{2})/(\d{2})/(\d{4})",
        text, re.I | re.S,
    )
    if not m:
        return None
    return {"date": iso_from_it(m.group(2), m.group(3), m.group(4)), "price": round(to_number(m.group(1)), 4)}


PARSERS = {"fondionline": parse_fondionline, "finanzen": parse_finanzen, "quefondos": parse_quefondos}


# --------------------------------------------------------------------------- logica
def read_source(inst, src):
    text = to_text(fetch(src["url"]))
    if inst["isin"] not in text:
        raise ValueError("ISIN non presente nella pagina (URL errato o pagina cambiata)")
    parser = PARSERS.get(src["type"])
    if parser is None:
        raise ValueError(f"tipo fonte sconosciuto: {src['type']}")
    parsed = parser(text)
    if not parsed:
        raise ValueError("NAV e data non trovati: il formato della pagina e' cambiato?")
    return parsed


def validate(parsed, previous, today):
    price, date = parsed["price"], parsed["date"]
    if not (1 < price < 100000):
        raise ValueError(f"prezzo fuori range: {price}")
    if date > (today + dt.timedelta(days=1)).isoformat():
        raise ValueError(f"data nel futuro: {date}")
    if previous:
        if date < previous["date"]:
            raise OlderThanKnown(f"data {date} piu' vecchia dell'ultima registrata {previous['date']}")
        if abs(price / previous["price"] - 1) > MAX_JUMP:
            raise ValueError(f"variazione anomala {previous['price']} -> {price}: controllare a mano")


class OlderThanKnown(ValueError):
    """La fonte e' raggiungibile ma ha un dato meno recente di quello gia' registrato."""


def update_instrument(inst, old_entry, today):
    errors = []
    only_older = False
    previous = None
    if old_entry and old_entry.get("price") and old_entry.get("date"):
        previous = {"price": old_entry["price"], "date": old_entry["date"]}
    for src in inst["sources"]:
        try:
            parsed = read_source(inst, src)
            validate(parsed, previous, today)
            hist = {p["date"]: p["price"] for p in (old_entry or {}).get("history", [])}
            hist[parsed["date"]] = parsed["price"]
            history = [{"date": d, "price": hist[d]} for d in sorted(hist)][-MAX_HISTORY:]
            return {
                "name": inst["name"],
                "price": parsed["price"],
                "date": parsed["date"],
                "source": src["type"],
                "sourceUrl": src["url"],
                "status": "ok",
                "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "history": history,
            }, None
        except OlderThanKnown as exc:
            only_older = True
            errors.append(f"{src['type']}: {exc}")
        except Exception as exc:  # noqa: BLE001 - vogliamo registrare qualsiasi errore di fonte
            errors.append(f"{src['type']}: {exc}")
    if only_older and old_entry:
        # nessuna fonte ha un dato piu' nuovo (es. fonte in ritardo di un giorno): non e' un errore
        entry = dict(old_entry)
        entry["status"] = "ok"
        entry["note"] = " | ".join(errors)
        entry["fetchedAt"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        return entry, None
    entry = dict(old_entry or {"name": inst["name"], "history": []})
    entry["status"] = "error"
    entry["error"] = " | ".join(errors)
    entry["fetchedAt"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return entry, entry["error"]


def main():
    today = dt.date.today()
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8")).get("instruments", {})
        except json.JSONDecodeError:
            old = {}
    result, failures = {}, []
    for inst in INSTRUMENTS:
        entry, err = update_instrument(inst, old.get(inst["isin"]), today)
        result[inst["isin"]] = entry
        if err:
            failures.append(f"{inst['isin']}: {err}")
            print(f"[ERRORE] {inst['isin']}: {err}", file=sys.stderr)
        else:
            print(f"[OK] {inst['isin']}: {entry['price']} EUR al {entry['date']} ({entry['source']})")
    payload = {
        "schema": 1,
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "instruments": result,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 1 if failures else 0


# --------------------------------------------------------------------------- test
def selftest():
    fo_inline = "<p>Prezzo/Nav al 11/12/2026: 93,46 EUR</p>"
    fo_split = "<td>Prezzo/Nav al <b>11/12/2026</b> :</td><td>93,46&nbsp;EUR</td>"
    assert parse_fondionline(to_text(fo_inline)) == {"date": "2026-12-11", "price": 93.46}
    assert parse_fondionline(to_text(fo_split)) == {"date": "2026-12-11", "price": 93.46}

    fi_table = "<tr><td>Kurs</td><td>100,61 EUR</td></tr><tr><td>Kursdatum</td><td>14.12.2026</td></tr>"
    fi_head = "<span>100,61 EUR</span><span>+0,42 EUR</span><span>+0,42 %</span><span>14.12.26</span><span>NAV</span>"
    assert parse_finanzen(to_text(fi_table)) == {"date": "2026-12-14", "price": 100.61}
    assert parse_finanzen(to_text(fi_head)) == {"date": "2026-12-14", "price": 100.61}
    assert parse_finanzen("niente di utile") is None
    qf = "<p>Valor liquidativo: 100,188900 EUR</p><p>Patrimonio (miles de euros): 9.388,10</p><p>Fecha: 11/12/2026</p>"
    assert parse_quefondos(to_text(qf)) == {"date": "2026-12-11", "price": 100.1889}
    assert parse_quefondos("niente di utile") is None

    assert to_number("1.234,56") == 1234.56 and to_number("93,46") == 93.46 and to_number("100.61") == 100.61

    today = dt.date(2026, 12, 16)
    prev = {"price": 93.19, "date": "2026-12-04"}
    validate({"price": 93.46, "date": "2026-12-11"}, prev, today)
    for bad in ({"price": 120.0, "date": "2026-12-11"},      # salto > 15%
                {"price": 93.4, "date": "2026-12-01"},        # data vecchia
                {"price": 93.4, "date": "2027-02-01"},        # data futura
                {"price": 0.5, "date": "2026-12-11"}):        # fuori range
        try:
            validate(bad, prev, today)
        except ValueError:
            continue
        raise AssertionError(f"avrebbe dovuto fallire: {bad}")
    print("selftest OK")
    return 0


if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else main())
