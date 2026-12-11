// Pages légales publiques de cm.chapote.fr (/privacy, /terms, /cgv) : lisibles sans compte, connecté ou non.
// Texte : la version en vigueur publiée par l'équipe (Administration → Textes légaux, api/src/services/cm_legal.py)
// s'il y en a une, sinon le texte d'origine de src/legal/*.md (déclaré chez Google pour la connexion Google Drive ;
// c'est aussi lui que lit le pré-rendu). `?version=N` montre une version précise (lien du bandeau « Nos
// conditions évoluent » et de l'e-mail) ; une version à accepter se valide en bas de la page.
import { useEffect, useState } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import { Link, useLocation } from 'react-router-dom'
import LangSwitch from '../components/LangSwitch'
import { getLegal, type LegalDoc, type LegalKind } from '../api/admin'
import { BrandMark, Msg } from '../components/ui'
import { useLegalPending } from '../components/LegalBanner'
import LegalFooter from '../components/LegalFooter'
import privacy from '../legal/privacy.md?raw'
import terms from '../legal/terms.md?raw'
import privacyEn from '../legal/privacy.en.md?raw'
import termsEn from '../legal/terms.en.md?raw'
import { getLang, locale, t } from '../i18n'
import { localPath } from '../public-links'
import { useSession } from '../session'
import { ConsentSettings } from '../components/ConsentBanner'
import { headingId, splitAfterSection } from '../legal/platform-legal'

// Ancres stables des titres (#instagram…), déclarées chez les plateformes : « 8. Instagram » -> instagram.
function slug(children: unknown): string {
  return headingId((Array.isArray(children) ? children : [children]).map(c => typeof c === 'string' ? c : '').join(''))
}

const MARKDOWN: Components = {
  h2: ({ children }) => <h2 id={slug(children)}>{children}</h2>,
  h3: ({ children }) => <h3 id={slug(children)}>{children}</h3>,
  a: ({ href, children }) => href?.startsWith('/') ? <Link to={localPath(href)}>{children}</Link>
    : <a href={href} target="_blank" rel="noreferrer">{children}</a>,
}
// Ancre de la fenêtre d'accord (« En savoir plus ») : le titre « Cookies » du texte s'il en a un, le réglage suit
// alors sa section ; sinon le réglage seul, en bas de la page.
const COOKIES = 'cookies'

const DOCS: Record<'privacy' | 'terms' | 'sales', { md: string | null; en: string | null; title: string; kind: LegalKind }> = {
  privacy: { md: privacy, en: privacyEn, title: 'Politique de confidentialité', kind: 'privacy' },
  terms: { md: terms, en: termsEn, title: 'Conditions d’utilisation', kind: 'terms' },
  sales: { md: null, en: null, title: 'Conditions de vente', kind: 'sales' },
}
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })

