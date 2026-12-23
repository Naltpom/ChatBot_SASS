// Comptes (comme cm/src/apps/espace/accounts/AccountsPage.tsx) : une action principale « Connecter un compte », un bloc
// « À traiter » seulement s'il y a quelque chose à faire, puis la liste de TOUS mes comptes (le filtre
// « Afficher » est ignoré), triée : à traiter d'abord, puis plateforme et nom. Les outils de liste apparaissent
// selon le nombre de comptes (apps/espace/accounts/logic.ts). Une ligne ouvre la fiche du compte
// (account-sheet/[key]) où se font ses actions. Onglet Groupes (?view=groups, ?group=<id> ouvre un groupe) :
// ./groups.tsx ; le partage se gère dans Partage.
// La connexion d'un compte passe par la page web de cm.chapote.fr, ouverte dans le navigateur : la liste est
// relue au retour dans l'app. Threads et Pages Facebook : la page web de retour termine la connexion (choix des
// Pages Facebook à connecter compris). Podcast : pas de page d'autorisation, le formulaire de l'émission s'ouvre et
// la fiche du compte créé suit. Chaque action sur un compte vise le tiroir du compte (a.org_id : null = le mien, -N =
// celui de la personne N) ; un nouveau compte va toujours dans mon tiroir. Une seule liste pour tous les réseaux : les
// chaînes Twitch de Clip Maker y figurent (apps/espace/accounts/twitch.tsx), et un compte d'un réseau fermé pour la personne
// y reste, avec ses statistiques, marqué « Publication fermée ». « Connecter un compte » ne propose que les réseaux
// ouverts à la personne.
import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AppState, Pressable, View } from 'react-native'
import {
  addRoutineAccount, getAccountRequests, getTransfers, openAuthorize, startOAuth, syncAccount, PLATFORM_LABEL, type Config, type Platform,
} from '../../../lib/api'
import { getAllNetworks, isSuperadmin, type ManagedAccount } from '../../../lib/api-accounts'
import type { ManagedGroup } from '../../../lib/api-sharing'
import { useLoad, useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { Button, Card, Empty, Field, Icon, Label, Msg, PlatformLogo, Row, Screen, SearchField, Seg, Sheet, Skeleton, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { AccountLine, FilterBar, Sections, TodoBlock } from './components'
import { AddToGroupSheet, canAddToGroup, ReconnectPanel } from './bulk'
import { needsReconnect, planReconnect, progress as queueProgress, syncQueue, type ReconnectQueue } from '../../../core/apps/espace/accounts/reconnect.ts'
import { loadQueue, saveQueue } from './reconnect-store'
import { TwitchLine, useTwitchChannels, type TwitchChannels } from './twitch'
import { TwitchLogo } from './TwitchLogo'
import {
  TWITCH_CONNECT_HINT, filterNetworkRows, networkRows, platformOffMessage, twitchCanReconnect, type NetworkFilter,
} from '../../../core/socle/networks.ts'
import type { TwitchAccount } from '../../../core/socle/twitch.ts'
import { GiveAccessSheet } from '../sharing'
import { patchNotifSettings } from '../../../lib/api-notifications'
import {
  BROWSER_HINT, CONNECT_HINT, akey, bulkTargets, canReconnectAccount, connectChoices, listTools, parseAccountKey, sortAccounts, toggleKey, toggleSection,
  isDisconnected,
} from './logic'
import { ShowSheet } from './podcasts/ShowSheet'
import { AccountGroups } from './groups'
import { reconnectShow } from './podcasts/api'
import { useDebounced } from '../../../lib/list-hooks'
import { t } from '../../../lib/i18n'
import { APP_PLATFORMS, isOAuth } from '../../../lib/platforms'

type Flash = { kind: 'err' | 'ok' | 'info'; text: string } | null
/** La feuille « Connecter un compte » (Modal) doit avoir fini de descendre avant le formulaire de l'émission (autre
 *  Modal) : sinon iOS ne l'affiche pas. */
const afterSheet = () => new Promise<void>(r => setTimeout(r, 380))

export default function Accounts() {
  const router = useRouter()
  const { c } = useTheme()
  const { config, groups, reloadGroups, me, spaces } = useSession()
  const networks = useLoad(() => getAllNetworks(), [], 'accounts.networks')
  const accountsData = networks.data?.accounts ?? null
  const transfers = useLoad(() => getTransfers().catch(() => null), [], 'accounts.transfers')
  const requests = useLoad(() => getAccountRequests().catch(() => null), [], 'accounts.requests')
  const [msg, setMsg] = useState<Flash>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [browserHint, setBrowserHint] = useState(false)
  const [adding, setAdding] = useState(false)
  const [creatingShow, setCreatingShow] = useState(false)
  const [filter, setFilter] = useState<NetworkFilter>('all')
  const [input, setInput] = useState('')
  const q = useDebounced(input.trim(), 200)
  const [routineName, setRoutineName] = useState('')
  const [refreshing, setRefreshing] = useState(false)

  // Déconnectés (gardés jusqu'à « Supprimer les données ») : à part, en bas, hors des outils de la liste.
  const all = useMemo(() => sortAccounts((accountsData || []).filter(a => !isDisconnected(a))), [accountsData])
  const gone = useMemo(() => sortAccounts((accountsData || []).filter(isDisconnected)), [accountsData])
  const twitch = useTwitchChannels(networks.data?.twitch, refreshing, n => { setMsg(n); setBrowserHint(false) })
  const rows = networkRows(all, twitch.channels)
  const tools = listTools(rows.length)
  const shownRows = filterNetworkRows(rows, tools.chips ? filter : 'all', tools.search ? q : '')
  const shown = shownRows.flatMap(r => ('account' in r ? [r.account] : []))
  const shownTwitch = shownRows.flatMap(r => ('twitch' in r ? [r.twitch] : []))
  const open = (a: Pick<ManagedAccount, 'platform' | 'id'>) => router.push({ pathname: '/account-sheet/[key]', params: { key: akey(a.platform, a.id) } })
  // Sélection en lot (≥ 50 comptes, spec §1.1), comme le site : actualiser, donner accès, ajouter à un groupe,
  // reconnecter à la suite, notifications.
  const [selecting, setSelecting] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(() => new Set())
  const [sharing, setSharing] = useState<string[] | null>(null)
  const [grouping, setGrouping] = useState<ManagedAccount[] | null>(null)
  const stopSelecting = () => { setSelecting(false); setSelected(new Set()) }
  const bulk = bulkTargets(selected, all)
  const toReconnect = all.filter(needsReconnect)

  // Reconnexion en lot (core/apps/espace/accounts/reconnect.ts) : la file est gardée dans AsyncStorage. À chaque retour dans l'app (et à
  // l'ouverture de l'écran), elle est relue avec les comptes frais : écran oauth-return passé par là, ou connexion
  // finie dans le navigateur (le compte n'est plus à reconnecter).
  const [queue, setQueueState] = useState<ReconnectQueue | null>(null)
  const setQueue = (q: ReconnectQueue | null) => { setQueueState(q); saveQueue(q) }
  const afterReturn = () => loadQueue().then(q => {
    if (!q) { setQueueState(null); return }
    return getAllNetworks().then(fresh => {
      networks.setData(fresh)
      // Relue après le chargement : l'écran oauth-return a pu noter le retour entre-temps.
      return loadQueue().then(latest => {
        if (latest) setQueue(syncQueue(latest, fresh.accounts, true, Date.now()))
        else setQueueState(null)
      })
    }).catch(() => { setQueueState(q) })
  })
  useEffect(() => { afterReturn() }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule fois au montage : afterReturn, recréée à chaque rendu, ne lit que le stockage et l'API et n'écrit que le stockage et des setState stables
  const startReconnect = () => {
    const plan = planReconnect(all, selected, canReconnectAccount, Date.now())
    stopSelecting()
    const notes = [
      plan.notAllowed.length ? t('{n} compte(s) écarté(s) : seul leur propriétaire peut les reconnecter', { n: plan.notAllowed.length }) : null,
      plan.upToDate.length ? t('{n} déjà à jour', { n: plan.upToDate.length }) : null,
    ].filter(Boolean)
    setMsg(notes.length ? { kind: 'info', text: notes.join(' · ') + '.' } : null)
    setQueue(plan.queue)
  }
  const stopReconnect = (q: ReconnectQueue) => {
    const p = queueProgress(q)
    setQueue(null)
    setMsg({ kind: 'ok', text: t('{done} reconnecté(s), {skipped} passé(s).', { done: p.done, skipped: p.skipped }) })
  }
  const bulkRefresh = async () => {
    setBusy('bulk'); setMsg(null)
    let ok = 0, failed = 0
    for (const a of bulk.refresh) { try { await syncAccount(a.org_id ?? null, a); ok++ } catch { failed++ } }
    setBusy(null); stopSelecting(); reloadAll()
    setMsg({ kind: failed ? 'info' : 'ok', text: [ok > 1 ? t('{n} comptes actualisés', { n: ok }) : t('{n} compte actualisé', { n: ok }), failed ? t('{n} en erreur', { n: failed }) : null].filter(Boolean).join(' · ') + '.' })
  }
  const bulkNotify = async (mode: 'none' | 'important') => {
    setBusy('bulk'); setMsg(null)
    try {
      await patchNotifSettings({ accounts: Object.fromEntries(bulk.notify.map(a => [akey(a.platform, a.id), { mode, off: [] as string[] }])) })
      setMsg({ kind: 'ok', text: mode === 'none' ? t('Notifications coupées pour {n} compte(s).', { n: bulk.notify.length }) : t('Seulement l’important pour {n} compte(s).', { n: bulk.notify.length }) })
      stopSelecting()
    } catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) } finally { setBusy(null) }
  }

  // Arrivée depuis une notification (?reconnect=instagram:10) : la fiche de ce compte, qui propose la reconnexion.
  const { reconnect, view: askedView, group: askedGroup } = useLocalSearchParams<{ reconnect?: string; view?: string; group?: string }>()
  const [view, setView] = useState<'accounts' | 'groups'>(askedView === 'groups' ? 'groups' : 'accounts')
  if (useChanged(askedView, askedGroup) && askedView) setView(askedView === 'groups' ? 'groups' : 'accounts')
  const handled = useRef<string | null>(null)
  useEffect(() => {
    if (reconnect && handled.current !== reconnect && parseAccountKey(reconnect)) {
      handled.current = reconnect
      router.push({ pathname: '/account-sheet/[key]', params: { key: reconnect } })
    }
  }, [reconnect]) // eslint-disable-line react-hooks/exhaustive-deps -- router omis : la fiche ne s'ouvre qu'à l'arrivée d'un nouveau ?reconnect= (handled empêche de la rouvrir)

  const reloadAll = () => { networks.reload(); transfers.reload(); requests.reload(); reloadGroups() }
  // Retour depuis la fiche d'un compte (déconnecté, changé de propriétaire…) : la liste est relue.
  const focused = useRef(false)
  const [onTop, setOnTop] = useState(true)
  useFocusEffect(useCallback(() => {
    if (focused.current) { networks.reload(); transfers.reload(); afterReturn() }
    focused.current = true
    setOnTop(true)
    return () => setOnTop(false)
  }, [])) // eslint-disable-line react-hooks/exhaustive-deps -- rappel créé une fois : networks.reload, transfers.reload et afterReturn, neufs à chaque rendu, ne lisent que le stockage et l'API et n'écrivent que le stockage et des setState stables
  // Retour dans l'app (après la connexion d'un compte dans le navigateur) : tout est relu.
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') { networks.reload(); transfers.reload(); requests.reload(); afterReturn() } })
    return () => sub.remove()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- écoute posée une fois au montage : les reload et afterReturn, neufs à chaque rendu, ne lisent que le stockage et l'API et n'écrivent que le stockage et des setState stables

  // Un nouveau compte se connecte dans mon tiroir (null) ; dans le groupe d'une autre personne : depuis la fiche du groupe.
  const connect = async (p: Platform, where: number | null = null) => {
    if (!isOAuth(p)) {
      setMsg(null)
      if (adding) { setAdding(false); await afterSheet() }
      setCreatingShow(true)
      return
    }
    setBusy(p); setMsg(null); setBrowserHint(true); setAdding(false)
    try { await openAuthorize((await startOAuth(p, where)).authorize_url) }
    catch (e) {
      const off = platformOffMessage(e)
      setMsg({ kind: 'err', text: off ? t(off[0], off[1]) : (e as Error).message })
    }
    finally { setBusy(null); reloadAll() }
  }
  // Un compte existant : l'émission de podcast se reconnecte sur place, les autres par la page de leur plateforme.
  const reconnectOne = async (a: ManagedAccount) => {
    if (isOAuth(a.platform)) return connect(a.platform, a.org_id ?? null)
    setBusy(a.platform); setMsg(null)
    try {
      await reconnectShow(a.org_id ?? null, a.id)
      setMsg({ kind: 'ok', text: t('{account} est reconnecté.', { account: a.name || PLATFORM_LABEL[a.platform] }) })
    }
    catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(null); reloadAll() }
  }
  // Équipe Chapote seulement : compte Instagram géré par la routine Claude (sans connexion officielle).
  const addRoutine = async () => {
    if (!routineName.trim()) return
    setBusy('routine'); setMsg(null)
    try {
      await addRoutineAccount(null, routineName.trim())
      setRoutineName(''); setMsg({ kind: 'ok', text: t('Compte ajouté : la routine publiera les Reels programmés et enverra les chiffres.') }); reloadAll()
    } catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) } finally { setBusy(null) }
  }

  const loaded = !!accountsData
  const connectTwitch = () => { setAdding(false); setBrowserHint(false); twitch.connect() }
  const choices = <PlatformChoices config={config} busy={busy} twitch={twitch} first={loaded && rows.length === 0}
    onPick={p => (p === 'twitch' ? connectTwitch() : connect(p))} />
  const twitchLines = (list: TwitchAccount[]) => list.map((a, i) => (
    <TwitchLine key={`twitch:${a.id}`} a={a} first={i === 0} busy={twitch.busy === a.id} locked={twitch.busy !== null || twitch.connecting}
      canReconnect={twitchCanReconnect(twitch.offer, a)} onReconnect={connectTwitch} onDisconnect={() => twitch.askDisconnect(a)} />
  ))
  return (
    <Screen refreshing={refreshing} onRefresh={async () => { setRefreshing(true); reloadAll(); setTimeout(() => setRefreshing(false), 600) }}>
      {loaded ? <Seg<'accounts' | 'groups'> label={t('Mes réseaux')} value={view} onChange={setView}
        options={[['accounts', t('Comptes')], ['groups', t('Groupes')]]} /> : null}
      {view === 'groups' ? <AccountGroups group={askedGroup ? Number(askedGroup) || null : null} /> : <>
      {loaded && rows.length > 0 ? <Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => setAdding(true)} /> : null}
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      {browserHint ? <Msg>{t(BROWSER_HINT)}</Msg> : null}
      {networks.error ? <Msg kind="err">{networks.error}</Msg> : null}
      {twitch.loadError ? <Msg kind="err">{twitch.loadError}</Msg> : null}

      {queue ? <ReconnectPanel queue={queue} accounts={all} hint={p => (APP_PLATFORMS[p]?.reconnectHint ? t(CONNECT_HINT[p]) : null)} onChange={setQueue} onStop={stopReconnect} focused={onTop} /> : null}

      <TodoBlock accounts={all} transfers={transfers.data} requests={requests.data} busy={busy}
        onOpen={open} onReconnect={reconnectOne}
        onChanged={(text, err) => { setMsg(err ? { kind: 'err', text: err } : { kind: 'ok', text: text || '' }); reloadAll() }} />

      {!loaded && networks.loading ? <Skeleton h={64} n={4} /> : null}
      {loaded && rows.length === 0 ? (
        <Empty title={t('Connectez votre premier compte')} icon="users">
          <Txt muted center small>{t('Chapote publie vos vidéos et lit vos commentaires sur TikTok, YouTube, Instagram, Threads et Facebook. Choisissez la plateforme : sa page de connexion s’ouvre.')}</Txt>
          <View style={{ alignSelf: 'stretch', marginTop: space.sm }}>{choices}</View>
        </Empty>
      ) : null}

      {loaded && rows.length > 0 ? (
        <>
          {tools.chips ? <FilterBar rows={rows} value={filter} onChange={setFilter} /> : null}
          {tools.search ? <SearchField value={input} onChangeText={setInput} placeholder={t('Rechercher un compte')} /> : null}
          {tools.sections ? <Button small icon="check" style={{ alignSelf: 'flex-start' }} title={selecting ? t('Annuler la sélection') : t('Sélectionner')}
            onPress={() => (selecting ? stopSelecting() : setSelecting(true))} /> : null}
          {tools.sections && selecting && toReconnect.length > 0 ? <Button small kind="ghost" style={{ alignSelf: 'flex-start' }}
            title={t('Tous les comptes à traiter ({n})', { n: toReconnect.length })}
            onPress={() => setSelected(new Set(toReconnect.map(a => akey(a.platform, a.id))))} /> : null}
          {selecting ? (
            <Card>
              <Txt bold>{selected.size > 1 ? t('{n} sélectionnés', { n: selected.size }) : t('{n} sélectionné', { n: selected.size })}</Txt>
              <Row wrap>
                <Button small icon="refresh" title={t('Actualiser les chiffres')} disabled={!bulk.refresh.length || busy === 'bulk'} onPress={bulkRefresh} />
                <Button small icon="share" title={t('Donner accès')} disabled={!bulk.share.length} onPress={() => setSharing(bulk.share.map(a => akey(a.platform, a.id)))} />
                <Button small icon="plus" title={t('Ajouter à un groupe')} disabled={!canAddToGroup(bulk.group, groups as ManagedGroup[], spaces)} onPress={() => setGrouping(bulk.group)} />
                <Button small icon="refresh" title={t('Reconnecter')} disabled={!bulk.reconnect.length || queue != null} onPress={startReconnect} />
                <Button small icon="bell" title={t('Seulement l’important')} disabled={!bulk.notify.length || busy === 'bulk'} onPress={() => bulkNotify('important')} />
                <Button small title={t('Aucune notification')} disabled={!bulk.notify.length || busy === 'bulk'} onPress={() => bulkNotify('none')} />
              </Row>
            </Card>
          ) : null}
          {shownRows.length === 0 ? <Txt small muted>{q ? t('Aucun compte ne correspond à « {q} ».', { q }) : t('Aucun compte ici.')}</Txt>
            : tools.sections ? (
              <>
                {shown.length ? <Sections list={shown} groups={groups} onOpen={open} forceOpen={!!q || filter !== 'all'}
                  selection={selecting ? { selected, onToggle: k => setSelected(s => toggleKey(s, k)), onToggleAll: ks => setSelected(s => toggleSection(s, ks)) } : null} /> : null}
                {shownTwitch.length ? (
                  <View style={{ gap: space.xs }}>
                    <Label>{t('Twitch')}</Label>
                    <Card style={{ paddingVertical: space.xs }}>{twitchLines(shownTwitch)}</Card>
                  </View>
                ) : null}
              </>
            )
            : <Card style={{ paddingVertical: space.xs }}>{shownRows.map((r, i) => ('account' in r
                ? <AccountLine key={r.key} a={r.account} first={i === 0} onOpen={() => open(r.account)} />
                : <TwitchLine key={r.key} a={r.twitch} first={i === 0} busy={twitch.busy === r.twitch.id} locked={twitch.busy !== null || twitch.connecting}
                    canReconnect={twitchCanReconnect(twitch.offer, r.twitch)}
                    onReconnect={connectTwitch} onDisconnect={() => twitch.askDisconnect(r.twitch)} />))}</Card>}
          {gone.length ? <Disconnected list={gone} onOpen={open} /> : null}
          <Txt small muted>{t('Pour ranger vos comptes en groupes :')} <Txt small bold color={c.primary} onPress={() => setView('groups')}>{t('Groupes')}</Txt> · {t('pour les partager :')} <Txt small bold color={c.primary} onPress={() => router.push('/people')}>{t('Partage')}</Txt></Txt>
        </>
      ) : null}

      {loaded && rows.length === 0 && gone.length ? <Disconnected list={gone} onOpen={open} /> : null}

      {isSuperadmin(me) ? (
        <Card>
          <Txt small bold>{t('Équipe Chapote')}</Txt>
          <Field label={t('Compte géré par la routine Claude')} value={routineName} onChangeText={setRoutineName} placeholder={t('@nom.du.compte')}
            autoCapitalize="none" autoCorrect={false} returnKeyType="done" onSubmitEditing={addRoutine}
            hint={t('Sans connexion officielle : la routine publie les Reels programmés et envoie les chiffres.')} />
          <Button title={t('Ajouter')} loading={busy === 'routine'} disabled={!routineName.trim()} onPress={addRoutine} style={{ alignSelf: 'flex-start' }} />
        </Card>
      ) : null}
      </>}

      <Sheet visible={adding} title={t('Connecter un compte')} onClose={() => setAdding(false)}>{choices}</Sheet>
      {creatingShow ? <ShowSheet show={null} onClose={() => { setCreatingShow(false); reloadAll() }}
        onDone={show => {
          setCreatingShow(false); reloadAll()
          setMsg({ kind: 'ok', text: t('Émission « {title} » connectée : inscrivez son flux sur les plateformes d’écoute.', { title: show.title }) })
          open({ platform: 'podcast', id: show.id })
        }} /> : null}
      {grouping ? <AddToGroupSheet picked={grouping} onClose={() => setGrouping(null)}
        onDone={m => { setGrouping(null); stopSelecting(); setMsg(m); reloadAll() }} /> : null}
      {sharing ? <GiveAccessSheet initialAccounts={sharing} onClose={() => setSharing(null)}
        onDone={text => { setSharing(null); stopSelecting(); setMsg({ kind: 'ok', text }); reloadAll() }} /> : null}
    </Screen>
  )
}

