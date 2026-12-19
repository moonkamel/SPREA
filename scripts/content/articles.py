"""Daily articles for sprea.app/actualites, written by Claude.

    python scripts/content/articles.py --count 10            # writes content/articles/*.json
    python scripts/content/articles.py --count 10 --plan     # prints the plan only, no API call

Each day mixes four kinds of articles, so that every page carries something
nobody else has, and points to the free estimator:
  - news (actualite): the week's French real-estate news, found with the web
    search tool; only the sources actually read can be cited;
  - town markets (prix-immobilier): one commune, from our DVF figures
    (public/prix/<dep>.json), with a worked valuation example;
  - green value (dpe-renovation): one department, from the observatory
    (src/data/observatoire.json);
  - guides (fiscalite, credit, vendre...): one topic of content/topics.json,
    with the current rules and amounts checked on the web, and worked examples.
Every article is validated (length, sources, links, no placeholder) before it
is saved; a failed one is skipped, never published half done.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import logging
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
ARTICLES = ROOT / "content" / "articles"
CATEGORIES = {c["slug"]: c["name"] for c in json.loads((ROOT / "content" / "categories.json").read_text("utf-8"))}
MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
WEB_SEARCH = {"type": "web_search_20260318", "name": "web_search", "max_uses": 6,
              "user_location": {"type": "approximate", "country": "FR", "timezone": "Europe/Paris"}}
# Default daily mix (10 articles)
MIX = {"news": 3, "city": 3, "department": 1, "guide": 3}
MIN_WORDS = {"news": 550, "city": 800, "department": 700, "guide": 900}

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
    if allowed_sources is not None:
        cited = [s.get("url", "") for s in article.get("sources", [])]
        if not cited:
            problems.append("aucune source citée")
        unknown = [u for u in cited if u not in allowed_sources]
        if unknown:
            problems.append(f"sources non consultées : {unknown[:3]}")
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
        "periode_ventes": f"{min(dep['years'])}-{max(dep['years'])}", "nombre_de_ventes": c["sales"],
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


# --- Claude ---

SYSTEM = """Tu es le rédacteur en chef de SPREA (sprea.app), site français d'estimation immobilière gratuite en ligne et d'actualité du marché immobilier. Tes lecteurs sont des particuliers qui possèdent, vendent, achètent ou louent un logement en France.

