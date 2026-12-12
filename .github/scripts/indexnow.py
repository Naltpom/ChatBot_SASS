"""Signale à IndexNow (Bing, Yandex, Seznam…) les pages de cm.chapote.fr modifiées récemment, d'après le plan du site.

Google ne lit pas IndexNow : pour lui, le plan du site reste la voie normale.
Usage : python3 .github/scripts/indexnow.py [--jours N | --toutes] [--essai]
La clé est publique par construction : elle doit être servie à https://cm.chapote.fr/<clé>.txt (cm/public/).
"""
import argparse
import datetime as dt
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET

HOST = "cm.chapote.fr"
KEY = "3e5aa7dd09b47b8e860e6b26d15f7be1"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def pages(sitemap: bytes) -> list[tuple[str, str]]:
    root = ET.fromstring(sitemap)
    return [(u.findtext("s:loc", "", NS), u.findtext("s:lastmod", "", NS)) for u in root.findall("s:url", NS)]


def choisir(entrees: list[tuple[str, str]], depuis: str | None) -> list[str]:
    return [loc for loc, lastmod in entrees if loc and (depuis is None or lastmod >= depuis)]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--jours", type=int, default=3, help="pages dont le lastmod date de N jours au plus")
    p.add_argument("--toutes", action="store_true", help="toutes les pages du plan du site")
    p.add_argument("--essai", action="store_true", help="affiche la liste sans rien envoyer")
    a = p.parse_args()
    with urllib.request.urlopen(f"https://{HOST}/sitemap.xml", timeout=30) as r:
        entrees = pages(r.read())
    depuis = None if a.toutes else (dt.date.today() - dt.timedelta(days=a.jours)).isoformat()
    urls = choisir(entrees, depuis)
    print(f"IndexNow : {len(urls)} page(s) sur {len(entrees)}")
    for u in urls:
        print(" ", u)
    if not urls or a.essai:
        return 0
    corps = json.dumps({"host": HOST, "key": KEY, "keyLocation": f"https://{HOST}/{KEY}.txt", "urlList": urls}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=corps, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("IndexNow : réponse", r.status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
