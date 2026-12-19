import { StrictMode, Suspense, lazy, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
import { CartProvider } from './cart'
import { AuthProvider } from './auth'
import { RatesProvider } from './money'
import { LangProvider, useI18n } from './i18n'
import { useLandingText } from './landing-text'
import { Center, Footer, Header, TrackBanner } from './components/ui'
import { captureParams, landing, track } from './track'
import CheckoutSheet from './components/CheckoutSheet'
import './styles.css'
import './landing.css'
import LandingPage from './pages/Landing'
import CataloguePage from './pages/Catalogue'
import PiecePage from './pages/Piece'
const BetaPage = lazy(() => import('./pages/Beta'))
const ThanksPage = lazy(() => import('./pages/Thanks'))
const LegalPage = lazy(() => import('./pages/Legal'))
const AccountPage = lazy(() => import('./pages/Account'))
const DeleteAccountPage = lazy(() => import('./pages/DeleteAccount'))
const StudioPage = lazy(() => import('./studio/Studio'))
const AdminPage = lazy(() => import('./admin/Admin'))
const GroovePage = lazy(() => import('./pages/Groove'))
const ProfilePage = lazy(() => import('./pages/Profile'))

function NotFound() {
  const { t } = useI18n()
  return <Center><p>{t.notFound}</p><Link to="/shop">{t.backHome}</Link></Center>
}

function Shell() {
  const { pathname } = useLocation()
  const L = useLandingText()
  useEffect(() => { landing() }, [])
  useEffect(() => { track('page') }, [pathname])
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  useEffect(() => {
    const title = { '/': L.landTitle, '/shop': 'Ghost Hands Sheets — sheet music from the Reels', '/beta': L.betaTitle }[pathname]
    if (title) document.title = title
  }, [pathname, L])
  return (
    <div className={`shell${pathname.startsWith('/s/') ? ' has-buybar' : ''}${pathname === '/' ? ' night' : ''}`}>
      <Header />
      <Suspense fallback={<Center>…</Center>}>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/shop" element={<CataloguePage />} />
        <Route path="/beta" element={<BetaPage />} />
        <Route path="/s/:slug" element={<PiecePage />} />
        <Route path="/g/:token" element={<GroovePage />} />
        <Route path="/u/:handle" element={<ProfilePage />} />
        <Route path="/thanks" element={<ThanksPage />} />
        <Route path="/legal/:doc" element={<LegalPage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="/account/delete" element={<DeleteAccountPage />} />
        <Route path="/account/:section" element={<AccountPage />} />
        <Route path="/studio" element={<Suspense fallback={<Center>…</Center>}><StudioPage /></Suspense>} />
        <Route path="/admin/:tab?" element={<Suspense fallback={<main className="admin" aria-busy="true" />}><AdminPage /></Suspense>} />
        <Route path="/admin/members/:memberId" element={<Suspense fallback={<main className="admin" aria-busy="true" />}><AdminPage /></Suspense>} />
        <Route path="*" element={<NotFound />} />
      </Routes>
      </Suspense>
      <Footer />
      <CheckoutSheet />
      <TrackBanner />
    </div>
  )
}

captureParams()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <LangProvider>
      <RatesProvider>
      <AuthProvider>
        <CartProvider>
          <BrowserRouter>
            <Shell />
          </BrowserRouter>
        </CartProvider>
      </AuthProvider>
      </RatesProvider>
    </LangProvider>
  </StrictMode>,
)
