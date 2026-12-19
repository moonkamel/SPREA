import { useEffect, useState } from 'react';
import { ArrowRight, CalendarDays, ExternalLink, Newspaper } from 'lucide-react';
import { NotFound, SiteFooter, SiteHeader } from './site';
import { Link, navigate } from '../router';
import { useSeo } from '../seo';
import { GlowButton } from '../views/home/fx';

// News and guides: /actualites, /actualites/categorie/<category>, /actualites/<slug>.
// Written daily by scripts/content/articles.py into content/articles/; the
// prerender publishes them as /articles/index.json and /articles/<slug>.json
// (and as static HTML pages for the crawlers).

export interface ArticleSummary {
    slug: string; title: string; description: string; category: string; category_slug: string; date: string;
}
interface Article extends ArticleSummary {
    updated: string; html: string; faq: { q: string; a: string }[]; sources: { title: string; url: string }[];
    city: { name: string; insee: string; slug: string } | null; related: ArticleSummary[];
}
interface Index { categories: { slug: string; name: string }[]; articles: ArticleSummary[] }

const day = (d: string) => new Date(d).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' });
const PAGE = 24;

function Card({ a }: { a: ArticleSummary }) {
    return (
        <Link to={`/actualites/${a.slug}`} className="group flex flex-col h-full rounded-3xl border border-white/10 bg-panel/60 p-5 sm:p-6 hover:border-brass/50 transition-colors">
            <span className="flex items-center justify-between gap-3 text-xs"><span className="text-brass">{a.category}</span><span className="text-faint">{day(a.date)}</span></span>
            <h2 className="mt-3 text-lg text-ink font-sans font-medium leading-snug group-hover:text-brass-light">{a.title}</h2>
            <p className="mt-2 text-sm text-muted leading-relaxed line-clamp-3">{a.description}</p>
        </Link>
    );
}

