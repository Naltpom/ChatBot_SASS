// Page Comptes : les comptes où Chapote publie (les miens et ceux partagés avec moi). Une action principale,
// « Connecter un compte » ; au-dessus de la liste, un bloc « À traiter » seulement s'il y a quelque chose à faire
// (compte à reconnecter, permissions à donner, changement de propriétaire proposé, demande de reprise reçue) ;
// puis la liste, triée (à traiter d'abord, puis plateforme et nom), avec des outils qui apparaissent selon le
// nombre de comptes (accounts-logic.ts). Une ligne ouvre la fiche du compte (?compte=<platform>:<id>), où se font
// toutes ses actions. Les groupes et le partage se gèrent dans Partage. La liste ignore le filtre « Afficher ».
// Sous la liste, les chaînes Twitch de Clip Maker (AccountsTwitch.tsx), à part : Twitch ne publie rien.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import {
  acceptTransfer, cancelTransfer, declineTransfer, getTransfers, startOAuth, syncAccount,
  PLATFORM_LABEL, type Platform, type Transfer,
} from '../api'
import {
  acceptAccountRequest, cancelAccountRequest, declineAccountRequest, disputeAccountRequest, getAccountRequests,
  type AccountRequest, type ManagedAccount, getAllAccounts,
} from '../api/comptes'
import { PlatformLogo } from '../components/PlatformLogo'
import { Avatar, Empty, Icon, Msg, Sheet, Skeleton } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import { MoreMenu } from '../components/CommentCard'
import { SearchBox } from '../components/list'
import { short } from '../format'
import { useLoad, useSession } from '../session'
import { useChangedOrMount, useNow } from '../hooks'
import { t } from '../i18n'
import {
  accountKey, addChoices, applyFilter, bulkTargets, canReconnectAccount, connectEnabled, connectsByForm, filterChips, initiallyOpen, isDisconnected, listTools, parseAccountKey, problemOf, sectionsOf, sectionState,
  sortAccounts, stateOf, toggleKey, toggleSection, SECTION_PAGE, type Filter, type Section,
} from './accounts-logic'
import { patchNotifSettings } from '../api/notifications'
import { GiveAccessSheet } from '../components/groups'
import type { ManagedGroup } from '../api/partage'
import { AccountSheet } from './AccountSheet'
import { AddToGroupSheet, canAddToGroup, ReconnectPanel } from './AccountsBulk'
import { AccountsTwitch } from './AccountsTwitch'
import { needsReconnect, planReconnect, progress as queueProgress, syncQueue, type ReconnectQueue } from './reconnect-logic'
import { loadQueue, saveQueue } from './reconnect-store'
import { CM_PLATFORMS, upgradeOf } from '../platforms'
import { reconnectShow, type PodcastShow } from '../api/podcasts'
import { ShowForm } from './podcasts/ShowForm'
import './accounts.css'
import { GroupAvatar } from '../components/GroupAvatar'

// Aides et libellés de connexion par plateforme : registre du site (platforms.ts).
type Flash = { kind: 'err' | 'ok' | 'info'; text: string } | null