/** Comptes déconnectés : Chapote n'y a plus accès, ils gardent leurs groupes et leur planning en attente. */
function Disconnected({ list, onOpen }: { list: ManagedAccount[]; onOpen: (a: ManagedAccount) => void }) {
  return (
    <View style={{ gap: space.xs }}>
      <Label>{t('Déconnectés ({n})', { n: list.length })}</Label>
      <Txt small muted>{t('Chapote n’y a plus accès. Reconnectez-les pour reprendre leurs publications en attente, ou supprimez leurs données.')}</Txt>
      <Card style={{ paddingVertical: space.xs }}>{list.map((a, i) => <AccountLine key={akey(a.platform, a.id)} a={a} first={i === 0} onOpen={() => onOpen(a)} />)}</Card>
    </View>
  )
}

/** Choix du réseau : sa page de connexion s'ouvre, ou le formulaire de l'émission pour un podcast (avec l'astuce
 *  utile pour chacun) ; Twitch en dernier, s'il est ouvert à la personne. */
function PlatformChoices({ config, busy, twitch, onPick, first }: {
  config: Config | null; busy: string | null; twitch: Pick<TwitchChannels, 'offer' | 'connecting'>; onPick: (p: Platform | 'twitch') => void; first?: boolean
}) {
  const { c } = useTheme()
  return (
    <View style={{ gap: space.sm }}>
      {connectChoices(config).map(({ platform: p, enabled: on }) => {
        const P = APP_PLATFORMS[p]
        return (
          <Pressable key={p} disabled={!on || busy === p} onPress={() => onPick(p)} accessibilityRole="button"
            accessibilityLabel={t('Connecter un compte {plateforme}', { plateforme: PLATFORM_LABEL[p] })} accessibilityState={{ disabled: !on }}
            style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, borderRadius: 14,
              backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, opacity: !on ? 0.5 : pressed ? 0.7 : 1 })}>
            <PlatformLogo platform={p} size={28} />
            <View style={{ flex: 1 }}>
              <Txt bold>{PLATFORM_LABEL[p]}</Txt>
              {first && on && P.hideHintWhenFirst ? null : <Txt small muted>{on ? t(CONNECT_HINT[p]) : t(P.unavailable)}</Txt>}
            </View>
            {on ? <Icon name="right" size={18} color={c.muted} /> : null}
          </Pressable>
        )
      })}
      {twitch.offer !== 'hidden' ? <TwitchChoice open={twitch.offer === 'open'} busy={twitch.connecting} onPick={() => onPick('twitch')} /> : null}
    </View>
  )
}

function TwitchChoice({ open, busy, onPick }: { open: boolean; busy: boolean; onPick: () => void }) {
  const { c } = useTheme()
  return (
    <Pressable disabled={!open || busy} onPress={onPick} accessibilityRole="button"
      accessibilityLabel={t('Connecter un compte {plateforme}', { plateforme: 'Twitch' })} accessibilityState={{ disabled: !open, busy }}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, borderRadius: 14,
        backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, opacity: !open ? 0.5 : pressed || busy ? 0.7 : 1 })}>
      <TwitchLogo size={28} />
      <View style={{ flex: 1 }}>
        <Txt bold>{t('Twitch')}</Txt>
        <Txt small muted>{open ? t(TWITCH_CONNECT_HINT) : t('La connexion Twitch n’est pas encore disponible.')}</Txt>
      </View>
      {open ? <Icon name="right" size={18} color={c.muted} /> : null}
    </Pressable>
  )
}
