// Fiche d'un compte (/comptes?compte=<platform>:<id>) : panneau à droite sur ordinateur, plein écran sur téléphone.
// Tout ce qui concerne UN compte est ici, pas sur la ligne de la liste : état et reconnexion, chiffres,
// raccourcis (planning, statistiques, commentaires, notifications), réglages de publication, groupes (le ranger dans un
// groupe existant ou nouveau ; gérés dans Mes réseaux › Groupes) et « Qui a accès » (géré dans Partage), lien vers le profil chez la plateforme, puis, pour
// le propriétaire du compte seulement (la personne à qui il appartient ; le serveur le dit par `can_manage`),
// « Changer de propriétaire » et « Déconnecter le compte ». Le serveur applique la même règle.
// Compte déconnecté (gardé, statut « disconnected ») : « Reconnecter » et, pour le propriétaire, « Supprimer les données ».
// Un compte né d'un formulaire de Chapote (émission de podcast) montre aussi ses réglages (ACCOUNT_SETTINGS).
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type ComponentType, type FormEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link, useNavigate } from 'react-router-dom'
import { PLATFORM_LABEL, syncAccount, type Group, type Platform } from '../../../lib/api'
import { disconnect, transferAccount } from './api'
import { canManage, type ManagedAccount } from './api'
import { accountAccess, type AccountAccessPerson } from '../sharing'
import { Avatar, Delta, Icon, Msg, Sheet, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { metricWord } from '../../../core/socle/planning-actions.ts'
import { cap, fmtDateTime, short } from '../../../lib/format'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { accountKey, canReconnectAccount, isDisconnected, profileUrl, stateOf } from './accounts-logic'
import { EraseAccountSheet } from './EraseAccount'
import { can, cmPlatform, upgradeOf } from '../../../platforms'
import { GroupAvatar } from '../../../ui/GroupAvatar'
import { GroupEditor, type ManagedGroup } from '../sharing'
import { AddToGroupSheet } from './AccountsBulk'
import { joinableGroups } from './accounts-logic'

const ROLE_LABEL = { admin: 'Admin', editor: 'Peut publier', viewer: 'Lecture seule' } as const

/** Réglages propres au compte, chargés avec la fiche : `owner` = la personne à qui il appartient (réglages réservés),
 *  `onChanged` : message après un enregistrement (nom ou image du compte changés). */
type SettingsProps = { id: number; onChanged: (text: string) => void }
const ACCOUNT_SETTINGS: Partial<Record<Platform, ComponentType<SettingsProps>>> = {
  podcast: lazy(() => import('./PodcastSettings')),
}

export function AccountSheet({ a, groups, busy, onClose, onReconnect, onChanged }: {
  a: ManagedAccount; groups: Group[]; busy: boolean; onClose: () => void; onReconnect: () => void
  /** Après une action : message à afficher sur la page, `gone` si le compte n'est plus dans la liste. */
  onChanged: (msg: { kind: 'ok' | 'err' | 'info'; text: string }, gone?: boolean) => void
}) {
  const { me, config, setAccount, reloadGroups } = useSession()
  const nav = useNavigate()
  const dlg = useRef<HTMLDialogElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const mounted = useRef(false)
  const [err, setErr] = useState('')
  const [working, setWorking] = useState<string | null>(null)
  const [owner, setOwner] = useState(false)
  const [erasing, setErasing] = useState(false)
  const [newGroup, setNewGroup] = useState(false)
  const [joining, setJoining] = useState(false)
  const name = a.name || a.username || PLATFORM_LABEL[a.platform]
  const key = accountKey(a)
  const st = stateOf(a)
  const manage = canManage(a)
  const reader = a.role === 'viewer'
  const reconnectable = canReconnectAccount(a)
  const org = a.org_id ?? null
  const gone = isDisconnected(a)
  // Ce qui est propre à la plateforme (type de compte, nouvelles permissions, section Publication) : registre du site.
  // Plateforme inconnue (valeur de l'API absente du registre) : replis de l'ancien code (cmPlatform, upgradeOf, can).
  const cm = cmPlatform(a.platform)
  const statsNote = cm?.statsPending?.(config) ?? null
  const SheetPublication = cm?.SheetPublication
  const Settings = ACCOUNT_SETTINGS[a.platform]
  // Déconnecté : ses groupes viennent de la liste des comptes (les groupes n'exposent que les comptes actifs).
  const mine = gone ? groups.filter(g => a.groups?.includes(g.id))
    : groups.filter(g => g.accounts.some(x => x.platform === a.platform && x.id === a.id))
  const joinable = gone ? [] : joinableGroups(groups as ManagedGroup[], [a])

  useLayoutEffect(() => {
    const d = dlg.current
    mounted.current = true
    if (d && !d.open) d.showModal()
    box.current?.focus()
    // close() rend le focus à l'élément d'origine ; retirée du document encore ouverte, la fiche ne le rendrait pas.
    return () => { mounted.current = false; d?.close() }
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

  const profile = profileUrl(a)
  const stats = a.stats_available && a.stats ? a.stats : null
  const kpis = (stats ? [
    { label: t('Abonnés'), value: stats.followers, delta: stats.delta_followers },
    { label: cap(t(metricWord(a.platform, 'views'))), value: stats.views, delta: stats.delta_views },
    { label: t('J’aime'), value: stats.likes, delta: null },
    { label: a.platform === 'podcast' ? t('Épisodes') : t('Vidéos'), value: stats.videos, delta: null },
  ] : []).filter(k => k.value != null)
  return createPortal(
    // Échap la ferme (natif). Le close d'une feuille ouverte par-dessus remonte jusqu'ici par l'arbre React : seul le
    // sien compte, et seulement si la fiche est encore fermée (effet rejoué par React en développement).
    <dialog ref={dlg} className="acc-panel-back" aria-labelledby="acc-panel-title" onClick={onClose}
            onClose={e => { if (e.target === e.currentTarget && mounted.current && !e.currentTarget.open) onClose() }}>
      <div className="acc-panel" ref={box} tabIndex={-1} onClick={e => e.stopPropagation()}>
        <div className="acc-panel-head">
          <Avatar src={a.avatar_url} name={name} platform={a.platform} />
          <div className="col grow" style={{ gap: 0, minWidth: 0 }}>
            <h1 id="acc-panel-title" className="ellipsis acc-panel-title">{name}</h1>
            <span className="small muted ellipsis">
              {cm?.kindLabel?.() ?? PLATFORM_LABEL[a.platform]}{can(a.platform, 'hasCategory') && a.category ? ` · ${a.category}` : ''}{a.owner && a.mine === false ? ` · ${t('De {owner}', { owner: a.owner })} · ${t(ROLE_LABEL[a.role || 'viewer'])}` : ''}
            </span>
          </div>
          <button type="button" className="btn btn-ghost icon-btn btn-sm" aria-label={t('Fermer')} onClick={onClose}><Icon name="close" /></button>
        </div>
        {profile && (
          <a href={profile} target="_blank" rel="noopener noreferrer" className="small" style={{ alignSelf: 'flex-start' }}>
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
            <p className="small" style={{ margin: 0 }}>{upgradeOf(a.platform).text()}</p>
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
          {statsNote && <p className="tiny muted" style={{ margin: 0 }}>{statsNote}</p>}
        </section>

        {/* Seulement les chiffres connus : pas de tuiles « — » (même fiche pour toutes les plateformes). */}
        {kpis.length > 0 && !gone && (
          <section className="acc-kpis" aria-label={t('Chiffres')}>
            {kpis.map(k => <Kpi key={k.label} label={k.label} value={short(k.value)} delta={k.delta} />)}
          </section>
        )}

        {Settings && !gone && (
          <Suspense fallback={<Skeleton h={160} />}>
            <Settings id={a.id} onChanged={text => onChanged({ kind: 'ok', text })} />
          </Suspense>
        )}

        {!gone && <nav className="card set-card set-list" aria-label={t('Raccourcis')}>
          <button type="button" className="set-row" onClick={() => goTo('/planning')}><Icon name="calendar" /><span className="grow">{t('Planning de ce compte')}</span><Icon name="right" size={16} /></button>
          <button type="button" className="set-row" onClick={() => goTo('/stats')}><Icon name="chart" /><span className="grow">{t('Statistiques de ce compte')}</span><Icon name="right" size={16} /></button>
          {can(a.platform, 'comments', true) && (
            <button type="button" className="set-row" onClick={() => goTo('/commentaires')}><Icon name="comment" /><span className="grow">{t('Commentaires de ce compte')}</span><Icon name="right" size={16} /></button>
          )}
          <Link to={`/reglages/notifications?compte=${encodeURIComponent(key)}`} className="set-row"><Icon name="bell" /><span className="grow">{t('Notifications de ce compte')}</span><Icon name="right" size={16} /></Link>
        </nav>}

        {!gone && SheetPublication && (
          <section className="card col acc-panel-card" aria-labelledby="acc-pub">
            <h3 id="acc-pub" className="acc-panel-h">{t('Publication')}</h3>
            <SheetPublication a={a} org={org} manage={manage} working={working} run={run} />
          </section>
        )}

        <section className="card col acc-panel-card" aria-labelledby="acc-groups">
          <h3 id="acc-groups" className="acc-panel-h">{t('Groupes')}</h3>
          {mine.length ? (
            <div className="row" style={{ gap: 6 }}>
              {mine.map(g => <Link key={g.id} to={(g as ManagedGroup).can_share ? `/comptes/groupes?groupe=${g.id}` : '/partage?vue=avec-moi'} className="chip"><GroupAvatar group={g} />{g.name}</Link>)}
            </div>
          ) : <p className="small muted" style={{ margin: 0 }}>{t('Dans aucun groupe.')}</p>}
          {/* Partager = ajouter quelqu'un à un groupe : un compte seul se partage en créant un groupe avec lui (titre et
              photo du compte proposés). Seulement pour mes comptes : un groupe ne contient que ceux de sa propriétaire. */}
          {(joinable.length > 0 || (a.mine !== false && !gone)) && (
            <div className="row" style={{ gap: 6 }}>
              {joinable.length > 0 && (
                <button type="button" className="btn btn-sm" onClick={() => setJoining(true)}>
                  <Icon name="plus" size={16} />{t('Ajouter à un groupe existant')}
                </button>
              )}
              {a.mine !== false && !gone && (
                <button type="button" className="btn btn-sm" onClick={() => setNewGroup(true)}>
                  <Icon name="plus" size={16} />{t('Nouveau groupe avec ce compte')}
                </button>
              )}
            </div>
          )}
          <Link to="/comptes/groupes" className="small">{t('Gérer les groupes')}</Link>
        </section>
        {joining && <AddToGroupSheet picked={[a]} existingOnly onClose={() => setJoining(false)}
                                     onDone={m => { setJoining(false); onChanged(m) }} />}
        {newGroup && <GroupEditor group={null} initialAccounts={[key]} onClose={() => setNewGroup(false)}
                                  onSaved={async g => { setNewGroup(false); await reloadGroups(); nav(`/comptes/groupes?groupe=${g.id}`) }} />}

        {!gone && <WhoHasAccess a={a} />}

        {me?.is_superadmin && a.mode === 'routine' && (
          <p className="tiny muted" style={{ margin: 0 }}>{t('Équipe Chapote : compte géré par la routine Claude (sans connexion officielle).')}</p>
        )}

        {err && <Msg kind="err">{err}</Msg>}

        {manage && gone && (
          <section className="col acc-panel-danger" aria-label={t('Propriétaire du compte')}>
            <button type="button" className="btn btn-danger" onClick={() => setErasing(true)}><Icon name="trash" size={16} />{t('Supprimer les données…')}</button>
            <p className="tiny muted" style={{ margin: 0 }}>{t('Publications, fichiers, chiffres et réglages de ce compte dans Chapote. Un Google Drive relié n’est pas touché, sauf si vous le demandez.')}</p>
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
    </dialog>,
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