export default function Accounts() {
  const { config, groups, reloadGroups, me, spaces } = useSession()
  const loc = useLocation()
  const [params, setParams] = useSearchParams()
  const accounts = useLoad(() => getAllAccounts(), ['all'])
  const transfers = useLoad(() => getTransfers().catch(() => null), [])
  const requests = useLoad(() => getAccountRequests().catch(() => null), [])
  const [msg, setMsg] = useState<Flash>(
    (loc.state as { flash?: string } | null)?.flash ? { kind: 'ok', text: (loc.state as { flash: string }).flash } : null)
  const [busy, setBusy] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const [q, setQ] = useState('')
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)

  // Déconnectés (gardés jusqu'à « Supprimer les données ») : à part, en bas, hors des outils de la liste.
  const all = useMemo(() => sortAccounts((accounts.data || []).filter(a => !isDisconnected(a))), [accounts.data])
  const gone = useMemo(() => sortAccounts((accounts.data || []).filter(isDisconnected)), [accounts.data])
  const tools = listTools(all.length)
  const shown = useMemo(() => applyFilter(all, tools.chips ? filter : 'all', tools.search ? q : ''), [all, filter, q, tools.chips, tools.search])
  // Sélection en lot (≥ 50 comptes, spec §1.1) : cases par compte et « Tout le groupe » ; gardée quand le filtre ou la
  // recherche change, vidée après une action ou « Annuler ». Actions : actualiser, donner accès, ajouter à un groupe,
  // reconnecter à la suite (AccountsBulk.tsx), notifications.
  const [selecting, setSelecting] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(() => new Set())
  const [sharing, setSharing] = useState<string[] | null>(null)
  const [grouping, setGrouping] = useState<ManagedAccount[] | null>(null)
  const stopSelecting = () => { setSelecting(false); setSelected(new Set()) }
  const bulk = bulkTargets(selected, all)
  const toReconnect = all.filter(needsReconnect)

  // Reconnexion en lot (reconnect-logic.ts) : la file survit aux allers-retours chez la plateforme (sessionStorage).
  // Chaque relecture des comptes la met à jour ; la première après l'arrivée sur la page compte comme un retour.
  const [queue, setQueueState] = useState<ReconnectQueue | null>(() => loadQueue())
  const setQueue = (q: ReconnectQueue | null) => { saveQueue(q); setQueueState(q) }
  const returned = useRef(true)
  useEffect(() => {
    if (!queue || !accounts.data || accounts.loading) return
    const next = syncQueue(queue, accounts.data, returned.current, Date.now())
    returned.current = false
    if (next !== queue) setQueue(next)
  }, [accounts.data, accounts.loading]) // eslint-disable-line react-hooks/exhaustive-deps -- queue lu à ce moment : la file avance à chaque relecture des comptes, pas quand l'effet vient de la mettre à jour
  const startReconnect = () => {
    const plan = planReconnect(all, selected, canReconnectAccount, Date.now())
    stopSelecting()
    const notes = [
      plan.notAllowed.length ? t('{n} compte(s) écarté(s) : seul leur propriétaire peut les reconnecter', { n: plan.notAllowed.length }) : null,
      plan.upToDate.length ? t('{n} déjà à jour', { n: plan.upToDate.length }) : null,
    ].filter(Boolean)
    setMsg(notes.length ? { kind: 'info', text: notes.join(' · ') + '.' } : null)
    returned.current = false
    setQueue(plan.queue)
  }
  const stopReconnect = (q: ReconnectQueue) => {
    const p = queueProgress(q)
    setQueue(null)
    setMsg({ kind: 'ok', text: t('{done} reconnecté(s), {skipped} passé(s).', { done: p.done, skipped: p.skipped }) })
  }
  const notifyAll = async (mode: 'none' | 'important') => {
    const changes = Object.fromEntries(bulk.notify.map(a => [accountKey(a), { mode, off: [] as string[] }]))
    await act('bulk-notif', () => patchNotifSettings({ accounts: changes }),
      mode === 'none' ? t('Notifications coupées pour {n} compte(s).', { n: bulk.notify.length })
        : t('Seulement l’important pour {n} compte(s).', { n: bulk.notify.length }))
    stopSelecting()
  }

  // Fiche ouverte : ?compte=tiktok:12 ; anciens liens des notifications (?reconnect=…) : même fiche.
  useEffect(() => {
    const legacy = params.get('reconnect')
    if (legacy && parseAccountKey(legacy)) setParams(p => { p.delete('reconnect'); p.set('compte', legacy); return p }, { replace: true })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule fois à l'arrivée : un lien ?reconnect= devient ?compte= ; params et setParams sont lus à ce moment
  const openKey = params.get('compte')
  const open = openKey ? [...all, ...gone].find(a => accountKey(a) === openKey) : undefined
  const openSheet = (a: ManagedAccount) => setParams(p => { p.set('compte', accountKey(a)); return p })
  const closeSheet = () => setParams(p => { p.delete('compte'); return p }, { replace: true })
  // Lien vers un compte qui n'est plus là (déconnecté, plus partagé) : on le dit au lieu de ne rien ouvrir.
  const openChanged = useChangedOrMount(openKey, accounts.data, accounts.loading)
  if (openChanged && openKey && accounts.data && !accounts.loading && !open) setMsg({ kind: 'info', text: t('Ce compte a été déconnecté, ou il n’est plus partagé avec vous.') })
  useEffect(() => {
    if (openKey && accounts.data && !accounts.loading && !open) closeSheet()
  }, [openKey, accounts.data, accounts.loading]) // eslint-disable-line react-hooks/exhaustive-deps -- open dérive de l'adresse et des comptes ; closeSheet, recréée à chaque rendu, est lue à ce moment : la fiche ne se ferme que si la fiche demandée ou les comptes changent

  const enabled = (p: Platform) => connectEnabled(config, p)
  const choices = addChoices(config)
  const [creating, setCreating] = useState(false)
  // Un nouveau compte se connecte dans mon tiroir (null) ; dans le groupe d'une autre personne : depuis la fiche du groupe.
  // Une émission de podcast n'a pas de page de connexion : son formulaire la crée.
  const connect = async (p: Platform, where: number | null = null, opts: { commentsTest?: boolean } = {}) => {
    setMsg(null)
    if (connectsByForm(p)) { setCreating(true); return }
    setBusy(p)
    try { window.location.assign((await startOAuth(p, where, opts)).authorize_url) }
    catch (e) { setMsg({ kind: 'err', text: (e as Error).message }); setBusy(null) }
  }
  const reconnect = (a: ManagedAccount) => {
    const name = a.name || PLATFORM_LABEL[a.platform]
    if (connectsByForm(a.platform)) act(a.platform, () => reconnectShow(a.id, a.org_id ?? null), t('{account} est reconnecté.', { account: name }))
    else connect(a.platform, a.org_id ?? null)
  }
  // Émission créée : la liste est relue avant d'ouvrir sa fiche (adresse du flux, inscription sur les plateformes).
  const created = async (s: PodcastShow) => {
    setCreating(false); setAdding(false)
    const list = await getAllAccounts().catch(() => null)
    if (list) accounts.setData(list)
    reloadGroups()
    setMsg({ kind: 'ok', text: t('Émission « {title} » connectée : inscrivez son flux sur les plateformes d’écoute.', { title: s.title }) })
    setParams(p => { p.set('compte', `podcast:${s.id}`); return p })
  }
  const reloadAll = () => { accounts.reload(); transfers.reload(); requests.reload(); reloadGroups() }
  const act = async (id: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(id); setMsg(null)
    try { await fn(); setMsg({ kind: 'ok', text: ok }); reloadAll() }
    catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) } finally { setBusy(null) }
  }

  // Tout actualiser : les comptes que je peux actualiser (pas en lecture seule, ni à reconnecter, ni gérés par la routine).
  const refreshable = all.filter(a => a.mode !== 'routine' && !a.needs_reconnect && a.role !== 'viewer')
  const refreshAll = async (list: ManagedAccount[] = refreshable) => {
    setBusy('all'); setMsg(null)
    let ok = 0, recent = 0, reconnect = 0, failed = 0
    for (let i = 0; i < list.length; i++) {
      setProgress({ done: i, total: list.length })
      try {
        const r = await syncAccount(list[i].org_id ?? null, list[i])
        if (r?.needs_reconnect) reconnect++
        else ok++
      } catch (e) {
        if ((e as { status?: number }).status === 429) recent++
        else failed++
      }
    }
    setProgress(null); setBusy(null)
    const parts = [ok > 1 ? t('{n} comptes actualisés', { n: ok }) : t('{n} compte actualisé', { n: ok })]
    if (recent) parts.push(recent > 1 ? t('{n} déjà actualisés récemment', { n: recent }) : t('{n} déjà actualisé récemment', { n: recent }))
    if (reconnect) parts.push(t('{n} à reconnecter', { n: reconnect }))
    if (failed) parts.push(t('{n} en erreur', { n: failed }))
    setMsg({ kind: failed || reconnect ? 'info' : 'ok', text: parts.join(' · ') + '.' })
    reloadAll()
  }

  const menu = [
    ...(refreshable.length ? [{ label: busy === 'all' && progress ? t('Actualisation {done}/{total}…', progress) : t('Tout actualiser'), onClick: () => { refreshAll() } }] : []),
    // Équipe Chapote : connexion YouTube avec la permission « commentaires » en attente de validation Google.
    // Outil interne (équipe) pour la validation par Google de la permission « commentaires » de YouTube : propre à
    // YouTube, pas une liste de plateformes.
    ...(me?.is_superadmin && enabled('youtube') ? [{ label: t('Connexion de test : commentaires YouTube (équipe)'), onClick: () => connect('youtube', null, { commentsTest: true }) }] : []),
  ]
  const loaded = !!accounts.data

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Mes réseaux')}</h1>
        </div>
        {loaded && all.length > 0 && (
          <div className="row-nw" style={{ gap: 4 }}>
            <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}><Icon name="plus" />{t('Connecter un compte')}</button>
            <MoreMenu items={menu} />
          </div>
        )}
      </div>
      {msg && <Msg kind={msg.kind}>{msg.text}</Msg>}
      {accounts.error && <Msg kind="err">{accounts.error}</Msg>}

      {queue && <ReconnectPanel queue={queue} accounts={all} hint={p => (CM_PLATFORMS[p].reconnectHint ? CM_PLATFORMS[p].connectHint() : null)} onChange={setQueue} onStop={stopReconnect} onReload={reloadAll} />}

      <TodoBlock accounts={all} transfers={transfers.data} requests={requests.data} busy={busy} highlight={Number(params.get('demande')) || null}
                 onOpen={openSheet} onReconnect={reconnect} onAct={act} queued={queue != null} />

      {!loaded && accounts.loading && <Skeleton h={64} n={4} />}
      {loaded && all.length === 0 && (
        <Empty title={t('Connectez votre premier compte')} icon="users">
          <p style={{ marginTop: 0 }}>{t('Chapote publie vos vidéos et lit vos commentaires sur TikTok, YouTube, Instagram, Threads et Facebook. Choisissez la plateforme : sa page de connexion s’ouvre.')}</p>
          <PlatformChoices first platforms={choices} enabled={enabled} busy={busy} onPick={p => connect(p)} />
        </Empty>
      )}

      {loaded && all.length > 0 && (
        <>
          {(tools.chips || tools.search) && (
            <div className="col" style={{ gap: 10 }}>
              {tools.chips && <FilterBar list={all} value={filter} onChange={setFilter} />}
              {tools.search && <SearchBox value={q} onChange={setQ} label={t('Rechercher un compte')} />}
              {tools.sections && (
                <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} aria-pressed={selecting}
                        onClick={() => (selecting ? stopSelecting() : setSelecting(true))}>
                  <Icon name="check" size={16} />{selecting ? t('Annuler la sélection') : t('Sélectionner')}
                </button>
              )}
              {tools.sections && selecting && toReconnect.length > 0 && (
                <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }}
                        onClick={() => setSelected(new Set(toReconnect.map(accountKey)))}>
                  {t('Tous les comptes à traiter ({n})', { n: toReconnect.length })}
                </button>
              )}
            </div>
          )}
          {shown.length === 0 ? (
            <p className="muted small">{q ? t('Aucun compte ne correspond à « {q} ».', { q }) : t('Aucun compte ici.')}</p>
          ) : tools.sections ? (
            <Sections list={shown} groups={groups} openKey={openKey} onOpen={openSheet} forceOpen={!!q || filter !== 'all'}
                      selection={selecting ? { selected, onToggle: k => setSelected(s => toggleKey(s, k)), onToggleAll: ks => setSelected(s => toggleSection(s, ks)) } : null} />
          ) : (
            <ul className="list card acc-list" style={{ padding: '4px 8px' }} aria-label={t('Comptes')}>
              {shown.map(a => <AccountLine key={accountKey(a)} a={a} current={openKey === accountKey(a)} onOpen={() => openSheet(a)} />)}
            </ul>
          )}
          {gone.length > 0 && <Disconnected list={gone} openKey={openKey} onOpen={openSheet} />}
          <p className="small muted">{t('Pour organiser vos comptes en groupes ou les partager :')} <Link to="/partage">{t('Partage')}</Link></p>
          {selecting && (
            <div className="card row acc-bulk" role="toolbar" aria-label={t('Actions sur la sélection')}>
              <span className="strong">{selected.size > 1 ? t('{n} sélectionnés', { n: selected.size }) : t('{n} sélectionné', { n: selected.size })}</span>
              <button type="button" className="btn btn-sm" disabled={!bulk.refresh.length || busy != null}
                      onClick={async () => { await refreshAll(bulk.refresh); stopSelecting() }}>
                <Icon name="refresh" size={16} />{t('Actualiser les chiffres')}
              </button>
              <button type="button" className="btn btn-sm" disabled={!bulk.share.length} onClick={() => setSharing(bulk.share.map(accountKey))}>
                <Icon name="share" size={16} />{t('Donner accès')}
              </button>
              <button type="button" className="btn btn-sm" disabled={!canAddToGroup(bulk.group, groups as ManagedGroup[], spaces)} onClick={() => setGrouping(bulk.group)}>
                <Icon name="plus" size={16} />{t('Ajouter à un groupe')}
              </button>
              <button type="button" className="btn btn-sm" disabled={!bulk.reconnect.length || queue != null} onClick={startReconnect}>
                <Icon name="refresh" size={16} />{t('Reconnecter')}
              </button>
              <button type="button" className="btn btn-sm" disabled={!bulk.notify.length || busy != null} onClick={() => notifyAll('important')}>
                <Icon name="bell" size={16} />{t('Seulement l’important')}
              </button>
              <button type="button" className="btn btn-sm" disabled={!bulk.notify.length || busy != null} onClick={() => notifyAll('none')}>
                {t('Aucune notification')}
              </button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={stopSelecting}>{t('Annuler')}</button>
            </div>
          )}
        </>
      )}
      {loaded && all.length === 0 && gone.length > 0 && <Disconnected list={gone} openKey={openKey} onOpen={openSheet} />}
      <AccountsTwitch />
      {grouping && <AddToGroupSheet picked={grouping} onClose={() => setGrouping(null)}
                                    onDone={m => { setGrouping(null); stopSelecting(); setMsg(m); reloadAll() }} />}
      {sharing && <GiveAccessSheet initialAccounts={sharing} onClose={() => setSharing(null)}
                                   onDone={text => { setSharing(null); stopSelecting(); setMsg({ kind: 'ok', text }); reloadAll() }} />}

      {adding && (
        <Sheet title={t('Connecter un compte')} onClose={() => setAdding(false)}>
          <PlatformChoices platforms={choices} enabled={enabled} busy={busy} onPick={p => connect(p)} />
        </Sheet>
      )}
      {creating && <ShowForm show={null} onClose={() => { setCreating(false); reloadAll() }} onDone={created} />}
      {open && (
        <AccountSheet a={open} groups={groups} busy={busy === open.platform} onClose={closeSheet}
                      onReconnect={() => reconnect(open)}
                      onChanged={(m, gone) => { setMsg(m); if (gone) closeSheet(); reloadAll() }} />
      )}
    </>
  )
}

