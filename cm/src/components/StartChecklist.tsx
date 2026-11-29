// Premiers pas sur le Planning du site, comme dans l'app (mobile/src/features/StartChecklist.tsx et ExampleWeek.tsx) :
// - « Bien démarrer » : de vraies actions, une progression qui ne part jamais de zéro (compte créé) ; la carte
//   disparaît quand tout est fait ou si on la masque (mémorisé par personne, sur ce navigateur).
// - « À quoi ressemblera votre semaine » : aperçu grisé d'une semaine type, marqué « Exemple », tant que rien
//   n'est prévu ni publié, sous l'en-tête du calendrier.
// - « Protégez vos comptes » : après le premier compte connecté, proposer une clé d'accès (masquable 30 jours).
// Une seule carte à la fois au-dessus du calendrier (PlanningNudge) : sur téléphone, empilées, elles repoussaient le
// planning trois écrans plus bas. Priorité : connecter un compte (écran vide du Planning) > Google Drive (bandeau
// général de Layout) > clé d'accès > Bien démarrer.
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ALL, get2fa, getPosts, requestEmailVerification, type Platform } from '../api'
import { useRole, useSession } from '../session'
import { t } from '../i18n'
import { currentSubscription, enablePush, pushPermission, pushSupported, serverKey } from '../webpush'
import { PlatformLogo } from './PlatformLogo'
import { Icon } from './ui'

const read = (k: string) => { try { return localStorage.getItem(k) } catch { return null } }
const write = (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* stockage indisponible */ } }

type Item = { key: string; title: string; done: boolean; run?: () => void }

