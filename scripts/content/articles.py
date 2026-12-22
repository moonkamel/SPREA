"""Daily articles for sprea.app/actualites: planning and publication.

No API is called: the articles are written by hand (or in a Claude Code
session) as drafts, then checked and published by this script.

    python scripts/content/articles.py plan --count 5        # the day's plan, with the data of each article
    python scripts/content/articles.py publish content/drafts/*.md   # checks the drafts, writes content/articles/*.json

A draft is a markdown file with a JSON header between two "---" lines:
    ---
    {"kind": "city", "topic_key": "city:59350", "title": "...", "description": "...",
     "category_slug": "prix-immobilier", "faq": [{"q": "...", "a": "..."}],
     "sources": [{"title": "...", "url": "https://..."}], "keywords": ["..."],
     "city": {"name": "Lille", "insee": "59350", "slug": "lille-59350"}}
    ---
    Corps de l'article en markdown...
The editorial line is in content/LIGNE_EDITORIALE.md.

Each day mixes four kinds of articles, so that every page carries something
nobody else has, and points to the free estimator:
  - news (actualite): the week's French real-estate news, with its sources;
  - town markets (prix-immobilier): one commune, from our DVF figures
    (public/prix/<dep>.json), with a worked valuation example;
  - green value (dpe-renovation): one department, from the observatory
    (src/data/observatoire.json);
  - guides (fiscalite, credit, vendre...): one topic of content/topics.json,
    with the current rules and amounts checked on official sources, and worked examples.
Every article is validated (length, sources, links, no placeholder) before it
is saved; a failed one is skipped, never published half done.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import logging
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
ARTICLES = ROOT / "content" / "articles"
CATEGORIES = {c["slug"]: c["name"] for c in json.loads((ROOT / "content" / "categories.json").read_text("utf-8"))}
DRAFTS = ROOT / "content" / "drafts"
# Default daily mix (5 articles: fewer, more thorough articles rank better than many thin ones)
MIX = {"news": 1, "city": 2, "department": 1, "guide": 1}
MIN_WORDS = {"news": 500, "city": 650, "department": 600, "guide": 700}

log = logging.getLogger("articles")


# --- Text helpers ---

def slugify(text: str, max_len: int = 80) -> str:
    s = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > max_len:
        s = s[:max_len].rsplit("-", 1)[0]
    return s or "article"


def norm_title(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", slugify(text, 200).replace("-", " ")).strip()


def euro(n: float) -> str:
    return f"{round(n):,}".replace(",", " ") + " €"


def words(markdown_text: str) -> int:
    return len(re.findall(r"\w+", markdown_text))


def markdown_to_html(md_text: str, allowed_internal: Callable[[str], bool]) -> str:
    """Markdown from the model to the HTML of the page. Raw HTML is not
    allowed (escaped before conversion); links are kept only towards https
    sites and the internal pages that exist, the others become plain text."""
    import markdown  # imported here: the plan mode needs no dependency

    safe = md_text.replace("&", "&amp;").replace("<", "&lt;")
    out = markdown.markdown(safe, extensions=["tables", "sane_lists"], output_format="html")

    def link(m: re.Match) -> str:
        href, text = html.unescape(m.group(1)), m.group(2)
        if href.startswith("https://"):
            return f'<a href="{html.escape(href)}" rel="noopener nofollow" target="_blank">{text}</a>'
        if href.startswith("/") and allowed_internal(href.split("?")[0].split("#")[0]):
            return f'<a href="{html.escape(href)}">{text}</a>'
        return text
    out = re.sub(r'<a href="([^"]*)"[^>]*>(.*?)</a>', link, out, flags=re.S)
    # The page has its own h1 and lede
    out = re.sub(r"<h1>(.*?)</h1>", r"<h2>\1</h2>", out, flags=re.S)
    return out


FORBIDDEN = [r"\[(?:à compléter|insérer|xx+|source)\]", r"\bXX+\b", r"en tant qu'(?:ia|intelligence artificielle|assistant)",
             r"je ne peux pas", r"lorem ipsum", r"\{\{", r"TODO"]


def validate(article: Dict[str, Any], kind: str, allowed_sources: Optional[set], existing_titles: set) -> List[str]:
    """Problems that keep an article from being published (empty: fine)."""
    problems = []
    body = article.get("body_markdown") or ""
    if words(body) < MIN_WORDS[kind]:
        problems.append(f"trop court ({words(body)} mots, minimum {MIN_WORDS[kind]})")
    if len(re.findall(r"^## ", body, flags=re.M)) < 3:
        problems.append("moins de 3 intertitres")
    title = (article.get("title") or "").strip()
    if not 20 <= len(title) <= 110:
        problems.append(f"titre de {len(title)} caractères")
    if norm_title(title) in existing_titles:
        problems.append("titre déjà publié")
    desc = (article.get("description") or "").strip()
    if not 70 <= len(desc) <= 200:
        problems.append(f"description de {len(desc)} caractères")
    text = " ".join([title, desc, body] + [f["q"] + " " + f["a"] for f in article.get("faq", [])])
    for pat in FORBIDDEN:
        if re.search(pat, text, flags=re.I):
            problems.append(f"motif interdit : {pat}")
    cited = [s.get("url", "") for s in article.get("sources", [])]
    if kind in ("news", "guide") and not cited:
        problems.append("aucune source citée")
    if any(not u.startswith("https://") for u in cited):
        problems.append("source sans https")
    if allowed_sources is not None:
        unknown = [u for u in cited if u not in allowed_sources]
        if unknown:
            problems.append(f"sources non consultées : {unknown[:3]}")
    if article.get("category_slug") not in CATEGORIES:
        problems.append(f"catégorie inconnue : {article.get('category_slug')}")
    return problems


# --- Existing articles ---

def load_existing() -> List[Dict[str, Any]]:
    out = []
    for f in sorted(ARTICLES.glob("*.json")):
        try:
            out.append(json.loads(f.read_text("utf-8")))
        except ValueError:
            log.warning(f"Unreadable article {f.name}")
    return out


def used_keys(existing: List[Dict[str, Any]]) -> set:
    """A town, a department or a guide topic gets one article, never a near duplicate."""
    return {a.get("topic_key") for a in existing}


# --- Data for the plan ---

def load_json(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


def city_candidates(used: set) -> List[Dict[str, Any]]:
    """Communes with the most sales first (where people search), skipping
    the arrondissements and those covered recently."""
    index = load_json(ROOT / "src" / "data" / "prix_index.json")
    rows = [r for r in index["communes"] if (r.get("k") or 0) >= 150 and f"city:{r['c']}" not in used]
    rows = [r for r in rows if not re.match(r"^(751|6938|132)\d\d$", r["c"])]
    return sorted(rows, key=lambda r: -(r.get("k") or 0))


def city_data(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    path = ROOT / "public" / "prix" / f"{row['d']}.json"
    if not path.exists():
        return None
    dep = load_json(path)
    c = dep["communes"].get(row["c"])
    if not c:
        return None
    near = [{"commune": dep["names"][x]["name"], "prix_m2_median": dep["names"][x].get("m2"), "lien": f"/prix-m2/{dep['names'][x]['slug']}"}
            for x in c.get("near", []) if x in dep["names"]]
    return {
        "commune": c["name"], "code_insee": c["code"], "departement": f"{dep['depName']} ({dep['dep']})", "population": c.get("pop"),
        # The medians, typical prices, prices by rooms and the number of sales cover the two most recent
        # years; only the per-year figures ("years") go back to the third one
        "periode_prix_medians_et_ventes": "-".join(str(y) for y in sorted(dep["years"])[-2:]),
        "annees_de_l_evolution": "-".join(str(y) for y in sorted(dep["years"])),
        "nombre_de_ventes": c["sales"],
        "appartements": c["kinds"].get("appartement"), "maisons": c["kinds"].get("maison"),
        "ecart_de_prix_selon_dpe_dans_le_departement_vs_classe_D_en_pct": dep.get("dpe"),
        "communes_voisines": near, "page_prix_m2": f"/prix-m2/{c['slug']}", "slug": c["slug"],
        "source": "DVF (Demandes de valeurs foncières, DGFiP), ventes de logements, prix médians",
    }


def department_candidates(used: set) -> List[Dict[str, Any]]:
    obs = load_json(ROOT / "src" / "data" / "observatoire.json")
    deps = [d for d in obs["departments"] if f"dep:{d['code']}" not in used]
    return sorted(deps, key=lambda d: -((d.get("maisons") or {}).get("sales", 0) + (d.get("appartements") or {}).get("sales", 0)))


def department_data(d: Dict[str, Any]) -> Dict[str, Any]:
    obs = load_json(ROOT / "src" / "data" / "observatoire.json")
    dep_slug = slugify(d["name"], 200) + "-" + d["code"].lower()
    return {
        "departement": d["name"], "code": d["code"], "periode": obs.get("period"),
        "methode": "Régression hédonique sur les ventes DVF rapprochées une à une du DPE du logement vendu ; écart de prix par rapport à un logement classé D comparable (emplacement, surface, époque, date de vente).",
        "maisons": d.get("maisons"), "appartements": d.get("appartements"),
        "france_entiere": obs.get("national"), "page_observatoire": f"/observatoire/{dep_slug}",
        "source": "Observatoire SPREA de la valeur verte, DVF (DGFiP) et DPE (ADEME)",
    }


def guide_candidates(used: set) -> List[Dict[str, Any]]:
    topics = load_json(ROOT / "content" / "topics.json")
    return [t for t in topics if f"guide:{t['key']}" not in used]


def build_plan(count: int, today: dt.date, existing: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The day's articles, in the MIX proportions scaled to `count`; a kind
    without candidates leaves its place to the towns (always plenty)."""
    scale = count / sum(MIX.values())
    want = {k: int(round(v * scale)) for k, v in MIX.items()}
    want["city"] += count - sum(want.values())
    plan: List[Dict[str, Any]] = [{"kind": "news", "n": i} for i in range(want["news"])]
    deps = department_candidates(used_keys(existing))[:want["department"]]
    plan += [{"kind": "department", "topic_key": f"dep:{d['code']}", "data": d} for d in deps]
    # One guide per category at most in a day, the least recent categories first
    last_cat: Dict[str, str] = {}
    for a in existing:
        if a.get("kind") == "guide":
            last_cat[a["category_slug"]] = max(last_cat.get(a["category_slug"], ""), a.get("date", ""))
    guides, cats = [], set()
    for t in sorted(guide_candidates(used_keys(existing)), key=lambda t: (last_cat.get(t["category"], ""), t.get("priority", 5))):
        if t["category"] in cats:
            continue
        guides.append(t)
        cats.add(t["category"])
        if len(guides) == want["guide"]:
            break
    plan += [{"kind": "guide", "topic_key": f"guide:{t['key']}", "topic": t} for t in guides]
    rows = city_candidates(used_keys(existing))
    plan += [{"kind": "city", "topic_key": f"city:{r['c']}", "row": r} for r in rows[:count - len(plan)]]
    # Spare towns, for the news that could not be found
    spare = [{"kind": "city", "topic_key": f"city:{r['c']}", "row": r, "spare": True} for r in rows[count - len(plan):][:want["news"]]]
    return plan[:count] + spare