/** Comptes déconnectés : Chapote n'y a plus accès, ils gardent leurs groupes et leur planning en attente. */
function Disconnected({ list, openKey, onOpen }: { list: ManagedAccount[]; openKey: string | null; onOpen: (a: ManagedAccount) => void }) {
  return (
    <section className="col" style={{ gap: 6 }} aria-labelledby="acc-gone">
      <h2 id="acc-gone" className="acc-panel-h">{t('Déconnectés ({n})', { n: list.length })}</h2>
      <p className="small muted" style={{ margin: 0 }}>{t('Chapote n’y a plus accès. Reconnectez-les pour reprendre leurs publications en attente, ou supprimez leurs données.')}</p>
      <ul className="list card acc-list" style={{ padding: '4px 8px' }} aria-label={t('Comptes déconnectés')}>
        {list.map(a => <AccountLine key={accountKey(a)} a={a} current={openKey === accountKey(a)} onOpen={() => onOpen(a)} />)}
      </ul>
    </section>
  )
}

/** Choix de la plateforme : sa page de connexion s'ouvre (avec l'astuce utile pour chacune ; celle de TikTok sur le
 *  « compte de plus » n'a pas de sens pour un premier compte : `hideHintWhenFirst`). */
function PlatformChoices({ platforms, enabled, busy, onPick, first }: {
  platforms: Platform[]; enabled: (p: Platform) => boolean; busy: string | null; onPick: (p: Platform) => void; first?: boolean
}) {
  return (
    <div className="col" style={{ gap: 10, width: '100%', textAlign: 'left' }}>
      {platforms.map(p => (
        <button key={p} type="button" className="card row-nw" disabled={!enabled(p) || busy === p} onClick={() => onPick(p)}
                style={{ gap: 12, textAlign: 'left', cursor: enabled(p) ? 'pointer' : 'not-allowed', color: 'var(--text)', opacity: enabled(p) ? 1 : 0.6, width: '100%', border: '1px solid var(--border)' }}>
          <PlatformLogo platform={p} size={28} />
          <span className="col grow" style={{ gap: 2 }}>
            <span className="strong">{CM_PLATFORMS[p].connectLabel?.() ?? PLATFORM_LABEL[p]}</span>
            {!(first && CM_PLATFORMS[p].hideHintWhenFirst && enabled(p)) && <span className="tiny muted">{enabled(p) ? CM_PLATFORMS[p].connectHint() : CM_PLATFORMS[p].unavailable()}</span>}
          </span>
          {enabled(p) && <Icon name="right" size={18} />}
        </button>
      ))}
    </div>
  )
}

