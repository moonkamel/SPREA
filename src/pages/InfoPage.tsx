import { useEffect, useState, type MouseEvent } from 'react';
import { navigate } from '../router';
import { useSeo } from '../seo';
import { NotFound, PageShell, SiteHeader } from './site';

// Methodology and about pages: content/pages.json, with its figures filled in
// by scripts/seo/prerender.mjs into /pages/<name>.json
type Section = { title: string; paragraphs?: string[]; list?: string[] };
type Info = { path: string; title: string; seo_title: string; description: string; intro: string; sections: Section[] };

// Internal links of the HTML content go through the router
const followLink = (e: MouseEvent) => {
    const a = (e.target as HTMLElement).closest('a');
    const href = a?.getAttribute('href');
    if (!href?.startsWith('/') || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    navigate(href);
};

export default function InfoPage({ name }: { name: 'methodologie' | 'a-propos' }) {
    const [page, setPage] = useState<Info | null>(null);
    const [failed, setFailed] = useState(false);
    useEffect(() => {
        setPage(null); setFailed(false);
        fetch(`/pages/${name}.json`).then(r => (r.ok ? r.json() : Promise.reject())).then(setPage).catch(() => setFailed(true));
    }, [name]);
    useSeo({ title: page?.seo_title || 'SPREA', description: page?.description, path: `/${name}` });
    if (failed) return <NotFound />;
    if (!page) return <div className="min-h-screen bg-canvas"><SiteHeader /></div>;
    return (
        <PageShell>
            <article className="max-w-3xl mx-auto space-y-10" onClick={followLink}>
                <header className="border-b border-line pb-8">
                    <h1 className="text-4xl text-ink">{page.title}</h1>
                    <p className="mt-4 text-lg text-ink-soft leading-relaxed">{page.intro}</p>
                </header>
                {page.sections.map(s => (
                    <section key={s.title} className="space-y-3">
                        <h2 className="text-xl text-ink">{s.title}</h2>
                        <div className="article-body space-y-3 text-[15px] text-ink-soft leading-relaxed">
                            {s.paragraphs?.map(p => <p key={p} dangerouslySetInnerHTML={{ __html: p }} />)}
                            {s.list && <ul>{s.list.map(i => <li key={i} dangerouslySetInnerHTML={{ __html: i }} />)}</ul>}
                        </div>
                    </section>
                ))}
            </article>
        </PageShell>
    );
}
