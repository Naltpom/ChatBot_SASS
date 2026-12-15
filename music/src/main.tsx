import { StrictMode, Suspense, lazy, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
import { CartProvider } from './cart'
import { AuthProvider } from './auth'
import { RatesProvider } from './money'
import { LangProvider, useI18n } from './i18n'
import { Center, Footer, Header, TrackBanner } from './components/ui'
import { captureParams, landing, track } from './track'
import CheckoutSheet from './components/CheckoutSheet'
import CataloguePage from './pages/Catalogue'
import PiecePage from './pages/Piece'
import ThanksPage from './pages/Thanks'
import LegalPage from './pages/Legal'
import AccountPage from './pages/Account'
import DeleteAccountPage from './pages/DeleteAccount'
const StudioPage = lazy(() => import('./studio/Studio'))
const AdminPage = lazy(() => import('./admin/Admin'))
import './styles.css'

function NotFound() {
  const { t } = useI18n()
  return <Center><p>{t.notFound}</p><Link to="/">{t.backHome}</Link></Center>
}

function Shell() {
  const { pathname } = useLocation()
  useEffect(() => { landing() }, [])
  useEffect(() => { track('page') }, [pathname])
  useEffect(() => {
    window.scrollTo(0, 0)
    if (pathname === '/') document.title = 'Ghost Hands Sheets — sheet music from the Reels'
  }, [pathname])
  return (
    <div className={`shell${pathname.startsWith('/s/') ? ' has-buybar' : ''}`}>
      <Header />
      <Routes>
        <Route path="/" element={<CataloguePage />} />
        <Route path="/s/:slug" element={<PiecePage />} />
        <Route path="/thanks" element={<ThanksPage />} />
        <Route path="/legal/:doc" element={<LegalPage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="/account/delete" element={<DeleteAccountPage />} />
        <Route path="/account/:section" element={<AccountPage />} />
        <Route path="/studio" element={<Suspense fallback={<Center>…</Center>}><StudioPage /></Suspense>} />
        <Route path="/admin/:tab?" element={<Suspense fallback={<main className="admin" aria-busy="true" />}><AdminPage /></Suspense>} />
        <Route path="*" element={<NotFound />} />
      </Routes>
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