function FilterBar({ list, value, onChange }: { list: ManagedAccount[]; value: Filter; onChange: (f: Filter) => void }) {
  const chips = filterChips(list)
  // Le filtre choisi n'existe plus (plus rien à traiter) : retour à « Tous ».
  useEffect(() => { if (!chips.some(c => c.value === value)) onChange('all') }, [chips.map(c => c.value).join(), value]) // eslint-disable-line react-hooks/exhaustive-deps -- chips comparé par ses valeurs jointes (tableau neuf à chaque rendu) ; onChange est lu à ce moment
  const label = (f: Filter) => (f === 'all' ? t('Tous') : f === 'todo' ? t('À traiter') : PLATFORM_LABEL[f])
  return (
    <div className="chips chips-wrap" role="group" aria-label={t('Filtrer les comptes')}>
      {chips.map(c => (
        <button key={c.value} type="button" className="chip" aria-pressed={c.value === value} onClick={() => onChange(c.value)}
                aria-label={`${label(c.value)} ${c.count}${c.alert ? ` · ${t('à traiter')}` : ''}`}>
          {c.value !== 'all' && c.value !== 'todo' && <PlatformLogo platform={c.value} size={16} />}
          {label(c.value)} <span className="muted" style={{ fontWeight: 400 }}>{c.count}</span>
          {c.alert && <span className="acc-dot" aria-hidden="true" />}
        </button>
      ))}
    </div>
  )
}

