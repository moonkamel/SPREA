import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "content"))
import articles  # noqa: E402

TODAY = dt.date(2026, 12, 19)


def good_article(**over):
    body = "Introduction courte.\n\n" + "\n\n".join(
        f"## Partie {i}\n\n" + " ".join(["mot"] * 260) for i in range(4))
    a = {
        "title": "Prix immobilier à Toulouse : ce que valent les logements en 2026",
        "description": "Prix médian au m², évolution, prix par nombre de pièces et exemples chiffrés d'estimation à Toulouse, d'après les ventes réelles.",
        "category_slug": "prix-immobilier", "body_markdown": body,
        "faq": [{"q": "Quel est le prix du m² à Toulouse ?", "a": "Environ 3 500 € pour un appartement."}],
        "sources": [], "keywords": ["prix m2 toulouse"],
    }
    a.update(over)
    return a


def test_slugify():
    assert articles.slugify("Plus-value : l'abattement « 22 ans » à Évreux !") == "plus-value-l-abattement-22-ans-a-evreux"
    assert len(articles.slugify("mot " * 60)) <= 80


def test_markdown_is_escaped_and_links_filtered():
    ok = lambda p: p in ("/", "/prix-m2/lille-59350")  # noqa: E731
    out = articles.markdown_to_html(
        "Texte <script>alert(1)</script> & co [estimer](/) [lille](/prix-m2/lille-59350) [x](/prix-m2/inconnu-00000)"
        " [ext](https://www.service-public.fr) [js](javascript:alert(1)) [http](http://exemple.fr)\n\n# Titre", ok)
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert '<a href="/">estimer</a>' in out and '<a href="/prix-m2/lille-59350">lille</a>' in out
    assert "inconnu" not in out and "javascript" not in out and "http://exemple.fr" not in out
    assert 'href="https://www.service-public.fr" rel="noopener nofollow"' in out
    assert "<h1>" not in out and "<h2>Titre</h2>" in out
    assert "&amp; co" in out


def test_validate_accepts_a_good_article():
    assert articles.validate(good_article(), "city", None, set()) == []


def test_validate_rejects_short_placeholders_and_unread_sources():
    a = good_article(body_markdown="## Un\n\ntexte [à compléter]", sources=[{"title": "x", "url": "https://inventee.fr"}])
    problems = articles.validate(a, "news", {"https://lue.fr"}, set())
    assert any("trop court" in p for p in problems)
    assert any("motif interdit" in p for p in problems)
    assert any("sources non consultées" in p for p in problems)
    assert any("aucune source" in p for p in articles.validate(good_article(), "guide", {"https://lue.fr"}, set()))


def test_validate_rejects_a_title_already_published():
    a = good_article()
    assert "titre déjà publié" in articles.validate(a, "city", None, {articles.norm_title(a["title"])})


def test_plan_mixes_kinds_and_never_repeats_a_topic():
    kinds = [i["kind"] for i in articles.build_plan(5, TODAY, []) if not i.get("spare")]
    assert len(kinds) == 5
    assert kinds.count("news") == 1 and kinds.count("guide") == 1 and kinds.count("department") == 1 and kinds.count("city") == 2
    plan = articles.build_plan(10, TODAY, [])
    guides = [i["topic"]["category"] for i in plan if i["kind"] == "guide"]
    assert len(set(guides)) == len(guides)  # one guide per category in a day
    done = [{"topic_key": i["topic_key"], "kind": i["kind"], "category_slug": "x", "date": "2026-12-18"} for i in plan if i.get("topic_key")]
    again = articles.build_plan(10, TODAY, done)
    assert not {i.get("topic_key") for i in again} & {d["topic_key"] for d in done}


def test_city_and_department_data_come_from_the_site_files():
    row = articles.city_candidates(set())[0]
    data = articles.city_data(row)
    assert data["commune"] == row["n"] and data["page_prix_m2"] == f"/prix-m2/{row['s']}"
    dep = articles.department_data(articles.department_candidates(set())[0])
    assert dep["page_observatoire"].startswith("/observatoire/")
    ok = articles.allowed_internal_factory(set())
    assert ok(data["page_prix_m2"]) and ok(dep["page_observatoire"]) and ok("/") and not ok("/tarifs")


def test_topics_are_well_formed():
    topics = json.loads((articles.ROOT / "content" / "topics.json").read_text("utf-8"))
    assert len({t["key"] for t in topics}) == len(topics)
    assert all(t["category"] in articles.CATEGORIES for t in topics)


def test_save_writes_the_published_format(tmp_path, monkeypatch):
    monkeypatch.setattr(articles, "ARTICLES", tmp_path)
    slugs = {articles.slugify(good_article()["title"])}
    slug = articles.save(good_article(), {"kind": "city", "topic_key": "city:31555"}, TODAY, slugs, lambda p: True,
                         {"name": "Toulouse", "insee": "31555", "slug": "toulouse-31555"})
    assert slug.endswith("-2")  # the first slug was taken
    saved = json.loads((tmp_path / f"{slug}.json").read_text("utf-8"))
    assert saved["date"] == "2026-12-19" and saved["topic_key"] == "city:31555" and saved["html"].startswith("<p>")
    assert saved["city"]["insee"] == "31555"


def test_publish_checks_and_saves_a_draft(tmp_path, monkeypatch):
    out = tmp_path / "articles"
    monkeypatch.setattr(articles, "ARTICLES", out)
    a = good_article()
    head = {k: v for k, v in a.items() if k != "body_markdown"}
    head.update(kind="city", topic_key="city:31555", city={"name": "Toulouse", "insee": "31555", "slug": "toulouse-31555"})
    draft = tmp_path / "d.md"
    draft.write_text("---\n" + json.dumps(head, ensure_ascii=False) + "\n---\n" + a["body_markdown"], "utf-8")
    assert articles.publish([draft], TODAY) == 0
    assert not draft.exists()  # published drafts are removed
    saved = json.loads(next(out.glob("*.json")).read_text("utf-8"))
    assert saved["topic_key"] == "city:31555" and saved["city"]["slug"] == "toulouse-31555"
    # The same topic is refused the second time
    draft.write_text("---\n" + json.dumps(dict(head, title="Un autre titre pour Toulouse et ses prix"), ensure_ascii=False) + "\n---\n" + a["body_markdown"], "utf-8")
    assert articles.publish([draft], TODAY) == 1 and draft.exists()


def test_news_and_guides_need_sources():
    assert any("aucune source" in p for p in articles.validate(good_article(category_slug="actualite"), "news", None, set()))
    assert any("catégorie inconnue" in p for p in articles.validate(good_article(category_slug="x"), "city", None, set()))


def test_next_item_follows_the_day_slots(tmp_path, monkeypatch):
    monkeypatch.setattr(articles, "ARTICLES", tmp_path)
    first = articles.next_item(TODAY)
    assert first["kind"] == "news" and first["slot"] == 1
    for i in range(len(articles.SLOTS)):
        (tmp_path / f"a{i}.json").write_text(json.dumps({"slug": f"a{i}", "title": f"Titre {i}", "date": TODAY.isoformat(), "topic_key": f"news:{i}"}), "utf-8")
    assert len(articles.SLOTS) == 5
    assert articles.next_item(TODAY) is None  # the day's 5 are out
    assert articles.next_item(TODAY, "city")["kind"] == "city"