/** Accord demandé pour ce texte (personne connectée) : lire cette version ou une plus récente suffit. */
function AcceptBar({ doc }: { doc: LegalDoc }) {
  const [pending, accept] = useLegalPending()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [done, setDone] = useState(false)
  const mine = pending.filter(p => p.kind === doc.kind && p.version <= doc.version)
  if (done) return <Msg kind="ok">{t('Merci, votre accord est enregistré.')} <Link to="/planning">{t('Retour à Chapote CM')}</Link></Msg>
  if (!mine.length) return null
  const onAccept = async () => {
    setBusy(true); setErr('')
    try { await accept(mine.map(p => p.id)); setDone(true) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="msg msg-info col" style={{ gap: 10, alignItems: 'flex-start', marginTop: 24 }}>
      <span>{t('Cette version demande votre accord.')}</span>
      <button type="button" className="btn btn-primary" disabled={busy} onClick={onAccept}>{busy ? t('Enregistrement…') : t('J’accepte')}</button>
      {err && <span className="field-err" role="alert">{err}</span>}
    </div>
  )
}

export default function Legal({ doc }: { doc: 'privacy' | 'terms' | 'sales' }) {
  const d = DOCS[doc]
  const { me } = useSession()
  const loc = useLocation()
  const version = Number(new URLSearchParams(loc.search).get('version')) || null
  // undefined : en cours de lecture ; null : aucune version publiée (texte d'origine).
  const [pub, setPub] = useState<LegalDoc | null | undefined>(undefined)
  useEffect(() => { document.title = `${t(d.title)} · Chapote CM`; if (!loc.hash) window.scrollTo(0, 0) }, [d]) // eslint-disable-line react-hooks/exhaustive-deps -- loc.hash lu à l'arrivée sur le document : changer d'ancre dans la page ne remonte pas en haut
  useEffect(() => {
    let alive = true
    getLegal(d.kind, version).then(r => { if (alive) setPub(r) }).catch(() => { if (alive) setPub(null) })
    return () => { alive = false }
  }, [d.kind, version])
  // Lien vers une section (/privacy#cookies) : on y descend une fois le texte de la version publiée arrivé, sinon
  // la page restait en haut (remise en haut à l'ouverture, puis texte chargé après coup qui décale la section).
  useEffect(() => {
    if (!loc.hash || pub === undefined) return
    const id = decodeURIComponent(loc.hash.slice(1))
    const el = id ? document.querySelector('#' + CSS.escape(id)) : null
    if (el) requestAnimationFrame(() => el.scrollIntoView({ block: 'start' }))
  }, [loc.hash, pub])
  const fallback = getLang() === 'en' ? d.en : d.md
  // Pendant la lecture : le texte d'origine (celui du pré-rendu), sauf si une version précise est demandée.
  const text = pub ? pub.content : pub === undefined && version ? null : fallback
  const cookies = doc === 'privacy' && text != null ? splitAfterSection(text, COOKIES) : null
  return (
    <div style={{ minHeight: '100dvh', background: 'var(--bg)' }}>
      <header style={{ maxWidth: 760, margin: '0 auto', padding: '16px 16px 0', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Link to={localPath('/')} className="row-nw" style={{ gap: 8, color: 'var(--text)', fontWeight: 700 }} aria-label={t('Chapote CM, accueil')}><BrandMark size={28} />Chapote CM</Link>
        <LangSwitch style={{ marginInlineStart: 'auto' }} />
      </header>
      <main className="legal" style={{ maxWidth: 760, margin: '0 auto', padding: '8px 16px 48px', lineHeight: 1.6, overflowWrap: 'anywhere' }}>
        {pub && (
          <p className="small muted" style={{ margin: '16px 0 0' }}>
            {pub.in_force ? t('Version {n}, en vigueur depuis le {date}.', { n: pub.version, date: day(pub.effective_at) })
              : t('Version {n}, en vigueur à partir du {date}.', { n: pub.version, date: day(pub.effective_at) })}
            {pub.summary && !pub.in_force ? ` ${t('Ce qui change : {summary}', { summary: pub.summary })}` : ''}
          </p>
        )}
        {pub?.upcoming && (
          <div className="msg msg-info" style={{ marginTop: 12 }}>
            {t('Une nouvelle version s’applique à partir du {date}.', { date: day(pub.upcoming.effective_at) })} <Link to={pub.upcoming.url}>{t('Lire la nouvelle version')}</Link>
          </div>
        )}
        {cookies ? (
          <>
            <ReactMarkdown components={MARKDOWN}>{cookies[0]}</ReactMarkdown>
            <ConsentSettings inSection />
            <ReactMarkdown components={MARKDOWN}>{cookies[1]}</ReactMarkdown>
          </>
        ) : text != null ? (
          <ReactMarkdown components={MARKDOWN}>{text}</ReactMarkdown>
        ) : pub === null && (
          <>
            <h1>{t(d.title)}</h1>
            <p>{t('Aucune version n’est publiée pour l’instant.')} <Link to={localPath('/terms')}>{t('Conditions d’utilisation')}</Link></p>
          </>
        )}
        {doc === 'privacy' && !cookies && <ConsentSettings />}
        {me && pub && <AcceptBar doc={pub} />}
      </main>
      <LegalFooter />
    </div>
  )
}