/** Une ligne : avatar (logo de la plateforme en pastille), nom, état. Toute la ligne ouvre la fiche ; en mode
 *  sélection, une case à cocher au début et la ligne coche le compte. */
function AccountLine({ a, current, onOpen, checked }: { a: ManagedAccount; current: boolean; onOpen: () => void; checked?: boolean }) {
  const st = stateOf(a)
  const name = a.name || a.username || PLATFORM_LABEL[a.platform]
  const followers = a.stats_available && a.stats?.followers != null ? a.stats.followers : null
  return (
    <li>
      <button type="button" className="acc-line" aria-current={current || undefined} onClick={onOpen}
              {...(checked !== undefined ? { role: 'checkbox', 'aria-checked': checked } : {})}>
        {checked !== undefined && <input type="checkbox" checked={checked} readOnly tabIndex={-1} aria-hidden="true" />}
        <Avatar src={a.avatar_url} name={name} platform={a.platform} />
        <span className="acc-main">
          <span className="strong ellipsis">{name}</span>
          <span className="tiny muted ellipsis">
            <span className={`status-${st.tone}`}>{t(st.label)}</span>
            {followers != null && <> · {t('{n} abonnés', { n: short(followers) })}</>}
            {a.owner && a.mine === false && <> · {t('de {owner}', { owner: a.owner })}</>}
          </span>
        </span>
        <Icon name="right" size={18} />
      </button>
    </li>
  )
}

/** ≥ 50 comptes : sections par groupe (sinon par plateforme), repliables, affichées par tranches de 50. */
type Selection = { selected: ReadonlySet<string>; onToggle: (k: string) => void; onToggleAll: (keys: string[]) => void }