Ligne éditoriale :
- Exact avant tout. Chaque chiffre vient des données fournies ou de la documentation de recherche fournie, jamais de ta mémoire. Si une information manque, tu ne l'inventes pas : tu écris autour, ou tu l'omets. Pas de citation inventée, pas de témoignage fictif présenté comme réel.
- Utile et concret : au moins un « exemple chiffré » pas à pas (un cas type avec des montants réalistes, le calcul détaillé et le résultat), clairement présenté comme un exemple.
- Clair : phrases courtes, vocabulaire juste, un terme technique est expliqué la première fois. Pas de remplissage, pas de formules creuses (« dans un monde en constante évolution »), pas de superlatifs publicitaires.
- Structure : une introduction de 2 à 3 phrases qui donne la réponse ou l'essentiel tout de suite, puis 4 à 7 parties en intertitres « ## » (des « ### » si besoin), listes et tableaux markdown quand ils aident. Pas de titre « # » dans le corps.
- Liens internes : intègre naturellement 2 à 4 liens markdown vers les pages listées dans « Liens internes autorisés », dont au moins un vers l'estimation gratuite (lien « / »). Aucun autre lien interne. Aucun lien externe dans le corps : les sources sont listées à part.
- Prudence : pas de conseil juridique ou fiscal personnalisé ; quand la situation de chacun compte, recommande de vérifier auprès d'un notaire, d'un conseiller ou de l'administration.
- Le titre (50 à 90 caractères) contient la requête qu'un internaute taperait dans Google ; la description (130 à 160 caractères) donne envie de lire et résume la réponse.
- La FAQ : 3 à 5 questions que les internautes posent vraiment, réponses de 1 à 3 phrases, cohérentes avec l'article.
- Français de France, typographie française (espace avant « : ; ? ! », guillemets « »), montants en euros « 250 000 € »."""

ARTICLE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "description", "category_slug", "body_markdown", "faq", "sources", "keywords"],
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "category_slug": {"type": "string", "enum": list(CATEGORIES)},
        "body_markdown": {"type": "string"},
        "faq": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["q", "a"],
                                            "properties": {"q": {"type": "string"}, "a": {"type": "string"}}}},
        "sources": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["title", "url"],
                                                "properties": {"title": {"type": "string"}, "url": {"type": "string"}}}},
        "keywords": {"type": "array", "items": {"type": "string"}},
    },
}


class Writer:
    """The two calls: research (web search, plain text) and writing (structured output)."""

    def __init__(self):
        import anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(timeout=600, max_retries=2)
        self.cost = {"input": 0, "output": 0, "searches": 0}

    def _count(self, message) -> None:
        u = message.usage
        self.cost["input"] += (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        self.cost["output"] += u.output_tokens or 0
        stu = getattr(u, "server_tool_use", None)
        self.cost["searches"] += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0

    def research(self, prompt: str, max_uses: int = 6) -> Dict[str, Any]:
        """Web research; returns the text written by Claude and the sources it read."""
        messages: List[Dict[str, Any]] = [{"role": "user", "content": prompt}]
        sources: Dict[str, str] = {}
        text_parts: List[str] = []
        for _ in range(4):
            with self.client.beta.messages.stream(
                model=MODEL, max_tokens=16000, system=SYSTEM, messages=messages,
                tools=[{**WEB_SEARCH, "max_uses": max_uses}], output_config={"effort": "medium"},
                betas=[FALLBACK_BETA], fallbacks="default",
            ) as stream:
                message = stream.get_final_message()
            self._count(message)
            for block in message.content:
                if block.type == "web_search_tool_result" and isinstance(block.content, list):
                    for r in block.content:
                        if getattr(r, "url", None):
                            sources[r.url] = getattr(r, "title", "") or r.url
                elif block.type == "text":
                    text_parts.append(block.text)
            if message.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": message.content})
                continue
            if message.stop_reason == "refusal":
                raise RuntimeError("recherche refusée")
            break
        return {"text": "\n".join(text_parts).strip(), "sources": sources}

    def write(self, brief: str) -> Dict[str, Any]:
        with self.client.beta.messages.stream(
            model=MODEL, max_tokens=32000, system=SYSTEM,
            messages=[{"role": "user", "content": brief}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": ARTICLE_SCHEMA}},
            betas=[FALLBACK_BETA], fallbacks="default",
        ) as stream:
            message = stream.get_final_message()
        self._count(message)
        if message.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"rédaction interrompue ({message.stop_reason})")
        text = next((b.text for b in message.content if b.type == "text"), "")
        return json.loads(text)

    def dollars(self) -> float:
        # Claude Opus 5.5: $4 / $20 per million tokens; web search $10 per 1 000 searches
        return self.cost["input"] * 4e-6 + self.cost["output"] * 20e-6 + self.cost["searches"] * 0.01


def parse_json_block(text: str) -> Any:
    m = re.search(r"```(?:json)?\s*(\[.*?\]|\{.*?\})\s*```", text, flags=re.S) or re.search(r"(\[\s*\{.*\}\s*\])", text, flags=re.S)
    if not m:
        raise ValueError("pas de JSON dans la réponse")
    return json.loads(m.group(1))


# --- One article of each kind ---

def links_block(links: List[tuple]) -> str:
    return "\n".join(f"- {path} : {label}" for path, label in links)


def common_links(recent: List[Dict[str, Any]]) -> List[tuple]:
    links = [("/", "estimation immobilière gratuite en ligne"), ("/prix-m2", "prix du m² de toutes les communes"),
             ("/observatoire", "observatoire de la valeur verte (prix selon le DPE)")]
    links += [(f"/actualites/{a['slug']}", a["title"]) for a in recent[:12]]
    return links


def discover_news(writer: Writer, n: int, today: dt.date, recent_titles: List[str]) -> List[Dict[str, Any]]:
    prompt = f"""Nous sommes le {today.strftime('%d/%m/%Y')}. Cherche sur le web les actualités de l'immobilier en France publiées ces 7 derniers jours (marché et prix, taux et crédit immobilier, lois et décrets, fiscalité, DPE et rénovation, location, construction). Privilégie les sources de référence (service-public.fr, legifrance, economie.gouv.fr, impots.gouv.fr, notaires de France, Banque de France, INSEE, ANIL, ADEME, presse économique et nationale).

Choisis les {n} sujets les plus utiles pour un particulier, différents entre eux et différents de ces articles déjà publiés :
{chr(10).join('- ' + t for t in recent_titles[:60]) or '- (aucun)'}