export default function ArticlesPage({ category }: { category?: string }) {
    const [index, setIndex] = useState<Index | null>(null);
    const [failed, setFailed] = useState(false);
    const [shown, setShown] = useState(PAGE);
    useEffect(() => {
        fetch('/articles/index.json').then(r => (r.ok ? r.json() : Promise.reject())).then(setIndex).catch(() => setFailed(true));
    }, []);
    useEffect(() => setShown(PAGE), [category]);
    const cat = category ? index?.categories.find(c => c.slug === category) : null;
    useSeo({
        title: cat ? `${cat.name} : actualité immobilière | SPREA` : 'Actualité immobilière : marché, prix, fiscalité, crédit | SPREA',
        description: cat
            ? `Tous les articles ${cat.name.toLowerCase()} de SPREA : chiffres des ventes réelles, exemples chiffrés et sources officielles.`
            : "L'actualité de l'immobilier chaque jour : prix et marché par ville, taux de crédit, fiscalité, DPE et rénovation, avec des exemples chiffrés et les ventes réelles DVF.",
        path: category ? `/actualites/categorie/${category}` : '/actualites',
    });
    if (category && index && !cat) return <NotFound />;
    const list = (index?.articles || []).filter(a => !category || a.category_slug === category);
    return (
        <div className="min-h-screen flex flex-col bg-canvas overflow-x-clip">
            <SiteHeader />
            <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-10 sm:py-14">
                <p className="inline-flex items-center gap-2 text-sm text-brass"><Newspaper size={16} /> Actualité immobilière</p>
                <h1 className="mt-3 text-[2rem] sm:text-5xl leading-[1.08] text-ink">{cat ? cat.name : "L'immobilier, chaque jour, chiffres à l'appui"}</h1>
                <p className="mt-3 max-w-2xl text-[15px] sm:text-base text-ink-soft/90">
                    Marché et prix ville par ville, crédit, fiscalité, DPE : des articles appuyés sur les ventes réelles (DVF) et les sources officielles, avec des exemples chiffrés.
                </p>
                {index && (
                    <nav className="mt-6 flex flex-wrap gap-2" aria-label="Catégories">
                        <Link to="/actualites" className={`rounded-full border px-3.5 py-1.5 text-sm transition-colors ${!category ? 'border-brass/60 text-brass-light' : 'border-white/10 text-muted hover:text-ink'}`}>Tout</Link>
                        {index.categories.map(c => (
                            <Link key={c.slug} to={`/actualites/categorie/${c.slug}`}
                                className={`rounded-full border px-3.5 py-1.5 text-sm transition-colors ${category === c.slug ? 'border-brass/60 text-brass-light' : 'border-white/10 text-muted hover:text-ink'}`}>{c.name}</Link>
                        ))}
                    </nav>
                )}
                {failed && <p className="mt-10 text-muted">Les articles n'ont pas pu être chargés. Réessayez dans un instant.</p>}
                {index && !list.length && <p className="mt-10 text-muted">Aucun article pour le moment.</p>}
                <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {list.slice(0, shown).map(a => <Card key={a.slug} a={a} />)}
                </div>
                {list.length > shown && (
                    <div className="mt-8 text-center">
                        <button type="button" onClick={() => setShown(s => s + PAGE)} className="rounded-xl border border-white/15 px-5 h-11 text-sm text-ink-soft hover:border-brass/50 hover:text-ink">Plus d'articles</button>
                    </div>
                )}
                <EstimateBox />
            </main>
            <SiteFooter />
        </div>
    );
}

function EstimateBox({ city }: { city?: Article['city'] }) {
    const to = city ? `/?commune=${encodeURIComponent(city.name)}&insee=${city.insee}` : '/';
    return (
        <div className="mt-12 flex flex-col sm:flex-row sm:items-center gap-4 rounded-3xl border border-brass/30 bg-gradient-to-r from-brass/[0.10] to-transparent p-5 sm:p-6">
            <p className="flex-1 text-ink">
                Combien vaut votre bien{city ? ` à ${city.name}` : ''}&nbsp;?{' '}
                <span className="text-muted">Estimation gratuite en 30 secondes, calculée sur les ventes réelles autour de chez vous.</span>
            </p>
            <GlowButton onClick={() => navigate(to)}>Estimer mon bien <ArrowRight size={16} /></GlowButton>
        </div>
    );
}

export function ArticlePage({ slug }: { slug: string }) {
    const [a, setA] = useState<Article | null>(null);
    const [failed, setFailed] = useState(false);
    useEffect(() => {
        setA(null); setFailed(false);
        fetch(`/articles/${slug}.json`).then(r => (r.ok ? r.json() : Promise.reject())).then(setA).catch(() => setFailed(true));
    }, [slug]);
    useSeo({
        title: a ? `${a.title} | SPREA` : 'Actualité immobilière | SPREA',
        description: a?.description,
        path: `/actualites/${slug}`,
    });
    if (failed) return <NotFound />;
    if (!a) return <div className="min-h-screen bg-canvas"><SiteHeader /></div>;
    return (
        <div className="min-h-screen flex flex-col bg-canvas overflow-x-clip">
            <SiteHeader />
            <main className="flex-1">
                <article className="max-w-3xl mx-auto px-4 sm:px-6 py-10 sm:py-14">
                    <nav className="text-xs text-faint flex flex-wrap gap-1.5" aria-label="Fil d'Ariane">
                        <Link to="/actualites" className="hover:text-ink">Actualités</Link><span>›</span>
                        <Link to={`/actualites/categorie/${a.category_slug}`} className="hover:text-ink">{a.category}</Link>
                    </nav>
                    <h1 className="mt-4 text-[2rem] sm:text-[2.75rem] leading-[1.1] text-ink">{a.title}</h1>
                    <p className="mt-4 flex items-center gap-2 text-sm text-faint"><CalendarDays size={15} /> Publié le {day(a.date)}{a.updated !== a.date ? ` · mis à jour le ${day(a.updated)}` : ''} · Rédaction SPREA</p>
                    <p className="mt-6 text-lg text-ink-soft leading-relaxed">{a.description}</p>
                    <div className="article-body mt-8" dangerouslySetInnerHTML={{ __html: a.html }} />
                    <EstimateBox city={a.city} />
                    {a.faq.length > 0 && (
                        <section className="mt-12">
                            <h2 className="text-2xl text-ink">Questions fréquentes</h2>
                            <div className="mt-4 space-y-5">
                                {a.faq.map(f => (
                                    <div key={f.q}>
                                        <h3 className="text-base text-ink font-sans font-medium">{f.q}</h3>
                                        <p className="mt-1.5 text-[15px] text-ink-soft leading-relaxed">{f.a}</p>
                                    </div>
                                ))}
                            </div>
                        </section>
                    )}
                    {a.sources.length > 0 && (
                        <section className="mt-12 rounded-2xl border border-white/10 bg-panel/40 p-5">
                            <h2 className="text-base text-ink font-sans font-medium">Sources</h2>
                            <ul className="mt-3 space-y-1.5 text-sm">
                                {a.sources.map(s => (
                                    <li key={s.url}><a href={s.url} target="_blank" rel="noopener nofollow" className="inline-flex items-center gap-1.5 text-muted hover:text-ink">{s.title} <ExternalLink size={12} /></a></li>
                                ))}
                            </ul>
                        </section>
                    )}
                    {a.city && (
                        <p className="mt-8 text-sm"><Link to={`/prix-m2/${a.city.slug}`} className="text-brass-light hover:text-ink">Prix du m² à {a.city.name} : évolution et prix par nombre de pièces →</Link></p>
                    )}
                </article>
                {a.related.length > 0 && (
                    <section className="max-w-6xl mx-auto px-4 sm:px-6 pb-16">
                        <h2 className="text-2xl text-ink">À lire aussi</h2>
                        <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{a.related.map(r => <Card key={r.slug} a={r} />)}</div>
                    </section>
                )}
            </main>
            <SiteFooter />
        </div>
    );
}