function Sections({ list, groups, openKey, onOpen, forceOpen, selection }: {
  list: ManagedAccount[]; groups: ReturnType<typeof useSession>['groups']; openKey: string | null; onOpen: (a: ManagedAccount) => void; forceOpen: boolean
  selection: Selection | null
}) {
  const sections = useMemo(() => sectionsOf(list, groups), [list, groups])
  const [open, setOpen] = useState<Set<string>>(() => initiallyOpen(sections))
  const [limit, setLimit] = useState<Record<string, number>>({})
  const toggle = (k: string) => setOpen(s => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n })
  return (
    <div className="col" style={{ gap: 10 }}>
      {sections.map(s => {
        const isOpen = forceOpen || open.has(s.key)
        const max = limit[s.key] ?? SECTION_PAGE
        const alerts = s.accounts.filter(a => problemOf(a)).length
        return (
          <section key={s.key} className="card acc-section">
            <div className="row-nw" style={{ gap: 8 }}>
              {selection && (() => {
                const keys = s.accounts.map(accountKey)
                const st = sectionState(selection.selected, keys)
                return (
                  <label className="check small" style={{ flex: 'none' }}>
                    <input type="checkbox" checked={st === 'all'} ref={el => { if (el) el.indeterminate = st === 'some' }}
                           onChange={() => selection.onToggleAll(keys)} />
                    <span className="sr-only">{t('Tout le groupe')}</span>
                  </label>
                )
              })()}
              <button type="button" className="acc-section-head grow" aria-expanded={isOpen} onClick={() => toggle(s.key)}>
                <SectionTitle s={s} />
                <span className="muted" style={{ fontWeight: 400 }}>{s.accounts.length}</span>
                {alerts > 0 && <span className="tiny status-danger">{t('{n} à traiter', { n: alerts })}</span>}
                <Icon name={isOpen ? 'up' : 'down'} size={18} />
              </button>
            </div>
            {isOpen && (
              <>
                <ul className="list acc-list">
                  {s.accounts.slice(0, max).map(a => {
                    const k = accountKey(a)
                    return selection
                      ? <AccountLine key={k} a={a} current={false} checked={selection.selected.has(k)} onOpen={() => selection.onToggle(k)} />
                      : <AccountLine key={k} a={a} current={openKey === k} onOpen={() => onOpen(a)} />
                  })}
                </ul>
                {s.accounts.length > max && (
                  <button type="button" className="btn btn-sm acc-more" onClick={() => setLimit(l => ({ ...l, [s.key]: max + SECTION_PAGE }))}>
                    {t('Afficher {n} de plus', { n: Math.min(SECTION_PAGE, s.accounts.length - max) })}
                  </button>
                )}
              </>
            )}
          </section>
        )
      })}
    </div>
  )
}

function SectionTitle({ s }: { s: Section<ManagedAccount> }) {
  if (s.kind === 'group') return <><GroupAvatar group={s.group} /><span className="ellipsis">{s.group.name}</span></>
  if (s.kind === 'platform') return <><PlatformLogo platform={s.platform} size={18} /><span>{PLATFORM_LABEL[s.platform]}</span></>
  return <span>{t('Sans groupe')}</span>
}

/** Un compte à reconnecter (ou à qui donner les nouvelles permissions), avec son bouton. */
function ProblemRow({ a, busy, compact, onOpen, onReconnect }: {
  a: ManagedAccount; busy: string | null; compact?: boolean; onOpen: (a: ManagedAccount) => void; onReconnect: (a: ManagedAccount) => void
}) {
  const p = problemOf(a)
  const name = a.name || a.username || PLATFORM_LABEL[a.platform]
  const can = canReconnectAccount(a)
  return (
    <div className="todo-row">
      <Avatar src={a.avatar_url} name={name} platform={a.platform} size="sm" />
      <span className="grow small">
        <button type="button" className="linkbtn strong" onClick={() => onOpen(a)}>{name}</button>{' '}
        {compact ? <span className="muted">{PLATFORM_LABEL[a.platform]}</span>
          : p === 'reconnect' ? t('Connexion expirée : les publications sur ce compte sont en pause.')
          : upgradeOf(a.platform).line()}
        {!can && <span className="muted"> {a.owner ? t('Demandez à {owner} de le reconnecter.', { owner: a.owner }) : t('Demandez au propriétaire de le reconnecter.')}</span>}
      </span>
      {can && (
        <span className="todo-actions">
          <button type="button" className="btn btn-sm btn-primary" disabled={busy === a.platform} onClick={() => onReconnect(a)}>
            {p === 'reconnect' ? t('Reconnecter') : t('Activer')}
          </button>
        </span>
      )}
    </div>
  )
}

/** « À traiter » : seulement s'il y a quelque chose à faire ; les comptes dans le même cas sont regroupés en une ligne. En dessous, en gris,
 *  ce que j'attends des autres (proposition envoyée, demande de reprise envoyée). */
