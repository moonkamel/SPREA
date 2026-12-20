// Prerenders the public pages after `vite build`: one HTML file per page with
// its own title, description, canonical URL, social preview, structured data
// (JSON-LD) and a readable version of its content inside #root, replaced by
// the React app once loaded. Crawlers and link previews that do not run
// JavaScript get the real page; also writes the sitemaps (an index and one per
// section) and robots.txt.
//
// The observatory pages (one per department) come from
// src/data/observatoire.json, exported monthly with the green value.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const DIST = join(ROOT, 'dist');
const SITE = (process.env.PUBLIC_SITE_URL || 'https://sprea.app').replace(/\/$/, '');
const OG_IMAGE = `${SITE}/og.jpg`;

const template = readFileSync(join(DIST, 'index.html'), 'utf8');
// Shell of the other routes (tools, owner pages): no indexing, no static content
writeFileSync(join(DIST, 'app.html'), template.replace(/<!--seo-->[\s\S]*<!--\/seo-->/,
    '<title>SPREA</title>\n    <meta name="robots" content="noindex" />'));
const obs = JSON.parse(readFileSync(join(ROOT, 'src', 'data', 'observatoire.json'), 'utf8'));
const faq = JSON.parse(readFileSync(join(ROOT, 'src', 'data', 'estimation_faq.json'), 'utf8'));

// --- Helpers ---

