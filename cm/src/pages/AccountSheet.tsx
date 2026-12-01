// Fiche d'un compte (/comptes?compte=<platform>:<id>) : panneau à droite sur ordinateur, plein écran sur téléphone.
// Tout ce qui concerne UN compte est ici, pas sur la ligne de la liste : état et reconnexion, chiffres,
// raccourcis (planning, statistiques, commentaires, notifications), réglages de publication, groupes et « Qui a
// accès » (gérés dans Partage), lien vers le profil chez la plateforme, puis, pour
// le propriétaire du compte seulement (la personne à qui il appartient ; le serveur le dit par `can_manage`),
// « Changer de propriétaire » et « Déconnecter le compte ». Le serveur applique la même règle.
// Compte déconnecté (gardé, statut « disconnected ») : « Reconnecter » et, pour le propriétaire, « Supprimer les données ».
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link, useNavigate } from 'react-router-dom'
import { disconnect, PLATFORM_LABEL, setYoutubeAccount, syncAccount, transferAccount, type Group } from '../api'
import { canManage, canReconnect, type ManagedAccount } from '../api/comptes'
import { accountAccess, type AccountAccessPerson } from '../api/partage'
import { Avatar, Delta, Icon, Msg, Sheet } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import { fmtDateTime, short } from '../format'
import { useSession } from '../session'
import { t } from '../i18n'
import { accountKey, isDisconnected, profileUrl, stateOf } from './accounts-logic'
import { EraseAccountSheet } from './EraseAccount'
import { GroupAvatar } from '../components/GroupAvatar'
import { GroupEditor } from '../components/groups'

const ROLE_LABEL = { admin: 'Admin', editor: 'Peut publier', viewer: 'Lecture seule' } as const

