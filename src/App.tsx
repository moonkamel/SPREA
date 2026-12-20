import { lazy, Suspense, useEffect } from 'react';
import { AccountProvider } from './account';
import { usePath } from './router';
import CgvPage from './pages/Cgv';
import ConfidentialitePage from './pages/Confidentialite';
import MentionsLegalesPage from './pages/MentionsLegales';
import { NotFound } from './pages/site';

// SPREA is a free online valuation site: the estimator (home page), the price
// per m2 of each commune, the green value observatory and the news articles.
const EstimationPage = lazy(() => import('./pages/Estimation'));
const ObservatoirePage = lazy(() => import('./pages/Observatoire'));
const CityPricePage = lazy(() => import('./pages/CityPrice'));
const CityPriceIndexPage = lazy(() => import('./pages/CityPrice').then(m => ({ default: m.CityPriceIndexPage })));
const ArticlesPage = lazy(() => import('./pages/Articles'));
const ArticlePage = lazy(() => import('./pages/Articles').then(m => ({ default: m.ArticlePage })));
const InfoPage = lazy(() => import('./pages/InfoPage'));
// Owner page reached from the QR code of a letter already sent
const OwnerPage = lazy(() => import('./pages/Owner'));
// Back office (leads), not linked
const AdminPage = lazy(() => import('./pages/Admin'));

export default function App() {
    const rawPath = usePath();
    // "/prix-m2/" -> "/prix-m2"; the estimator moved from /estimation to the home page
    const trimmed = rawPath.length > 1 ? rawPath.replace(/\/+$/, '') || '/' : rawPath;
    const path = trimmed === '/estimation' ? '/' : trimmed;
    useEffect(() => {
        if (path === rawPath) return;
        window.history.replaceState(window.history.state, '', `${path}${window.location.search}${window.location.hash}`);
        window.dispatchEvent(new PopStateEvent('popstate'));
    }, [path, rawPath]);

    const pages: Record<string, JSX.Element> = {
        '/': <EstimationPage />,
        '/observatoire': <ObservatoirePage />,
        '/prix-m2': <CityPriceIndexPage />,
        '/actualites': <ArticlesPage />,
        '/methodologie': <InfoPage name="methodologie" />,
        '/a-propos': <InfoPage name="a-propos" />,
        '/cgv': <CgvPage />,
        '/mentions-legales': <MentionsLegalesPage />,
        '/confidentialite': <ConfidentialitePage />,
        '/admin': <AccountProvider><AdminPage /></AccountProvider>,
    };
    const ownerCode = path.match(/^\/l\/([A-Za-z0-9]{8})$/)?.[1];
    // /observatoire/<name>-<code> (unknown slug: 404 shown by the page)
    const department = path.match(/^\/observatoire\/([a-z0-9-]+)$/)?.[1];
    // /prix-m2/<name>-<insee>
    const cityPrice = path.match(/^\/prix-m2\/([a-z0-9-]+-[0-9][0-9ab][0-9]{3})$/)?.[1];
    // /actualites/<slug> or /actualites/categorie/<category>
    const category = path.match(/^\/actualites\/categorie\/([a-z0-9-]+)$/)?.[1];
    const article = !category ? path.match(/^\/actualites\/([a-z0-9-]+)$/)?.[1] : undefined;
    const page = ownerCode ? <OwnerPage code={ownerCode} />
        : department ? <ObservatoirePage slug={department} />
        : cityPrice ? <CityPricePage slug={cityPrice} />
        : category ? <ArticlesPage category={category} />
        : article ? <ArticlePage slug={article} />
        : pages[path] ?? <NotFound />;
    return <Suspense fallback={<div className="min-h-screen bg-canvas" />}>{page}</Suspense>;
}