function TodoBlock({ accounts, transfers, requests, busy, highlight, onOpen, onReconnect, onAct, queued = false }: {
  accounts: ManagedAccount[]; transfers: { incoming: Transfer[]; outgoing: Transfer[] } | null
  requests: { incoming: AccountRequest[]; outgoing: AccountRequest[] } | null; busy: string | null; highlight: number | null
  onOpen: (a: ManagedAccount) => void; onReconnect: (a: ManagedAccount) => void
  onAct: (id: string, fn: () => Promise<unknown>, ok: string) => void
  queued?: boolean
}) {
  const [dispute, setDispute] = useState<AccountRequest | null>(null)
  const [batch, setBatch] = useState<'reconnect' | 'permissions' | null>(null)
  const now = useNow(30_000)
  useEffect(() => {
    if (highlight && requests) document.querySelector(`#${CSS.escape(`req-${highlight}`)}`)?.scrollIntoView({ block: 'center' })
  }, [highlight, requests])
  const problems = accounts.filter(a => problemOf(a))
  const inT = transfers?.incoming || []
  const inR = requests?.incoming || []
  const outT = transfers?.outgoing || []
  // Réponses récentes à mes demandes (7 jours), et celles encore en attente.
  const outR = (requests?.outgoing || []).filter(r => r.status === 'pending' || r.can_dispute || now - Date.parse(r.created_at) < 7 * 864e5)
  if (!problems.length && !inT.length && !inR.length && !outT.length && !outR.length) return null
  const nameOf = (x: { account_name: string | null; platform: Platform }) => `${x.account_name || t('Compte')} (${PLATFORM_LABEL[x.platform]})`
  const who = (r: AccountRequest) => r.requester?.name || r.requester?.email || t('Quelqu’un')
  const todo = problems.length + inT.length + inR.length
  return (
    <section className={`card col${todo ? ' todo-card' : ''}`} aria-labelledby="t-todo">
      <h2 id="t-todo">{todo ? t('À traiter') : t('En attente')}</h2>
      {/* Une ligne par compte quand il est seul dans son cas ; sinon UNE ligne « 5 comptes à reconnecter » dont le
          bouton ouvre la petite liste (chaque reconnexion passe par la page de la plateforme, une à la fois).
          Chaque compte reste une seule fois dans la liste du dessous, avec son état. */}
      {(['reconnect', 'permissions'] as const).map(kind => {
        const list = problems.filter(a => problemOf(a) === kind)
        if (!list.length) return null
        if (list.length === 1) return <ProblemRow key={kind} a={list[0]} busy={busy} onOpen={onOpen} onReconnect={onReconnect} />
        return (
          <div key={kind} className="todo-row">
            <span className="grow small">
              <b>{kind === 'reconnect' ? t('{n} comptes à reconnecter', { n: list.length }) : t('{n} comptes avec de nouvelles permissions', { n: list.length })}</b>{' '}
              {kind === 'reconnect' ? t('Connexion expirée : les publications sur ces comptes sont en pause.')
                : t('Reconnectez-les pour lire et répondre aux commentaires depuis Chapote.')}
            </span>
            {/* Pendant « Reconnecter » en lot, le panneau du dessus s'en charge : pas de second bouton. */}
            {!queued && <span className="todo-actions">
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setBatch(kind)}>
                {kind === 'reconnect' ? t('Reconnecter') : t('Activer')}
              </button>
            </span>}
          </div>
        )
      })}
      {batch && (
        <Sheet title={batch === 'reconnect' ? t('Comptes à reconnecter') : t('Nouvelles permissions')} onClose={() => setBatch(null)} labelledBy="batch-title">
          <div className="col" style={{ gap: 0 }}>
            <p className="small muted" style={{ margin: '0 0 4px' }}>{t('La page de connexion de la plateforme s’ouvre pour chaque compte ; revenez ici pour le suivant.')}</p>
            {problems.filter(a => problemOf(a) === batch).map(a => (
              <ProblemRow key={accountKey(a)} a={a} busy={busy} compact onOpen={x => { setBatch(null); onOpen(x) }} onReconnect={onReconnect} />
            ))}
          </div>
        </Sheet>
      )}
      {inT.map(tr => (
        <div key={`t${tr.id}`} className="todo-row">
          <span className="grow small">{t('{from} vous propose de devenir propriétaire de {account}.', { from: tr.from || t('Quelqu’un'), account: nameOf(tr) })}</span>
          <span className="todo-actions">
            <button type="button" className="btn btn-sm btn-primary" disabled={busy === `t${tr.id}`}
                    onClick={() => onAct(`t${tr.id}`, () => acceptTransfer(tr.id, null), t('{account} est maintenant dans vos comptes.', { account: tr.account_name || PLATFORM_LABEL[tr.platform] }))}>{t('Accepter')}</button>
            <button type="button" className="btn btn-sm" disabled={busy === `t${tr.id}`} onClick={() => onAct(`t${tr.id}`, () => declineTransfer(tr.id), t('Proposition refusée.'))}>{t('Refuser')}</button>
          </span>
        </div>
      ))}
      {inR.map(r => (
        <div key={`r${r.id}`} id={`req-${r.id}`} className={`todo-row${highlight === r.id ? ' hl' : ''}`}>
          <span className="grow small">
            {t('{who} demande à reprendre {account}. Cette personne vient de se connecter au compte chez {platform}.', { who: who(r) + (r.requester?.name && r.requester.email ? ` (${r.requester.email})` : ''), account: nameOf(r), platform: PLATFORM_LABEL[r.platform] })}
            {r.message && <span className="muted"> « {r.message} »</span>}
          </span>
          <span className="todo-actions">
            <button type="button" className="btn btn-sm btn-primary" disabled={busy === `r${r.id}`} onClick={async () => {
              if (await confirmDialog({ message: t('Donner {account} à {who} ? Le compte part avec ses publications à venir ; l’historique reste chez vous.', { account: nameOf(r), who: who(r) }), confirmLabel: t('Donner le compte') }))
                onAct(`r${r.id}`, () => acceptAccountRequest(r.id), t('{account} a été transféré.', { account: nameOf(r) }))
            }}>{t('Accepter')}</button>
            <button type="button" className="btn btn-sm" disabled={busy === `r${r.id}`} onClick={async () => {
              if (await confirmDialog({ message: t('Refuser la demande ? Le compte reste chez vous. La personne pourra s’adresser au support de Chapote.'), confirmLabel: t('Refuser'), danger: true }))
                onAct(`r${r.id}`, () => declineAccountRequest(r.id), t('Demande refusée.'))
            }}>{t('Refuser')}</button>
          </span>
        </div>
      ))}
      {outT.map(tr => (
        <div key={`ot${tr.id}`} className="todo-row muted-row">
          <span className="grow small">{t('Changement de propriétaire proposé à {email} : {account}.', { email: tr.to_email, account: nameOf(tr) })}</span>
          <span className="todo-actions">
            <button type="button" className="btn btn-sm" disabled={busy === `ot${tr.id}`} onClick={() => onAct(`ot${tr.id}`, () => cancelTransfer(tr.id), t('Proposition annulée.'))}>{t('Annuler')}</button>
          </span>
        </div>
      ))}
      {outR.map(r => (
        <div key={`or${r.id}`} className="todo-row muted-row">
          <span className="grow small">
            {t('Votre demande pour {account} : {status}.', { account: nameOf(r), status: t(REQUEST_STATUS[r.status]) })}
            {r.disputed ? ` ${t('Réclamation envoyée : le support vous répond par e-mail.')}`
              : r.status === 'pending' && !r.can_dispute ? ` ${t('La personne a 7 jours pour répondre ; réclamation possible au bout de 3 jours sans réponse.')}` : ''}
          </span>
          <span className="todo-actions">
            {r.can_dispute && <button type="button" className="btn btn-sm" onClick={() => setDispute(r)}>{t('Faire une réclamation')}</button>}
            {r.status === 'pending' && (
              <button type="button" className="btn btn-sm" disabled={busy === `or${r.id}`} onClick={() => onAct(`or${r.id}`, () => cancelAccountRequest(r.id), t('Demande annulée.'))}>{t('Annuler la demande')}</button>
            )}
          </span>
        </div>
      ))}
      {dispute && <DisputeSheet r={dispute} onClose={() => setDispute(null)}
                                onSend={text => { const r = dispute; setDispute(null); onAct(`or${r.id}`, () => disputeAccountRequest(r.id, text), t('Réclamation envoyée au support : réponse par e-mail sous 5 jours ouvrés.')) }} />}
    </section>
  )
}

