#!/usr/bin/env python3
"""
fetch_wikipedia_titles.py — finds the Wikipedia articles of each species and generates the title list

Looks up the Japanese and English article of every species and writes the titles to
data/wikipedia.json, keyed by scientific name. build.py reads this file and links to
the articles in it. A language without an article is left out, and the page gets no link.

An article comes from Wikidata by scientific name. A species without one there gets the
article that has one of its names as the title, when the text of the article has the
genus: a name alone can lead to something else, such as a racehorse with the name of a fish.

Nothing is written when a request fails.

Usage:
    python3 scripts/fetch_wikipedia_titles.py
"""

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import openpyxl
except ImportError:
    print("Error: openpyxl required. pip3 install --user --break-system-packages openpyxl")
    sys.exit(1)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = PROJECT_ROOT / "data" / "animal-sounds-data.xlsx"
OUTPUT_FILE = PROJECT_ROOT / "data" / "wikipedia.json"

LANGS = ("ja", "en")
SPARQL_URL = "https://query.wikidata.org/sparql"
USER_AGENT = "species-article-lookup/1.0"
NAMES_PER_QUERY = 150
TITLES_PER_REQUEST = 50  # the limit of the MediaWiki API
DELAY = 2  # seconds between requests
ATTEMPTS = 4
RETRY_STATUS = (429, 502, 503, 504)
MAX_WAIT = 60


def request_json(url, params):
    """POST the parameters and return the JSON answer. Waits and repeats while the server is busy."""
    body = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, ATTEMPTS + 1):
        time.sleep(DELAY)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUS or attempt == ATTEMPTS:
                raise
            retry_after = e.headers.get("Retry-After") or ""
            wait = min(int(retry_after) if retry_after.isdigit() else 15, MAX_WAIT)
            print(f"  HTTP {e.code}, waiting {wait} s")
            time.sleep(wait)