const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const int = n => n.toLocaleString('fr-FR').replace(/\u202f/g, ' ');
const pct = v => (v == null ? '–' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %`);
const abs = v => pct(v).replace(/^[+−]/, '');
// Same rule as departmentSlug in src/seo.ts
const slug = (name, code) => `${name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')}-${code.toLowerCase()}`;
const LABELS = ['A', 'B', 'C', 'D', 'E', 'F', 'G'];
const period = p => (p && /^\d{4}T\d-\d{4}T\d$/.test(p) ? `${p.slice(0, 4)} à ${p.slice(7, 11)}` : p);

const ORG = {
    '@type': 'Organization', '@id': `${SITE}/#org`, name: 'SPREA', url: SITE, logo: `${SITE}/favicon.svg`,
};
const WEBSITE = {
    '@context': 'https://schema.org', '@type': 'WebSite', '@id': `${SITE}/#website`, name: 'SPREA', url: SITE, inLanguage: 'fr-FR', publisher: ORG,
    description: "Estimation immobilière gratuite en ligne, prix du m² de chaque commune et actualité du marché immobilier.",
};
const DATASET = (name, description, path, sales) => ({
    '@context': 'https://schema.org', '@type': 'Dataset', name, description, url: `${SITE}${path}`,
    creator: ORG, license: 'https://www.etalab.gouv.fr/licence-ouverte-open-licence/',
    isBasedOn: ['https://www.data.gouv.fr/fr/datasets/demandes-de-valeurs-foncieres-geolocalisees/', 'https://data.ademe.fr/datasets/dpe03existant'],
    temporalCoverage: obs.period ? `${obs.period.slice(0, 4)}/${obs.period.slice(7, 11)}` : undefined,
    spatialCoverage: 'France', dateModified: obs.updated, variableMeasured: 'Écart de prix au m² selon la classe DPE',
    measurementTechnique: `Régression hédonique sur ${int(sales)} ventes DVF rapprochées de leur DPE`,
});
const BREADCRUMB = items => ({
    '@context': 'https://schema.org', '@type': 'BreadcrumbList',
    itemListElement: items.map(([name, path], i) => ({ '@type': 'ListItem', position: i + 1, name, item: `${SITE}${path}` })),
});

const page = ({ path, title, description, body = '', jsonld = [], noindex = false, type = 'website', extraHead = [] }) => {
    const url = `${SITE}${path}`;
    const head = [
        `<title>${esc(title)}</title>`,
        description && `<meta name="description" content="${esc(description)}" />`,
        `<link rel="canonical" href="${esc(url)}" />`,
        `<meta name="robots" content="${noindex ? 'noindex, nofollow' : 'index, follow'}" />`,
        '<meta property="og:site_name" content="SPREA" />',
        `<meta property="og:type" content="${type}" />`,
        '<meta property="og:locale" content="fr_FR" />',
        `<meta property="og:title" content="${esc(title)}" />`,
        description && `<meta property="og:description" content="${esc(description)}" />`,
        `<meta property="og:url" content="${esc(url)}" />`,
        `<meta property="og:image" content="${OG_IMAGE}" />`,
        '<meta property="og:image:width" content="1200" />',
        '<meta property="og:image:height" content="630" />',
        '<meta name="twitter:card" content="summary_large_image" />',
        ...extraHead,
        ...jsonld.map(j => `<script type="application/ld+json">${JSON.stringify(j).replace(/</g, '\\u003c')}</script>`),
    ].filter(Boolean).join('\n    ');
    let html = template.replace(/<!--seo-->[\s\S]*<!--\/seo-->/, head);
    if (body) {
        html = html.replace('<div id="root"></div>',
            `<div id="root"><div style="max-width:60rem;margin:0 auto;padding:3rem 1.25rem;color:#E8E6E1;font-family:system-ui,sans-serif;line-height:1.6">${body}\n${footer}</div></div>`);
    }
    const file = path === '/' ? join(DIST, 'index.html') : join(DIST, path.slice(1), 'index.html');
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, html);
    return path;
};

const nav = `<nav><a href="/">Estimation immobilière gratuite</a> · <a href="/prix-m2">Prix m² par commune</a> · <a href="/actualites">Actualité immobilière</a> · <a href="/observatoire">Observatoire de la valeur verte</a></nav>`;
const ul = items => `<ul>${items.map(i => `<li>${i}</li>`).join('')}</ul>`;
const footer = `<footer><p><a href="/methodologie">Méthodologie</a> · <a href="/a-propos">À propos</a> · <a href="/mentions-legales">Mentions légales</a> · <a href="/confidentialite">Confidentialité</a></p></footer>`;

// --- Pages ---

const pages = [];
// Last change of each page, for the sitemap (default: the observatory update)
const lastmod = {};

// --- Articles (content/articles/*.json, written by scripts/content/articles.py) ---

const CATEGORIES = JSON.parse(readFileSync(join(ROOT, 'content', 'categories.json'), 'utf8'));
const catName = slugc => CATEGORIES.find(c => c.slug === slugc)?.name || 'Actualité';
const ARTICLES_DIR = join(ROOT, 'content', 'articles');
const KIND_ORDER = { news: 0, guide: 1, department: 2, city: 3 };
const articles = (existsSync(ARTICLES_DIR) ? readdirSync(ARTICLES_DIR).filter(f => f.endsWith('.json')) : [])
    .map(f => JSON.parse(readFileSync(join(ARTICLES_DIR, f), 'utf8')))
    .filter(a => a.slug && a.title && a.html && a.date)
    .map(a => ({ ...a, updated: a.updated || a.date, category: catName(a.category_slug), faq: a.faq || [], sources: a.sources || [], city: a.city || null }))
    .map(a => ({ ...a, minutes: Math.max(2, Math.round(a.html.replace(/<[^>]+>/g, ' ').split(/\s+/).filter(Boolean).length / 220)) }))
    // Newest first; within a day, the news first, then guides, departments and towns
    .sort((a, b) => b.date.localeCompare(a.date) || (b.published || '').localeCompare(a.published || '') || (KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9) || a.slug.localeCompare(b.slug));
// Department of an article: the one it is about, else the one of its town
const depOf = a => (a.topic_key?.startsWith('dep:') ? a.topic_key.slice(4)
    : a.city?.insee ? a.city.insee.slice(0, a.city.insee.startsWith('97') ? 3 : 2) : undefined);
const summary = a => ({ slug: a.slug, title: a.title, description: a.description, category: a.category, category_slug: a.category_slug, date: a.date, published: a.published, kind: a.kind, minutes: a.minutes, insee: a.city?.insee, dep: depOf(a) });
const dayFr = d => new Date(d).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
const articleLinks = list => ul(list.map(a => `<a href="/actualites/${a.slug}">${esc(a.title)}</a> (${dayFr(a.date)})`));
const depArticles = {};
for (const a of articles) { const d = depOf(a); if (d) (depArticles[d] ||= []).push(a); }
// Articles about a town first, then the others of its department
const relatedTo = (insee, dep) => {
    const mine = insee ? articles.filter(a => a.city?.insee === insee) : [];
    return [...mine, ...(depArticles[dep] || []).filter(a => !mine.includes(a))].slice(0, 5);
};
const updatedLine = (d, what) => `<p>${what} mis à jour le ${dayFr(d)}. <a href="/methodologie">Méthodologie</a>.</p>`;

// --- Home page: the estimator ---

const TOP_CITIES = [['Paris', 'paris-75056'], ['Marseille', 'marseille-13055'], ['Toulouse', 'toulouse-31555'], ['Nice', 'nice-06088'],
    ['Lyon', 'lyon-69123'], ['Nantes', 'nantes-44109'], ['Montpellier', 'montpellier-34172'], ['Bordeaux', 'bordeaux-33063'],
    ['Lille', 'lille-59350'], ['Rennes', 'rennes-35238'], ['Toulon', 'toulon-83137'], ['Dijon', 'dijon-21231'],
    ['Saint-Étienne', 'saint-etienne-42218'], ['Brest', 'brest-29019'], ['Grenoble', 'grenoble-38185'], ['Reims', 'reims-51454'],
    ['Le Havre', 'le-havre-76351'], ['Angers', 'angers-49007'], ['Nîmes', 'nimes-30189'], ['Rouen', 'rouen-76540']];

pages.push(page({
    path: '/',
    title: 'Estimation immobilière gratuite en ligne : prix de votre maison ou appartement | SPREA',
    description: "Estimez gratuitement votre maison ou votre appartement en 30 secondes : prix calculé sur les ventes réelles autour de chez vous (DVF), ajusté de l'étiquette énergie. Sans inscription.",
    jsonld: [
        WEBSITE,
        {
            '@context': 'https://schema.org', '@type': 'WebApplication', name: 'Estimation immobilière gratuite SPREA',
            url: `${SITE}/`, applicationCategory: 'FinanceApplication', operatingSystem: 'Web', publisher: ORG,
            offers: { '@type': 'Offer', price: '0', priceCurrency: 'EUR' },
            description: "Estimation en ligne d'une maison ou d'un appartement à partir des ventes DVF comparables et de l'étiquette énergie.",
        },
        { '@context': 'https://schema.org', '@type': 'FAQPage', mainEntity: faq.map(f => ({ '@type': 'Question', name: f.q, acceptedAnswer: { '@type': 'Answer', text: f.a } })) },
    ],
    body: `${nav}
<h1>Estimation immobilière gratuite : combien vaut votre bien ?</h1>
<p>Estimez votre maison ou votre appartement en ligne, immédiatement et sans inscription. Le prix est calculé sur les ventes réelles enregistrées autour de votre adresse (DVF, DGFiP), pour des biens de même type et de surface comparable, puis ajusté de l'étiquette énergie, de l'état, de l'étage et des atouts du bien.</p>
<h2>Comment fonctionne l'estimation</h2>
${ul([
        "<strong>Les ventes réelles</strong> : les prix de vente enregistrés chez les notaires (DVF) autour de votre adresse, actualisés au dernier trimestre connu.",
        `<strong>L'étiquette énergie</strong> : l'écart de prix entre classes DPE, mesuré sur ${int(obs.total_sales)} ventes rapprochées de leur DPE.`,
        "<strong>Vos atouts</strong> : état, étage, balcon, terrasse, parking, chacun affiché avec son poids.",
    ])}
<h2>Questions fréquentes</h2>
${faq.map(f => `<h3>${esc(f.q)}</h3><p>${esc(f.a)}</p>`).join('\n')}
${articles.length ? `<h2>L'actualité immobilière</h2>${articleLinks(articles.slice(0, 6))}<p><a href="/actualites">Tous les articles</a></p>` : ''}
<h2>Prix immobilier et estimation dans les grandes villes</h2>
${ul(TOP_CITIES.map(([n, sl]) => `<a href="/prix-m2/${sl}">Prix m² ${esc(n)}</a>`))}
<p><a href="/prix-m2">Toutes les communes de France</a></p>`,
}));

// Observatory
const nat = obs.national;
const deps = obs.departments;
const totalSales = d => (d.maisons?.sales || 0) + (d.appartements?.sales || 0);
const table = series => `<table><thead><tr><th>Classe DPE</th>${series.map(([n]) => `<th>${n}</th>`).join('')}</tr></thead><tbody>${
    LABELS.map(c => `<tr><td>${c}</td>${series.map(([, s]) => `<td>${s ? pct(s.premium[c]) : '–'}</td>`).join('')}</tr>`).join('')}</tbody></table>`;

pages.push(page({
    path: '/observatoire',
    title: 'Observatoire de la valeur verte : prix des logements selon le DPE · SPREA',
    description: "Combien vaut un logement selon son DPE ? Écarts de prix entre classes énergétiques mesurés sur plus d'un million de ventes réelles, en France et par département.",
    jsonld: [DATASET('Observatoire de la valeur verte', 'Écarts de prix des logements entre classes DPE, en France et par département, mesurés sur les ventes DVF rapprochées de leur DPE.', '/observatoire', obs.total_sales),
        BREADCRUMB([['SPREA', '/'], ['Observatoire de la valeur verte', '/observatoire']])],
    body: `${nav}
<h1>Combien le DPE pèse-t-il sur le prix d'un logement ?</h1>
<p>Écarts de prix entre classes énergétiques, mesurés sur ${int(obs.total_sales)} ventes réelles rapprochées une à une du DPE du logement vendu (${period(obs.period)}). En France, une maison classée G se vend ${abs(nat.maisons?.premium.G)} moins cher qu'une maison classée D comparable, un appartement classé G ${abs(nat.appartements?.premium.G)} moins cher.</p>
${table([['Maisons', nat.maisons], ['Appartements', nat.appartements]])}
${updatedLine(obs.updated, 'Observatoire')}
<h2>Par département</h2>
${ul(deps.map(d => `<a href="/observatoire/${slug(d.name, d.code)}">Valeur verte ${esc(d.name)} (${d.code})</a> : maison G ${pct(d.maisons?.premium.G)}, appartement G ${pct(d.appartements?.premium.G)}`))}`,
}));

for (const [i, d] of deps.entries()) {
    const path = `/observatoire/${slug(d.name, d.code)}`;
    const where = d.name === 'Paris' ? 'à Paris' : `dans le département ${d.name} (${d.code})`;
    const parts = [];
    if (d.maisons) {
        const gap = d.maisons.premium.G - (nat.maisons?.premium.G ?? d.maisons.premium.G);
        parts.push(`Dans le département ${d.name === 'Paris' ? 'de Paris' : `${d.name} (${d.code})`}, une maison classée G se vend ${abs(d.maisons.premium.G)} moins cher qu'une maison classée D comparable`
            + (Math.abs(gap) >= 1 ? `, soit ${Math.abs(gap).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} points ${gap < 0 ? 'de plus' : 'de moins'} qu'en moyenne en France.` : ', comme en moyenne en France.'));
    }
    if (d.appartements) parts.push(`Pour un appartement, l'écart entre G et D atteint ${abs(d.appartements.premium.G)}.`);
    const summary = parts.join(' ');
    const poor = d.maisons ? Math.round((d.maisons.mix.F || 0) + (d.maisons.mix.G || 0)) : null;
    const prev = deps[i - 1], next = deps[i + 1];
    pages.push(page({
        path,
        title: `Valeur verte ${d.name} (${d.code}) : prix selon le DPE · SPREA`,
        description: `${summary} Calculé sur ${int(totalSales(d))} ventes réelles rapprochées de leur DPE.`,
        jsonld: [DATASET(`Valeur verte ${d.name} (${d.code})`, `Écarts de prix des logements entre classes DPE ${where}.`, path, totalSales(d)),
            BREADCRUMB([['SPREA', '/'], ['Observatoire de la valeur verte', '/observatoire'], [d.name, path]])],
        body: `${nav}
<p><a href="/observatoire">Observatoire de la valeur verte</a> › ${esc(d.name)}</p>
<h1>Valeur verte ${esc(where)}</h1>
<p>${esc(summary)}</p>
<p>Écart de prix par rapport à un logement classé D, à emplacement, surface, époque de construction et date de vente comparables, mesuré sur ${int(totalSales(d))} ventes (${period(obs.period)}).</p>
${table([['Maisons', d.maisons], ['Appartements', d.appartements]])}
${poor != null ? `<p>${poor} % des maisons vendues ${esc(where)} étaient classées F ou G.</p>` : ''}
<h2>Combien vaut votre logement ${esc(where)} ?</h2>
<p>L'estimation gratuite de SPREA part des ventes comparables autour de votre adresse et applique l'écart de prix mesuré pour votre étiquette énergie. <a href="/">Estimer mon bien gratuitement</a>.</p>
${(depArticles[d.code] || []).length ? `<h2>Actualité immobilière : ${esc(d.name)}</h2>${articleLinks(relatedTo(null, d.code))}` : ''}
${updatedLine(obs.updated, 'Observatoire')}
<p>${prev ? `<a href="/observatoire/${slug(prev.name, prev.code)}">← ${esc(prev.name)}</a>` : ''} ${next ? `<a href="/observatoire/${slug(next.name, next.code)}">${esc(next.name)} →</a>` : ''}</p>`,
    }));
}

// --- Price per m2 of each commune (scripts/seo/city_prices.py) ---

const obsDeps = new Set(deps.map(d => d.code));
const prixIndex = JSON.parse(readFileSync(join(ROOT, 'src', 'data', 'prix_index.json'), 'utf8'));
const euro = n => `${int(Math.round(n))} €`;
const thisYear = new Date().getFullYear();
if (prixIndex.communes.length) {
    const byDep = {};
    for (const r of prixIndex.communes) (byDep[r.d] ||= []).push(r);
    pages.push(page({
        path: '/prix-m2',
        title: 'Prix du m² par commune : prix immobilier de toutes les villes de France | SPREA',
        description: `Prix au m² des maisons et des appartements dans ${int(prixIndex.communes.length)} communes de France, calculé sur les ventes réelles (DVF) : prix médian, évolution, prix par nombre de pièces.`,
        jsonld: [BREADCRUMB([['SPREA', '/'], ['Prix m² par commune', '/prix-m2']])],
        body: `${nav}
<h1>Prix du m² par commune</h1>
<p>Le prix médian au m² des maisons et des appartements dans ${int(prixIndex.communes.length)} communes de France, calculé sur les ventes réelles enregistrées par l'administration fiscale (DVF).</p>
${Object.keys(byDep).sort().map(d => `<h2>${esc(prixIndex.deps[d] || d)} (${d})</h2>${ul(byDep[d].map(r => `<a href="/prix-m2/${r.s}">Prix m² ${esc(r.n)}</a>`))}`).join('\n')}`,
    }));
    for (const dep of Object.keys(byDep)) {
        const file = join(ROOT, 'public', 'prix', `${dep}.json`);
        let data;
        try { data = JSON.parse(readFileSync(file, 'utf8')); } catch { continue; }
        const period = `${data.years[1] ?? data.years[0]}-${data.years[0]}`;
        for (const c of Object.values(data.communes)) {
            const apt = c.kinds.appartement, house = c.kinds.maison;
            const path = `/prix-m2/${c.slug}`;
            const parent = c.parent ? data.names[c.parent] : null;
            const head = [apt && `appartements ${euro(apt.m2)}`, house && `maisons ${euro(house.m2)}`].filter(Boolean).join(', ');
            const evo = f => {
                const ys = Object.keys(f.years).sort();
                if (ys.length < 2) return '';
                const a = f.years[ys[0]].m2, b = f.years[ys[ys.length - 1]].m2, pctv = ((b - a) / a) * 100;
                return ` Entre ${ys[0]} et ${ys[ys.length - 1]}, le prix médian au m² est passé de ${euro(a)} à ${euro(b)} (${pctv > 0 ? '+' : ''}${pctv.toLocaleString('fr-FR', { maximumFractionDigits: 1 })} %).`;
            };
            const kindText = (f, what) => f ? `<p><strong>${what}</strong> : ${euro(f.m2)} le m² en prix médian, la moitié des ventes entre ${euro(f.q25)} et ${euro(f.q75)} le m², sur ${int(f.n)} ventes. Bien type : ${f.surface} m² vendu ${euro(f.price)}.${evo(f)}</p>` : '';
            const rooms = f => f && Object.keys(f.rooms).length ? ul(Object.entries(f.rooms).map(([r, v]) => `${r === '5' ? '5 pièces et plus' : `${r} pièce${r === '1' ? '' : 's'}`} : ${euro(v.price)} (${v.surface} m², ${euro(v.m2)}/m²)`)) : '';
            const faq = [
                [`Quel est le prix du m² à ${c.name} ?`, `D'après ${int(c.sales)} ventes réelles (${period}), le prix médian au m² à ${c.name} est de ${head}.`],
                apt && [`Combien coûte un appartement à ${c.name} ?`, `Un appartement type de ${apt.surface} m² s'y vend autour de ${euro(apt.price)}.`],
                house && [`Combien coûte une maison à ${c.name} ?`, `Une maison type de ${house.surface} m² s'y vend autour de ${euro(house.price)}.`],
                [`Comment estimer mon bien à ${c.name} ?`, `L'estimation gratuite de SPREA part des ventes comparables autour de votre adresse et tient compte de l'étiquette énergie, de l'état, de l'étage et des atouts du bien.`],
            ].filter(Boolean);
            // Same text as estimateExample in src/pages/CityPrice.tsx
            const main = apt || house;
            const dpeK = data.dpe?.[apt ? 'appartement' : 'maison'];
            let example = '';
            if (main) {
                const base = Math.round((main.m2 * main.surface) / 1000) * 1000;
                example = `À ${c.name}, ${apt ? `un appartement de ${main.surface} m²` : `une maison de ${main.surface} m²`} classé D se vend autour de ${euro(base)} : ${main.surface} m² au prix médian de ${euro(main.m2)} le m².`;
                if (dpeK && dpeK.F != null && dpeK.B != null) {
                    const at = q => euro(Math.round((base * (1 + q / 100)) / 1000) * 1000);
                    const sg = q => `${q > 0 ? '+' : ''}${q.toLocaleString('fr-FR')} %`;
                    example += ` Classé F, le même bien vaudrait environ ${at(dpeK.F)} (${sg(dpeK.F)}) ; classé B, environ ${at(dpeK.B)} (${sg(dpeK.B)}), d'après l'écart de prix mesuré dans le département.`;
                }
            }
            const near = c.near.filter(x => data.names[x]).map(x => `<a href="/prix-m2/${data.names[x].slug}">Prix m² ${esc(data.names[x].name)}</a>`);
            const kids = (c.children || []).filter(x => data.names[x]).map(x => `<a href="/prix-m2/${data.names[x].slug}">Prix m² ${esc(data.names[x].name)}</a>`);
            lastmod[path] = data.updated;
            pages.push(page({
                path,
                title: `Prix m² ${c.name} ${thisYear} : prix immobilier et estimation gratuite | SPREA`,
                description: `Prix au m² à ${c.name} (${c.dep}) : ${head} le m², d'après ${int(c.sales)} ventes réelles (DVF ${period}). Évolution, prix par nombre de pièces et estimation gratuite.`,
                jsonld: [
                    BREADCRUMB([['SPREA', '/'], ['Prix m² par commune', '/prix-m2'], ...(parent ? [[parent.name, `/prix-m2/${parent.slug}`]] : []), [c.name, path]]),
                    { '@context': 'https://schema.org', '@type': 'FAQPage', mainEntity: faq.map(([q, a]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: a } })) },
                ],
                body: `${nav}
<p><a href="/prix-m2">Prix m² par commune</a> › ${esc(data.depName)} (${c.dep})${parent ? ` › <a href="/prix-m2/${parent.slug}">${esc(parent.name)}</a>` : ''}</p>
<h1>Prix m² à ${esc(c.name)}</h1>
<p>Prix médian au m² des ventes réellement enregistrées à ${esc(c.name)} (${period}), d'après la base DVF de la DGFiP : ${int(c.sales)} ventes de maisons et d'appartements.</p>
${kindText(apt, 'Appartements')}${kindText(house, 'Maisons')}
${apt && Object.keys(apt.rooms).length ? `<h2>Prix d'un appartement selon le nombre de pièces</h2>${rooms(apt)}` : ''}
${house && Object.keys(house.rooms).length ? `<h2>Prix d'une maison selon le nombre de pièces</h2>${rooms(house)}` : ''}
${example ? `<h2>Estimation immobilière à ${esc(c.name)} : un exemple chiffré</h2><p>${esc(example)}</p>` : ''}
<p><a href="/?commune=${encodeURIComponent(c.name)}&amp;insee=${c.code}">Estimer gratuitement mon bien à ${esc(c.name)}</a></p>
${obsDeps.has(c.dep) ? `<p><a href="/observatoire/${slug(data.depName, c.dep)}">Valeur verte dans le département ${esc(data.depName)} : l'écart de prix selon le DPE</a></p>` : ''}
${relatedTo(c.code, c.dep).length ? `<h2>Actualité immobilière à ${esc(c.name)} et dans le département</h2>${articleLinks(relatedTo(c.code, c.dep))}` : ''}
${kids.length ? `<h2>Prix m² par arrondissement de ${esc(c.name)}</h2>${ul(kids)}` : ''}
${near.length ? `<h2>${parent ? `Autres arrondissements de ${esc(parent.name)}` : `Prix m² autour de ${esc(c.name)}`}</h2>${ul(near)}` : ''}
<h2>Questions fréquentes</h2>
${faq.map(([q, a]) => `<h3>${esc(q)}</h3><p>${esc(a)}</p>`).join('\n')}
${updatedLine(data.updated, 'Prix')}`,
            }));
        }
    }
}

// --- Methodology and about pages (content/pages.json, also read by the app from /pages/<name>.json) ---

const LEGAL_TS = readFileSync(join(ROOT, 'src', 'legal.ts'), 'utf8');
const legal = key => LEGAL_TS.match(new RegExp(`\\b${key}: '([^']*)'`))?.[1] || '';
const fill = text => text.replace(/\{(\w+)\}/g, (m, k) => ({
    sales: int(obs.total_sales), period: period(obs.period), obsUpdated: dayFr(obs.updated),
    communes: int(prixIndex.communes.length), years: [...prixIndex.years].sort().slice(-2).join(' et '), prixUpdated: dayFr(prixIndex.updated),
    publisher: `${legal('companyName')} (${legal('legalForm')})`, director: legal('publicationDirector'),
    email: `<a href="mailto:${legal('email')}">${legal('email')}</a>`,
})[k] ?? m);
const INFO = JSON.parse(readFileSync(join(ROOT, 'content', 'pages.json'), 'utf8'));
mkdirSync(join(DIST, 'pages'), { recursive: true });
for (const [name, p] of Object.entries(INFO)) {
    if (name.startsWith('_')) continue;
    const info = {
        ...p, intro: fill(p.intro), description: fill(p.description),
        sections: p.sections.map(x => ({ title: x.title, ...(x.paragraphs ? { paragraphs: x.paragraphs.map(fill) } : {}), ...(x.list ? { list: x.list.map(fill) } : {}) })),
    };
    if (JSON.stringify(info).match(/\{\w+\}/)) throw new Error(`${name}: unfilled placeholder`);
    writeFileSync(join(DIST, 'pages', `${name}.json`), JSON.stringify(info));
    const about = name === 'a-propos';
    pages.push(page({
        path: p.path,
        title: info.seo_title,
        description: info.description,
        jsonld: [
            about ? {
                '@context': 'https://schema.org', '@type': 'AboutPage', url: `${SITE}${p.path}`, name: info.title,
                mainEntity: { ...ORG, email: legal('email'), address: { '@type': 'PostalAddress', addressLocality: 'Lille', addressCountry: 'FR' },
                    founder: { '@type': 'Person', name: legal('publicationDirector') } },
            } : { '@context': 'https://schema.org', '@type': 'WebPage', url: `${SITE}${p.path}`, name: info.title, publisher: ORG, dateModified: obs.updated },
            BREADCRUMB([['SPREA', '/'], [info.title, p.path]]),
        ],
        body: `${nav}
<h1>${esc(info.title)}</h1>
<p>${esc(info.intro)}</p>
${info.sections.map(x => `<h2>${esc(x.title)}</h2>${(x.paragraphs || []).map(t => `<p>${t}</p>`).join('')}${x.list ? ul(x.list) : ''}`).join('\n')}`,
    }));
    lastmod[p.path] = [obs.updated, prixIndex.updated].sort().pop();
}

// Legal pages: metadata only, the app renders the content
pages.push(page({ path: '/cgv', title: 'Conditions générales de vente · SPREA' }));
pages.push(page({ path: '/mentions-legales', title: 'Mentions légales · SPREA' }));
pages.push(page({ path: '/confidentialite', title: 'Politique de confidentialité · SPREA' }));

// --- Articles: list, categories, one page each, JSON for the app, RSS ---

const ARTICLES_OUT = join(DIST, 'articles');
mkdirSync(ARTICLES_OUT, { recursive: true });
const usedCategories = CATEGORIES.filter(c => articles.some(a => a.category_slug === c.slug));
writeFileSync(join(ARTICLES_OUT, 'index.json'), JSON.stringify({ categories: usedCategories, articles: articles.map(summary) }));
const listBody = (h1, list) => `${nav}
<h1>${esc(h1)}</h1>
<p>Marché et prix ville par ville, crédit, fiscalité, DPE : des articles appuyés sur les ventes réelles (DVF) et les sources officielles, avec des exemples chiffrés.</p>
<p>${usedCategories.map(c => `<a href="/actualites/categorie/${c.slug}">${esc(c.name)}</a>`).join(' · ')}</p>
${articleLinks(list.slice(0, 200))}`;
pages.push(page({
    path: '/actualites',
    title: 'Actualité immobilière : marché, prix, fiscalité, crédit | SPREA',
    description: "L'actualité de l'immobilier chaque jour : prix et marché par ville, taux de crédit, fiscalité, DPE et rénovation, avec des exemples chiffrés et les ventes réelles DVF.",
    jsonld: [BREADCRUMB([['SPREA', '/'], ['Actualités', '/actualites']])],
    extraHead: [`<link rel="alternate" type="application/rss+xml" title="Actualité immobilière SPREA" href="${SITE}/actualites/rss.xml" />`],
    body: listBody("L'immobilier, chaque jour, chiffres à l'appui", articles),
}));
if (articles.length) lastmod['/actualites'] = lastmod['/'] = articles[0].updated;
for (const c of usedCategories) {
    const list = articles.filter(a => a.category_slug === c.slug);
    const path = `/actualites/categorie/${c.slug}`;
    pages.push(page({
        path,
        title: `${c.name} : actualité immobilière | SPREA`,
        description: `Tous les articles ${c.name.toLowerCase()} de SPREA : chiffres des ventes réelles, exemples chiffrés et sources officielles.`,
        jsonld: [BREADCRUMB([['SPREA', '/'], ['Actualités', '/actualites'], [c.name, path]])],
        body: listBody(c.name, list),
    }));
    lastmod[path] = list[0].updated;
}
for (const a of articles) {
    const path = `/actualites/${a.slug}`;
    // Related: same town first, then same category, most recent first
    const related = [...articles.filter(o => o.slug !== a.slug && a.city && o.city?.insee === a.city.insee),
        ...articles.filter(o => o.slug !== a.slug && o.category_slug === a.category_slug)]
        .filter((o, i, all) => all.findIndex(x => x.slug === o.slug) === i).slice(0, 3);
    const full = { ...summary(a), updated: a.updated, html: a.html, faq: a.faq, sources: a.sources, city: a.city, related: related.map(summary) };
    writeFileSync(join(ARTICLES_OUT, `${a.slug}.json`), JSON.stringify(full));
    const cta = a.city ? `/?commune=${encodeURIComponent(a.city.name)}&amp;insee=${a.city.insee}` : '/';
    pages.push(page({
        path,
        type: 'article',
        title: `${a.title} | SPREA`,
        description: a.description,
        extraHead: [`<meta property="article:published_time" content="${a.date}" />`, `<meta property="article:modified_time" content="${a.updated}" />`, `<meta property="article:section" content="${esc(a.category)}" />`],
        jsonld: [
            {
                '@context': 'https://schema.org', '@type': a.category_slug === 'actualite' ? 'NewsArticle' : 'Article',
                headline: a.title, description: a.description, datePublished: a.published || a.date, dateModified: a.updated, inLanguage: 'fr-FR',
                mainEntityOfPage: `${SITE}${path}`, image: OG_IMAGE, author: ORG, publisher: ORG, articleSection: a.category,
                ...(a.sources.length ? { citation: a.sources.map(x => x.url) } : {}),
            },
            BREADCRUMB([['SPREA', '/'], ['Actualités', '/actualites'], [a.category, `/actualites/categorie/${a.category_slug}`], [a.title, path]]),
            ...(a.faq.length ? [{ '@context': 'https://schema.org', '@type': 'FAQPage', mainEntity: a.faq.map(f => ({ '@type': 'Question', name: f.q, acceptedAnswer: { '@type': 'Answer', text: f.a } })) }] : []),
        ],
        body: `${nav}
<p><a href="/actualites">Actualités</a> › <a href="/actualites/categorie/${a.category_slug}">${esc(a.category)}</a></p>
<h1>${esc(a.title)}</h1>
<p>Publié le ${dayFr(a.date)} · Rédaction SPREA</p>
<p>${esc(a.description)}</p>
${a.html}
<p><a href="${cta}">Estimer gratuitement mon bien${a.city ? ` à ${esc(a.city.name)}` : ''}</a></p>
${a.faq.length ? `<h2>Questions fréquentes</h2>${a.faq.map(f => `<h3>${esc(f.q)}</h3><p>${esc(f.a)}</p>`).join('\n')}` : ''}
${a.sources.length ? `<h2>Sources</h2>${ul(a.sources.map(x => `<a href="${esc(x.url)}" rel="nofollow">${esc(x.title)}</a>`))}` : ''}
${a.city ? `<p><a href="/prix-m2/${a.city.slug}">Prix du m² à ${esc(a.city.name)}</a></p>` : ''}
${related.length ? `<h2>À lire aussi</h2>${articleLinks(related)}` : ''}`,
    }));
    lastmod[path] = a.updated;
}
const rssDate = d => new Date(`${d}T06:00:00Z`).toUTCString();
mkdirSync(join(DIST, 'actualites'), { recursive: true });
writeFileSync(join(DIST, 'actualites', 'rss.xml'), `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
<title>Actualité immobilière · SPREA</title>
<link>${SITE}/actualites</link>
<atom:link href="${SITE}/actualites/rss.xml" rel="self" type="application/rss+xml" />
<description>Marché, prix par ville, crédit, fiscalité, DPE : l'actualité immobilière chiffrée.</description>
<language>fr-FR</language>
${articles.slice(0, 50).map(a => `<item><title>${esc(a.title)}</title><link>${SITE}/actualites/${a.slug}</link><guid>${SITE}/actualites/${a.slug}</guid><pubDate>${a.published ? new Date(a.published).toUTCString() : rssDate(a.date)}</pubDate><category>${esc(a.category)}</category><description>${esc(a.description)}</description></item>`).join('\n')}
</channel>
</rss>
`);

// --- Sitemap and robots ---

const priority = p => (p === '/' ? '1.0' : ['/observatoire', '/prix-m2', '/actualites'].includes(p) ? '0.9' : p.startsWith('/actualites/') ? '0.7' : p.startsWith('/observatoire/') ? '0.7' : p.startsWith('/prix-m2/') ? '0.6' : ['/methodologie', '/a-propos'].includes(p) ? '0.5' : '0.3');
// One sitemap per section, so that Search Console reports the indexing of each, gathered by a sitemap index
const SECTIONS = { 'prix-m2': p => p.startsWith('/prix-m2/'), observatoire: p => p.startsWith('/observatoire/'), actualites: p => p.startsWith('/actualites/'), pages: () => true };
const bySection = {};
for (const p of pages) (bySection[Object.keys(SECTIONS).find(k => SECTIONS[k](p))] ||= []).push(p);
const modified = p => lastmod[p] || obs.updated;
for (const [name, list] of Object.entries(bySection)) {
    writeFileSync(join(DIST, `sitemap-${name}.xml`), `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${list.map(p => `  <url><loc>${SITE}${p}</loc><lastmod>${modified(p)}</lastmod><priority>${priority(p)}</priority></url>`).join('\n')}
</urlset>
`);
}
writeFileSync(join(DIST, 'sitemap.xml'), `<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${Object.entries(bySection).map(([name, list]) => `  <sitemap><loc>${SITE}/sitemap-${name}.xml</loc><lastmod>${list.map(modified).sort().pop()}</lastmod></sitemap>`).join('\n')}
</sitemapindex>
`);
writeFileSync(join(DIST, 'robots.txt'), `User-agent: *
Allow: /
Disallow: /api/
Disallow: /l/
Disallow: /admin

Sitemap: ${SITE}/sitemap.xml
`);
console.log(`Prerendered ${pages.length} pages, sitemaps (${Object.entries(bySection).map(([k, l]) => `${k} ${l.length}`).join(', ')}) and robots.txt`);