const REQUEST_STATUS: Record<AccountRequest['status'], string> = {
  pending: 'en attente de réponse', accepted: 'acceptée', declined: 'refusée', cancelled: 'annulée', expired: 'sans réponse',
}

function DisputeSheet({ r, onClose, onSend }: { r: AccountRequest; onClose: () => void; onSend: (text: string) => void }) {
  const [text, setText] = useState('')
  return (
    <Sheet title={t('Réclamation au support')} onClose={onClose} labelledBy="dispute-title">
      <form className="col" style={{ gap: 14 }} onSubmit={e => { e.preventDefault(); onSend(text.trim()) }}>
        <p className="small muted" style={{ margin: 0 }}>{t('Expliquez pourquoi ce compte vous revient (par exemple : c’est votre marque, la personne a quitté l’équipe). Le support de Chapote vérifie et vous répond par e-mail.')}</p>
        <label className="field">{t('Votre message')} · {r.account_name || PLATFORM_LABEL[r.platform]}
          <textarea className="textarea" rows={5} maxLength={2000} value={text} onChange={e => setText(e.target.value)} required autoFocus placeholder={t('Au moins quelques mots')} />
        </label>
        <div className="row-nw">
          <button type="button" className="btn grow" onClick={onClose}>{t('Annuler')}</button>
          <button className="btn btn-primary grow" disabled={text.trim().length < 10}>{t('Envoyer au support')}</button>
        </div>
      </form>
    </Sheet>
  )
}
