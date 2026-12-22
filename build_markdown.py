"""Bouwt Markdown-versies van de belangrijkste pagina's van Bushcraftshop.nl voor AI-crawlers.

Bron: de openbare JSON-weergave van de webwinkel (pagina-URL + ?format=json). Daardoor bevat
elk bestand precies wat de site op dat moment toont: dezelfde tekst, dezelfde zichtbare
producten, prijzen en leverbaarheid. Geen API-sleutels nodig.

Uitvoer: site/md/<naam>.md, gelinkt vanuit site/llms.txt.
Een pagina die niet opgehaald kan worden, wordt overgeslagen (de rest gaat gewoon door).
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.request

from bs4 import BeautifulSoup
from markdownify import markdownify

SHOP = "https://www.bushcraftshop.nl"
OUT_DIR = os.path.join(os.environ.get("OUT_DIR", "site"), "md")

# (bestandsnaam, pad op de site, soort)
PAGES = [
    ("tentkachels-accessoires", "/onderkomen/tenten-shelters/tentkachels-accessoires/", "categorie"),
    ("firesteels", "/uitrusting/vuur-maken/firesteels/", "categorie"),
    ("tarpen-toebehoren", "/onderkomen/tarpen-toebehoren/", "categorie"),
    ("hangmatten-toebehoren", "/onderkomen/hangmatten-toebehoren/", "categorie"),
    ("waterfilters", "/uitrusting/water/waterfilters/", "categorie"),
    ("wollen-dekens-quilts", "/onderkomen/slapen/wollen-dekens-quilts/", "categorie"),
    ("vuur-maken-in-de-natuur", "/blogs/nieuws-blog/vuur-maken-in-de-natuur-de-basis-nieuw/", "blog"),
    ("tarp-kiezen", "/blogs/nieuws-blog/tarp-kiezen/", "blog"),
    ("hangmat-kiezen", "/blogs/nieuws-blog/hangmat-kiezen/", "blog"),
    ("waterfilter-kiezen", "/blogs/nieuws-blog/waterfilter-kiezen/", "blog"),
]

SHOP_FACTS = """## Over Bushcraftshop.nl