export function AccountSheet({ a, groups, busy, onClose, onReconnect, onChanged }: {
  a: ManagedAccount; groups: Group[]; busy: boolean; onClose: () => void; onReconnect: () => void
  /** Après une action : message à afficher sur la page, `gone` si le compte n'est plus dans la liste. */
  onChanged: (msg: { kind: 'ok' | 'err' | 'info'; text: string }, gone?: boolean) => void
}) {
  const { me, config, setAccount, reloadGroups } = useSession()
  const nav = useNavigate()
  const box = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  close.current = onClose
  const [err, setErr] = useState('')
  const [working, setWorking] = useState<string | null>(null)
  const [owner, setOwner] = useState(false)
  const [erasing, setErasing] = useState(false)
  const [newGroup, setNewGroup] = useState(false)
  const name = a.name || a.username || PLATFORM_LABEL[a.platform]
  const key = accountKey(a)
  const st = stateOf(a)
  const manage = canManage(a)
  const reader = a.role === 'viewer'
  const reconnectable = canReconnect(a)
  const org = a.org_id ?? null
  const gone = isDisconnected(a)
  // Déconnecté : ses groupes viennent de la liste des comptes (les groupes n'exposent que les comptes actifs).
  const mine = gone ? groups.filter(g => a.groups?.includes(g.id))
    : groups.filter(g => g.accounts.some(x => x.platform === a.platform && x.id === a.id))

  // Ouverture : focus dans le panneau, Échap ferme (sauf si une fenêtre est ouverte par-dessus), page figée dessous.
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('.sheet-back')) close.current() }
    document.addEventListener('keydown', onKey)
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    box.current?.focus()
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = overflow; prev?.focus?.() }
  }, [])

  const run = async (id: string, fn: () => Promise<unknown>, ok: string, gone = false) => {
    setErr(''); setWorking(id)
    try {
      const r = await fn() as { warning?: string | null } | undefined
      onChanged(r && typeof r === 'object' && r.warning ? { kind: 'info', text: r.warning } : { kind: 'ok', text: ok }, gone)
    } catch (e) { setErr((e as Error).message) } finally { setWorking(null) }
  }
  const remove = async () => {
    const routine = a.mode === 'routine'
    if (!await confirmDialog({
      message: routine ? t('Retirer {account} ? Les publications à venir sur ce compte ne partiront plus.', { account: name })
        : t('Déconnecter {account} ? Chapote oublie seulement l’accès au compte. Il reste dans vos comptes et ses groupes ; ses publications à venir sont mises en attente et reprendront si vous le reconnectez.', { account: name }),
      confirmLabel: routine ? t('Retirer') : t('Déconnecter'), danger: true,
    })) return
    run('remove', () => disconnect(org, a), routine ? t('{account} est retiré.', { account: name }) : t('{account} est déconnecté.', { account: name }))
  }
  const goTo = (path: string) => { setAccount(key); nav(path) }

  const stats = a.stats_available && a.stats ? a.stats : null
  const kpis = (stats ? [
    { label: t('Abonnés'), value: stats.followers, delta: stats.delta_followers },
    { label: t('Vues'), value: stats.views, delta: stats.delta_views },
    { label: t('J’aime'), value: stats.likes, delta: null },
    { label: t('Vidéos'), value: stats.videos, delta: null },
  ] : []).filter(k => k.value != null)
  return createPortal(
    <div className="acc-panel-back" role="presentation" onClick={onClose}>
      <div className="acc-panel" role="dialog" aria-modal="true" aria-labelledby="acc-panel-title" ref={box} tabIndex={-1} onClick={e => e.stopPropagation()}>
        <div className="acc-panel-head">
          <Avatar src={a.avatar_url} name={name} platform={a.platform} />
          <div className="col grow" style={{ gap: 0, minWidth: 0 }}>
            <h2 id="acc-panel-title" className="ellipsis">{name}</h2>
            <span className="small muted ellipsis">
              {a.platform === 'facebook' ? t('Page Facebook') : PLATFORM_LABEL[a.platform]}{a.platform === 'facebook' && a.category ? ` · ${a.category}` : ''}{a.owner && a.mine === false ? ` · ${t('De {owner}', { owner: a.owner })} · ${t(ROLE_LABEL[a.role || 'viewer'])}` : ''}
            </span>
          </div>
          <button type="button" className="btn btn-ghost icon-btn btn-sm" aria-label={t('Fermer')} onClick={onClose}><Icon name="close" /></button>
        </div>
        {profileUrl(a) && (
          <a href={profileUrl(a)!} target="_blank" rel="noopener noreferrer" className="small" style={{ alignSelf: 'flex-start' }}>
            {t('Voir sur {platform}', { platform: PLATFORM_LABEL[a.platform] })} ↗
          </a>
        )}

        {/* État : la reconnexion d'abord, c'est ce qui bloque les publications. */}
        <section className="card col acc-panel-card" aria-label={t('État')}>
          <div className="row between" style={{ gap: 8 }}>
            <span className={`strong status-${st.tone}`}>{t(st.label)}</span>
            {stats?.updated_at && kpis.length > 0 && <span className="tiny muted">{t('Chiffres du {date}', { date: fmtDateTime(stats.updated_at) })}</span>}
          </div>
          {gone ? (
            <p className="small" style={{ margin: 0 }}>{t('Déconnecté le {date}. Ses publications à venir sont en attente : elles reprendront si vous le reconnectez. « Supprimer les données » l’efface de Chapote.', { date: a.disconnected_at ? fmtDateTime(a.disconnected_at) : '—' })}</p>
          ) : a.needs_reconnect ? (
            <p className="small" style={{ margin: 0 }}>{t('La connexion à {platform} a expiré ou a été retirée : les publications sur ce compte sont en pause jusqu’à la reconnexion.', { platform: PLATFORM_LABEL[a.platform] })}</p>
          ) : (a.missing_scopes?.length ?? 0) > 0 ? (
            <p className="small" style={{ margin: 0 }}>{a.platform === 'youtube'
              ? t('Google peut maintenant donner à Chapote l’accès aux commentaires de cette chaîne. Reconnectez-la et acceptez la nouvelle permission : rien d’autre ne change.')
              : a.platform === 'threads' || a.platform === 'facebook' ? t('{platform} demande de nouvelles permissions pour ce compte (publication, commentaires, statistiques ou messages). Reconnectez-le et acceptez-les : rien d’autre ne change.', { platform: PLATFORM_LABEL[a.platform] })
              : t('Instagram peut maintenant donner à Chapote l’accès aux commentaires et aux messages de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.')}</p>
          ) : null}
          {/* Une seule ligne d'état : l'erreur du relevé (« Compte à reconnecter. ») redirait le titre. */}
          {a.stats?.error && !gone && !a.needs_reconnect && !(a.missing_scopes?.length) && <p className="small status-warn" style={{ margin: 0 }}>{a.stats.error}</p>}
          {(gone || a.needs_reconnect || (a.missing_scopes?.length ?? 0) > 0) && (reconnectable
            ? <button type="button" className="btn btn-primary" disabled={busy} onClick={onReconnect}>{gone || a.needs_reconnect ? t('Reconnecter') : t('Activer')}</button>
            : <p className="small muted" style={{ margin: 0 }}>{a.owner ? t('Demandez à {owner} de le reconnecter.', { owner: a.owner }) : t('Demandez au propriétaire de le reconnecter.')}</p>)}
          {!reader && a.mode !== 'routine' && !a.needs_reconnect && !gone && (
            <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} disabled={working === 'sync'}
                    onClick={() => run('sync', () => syncAccount(org, a), a.stats_available ? t('Chiffres actualisés.') : t('Nom et photo du compte actualisés.'))}>
              <Icon name="refresh" size={16} />{a.stats_available ? t('Actualiser les chiffres') : t('Actualiser le nom et la photo')}
            </button>
          )}
          {a.platform === 'tiktok' && config && !config.tiktok_stats && (
            <p className="tiny muted" style={{ margin: 0 }}>{t("Statistiques TikTok : elles s'afficheront après la validation de l'accès aux chiffres par TikTok, puis une reconnexion des comptes.")}</p>
          )}
        </section>

        {/* Seulement les chiffres connus : pas de tuiles « — » (même fiche pour toutes les plateformes). */}
        {kpis.length > 0 && !gone && (
          <section className="acc-kpis" aria-label={t('Chiffres')}>
            {kpis.map(k => <Kpi key={k.label} label={k.label} value={short(k.value)} delta={k.delta} />)}
          </section>
        )}

        {!gone && <nav className="card set-card set-list" aria-label={t('Raccourcis')}>
          <button type="button" className="set-row" onClick={() => goTo('/planning')}><Icon name="calendar" /><span className="grow">{t('Planning de ce compte')}</span><Icon name="right" size={16} /></button>
          <button type="button" className="set-row" onClick={() => goTo('/stats')}><Icon name="chart" /><span className="grow">{t('Statistiques de ce compte')}</span><Icon name="right" size={16} /></button>
          {a.platform !== 'tiktok' && (
            <button type="button" className="set-row" onClick={() => goTo('/commentaires')}><Icon name="comment" /><span className="grow">{t('Commentaires de ce compte')}</span><Icon name="right" size={16} /></button>
          )}
          <Link to={`/reglages/notifications?compte=${encodeURIComponent(key)}`} className="set-row"><Icon name="bell" /><span className="grow">{t('Notifications de ce compte')}</span><Icon name="right" size={16} /></Link>
        </nav>}

        {!gone && (a.platform === 'youtube' || a.platform === 'tiktok') && (
          <section className="card col acc-panel-card" aria-labelledby="acc-pub">
            <h3 id="acc-pub" className="acc-panel-h">{t('Publication')}</h3>
            {a.platform === 'tiktok' && (
              <p className="small" style={{ margin: 0 }}>
                {t('Publication directe : {v}', { v: a.can_direct ? t('oui') : t('non') })} · {t('Brouillons : {v}', { v: a.can_draft ? t('oui') : t('non') })}
              </p>
            )}
            {a.platform === 'youtube' && (
              <label className={`check small${manage ? '' : ' disabled'}`}>
                <input type="checkbox" checked={!!a.public_domain_only} disabled={!manage || working === 'pd'}
                       onChange={e => { const v = e.target.checked; run('pd', () => setYoutubeAccount(org, a.id, { public_domain_only: v }),
                         v ? t('Cette chaîne n’accepte plus que des œuvres du domaine public.') : t('Réglage « domaine public seulement » retiré.')) }} />
                <span>{t('N’accepter que le domaine public')}<br /><span className="muted tiny">{t('Refuse les vidéos marquées « Œuvre protégée » ou « Droits inconnus », pour éviter les réclamations de droits d’auteur.')}</span></span>
              </label>
            )}
          </section>
        )}

        <section className="card col acc-panel-card" aria-labelledby="acc-groups">
          <h3 id="acc-groups" className="acc-panel-h">{t('Groupes')}</h3>
          {mine.length ? (
            <div className="row" style={{ gap: 6 }}>
              {mine.map(g => <Link key={g.id} to={`/partage?groupe=${g.id}`} className="chip"><GroupAvatar group={g} />{g.name}</Link>)}
            </div>
          ) : <p className="small muted" style={{ margin: 0 }}>{t('Dans aucun groupe.')}</p>}
          {/* Partager = ajouter quelqu'un à un groupe : un compte seul se partage en créant un groupe avec lui (titre et
              photo du compte proposés). Seulement pour mes comptes : un groupe ne contient que ceux de sa propriétaire. */}
          {a.mine !== false && !gone && (
            <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => setNewGroup(true)}>
              <Icon name="plus" size={16} />{t('Nouveau groupe avec ce compte')}
            </button>
          )}
          <Link to="/partage" className="small">{t('Organiser en groupes et partager : Partage')}</Link>
        </section>
        {newGroup && <GroupEditor group={null} initialAccounts={[key]} onClose={() => setNewGroup(false)}
                                  onSaved={async g => { setNewGroup(false); await reloadGroups(); nav(`/partage?groupe=${g.id}`) }} />}

        {!gone && <WhoHasAccess a={a} />}

        {me?.is_superadmin && a.mode === 'routine' && (
          <p className="tiny muted" style={{ margin: 0 }}>{t('Équipe Chapote : compte géré par la routine Claude (sans connexion officielle).')}</p>
        )}

        {err && <Msg kind="err">{err}</Msg>}

        {manage && gone && (
          <section className="col acc-panel-danger" aria-label={t('Propriétaire du compte')}>
            <button type="button" className="btn btn-danger" onClick={() => setErasing(true)}><Icon name="trash" size={16} />{t('Supprimer les données…')}</button>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Publications, chiffres et réglages de ce compte dans Chapote. Votre Google Drive n’est pas touché, sauf si vous le demandez.')}</p>
          </section>
        )}
        {erasing && <EraseAccountSheet a={a} onClose={() => setErasing(false)}
                                       onDone={text => { setErasing(false); onChanged({ kind: 'ok', text }, true) }} />}
        {manage && !gone && (
          <section className="col acc-panel-danger" aria-label={t('Propriétaire du compte')}>
            <button type="button" className="btn" onClick={() => setOwner(true)}>{t('Changer de propriétaire…')}</button>
            <button type="button" className="btn btn-danger" disabled={working === 'remove'} onClick={remove}>
              {a.mode === 'routine' ? t('Retirer le compte') : t('Déconnecter le compte')}
            </button>
          </section>
        )}
        {owner && (
          <ChangeOwnerSheet a={a} name={name} onClose={() => setOwner(false)}
                            onDone={text => { setOwner(false); onChanged({ kind: 'ok', text }) }} />
        )}
      </div>
    </div>,
    document.body,
  )
}