# --- Main ---

def allowed_internal_factory(known_articles: set) -> Callable[[str], bool]:
    index = load_json(ROOT / "src" / "data" / "prix_index.json")
    cities = {r["s"] for r in index["communes"]}
    obs = load_json(ROOT / "src" / "data" / "observatoire.json")
    deps = {slugify(d["name"], 200) + "-" + d["code"].lower() for d in obs["departments"]}

    def ok(path: str) -> bool:
        path = path.rstrip("/") or "/"
        if path in ("/", "/prix-m2", "/observatoire", "/actualites"):
            return True
        m = re.match(r"^/(prix-m2|observatoire|actualites)/([a-z0-9-]+)$", path)
        if not m:
            return False
        return m.group(2) in {"prix-m2": cities, "observatoire": deps, "actualites": known_articles}[m.group(1)]
    return ok


PARIS = ZoneInfo("Europe/Paris")
# Order of the day's 5 articles, one every two or three hours
SLOTS = ["news", "city", "guide", "department", "city"]


def published_at(day: dt.date) -> str:
    now = dt.datetime.now(PARIS).replace(microsecond=0)
    if now.date() != day:
        now = dt.datetime.combine(day, dt.time(8, 0), PARIS)
    return now.isoformat()


def next_item(today: dt.date, kind: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The next article to write today (None once the day's slots are out)."""
    existing = load_existing()
    done = sum(1 for a in existing if a.get("date") == today.isoformat())
    if done >= len(SLOTS) and not kind:
        return None
    kind = kind or SLOTS[done]
    if kind == "news":
        recent = sorted(existing, key=lambda a: a.get("published") or a.get("date", ""), reverse=True)[:30]
        return {"kind": "news", "slot": done + 1, "titres_recents_a_ne_pas_repeter": [a["title"] for a in recent]}
    for item in plan_with_data(len(SLOTS), today):
        if item["kind"] == kind and (item.get("data") or item.get("topic")):
            return dict(item, slot=done + 1)
    return None


def save(article: Dict[str, Any], item: Dict[str, Any], today: dt.date, existing_slugs: set, allowed_internal, city=None) -> str:
    slug = base = slugify(article["title"])
    i = 2
    while slug in existing_slugs:
        slug = f"{base}-{i}"
        i += 1
    out = {
        "slug": slug, "title": article["title"].strip(), "description": article["description"].strip(),
        "category_slug": article["category_slug"], "date": today.isoformat(), "updated": today.isoformat(),
        "published": published_at(today),
        "html": markdown_to_html(article["body_markdown"], allowed_internal),
        "faq": [{"q": f["q"].strip(), "a": f["a"].strip()} for f in article.get("faq", [])][:6],
        "sources": [{"title": s["title"].strip() or s["url"], "url": s["url"]} for s in article.get("sources", [])],
        "city": city, "kind": item["kind"], "topic_key": item.get("topic_key") or f"news:{slug}",
        "keywords": article.get("keywords", [])[:10],
    }
    ARTICLES.mkdir(parents=True, exist_ok=True)
    (ARTICLES / f"{slug}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", "utf-8")
    existing_slugs.add(slug)
    return slug



def plan_with_data(count: int, today: dt.date) -> List[Dict[str, Any]]:
    """The plan, each item with what the writer needs (figures, links)."""
    existing = load_existing()
    out = []
    for item in build_plan(count, today, existing):
        if item.get("spare"):
            continue
        entry = {"kind": item["kind"], "topic_key": item.get("topic_key")}
        if item["kind"] == "city":
            entry["data"] = city_data(item["row"])
        elif item["kind"] == "department":
            entry["data"] = department_data(item["data"])
        elif item["kind"] == "guide":
            entry["topic"] = item["topic"]
        out.append(entry)
    return out


def read_draft(path: Path) -> Dict[str, Any]:
    text = path.read_text("utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, flags=re.S)
    if not m:
        raise ValueError("en-tête JSON entre deux lignes --- introuvable")
    article = json.loads(m.group(1))
    article["body_markdown"] = m.group(2).strip() + "\n"
    return article


def publish(paths: List[Path], today: dt.date, keep: bool = False) -> int:
    existing = load_existing()
    titles = {norm_title(a["title"]) for a in existing}
    slugs = {a["slug"] for a in existing}
    keys = used_keys(existing)
    # Articles published in the same batch can link to each other
    drafts = []
    for path in paths:
        try:
            drafts.append((path, read_draft(path)))
        except ValueError as e:
            log.error(f"{path.name} : {e}")
    future = {slugify(a["title"]) for _, a in drafts}
    allowed_internal = allowed_internal_factory(slugs | future)
    ok, bad = 0, 0
    for path, article in drafts:
        kind = article.get("kind", "")
        problems = [] if kind in MIN_WORDS else [f"type inconnu : {kind}"]
        if not problems:
            problems = validate(article, kind, None, titles)
        key = article.get("topic_key")
        if key and not key.startswith("news:") and key in keys:
            problems.append(f"sujet déjà traité : {key}")
        if problems:
            bad += 1
            log.error(f"{path.name} refusé : " + " ; ".join(problems))
            continue
        slug = save(article, {"kind": kind, "topic_key": key}, today, slugs, allowed_internal, article.get("city"))
        titles.add(norm_title(article["title"]))
        if key:
            keys.add(key)
        if not keep:
            path.unlink()
        ok += 1
        log.info(f"[{kind}] /actualites/{slug}")
    log.info(f"{ok} articles publiés, {bad} refusés")
    return 0 if not bad else 1


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan", help="the day's plan, as JSON")
    pl.add_argument("--count", type=int, default=len(SLOTS))
    pl.add_argument("--next", action="store_true", help="only the next article to write today")
    pl.add_argument("--kind", choices=list(MIN_WORDS), help="with --next: force the kind (e.g. city when no news is worth it)")
    pu = sub.add_parser("publish", help="check the drafts and publish them")
    pu.add_argument("drafts", nargs="+", type=Path)
    pu.add_argument("--keep", action="store_true", help="keep the draft files")
    for x in (pl, pu):
        x.add_argument("--date", help="YYYY-MM-DD (default: today, Paris time)")
    a = p.parse_args()
    today = dt.date.fromisoformat(a.date) if a.date else dt.datetime.now(PARIS).date()
    if a.cmd == "plan" and a.next:
        print(json.dumps(next_item(today, a.kind), ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "plan":
        print(json.dumps(plan_with_data(a.count, today), ensure_ascii=False, indent=1))
        return 0
    return publish(a.drafts, today, a.keep)


if __name__ == "__main__":
    sys.exit(main())
