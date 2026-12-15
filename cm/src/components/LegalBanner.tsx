// Bandeau « Nos conditions évoluent » : une nouvelle version d'un texte légal demande l'accord de la personne
// (Administration → Textes légaux). Lire ouvre la nouvelle version, J'accepte enregistre l'accord pour tous les
// textes concernés. Il ne bloque rien (choix assumé : pas de blocage des publications après la date d'entrée en
// vigueur) ; « Plus tard » le cache jusqu'à la prochaine ouverture du site. Monté par la coque (Layout).
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { acceptLegal, getLegalPending, type PendingLegal } from '../api/admin'
import { locale, t } from '../lib/i18n'
import { Icon } from '../ui/ui'
import '../ui/admin.css'

const LATER = 'cm.legal-later'
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
const later = () => { try { return sessionStorage.getItem(LATER) || '' } catch { return '' } }
const keyOf = (p: PendingLegal[]) => p.map(x => x.id).join(',')

// Versions à accepter, partagées par le bandeau et les pages légales (bouton J'accepte en bas du texte).
let cache: PendingLegal[] | null = null
const listeners = new Set<(p: PendingLegal[]) => void>()
const publish = (p: PendingLegal[]) => { cache = p; listeners.forEach(fn => fn(p)) }

/** `fresh` : relire (le bandeau, à chaque ouverture de l'application) ; sinon la dernière lecture suffit. */
export function useLegalPending(fresh = false): [PendingLegal[], (ids: number[]) => Promise<void>] {
  const [pending, setPending] = useState<PendingLegal[]>(fresh ? [] : cache || [])
  useEffect(() => {
    listeners.add(setPending)
    if (fresh || cache === null) getLegalPending().then(r => publish(r.pending)).catch(() => {})
    return () => { listeners.delete(setPending) }
  }, [fresh])
  const accept = async (ids: number[]) => { publish((await acceptLegal(ids)).pending) }
  return [pending, accept]
}

/** Phrase d'une version : « Conditions d'utilisation : nouvelle version le 1 janvier 2027 ». */
export function legalLine(p: PendingLegal) {
  return p.in_force ? t('{title} : nouvelle version en vigueur depuis le {date}', { title: p.title, date: day(p.effective_at) })
    : t('{title} : nouvelle version le {date}', { title: p.title, date: day(p.effective_at) })
}

export default function LegalBanner() {
  const [pending, accept] = useLegalPending(true)
  const [hidden, setHidden] = useState(later)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [thanks, setThanks] = useState(false)
  useEffect(() => { if (!thanks) return; const tm = setTimeout(() => setThanks(false), 3000); return () => clearTimeout(tm) }, [thanks])
  if (thanks) return <div className="msg msg-ok legal-banner" role="status"><Icon name="check" size={16} /> {t('Merci, votre accord est enregistré.')}</div>
  if (!pending.length || hidden === keyOf(pending)) return null
  const onAccept = async () => {
    setBusy(true); setErr('')
    try { await accept(pending.map(p => p.id)); setThanks(true) }
    catch (e) { setErr((e as Error).message) }
    finally { setBusy(false) }
  }
  const onLater = () => { const k = keyOf(pending); try { sessionStorage.setItem(LATER, k) } catch { /* stockage indisponible */ } setHidden(k) }
  return (
    <section className="msg msg-info legal-banner" aria-labelledby="legal-banner-title">
      <div className="legal-banner-text">
        <h2 id="legal-banner-title">{t('Nos conditions évoluent')}</h2>
        {pending.map(p => (
          <p key={p.id} className="small">
            <span className="strong">{legalLine(p)}.</span>{p.summary ? ` ${p.summary}` : ''}
          </p>
        ))}
      </div>
      <div className="legal-banner-actions">
        {pending.map(p => (
          <Link key={p.id} to={p.url} className="btn btn-sm">{pending.length > 1 ? t('Lire : {title}', { title: p.title }) : t('Lire')}</Link>
        ))}
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={onAccept}>{busy ? t('Enregistrement…') : t('J’accepte')}</button>
        <button type="button" className="btn btn-sm btn-ghost icon-btn" aria-label={t('Plus tard')} title={t('Plus tard')} onClick={onLater}><Icon name="close" size={16} /></button>
      </div>
      {err && <p className="small field-err" role="alert" style={{ margin: 0 }}>{err}</p>}
    </section>
  )
}