Réponds uniquement par un bloc ```json contenant une liste de {n} objets :
{{"sujet": "...", "angle": "l'angle de l'article pour un particulier", "categorie": "une de {list(CATEGORIES)}", "faits": ["fait précis avec chiffres, dates, montants et qui l'annonce", "..."], "sources": ["url lue", "..."]}}
Les faits doivent venir des pages que tu as lues, avec leurs URL."""
    found = writer.research(prompt, max_uses=8)
    items = parse_json_block(found["text"])
    for it in items:
        it["sources"] = [u for u in it.get("sources", []) if u in found["sources"]]
        it["source_titles"] = {u: found["sources"][u] for u in it["sources"]}
    return [it for it in items if it.get("sources")][:n]


def brief_news(item: Dict[str, Any], today: dt.date, links: List[tuple]) -> str:
    return f"""Date du jour : {today.strftime('%d/%m/%Y')}.
Écris un article d'actualité immobilière (catégorie « {item.get('categorie', 'actualite')} », ou « actualite » si c'est avant tout une nouvelle du marché).

Sujet : {item['sujet']}
Angle : {item.get('angle', '')}
Faits vérifiés (seule base autorisée pour les chiffres et les dates) :
{chr(10).join('- ' + f for f in item.get('faits', []))}

Explique ce qui change concrètement pour un propriétaire, un vendeur, un acheteur ou un locataire, avec un exemple chiffré.
Dans « sources », reprends exactement ces URL (celles que tu utilises) avec un titre court :
{chr(10).join(f'- {u} ({t})' for u, t in item['source_titles'].items())}

Liens internes autorisés :
{links_block(links)}"""


def brief_city(data: Dict[str, Any], today: dt.date, links: List[tuple]) -> str:
    return f"""Date du jour : {today.strftime('%d/%m/%Y')}.
Écris l'analyse du marché immobilier de {data['commune']} (catégorie « prix-immobilier »), pour un habitant qui veut savoir combien vaut son logement ou ce qu'il peut acheter. Le titre contient « {data['commune']} » et une requête comme « prix immobilier », « prix m² » ou « estimation ».

Données (seule source autorisée pour les chiffres ; m2 = prix médian au m², q25/q75 = quartiles, n = nombre de ventes, surface et price = bien type, rooms = par nombre de pièces, years = par année) :
```json
{json.dumps(data, ensure_ascii=False)}
```

Attendu : le niveau des prix et ce qu'il signifie, l'évolution sur la période, les prix selon le nombre de pièces, la comparaison avec les communes voisines, l'effet de l'étiquette énergie (écart mesuré dans le département), et au moins deux exemples chiffrés d'estimation (par exemple un appartement de 3 pièces classé D et le même classé F), calcul détaillé. Rappelle qu'un prix médian n'est qu'un ordre de grandeur et que l'estimation en ligne part des ventes autour de l'adresse. Sources : liste vide (les données sont celles de SPREA, citées dans le texte).

Liens internes autorisés :
{links_block(links)}"""


def brief_department(data: Dict[str, Any], today: dt.date, links: List[tuple]) -> str:
    return f"""Date du jour : {today.strftime('%d/%m/%Y')}.
Écris un article (catégorie « dpe-renovation ») sur la valeur verte dans le département {data['departement']} ({data['code']}) : combien l'étiquette énergie (DPE) fait gagner ou perdre au prix d'un logement. Le titre contient le nom du département et « DPE ».

Données de l'observatoire (seule source autorisée pour les chiffres ; premium = écart de prix en % par rapport à la classe D, mix = répartition des ventes par classe en %, sales = nombre de ventes) :
```json
{json.dumps(data, ensure_ascii=False)}
```

Attendu : les écarts pour les maisons et les appartements, la comparaison avec la France entière, la part de passoires (F et G) parmi les ventes, ce que cela change pour un vendeur ou un acheteur, au moins deux exemples chiffrés (par exemple une maison de 250 000 € classée D : combien vaudrait-elle en G ? en B ?), et une explication simple de la méthode. Le calendrier de la loi Climat (interdictions de louer) peut être mentionné sans dates précises s'il n'est pas dans les données. Sources : liste vide.

Liens internes autorisés :
{links_block(links)}"""


def research_guide(writer: Writer, topic: Dict[str, Any], today: dt.date) -> Dict[str, Any]:
    prompt = f"""Nous sommes le {today.strftime('%d/%m/%Y')}. Prépare la documentation d'un guide pratique pour particuliers sur : « {topic['title']} ».
Points à couvrir : {topic.get('points', '')}
Cherche sur le web les règles, barèmes, taux, plafonds et montants EN VIGUEUR aujourd'hui en France (et les changements récents ou annoncés), sur des sources officielles en priorité (service-public.fr, impots.gouv.fr, legifrance.gouv.fr, economie.gouv.fr, anil.org, notaires.fr, banque-france.fr, france-renov.gouv.fr).
Rends une note structurée : chaque règle ou montant avec sa date d'effet et l'URL de la page où tu l'as lu. Signale ce qui est incertain ou en discussion."""
    return writer.research(prompt, max_uses=6)


def brief_guide(topic: Dict[str, Any], notes: Dict[str, Any], today: dt.date, links: List[tuple]) -> str:
    return f"""Date du jour : {today.strftime('%d/%m/%Y')}.
Écris un guide pratique (catégorie « {topic['category']} ») : « {topic['title']} ». Requête visée dans Google : « {topic.get('query', topic['title'])} ».
Points à couvrir : {topic.get('points', '')}

Documentation de recherche (seule base autorisée pour les règles, taux et montants) :
{notes['text']}

Attendu : la réponse claire dès l'introduction, les règles en vigueur, les erreurs à éviter, et au moins deux exemples chiffrés pas à pas (cas types différents). Dans « sources », reprends exactement les URL utilisées parmi celles-ci, avec un titre court :
{chr(10).join(f'- {u} ({t})' for u, t in notes['sources'].items())}

Liens internes autorisés :
{links_block(links)}"""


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


def save(article: Dict[str, Any], item: Dict[str, Any], today: dt.date, existing_slugs: set, allowed_internal, city=None) -> str:
    slug = base = slugify(article["title"])
    i = 2
    while slug in existing_slugs:
        slug = f"{base}-{i}"
        i += 1
    out = {
        "slug": slug, "title": article["title"].strip(), "description": article["description"].strip(),
        "category_slug": article["category_slug"], "date": today.isoformat(), "updated": today.isoformat(),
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


def run(count: int, plan_only: bool, today: dt.date) -> int:
    existing = load_existing()
    plan = build_plan(count, today, existing)
    if plan_only:
        for item in plan:
            if item.get("spare"):
                continue
            print(item["kind"], item.get("topic_key", ""), (item.get("row") or {}).get("n", "") or (item.get("topic") or {}).get("title", "") or (item.get("data") or {}).get("name", ""))
        return 0
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        log.error("ANTHROPIC_API_KEY manquante")
        return 1
    writer = Writer()
    recent = sorted(existing, key=lambda a: a.get("date", ""), reverse=True)
    titles = {norm_title(a["title"]) for a in existing}
    slugs = {a["slug"] for a in existing}
    allowed_internal = allowed_internal_factory(slugs)
    links = common_links(recent)
    written, failed = 0, 0

    news_items = [i for i in plan if i["kind"] == "news"]
    if news_items:
        try:
            news = discover_news(writer, len(news_items), today, [a["title"] for a in recent])
        except Exception as e:  # noqa: BLE001 - one failed step must not stop the day
            log.error(f"Recherche des actualités impossible : {e}")
            news = []
        for item, found in zip(news_items, news):
            item["found"] = found
    # A news item not found leaves its place to a spare town
    missing = sum(1 for i in news_items if "found" not in i)
    plan = [i for i in plan if not i.get("spare")] + [i for i in plan if i.get("spare")][:missing]

    for item in plan:
        kind = item["kind"]
        try:
            city = None
            if kind == "news":
                if "found" not in item:
                    continue
                brief, allowed = brief_news(item["found"], today, links), set(item["found"]["sources"])
            elif kind == "city":
                data = city_data(item["row"])
                if not data:
                    continue
                own = [("/", f"estimation immobilière gratuite à {data['commune']}"), (data["page_prix_m2"], f"prix du m² à {data['commune']}")]
                own += [(n["lien"], f"prix du m² à {n['commune']}") for n in data["communes_voisines"][:4]]
                brief, allowed = brief_city(data, today, own + links[1:]), None
                city = {"name": data["commune"], "insee": data["code_insee"], "slug": data["slug"]}
            elif kind == "department":
                data = department_data(item["data"])
                brief, allowed = brief_department(data, today, [(data["page_observatoire"], f"valeur verte {data['departement']}")] + links), None
            else:
                notes = research_guide(writer, item["topic"], today)
                if not notes["sources"]:
                    raise RuntimeError("aucune source trouvée")
                brief, allowed = brief_guide(item["topic"], notes, today, links), set(notes["sources"])
            article = writer.write(brief)
            if kind != "news" and allowed is None:
                article["sources"] = []
            problems = validate(article, kind, allowed, titles)
            if problems:
                # One more try, told what was wrong
                article = writer.write(brief + "\n\nUne première version a été refusée : " + " ; ".join(problems) + ". Corrige ces points.")
                if allowed is None:
                    article["sources"] = []
                problems = validate(article, kind, allowed, titles)
            if problems:
                raise RuntimeError(" ; ".join(problems))
            slug = save(article, item, today, slugs, allowed_internal, city)
            titles.add(norm_title(article["title"]))
            written += 1
            log.info(f"[{kind}] {slug}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            log.error(f"[{kind}] {item.get('topic_key', '')} non publié : {e}")
    log.info(f"{written} articles écrits, {failed} écartés · {writer.cost} · environ {writer.dollars():.2f} $")
    return 0 if written else 1


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--plan", action="store_true", help="print the plan, no API call")
    p.add_argument("--date", help="YYYY-MM-DD (default: today, Paris time)")
    a = p.parse_args()
    today = dt.date.fromisoformat(a.date) if a.date else dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date()
    return run(a.count, a.plan, today)


if __name__ == "__main__":
    sys.exit(main())
