import { useEffect, useState } from 'react';
import { Link } from '../router';

// Articles about a commune or a department, from /articles/index.json (written by scripts/seo/prerender.mjs)
type Summary = { slug: string; title: string; date: string; insee?: string; dep?: string };

export function RelatedArticles({ title, insee, dep }: { title: string; insee?: string; dep?: string }) {
    const [list, setList] = useState<Summary[]>([]);
    useEffect(() => {
        let live = true;
        setList([]);
        fetch('/articles/index.json').then(r => (r.ok ? r.json() : null)).then(d => {
            if (!live || !d) return;
            const all: Summary[] = d.articles;
            const mine = insee ? all.filter(a => a.insee === insee) : [];
            const near = dep ? all.filter(a => a.dep === dep && !mine.includes(a)) : [];
            setList([...mine, ...near].slice(0, 5));
        }).catch(() => {});
        return () => { live = false; };
    }, [insee, dep]);
    if (!list.length) return null;
    return (
        <section className="rounded-3xl border border-white/10 bg-panel/60 p-5 sm:p-6">
            <h2 className="text-xl text-ink">{title}</h2>
            <ul className="mt-3 space-y-2 text-[15px]">
                {list.map(a => (
                    <li key={a.slug}>
                        <Link to={`/actualites/${a.slug}`} className="text-brass-light hover:text-ink">{a.title}</Link>
                        <span className="text-faint text-sm"> · {new Date(a.date).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })}</span>
                    </li>
                ))}
            </ul>
        </section>
    );
}