function Kpi({ label, value, delta }: { label: string; value: ReactNode; delta?: number | null }) {
  return (
    <div className="kpi">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {delta != null && <div className="kpi-sub"><Delta value={delta} /> {t('en 7 jours')}</div>}
    </div>
  )
}

/** Changer de propriétaire : vers une autre personne, qui doit accepter. Rien ne change d'ici là. */
function ChangeOwnerSheet({ a, name, onClose, onDone }: { a: ManagedAccount; name: string; onClose: () => void; onDone: (text: string) => void }) {
  const [email, setEmail] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(''); setBusy(true)
    try {
      await transferAccount(a.org_id ?? null, a, { to_email: email.trim() })
      onDone(t('Proposition envoyée à {email} : {account} changera de propriétaire quand cette personne acceptera.', { email: email.trim(), account: name }))
    } catch (ex) { setErr((ex as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={t('Changer de propriétaire')} onClose={onClose} labelledBy="owner-title">
      <form className="col" style={{ gap: 14 }} onSubmit={submit}>
        <p className="small muted" style={{ margin: 0 }}>
          {t('{account} partira chez cette personne avec son planning à venir, ses chiffres et ses vidéos. Les publications déjà parties restent dans votre historique.', { account: name })}
        </p>
        <label className="field">{t('Adresse e-mail de la personne')}
          <input className="input" type="email" value={email} onChange={e => setEmail(e.target.value)} required autoFocus autoComplete="off" />
          <span className="field-hint">{t('Elle verra la proposition sur sa page Comptes et aura 14 jours pour l’accepter. Rien ne change d’ici là.')}</span>
        </label>
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row-nw">
          <button type="button" className="btn grow" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary grow" disabled={busy || !email.trim()}>{t('Proposer')}</button>
        </div>
      </form>
    </Sheet>
  )
}

/** « Qui a accès » à ce compte : son propriétaire et les membres de ses groupes (avec le nom du groupe), lus sur le
 *  serveur. Masqué si la liste n'est pas lisible (niveau insuffisant, ancien serveur). La gestion reste dans Partage. */
function WhoHasAccess({ a }: { a: ManagedAccount }) {
  const { groups } = useSession()
  const [list, setList] = useState<AccountAccessPerson[] | null>(null)
  const via = (p: AccountAccessPerson) => {
    if (p.owner) return t('Propriétaire')
    const names = p.scope.groups.map(id => groups.find(g => g.id === id)?.name).filter(Boolean) as string[]
    return names.length ? names.join(', ') : p.scope.groups.length ? t('Par un groupe') : null
  }
  useEffect(() => {
    let alive = true
    accountAccess(a.platform, a.id, a.org_id ?? null).then(l => { if (alive) setList(l) }).catch(() => { if (alive) setList(null) })
    return () => { alive = false }
  }, [a.platform, a.id, a.org_id])
  if (!list) return null
  return (
    <section className="card col acc-panel-card" aria-labelledby="acc-access">
      <h3 id="acc-access" className="acc-panel-h">{t('Qui a accès')}</h3>
      <ul className="list">
        {list.map(p => (
          <li key={p.email} className="row-nw" style={{ gap: 10 }}>
            <Avatar src={null} name={p.name || p.email} size="sm" />
            <span className="col grow" style={{ gap: 0, minWidth: 0 }}>
              <span className="strong ellipsis">{p.you ? t('Vous') : p.name || p.email}</span>
              <span className="tiny muted ellipsis">{[t(ROLE_LABEL[p.role] || 'Lecture seule'), via(p), p.pending && t('En attente')].filter(Boolean).join(' · ')}</span>
            </span>
          </li>
        ))}
      </ul>
      <Link to="/partage" className="small">{t('Gérer dans Partage')}</Link>
    </section>
  )
}