def _chunks(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def fetch_wikidata_titles(scientific_names):
    """Return {(scientific name, language): [titles]} of the articles Wikidata links to the taxon."""
    titles = {}
    for names in _chunks(sorted(set(scientific_names)), NAMES_PER_QUERY):
        query = """SELECT ?name ?lang ?title WHERE {
  VALUES ?name { %s }
  VALUES (?site ?lang) { %s }
  ?taxon wdt:P225 ?name .
  ?article schema:about ?taxon ; schema:isPartOf ?site ; schema:name ?title .
}""" % (
            " ".join(json.dumps(n) for n in names),
            " ".join(f'(<https://{lang}.wikipedia.org/> "{lang}")' for lang in LANGS),
        )
        answer = request_json(SPARQL_URL, {"query": query, "format": "json"})
        for b in answer["results"]["bindings"]:
            titles.setdefault((b["name"]["value"], b["lang"]["value"]), []).append(b["title"]["value"])
    return {key: sorted(found) for key, found in titles.items()}


def _query_wikipedia(lang, params):
    """Return (the query part of the answer, the parameters that ask for the rest)."""
    answer = request_json(f"https://{lang}.wikipedia.org/w/api.php", params)
    if "error" in answer:
        raise RuntimeError(f"{lang}.wikipedia.org: {answer['error']}")
    return answer["query"], answer.get("continue")


def fetch_articles(lang, titles):
    """Return {title: title of the article it leads to}. Titles that lead to no article are left out.

    A disambiguation page is not an article. A redirect to a section keeps its own title,
    because the title of the target page would lose the section.
    """
    articles = {}
    for chunk in _chunks(sorted(set(titles)), TITLES_PER_REQUEST):
        params = {
            "action": "query", "format": "json", "formatversion": 2, "redirects": 1,
            "prop": "pageprops", "ppprop": "disambiguation", "titles": "|".join(chunk),
        }
        renamed, sections, pages = {}, set(), {}
        while True:
            query, more = _query_wikipedia(lang, params)
            for step in query.get("normalized", []) + query.get("redirects", []):
                renamed[step["from"]] = step["to"]
                if step.get("tofragment"):
                    sections.add(step["from"])
            for page in query["pages"]:
                pages.setdefault(page["title"], {}).update(page)
            if not more:
                break
            params = {**params, **more}
        for title in chunk:
            target, keeps_title = title, False
            while target in renamed:
                keeps_title = keeps_title or target in sections
                target = renamed[target]
            page = pages[target]
            if "missing" in page or "invalid" in page or "disambiguation" in page.get("pageprops", {}):
                continue
            articles[title] = title if keeps_title else target
    return articles


def fetch_texts(lang, titles):
    """Return {title: wikitext} of the articles."""
    texts = {}
    for chunk in _chunks(sorted(set(titles)), TITLES_PER_REQUEST):
        params = {
            "action": "query", "format": "json", "formatversion": 2, "redirects": 1,
            "prop": "revisions", "rvprop": "content", "rvslots": "main", "titles": "|".join(chunk),
        }
        renamed = {}
        while True:
            query, more = _query_wikipedia(lang, params)
            renamed.update({step["from"]: step["to"] for step in query.get("redirects", [])})
            for page in query["pages"]:
                if "revisions" in page:
                    texts[page["title"]] = page["revisions"][0]["slots"]["main"]["content"]
            if not more:
                break
            params = {**params, **more}
        for title in chunk:
            texts[title] = texts[renamed.get(title, title)]
    return texts


def candidate_names(species, lang):
    """Return the names to look for as an article title, the most specific one first.

    A Japanese name like トラ（ベンガルトラ） holds the group and, in the brackets, the species.
    """
    if lang == "ja":
        m = re.fullmatch(r"(.+?)（(.+)）", species["nameJA"])
        names = [m.group(2), m.group(1)] if m else [species["nameJA"]]
    else:
        names = [species["nameEN"]]
    return [n for n in names + [species["scientificName"]] if n]


def find_titles(species_list):
    """Return ({scientific name: {language: title}}, [(id, language, title)] of those found by name)."""
    result = {s["scientificName"]: {} for s in species_list}
    by_name = []
    wikidata = fetch_wikidata_titles(result)
    for lang in LANGS:
        linked = fetch_articles(lang, [t for (_, code), found in wikidata.items() if code == lang for t in found])
        rest = []
        for s in species_list:
            found = [linked[t] for t in wikidata.get((s["scientificName"], lang), []) if t in linked]
            if found:
                result[s["scientificName"]][lang] = found[0]
            else:
                rest.append(s)
        named = fetch_articles(lang, [n for s in rest for n in candidate_names(s, lang)])
        texts = fetch_texts(lang, named.values())
        for s in rest:
            genus = s["scientificName"].split()[0]
            pages = [named[n] for n in candidate_names(s, lang) if n in named]
            title = next((p for p in pages if genus in texts[p]), None)
            if title:
                result[s["scientificName"]][lang] = title
                by_name.append((s["id"], lang, title))
    return result, by_name


def read_species(path):
    """Read the names of every species from the 名称マッピング (names) sheet."""
    ws = openpyxl.load_workbook(path, data_only=True)["名称マッピング"]
    return [
        {"id": str(row[0]), "nameJA": row[1] or "", "scientificName": row[2], "nameEN": row[3] or ""}
        for row in ws.iter_rows(min_row=2, values_only=True)
        if row[0] and row[2]
    ]


def main():
    species_list = read_species(DATA_FILE)
    print(f"Looking up {len(species_list)} species...")
    titles, by_name = find_titles(species_list)

    print("\nFound by name:")
    names = {s["id"]: s["nameJA"] for s in species_list}
    for aid, lang, title in by_name:
        print(f"  {aid} {names[aid]} [{lang}] {title}")
    for lang in LANGS:
        missing = [s["id"] for s in species_list if lang not in titles[s["scientificName"]]]
        print(f"\nNo article [{lang}] ({len(missing)}): {' '.join(missing)}")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(titles, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    print(f"\nSaved to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