- Nederlandse webwinkel voor bushcraft-, survival- en outdooruitrusting (BCS Wilderness BV, sinds 2012).
- Alleen online: geen fysieke winkel, showroom of afhaalpunt.
- Verzending naar Nederland (€ 6,99) en België (€ 8,99), gratis vanaf € 99. Op voorraad: binnen 1-2 werkdagen verzonden.
- 30 dagen bedenktijd. Contact per e-mail (info@bushcraftshop.nl) en WhatsApp.
- Meer informatie: [llms.txt](https://bushcraftshop.github.io/bushcraftshop-feeds/llms.txt)
"""


def fetch_json(path, extra=""):
    url = f"{SHOP}{path}?format=json{extra}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 bushcraftshop-feeds markdown"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                raise
            print(f"  opnieuw proberen ({e})")
            time.sleep(10)


def money(x):
    return "€ " + f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def html_to_md(h):
    soup = BeautifulSoup(h or "", "html.parser")
    for tag in soup(["style", "script", "noscript", "iframe", "img", "svg", "form", "button"]):
        tag.decompose()
    # knoppen "Bekijk product" in productkaarten
    for a in soup.select("a.bcs-btn"):
        a.decompose()
    # inhoudsopgave (lijst met alleen #anker-links) weglaten, met de kop "Inhoud" erboven
    for lst in soup.find_all(["ol", "ul"]):
        links = lst.find_all("a", href=True)
        if len(links) >= 3 and all(a["href"].startswith("#") for a in links):
            prev = lst.find_previous_sibling()
            if prev is not None and prev.get_text(strip=True).lower() == "inhoud":
                prev.decompose()
            lst.decompose()
    # nummer in koppen ("1.") los van de koptekst houden
    for n in soup.select("span.bcs-n"):
        n.replace_with(n.get_text(strip=True) + " ")
    # inhoudsopgave-links (#anker) werken niet in Markdown: alleen de tekst houden
    for a in soup.find_all("a", href=True):
        if a["href"].startswith("#"):
            a.unwrap()
        elif a["href"].startswith("/"):
            a["href"] = SHOP + a["href"]
    md = markdownify(str(soup), heading_style="ATX", bullets="-", strip=["span"])
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def product_lines(products):
    lines = []
    for p in products:
        title = (p.get("fulltitle") or p.get("title") or "").strip()
        url = f"{SHOP}/{p.get('url', '').lstrip('/')}"
        price = (p.get("price") or {}).get("price_incl")
        old = (p.get("price") or {}).get("price_old_incl") or 0
        parts = [f"[{title}]({url})"]
        if price:
            parts.append(money(price) + (f" (was {money(old)})" if old and old > price else ""))
        line = "- " + " · ".join(parts)
        desc = re.sub(r"\s+", " ", p.get("description") or "").strip()
        if desc:
            line += f"\n  {desc}"
        lines.append(line)
    return lines


def build_category(path):
    data = fetch_json(path, "&limit=100")
    c = data["collection"]
    products = list((c.get("products") or {}).values())
    pages = int(c.get("pages") or 1)
    for page in range(2, min(pages, 5) + 1):
        more = fetch_json(f"{path}page{page}.html", "&limit=100").get("collection", {})
        products += list((more.get("products") or {}).values())
    title = c.get("title") or ""
    out = [f"# {title}", ""]
    if c.get("description"):
        out += [f"> {re.sub(r'\s+', ' ', c['description']).strip()}", ""]
    out += [f"Bron: {SHOP}{path}", ""]
    body = html_to_md(c.get("content"))
    if body:
        out += [body, ""]
    available = [p for p in products if p.get("available")]
    if available:
        out += [f"## Leverbare producten in deze categorie ({len(available)})", "",
                "Prijzen in euro inclusief btw, zoals op de site bij het bijwerken van dit bestand.", ""]
        out += product_lines(available) + [""]
        sold_out = len(products) - len(available)
        if sold_out:
            out += [f"Daarnaast staan er {sold_out} tijdelijk uitverkochte producten op de categoriepagina.", ""]
    return title, "\n".join(out), len(body)


def build_blog(path):
    data = fetch_json(path)
    a = data["article"]
    title = a.get("title") or ""
    out = [f"# {title}", ""]
    if a.get("summary"):
        out += [f"> {re.sub(r'\s+', ' ', a['summary']).strip()}", ""]
    date = (a.get("date") or "")[:10]
    out += [f"Bron: {SHOP}{path}" + (f" · gepubliceerd {date}" if date else ""), ""]
    body = html_to_md(a.get("content"))
    out += [body, ""]
    return title, "\n".join(out), len(body)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    today = datetime.date.today().isoformat()
    ok, failed = [], []
    for name, path, kind in PAGES:
        try:
            title, md, body_len = (build_category if kind == "categorie" else build_blog)(path)
            if body_len < 200:
                raise ValueError(f"te weinig tekst ({body_len} tekens)")
            md = md.rstrip() + f"\n\n---\n\nBijgewerkt: {today}\n\n" + SHOP_FACTS
            with open(os.path.join(OUT_DIR, f"{name}.md"), "w", encoding="utf-8") as f:
                f.write(md)
            ok.append(name)
            print(f"OK   {name}: {title} ({len(md)} tekens)")
        except Exception as e:  # noqa: BLE001
            failed.append(name)
            print(f"FOUT {name}: {e}")
    print(json.dumps({"ok": len(ok), "failed": failed}))
    if not ok:
        sys.exit("Geen enkele Markdown-pagina gebouwd.")


if __name__ == "__main__":
    main()
