#!/usr/bin/env python3
"""Prevod Heureka feedu z Feedyio (funnywheelsrider.cz) na feed pro Zbozi.cz.

Feed pro Heureku ma skoro stejnou strukturu jako Zbozi.cz. Skript ho stahne,
upravi jen nasledujici a vse ostatni necha beze zmeny:
  1. korenovy prvek SHOP s namespace Zbozi.cz (povinne podle specifikace),
  2. CATEGORYTEXT z kategorii Heureky na kategorie Zbozi.cz,
  3. vyradi nahradni dily (klient je nepropaguje),
  4. utm_source=heureka v URL prepise na zbozi,
  5. IMGURL_ALTERNATIVE zkrati na 20 (Zbozi vic neprijme).

Pojistka: kdyz je stazeny feed rozbity nebo podezrele maly, skript skonci
chybou a vystupni soubor neprepise, takze na Zbozi zustane posledni dobra verze.

Specifikace: https://napoveda.sklik.cz/reklamy/xml-feed/specifikace/
"""
from __future__ import annotations

import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

SOURCE_URL = "https://storage.feedyio.com/funnywheelscz.myshopify.com/6b080843187494e4641a65f5.xml"
OUTPUT = os.environ.get("OUTPUT", "docs/zbozi.xml")
NS = "http://www.zbozi.cz/ns/offer/1.0"

# Kategorie z ciselniku Zbozi.cz (https://www.zbozi.cz/static/categories.csv)
CAT_ODRAZEDLA = "Dětské zboží | Hračky | Dětská vozidla | Dětská odrážedla"
CAT_ZVONKY = "Sport | Cyklistika | Příslušenství pro cyklistiku | Zvonky na kolo"

# Nahradni dily: na Zbozi nechceme (jen pro stavajici zakazniky)
SPARE_PARTS = re.compile(r"náhradní|osičk|osiček", re.IGNORECASE)
# Prislusenstvi, ktere neni odrazedlo (kosik, zvonek, lyze, botochranky...)
ACCESSORY = re.compile(r"^(košík|zvonek|set lyží|botochranky|světlo|černé gripy|černý popruh)", re.IGNORECASE)
BELL = re.compile(r"^zvonek", re.IGNORECASE)
BIKE = re.compile(r"odrážedlo", re.IGNORECASE)

REQUIRED = ["PRODUCTNAME", "DESCRIPTION", "URL", "PRICE_VAT", "DELIVERY_DATE", "IMGURL"]
MIN_ITEMS = 40          # dnes 85 polozek, vyrazne mene = neco je spatne
MAX_ALT_IMAGES = 20


def fail(msg: str) -> None:
    print(f"CHYBA: {msg}", file=sys.stderr)
    sys.exit(1)


def category_for(name: str) -> str | None:
    if BELL.search(name):
        return CAT_ZVONKY
    if ACCESSORY.search(name):
        return None  # Zbozi nema kategorii prislusenstvi k odrazedlum, radsi bez kategorie
    if BIKE.search(name):
        return CAT_ODRAZEDLA
    return None


def convert(raw: bytes) -> tuple[bytes, dict]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        fail(f"zdrojovy feed neni platne XML: {e}")
    if root.tag != "SHOP":
        fail(f"necekany korenovy prvek {root.tag!r}")

    items = root.findall("SHOPITEM")
    if len(items) < MIN_ITEMS:
        fail(f"zdrojovy feed ma jen {len(items)} polozek (minimum {MIN_ITEMS})")

    stats = {"zdroj": len(items), "vyrazeno_nahradni_dily": [], "bez_kategorie": []}
    out_root = ET.Element("SHOP", {"xmlns": NS})

    for item in items:
        name = (item.findtext("PRODUCTNAME") or "").strip()
        if SPARE_PARTS.search(name):
            stats["vyrazeno_nahradni_dily"].append(name)
            continue

        missing = [k for k in REQUIRED if not (item.findtext(k) or "").strip()]
        if missing:
            fail(f"polozce {name!r} chybi povinne pole {missing}")

        # kategorie Heureky Zbozi nezna, nahradit nebo odebrat
        for c in item.findall("CATEGORYTEXT"):
            item.remove(c)
        cat = category_for(name)
        if cat:
            el = ET.Element("CATEGORYTEXT")
            el.text = cat
            item.insert(list(item).index(item.find("DESCRIPTION")) + 1, el)
        else:
            stats["bez_kategorie"].append(name)

        url = item.find("URL")
        url.text = url.text.replace("utm_source=heureka", "utm_source=zbozi")

        for extra in item.findall("IMGURL_ALTERNATIVE")[MAX_ALT_IMAGES:]:
            item.remove(extra)

        # prazdne znacky (napr. <PRODUCTNO/>) vynechat
        for child in list(item):
            if not (child.text or "").strip() and len(child) == 0:
                item.remove(child)

        out_root.append(item)

    stats["vystup"] = len(out_root)
    if stats["vystup"] < MIN_ITEMS:
        fail(f"po uprave zbylo jen {stats['vystup']} polozek")

    ET.indent(out_root)
    body = ET.tostring(out_root, encoding="unicode")
    return ('<?xml version="1.0" encoding="utf-8"?>\n' + body + "\n").encode("utf-8"), stats


def main() -> None:
    if os.environ.get("SOURCE_FILE"):  # lokalni test bez stahovani
        with open(os.environ["SOURCE_FILE"], "rb") as f:
            raw = f.read()
    else:
        req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "fwrider-zbozi-feed"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
        except Exception as e:
            fail(f"zdrojovy feed nejde stahnout: {e}")

    data, stats = convert(raw)
    os.makedirs(os.path.dirname(OUTPUT) or ".", exist_ok=True)
    tmp = OUTPUT + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, OUTPUT)

    print(f"OK: {stats['zdroj']} polozek ve zdroji, {stats['vystup']} ve vystupu")
    print(f"Vyrazene nahradni dily ({len(stats['vyrazeno_nahradni_dily'])}): {stats['vyrazeno_nahradni_dily']}")
    print(f"Bez kategorie ({len(stats['bez_kategorie'])}): {stats['bez_kategorie']}")


if __name__ == "__main__":
    main()