export function StartChecklist() {
  const nav = useNavigate()
  const { me, accounts, spaces, org } = useSession()
  const own = accounts.filter(a => a.mine !== false)
  const shared = accounts.filter(a => a.mine === false)
  const key = `cm.checklist.hidden.${me?.id}`
  const [hidden, setHidden] = useState(() => read(key) === '1')
  const [push, setPush] = useState<boolean | null>(null)
  const [hasPost, setHasPost] = useState<boolean | null>(null)
  const [mailSent, setMailSent] = useState(false)
  useEffect(() => {
    if (!pushSupported()) { setPush(false); return }
    currentSubscription().then(s => setPush(!!s && pushPermission() === 'granted')).catch(() => setPush(false))
  }, [])
  useEffect(() => {
    if (!own.length) return
    getPosts(ALL, new Date(Date.now() - 90 * 864e5), new Date(Date.now() + 365 * 864e5), { limit: 1 })
      .then(p => setHasPost(p.length > 0)).catch(() => setHasPost(null))
  }, [own.length])

  const storage = spaces.find(s => (s.org_id ?? null) === org)?.storage
  const items: Item[] = [
    { key: 'account', title: t('Compte Chapote créé'), done: true },
    { key: 'connect', title: t('Connecter un compte TikTok, YouTube ou Instagram'), done: own.length > 0 || shared.length > 0, run: () => nav('/comptes') },
    ...(own.length ? [
      { key: 'drive', title: t('Relier Google Drive'), done: !!storage && storage.state !== 'missing', run: () => nav('/reglages/stockage') },
      { key: 'video', title: t('Planifier une première vidéo'), done: !!hasPost, run: () => nav('/nouvelle') },
    ] : []),
    // Vérification de l'e-mail demandée après la 1re victoire, pas à l'inscription.
    ...(hasPost && me && me.email_verified === false ? [{ key: 'email', title: mailSent ? t('E-mail envoyé à {email} : ouvrez le lien', { email: me.email }) : t('Confirmer mon adresse e-mail'), done: false,
      run: () => { requestEmailVerification().then(() => setMailSent(true)).catch(() => setMailSent(true)) } }] : []),
    ...(pushSupported() ? [{ key: 'push', title: t('Être prévenu quand une vidéo part'), done: !!push,
      run: () => { serverKey().then(k => (k ? enablePush(k) : null)).then(r => { if (r) setPush(true) }).catch(() => {}) } }] : []),
    { key: 'invite', title: t('Inviter quelqu’un de l’équipe (facultatif)'), done: false, run: () => nav('/partage') },
  ]
  const total = items.length - 1   // l'invitation reste facultative
  const count = items.filter(i => i.done && i.key !== 'invite').length
  if (hidden || push === null || count >= total) return null
  const hide = () => { setHidden(true); write(key, '1') }

  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="t-start">
      <div className="row between" style={{ alignItems: 'center' }}>
        <h2 id="t-start" style={{ margin: 0, fontSize: 17 }}>{t('Bien démarrer')}</h2>
        <button type="button" className="btn btn-ghost btn-sm" aria-label={t('Masquer Bien démarrer')} onClick={hide}>{t('Masquer')}</button>
      </div>
      <div role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={count}
           style={{ height: 6, borderRadius: 3, background: 'var(--border)', overflow: 'hidden' }}>
        <div style={{ width: `${Math.round((count / total) * 100)}%`, height: 6, background: 'var(--ok)' }} />
      </div>
      <p className="small muted" style={{ margin: 0 }}>{t('{count} sur {total} · plus que {left} pour tout avoir en place', { count, total, left: total - count })}</p>
      <p className="small" style={{ margin: 0, color: 'var(--ok)' }}>✓ {items.filter(i => i.done).map(i => i.title.replace(/ \((facultatif|optional)\)/, '')).join(' · ')}</p>
      <ul className="list">
        {items.filter(i => !i.done).map(i => (
          <li key={i.key}>
            <button type="button" className="set-row" style={{ width: '100%' }} onClick={i.run}>
              <span aria-hidden="true" style={{ width: 20, height: 20, borderRadius: 10, border: '1.5px solid var(--border-strong, var(--border))', flex: 'none' }} />
              <span className="grow" style={{ textAlign: 'left' }}>{i.title}</span>
              <Icon name="right" size={16} />
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

const SAMPLE: [string, string, Platform[]][] = [
  ['Lun. 18:30', 'Les coulisses du tournage', ['tiktok', 'instagram']],
  ['Mer. 12:00', 'Astuce de la semaine', ['youtube', 'tiktok']],
  ['Ven. 19:00', 'Avant / après', ['tiktok', 'youtube', 'instagram']],
]

export function ExampleWeek({ canEdit }: { canEdit: boolean }) {
  // Seulement quand rien n'a jamais été programmé (la semaine affichée peut être vide alors que d'autres existent).
  const [none, setNone] = useState(false)
  useEffect(() => {
    getPosts(ALL, new Date(Date.now() - 365 * 864e5), new Date(Date.now() + 365 * 864e5), { limit: 1 })
      .then(p => setNone(p.length === 0)).catch(() => setNone(false))
  }, [])
  if (!none) return null
  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="t-example">
      <div className="row between" style={{ alignItems: 'center' }}>
        <h2 id="t-example" style={{ margin: 0, fontSize: 17 }}>{t('À quoi ressemblera votre semaine')}</h2>
        <span className="chip tiny strong muted">{t('Exemple')}</span>
      </div>
      <div className="col" style={{ gap: 8, opacity: 0.55 }} aria-label={t('Exemple de planning')}>
        {SAMPLE.map(([when, title, nets]) => (
          <div key={title} className="row-nw" style={{ gap: 12, padding: 12, borderRadius: 10, border: '1px dashed var(--border)' }}>
            <b className="small" style={{ width: 80, flex: 'none' }}>{t(when)}</b>
            <span className="col grow" style={{ gap: 4, minWidth: 0 }}>
              <span className="ellipsis">{t(title)}</span>
              <span className="row-nw" style={{ gap: 6 }}>{nets.map(p => <PlatformLogo key={p} platform={p} size={14} />)}</span>
            </span>
            <span className="small muted">{t('programmée')}</span>
          </div>
        ))}
      </div>
      <p className="small muted" style={{ margin: 0 }}>{t('Chaque vidéo part toute seule à l’heure choisie, sur chaque compte. Vous suivez ici ce qui est publié.')}</p>
      {canEdit && <Link to="/nouvelle" className="btn btn-primary" style={{ alignSelf: 'flex-start' }}><Icon name="plus" size={16} />{t('Planifier ma vraie première vidéo')}</Link>}
    </section>
  )
}

const PROTECT_SNOOZE = 30 * 864e5

/** Clé d'accès à proposer ? null tant qu'on ne sait pas (pas de carte pendant le chargement, pour ne pas sauter). */
function useProtect(enabled: boolean) {
  const { me, accounts } = useSession()
  const key = `cm.protect.snoozed.${me?.id}`
  const [snoozed, setSnoozed] = useState(() => Date.now() - Number(read(key) || 0) < PROTECT_SNOOZE)
  const [needed, setNeeded] = useState<boolean | null>(null)
  const own = accounts.some(a => a.mine !== false)
  useEffect(() => {
    if (!enabled || !own || snoozed) return
    get2fa().then(s => setNeeded(s.passkeys.length === 0)).catch(() => setNeeded(false))
  }, [enabled, own, snoozed])
  const later = () => { write(key, String(Date.now())); setSnoozed(true) }
  return { needed: !own || snoozed ? false : needed, later }
}

/** Le bandeau « Connectez un Google Drive » (StorageGate, Layout) est affiché : c'est déjà LA carte de la page. */
function useDriveMissing() {
  const { spaces, org } = useSession()
  const { canAdmin } = useRole()
  const sp = spaces.find(x => (x.org_id ?? null) === org)
  return !!sp?.storage && canAdmin && !!sp.accounts && sp.storage.state === 'missing'
}

/** La carte d'accueil du Planning : une seule, la plus utile (voir l'en-tête du fichier). */
export function PlanningNudge() {
  const drive = useDriveMissing()
  const protect = useProtect(!drive)
  if (drive || protect.needed === null) return null
  return protect.needed ? <ProtectCard onLater={protect.later} /> : <StartChecklist />
}

/** Après le premier compte connecté, tant qu'aucune clé d'accès n'est enregistrée : la proposer. */
function ProtectCard({ onLater }: { onLater: () => void }) {
  return (
    <section className="card row" style={{ gap: 12, alignItems: 'center' }} aria-labelledby="t-protect">
      <span className="empty-ico" style={{ width: 36, height: 36, flex: 'none' }}><Icon name="shield" /></span>
      <span className="col grow" style={{ gap: 2, minWidth: 0, flex: '1 1 220px' }}>
        <b id="t-protect">{t('Protégez vos comptes')}</b>
        <span className="small muted">{t('Ajoutez une clé d’accès : connexion avec l’empreinte, le visage ou le code de l’appareil, sans mot de passe à retenir.')}</span>
      </span>
      <span className="row-nw" style={{ gap: 8 }}>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onLater}>{t('Plus tard')}</button>
        <Link to="/reglages/securite" className="btn btn-sm btn-primary">{t('Ajouter une clé d’accès')}</Link>
      </span>
    </section>
  )
}
