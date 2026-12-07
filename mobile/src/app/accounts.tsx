// Comptes (comme cm/src/pages/Accounts.tsx) : une action principale « Connecter un compte », un bloc
// « À traiter » seulement s'il y a quelque chose à faire, puis la liste de TOUS mes comptes (le filtre
// « Afficher » est ignoré), triée : à traiter d'abord, puis plateforme et nom. Les outils de liste apparaissent
// selon le nombre de comptes (features/accounts/logic.ts). Une ligne ouvre la fiche du compte
// (account-sheet/[key]) où se font ses actions ; les groupes et le partage se gèrent dans Partage.
// La connexion d'un compte passe par la page web de cm.chapote.fr, ouverte dans le navigateur : la liste est
// relue au retour dans l'app. Threads et Pages Facebook : la page web de retour termine la connexion (choix des
// Pages Facebook à connecter compris). Podcast : pas de page d'autorisation, le formulaire de l'émission s'ouvre et
// la fiche du compte créé suit. Chaque action sur un compte vise le tiroir du compte (a.org_id : null = le mien, -N =
// celui de la personne N) ; un nouveau compte va toujours dans mon tiroir. Sous la liste, les chaînes Twitch de Clip
// Maker (features/accounts/twitch.tsx), à part : Twitch ne publie rien.
import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AppState, Pressable, View } from 'react-native'
import {
  addRoutineAccount, getAccountRequests, getTransfers, openAuthorize, startOAuth, syncAccount, PLATFORM_LABEL, type Config, type Platform,
} from '../lib/api'
import { getAllAccounts, isSuperadmin, type ManagedAccount } from '../lib/api-comptes'
import type { ManagedGroup } from '../lib/api-partage'
import { useLoad, useSession } from '../lib/session'
import { Button, Card, Empty, Field, Icon, Label, Msg, PlatformLogo, Row, Screen, SearchField, Sheet, Skeleton, Txt } from '../ui/kit'
import { space, useTheme } from '../ui/theme'
import { AccountLine, FilterBar, Sections, TodoBlock } from '../features/accounts/components'
import { AddToGroupSheet, canAddToGroup, ReconnectPanel } from '../features/accounts/bulk'
import { needsReconnect, planReconnect, progress as queueProgress, syncQueue, type ReconnectQueue } from '../features/accounts/reconnect-logic'
import { loadQueue, saveQueue } from '../features/accounts/reconnect-store'
import { TwitchAccountsBlock } from '../features/accounts/twitch'
import { GiveAccessSheet } from '../features/people/components'
import { patchNotifSettings } from '../lib/api-notifications'
import {
  BROWSER_HINT, CONNECT_HINT, akey, applyFilter, bulkTargets, canReconnectAccount, connectChoices, listTools, parseAccountKey, sortAccounts, toggleKey, toggleSection,
  isDisconnected, type Filter,
} from '../features/accounts/logic'
import { ShowSheet } from '../features/podcasts/ShowSheet'
import { reconnectShow } from '../features/podcasts/api'
import { useDebounced } from '../features/library/hooks'
import { t } from '../lib/i18n'
import { APP_PLATFORMS, isOAuth } from '../lib/platforms'

type Flash = { kind: 'err' | 'ok' | 'info'; text: string } | null
/** La feuille « Connecter un compte » (Modal) doit avoir fini de descendre avant le formulaire de l'émission (autre
 *  Modal) : sinon iOS ne l'affiche pas. */
const afterSheet = () => new Promise<void>(r => setTimeout(r, 380))

export default function Accounts() {
  const router = useRouter()
  const { c } = useTheme()
  const { config, groups, reloadGroups, me, spaces } = useSession()
  const accounts = useLoad(() => getAllAccounts(), [], 'accounts.all')
  const transfers = useLoad(() => getTransfers().catch(() => null), [], 'accounts.transfers')
  const requests = useLoad(() => getAccountRequests().catch(() => null), [], 'accounts.requests')
  const [msg, setMsg] = useState<Flash>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [browserHint, setBrowserHint] = useState(false)
  const [adding, setAdding] = useState(false)
  const [creatingShow, setCreatingShow] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const [input, setInput] = useState('')
  const q = useDebounced(input.trim(), 200)
  const [routineName, setRoutineName] = useState('')
  const [refreshing, setRefreshing] = useState(false)

  // Déconnectés (gardés jusqu'à « Supprimer les données ») : à part, en bas, hors des outils de la liste.
  const all = useMemo(() => sortAccounts((accounts.data || []).filter(a => !isDisconnected(a))), [accounts.data])
  const gone = useMemo(() => sortAccounts((accounts.data || []).filter(isDisconnected)), [accounts.data])
  const tools = listTools(all.length)
  const shown = useMemo(() => applyFilter(all, tools.chips ? filter : 'all', tools.search ? q : ''), [all, filter, q, tools.chips, tools.search])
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

  // Reconnexion en lot (reconnect-logic.ts) : la file est gardée dans AsyncStorage. À chaque retour dans l'app (et à
  // l'ouverture de l'écran), elle est relue avec les comptes frais : écran oauth-return passé par là, ou connexion
  // finie dans le navigateur (le compte n'est plus à reconnecter).
  const [queue, setQueueState] = useState<ReconnectQueue | null>(null)
  const setQueue = (q: ReconnectQueue | null) => { setQueueState(q); saveQueue(q) }
  const afterReturn = () => loadQueue().then(q => {
    if (!q) { setQueueState(null); return }
    return getAllAccounts().then(fresh => {
      accounts.setData(fresh)
      // Relue après le chargement : l'écran oauth-return a pu noter le retour entre-temps.
      return loadQueue().then(latest => {
        if (latest) setQueue(syncQueue(latest, fresh, true, Date.now()))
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
  const { reconnect } = useLocalSearchParams<{ reconnect?: string }>()
  const handled = useRef<string | null>(null)
  useEffect(() => {
    if (reconnect && handled.current !== reconnect && parseAccountKey(reconnect)) {
      handled.current = reconnect
      router.push({ pathname: '/account-sheet/[key]', params: { key: reconnect } })
    }
  }, [reconnect]) // eslint-disable-line react-hooks/exhaustive-deps -- router omis : la fiche ne s'ouvre qu'à l'arrivée d'un nouveau ?reconnect= (handled empêche de la rouvrir)

  const reloadAll = () => { accounts.reload(); transfers.reload(); requests.reload(); reloadGroups() }
  // Retour depuis la fiche d'un compte (déconnecté, changé de propriétaire…) : la liste est relue.
  const focused = useRef(false)
  const [onTop, setOnTop] = useState(true)
  useFocusEffect(useCallback(() => {
    if (focused.current) { accounts.reload(); transfers.reload(); afterReturn() }
    focused.current = true
    setOnTop(true)
    return () => setOnTop(false)
  }, [])) // eslint-disable-line react-hooks/exhaustive-deps -- rappel créé une fois : accounts.reload, transfers.reload et afterReturn, neufs à chaque rendu, ne lisent que le stockage et l'API et n'écrivent que le stockage et des setState stables
  // Retour dans l'app (après la connexion d'un compte dans le navigateur) : tout est relu.
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') { accounts.reload(); transfers.reload(); requests.reload(); afterReturn() } })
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
    catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) }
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

  const loaded = !!accounts.data
  const choices = <PlatformChoices config={config} busy={busy} first={loaded && all.length === 0} onPick={p => connect(p)} />
  return (
    <Screen refreshing={refreshing} onRefresh={async () => { setRefreshing(true); reloadAll(); setTimeout(() => setRefreshing(false), 600) }}>
      {loaded && all.length > 0 ? <Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => setAdding(true)} /> : null}
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      {browserHint ? <Msg>{t(BROWSER_HINT)}</Msg> : null}
      {accounts.error ? <Msg kind="err">{accounts.error}</Msg> : null}

      {queue ? <ReconnectPanel queue={queue} accounts={all} hint={p => (APP_PLATFORMS[p]?.reconnectHint ? t(CONNECT_HINT[p]) : null)} onChange={setQueue} onStop={stopReconnect} focused={onTop} /> : null}

      <TodoBlock accounts={all} transfers={transfers.data} requests={requests.data} busy={busy}
        onOpen={open} onReconnect={reconnectOne}
        onChanged={(text, err) => { setMsg(err ? { kind: 'err', text: err } : { kind: 'ok', text: text || '' }); reloadAll() }} />

      {!loaded && accounts.loading ? <Skeleton h={64} n={4} /> : null}
      {loaded && all.length === 0 ? (
        <Empty title={t('Connectez votre premier compte')} icon="users">
          <Txt muted center small>{t('Chapote publie vos vidéos et lit vos commentaires sur TikTok, YouTube, Instagram, Threads et Facebook. Choisissez la plateforme : sa page de connexion s’ouvre.')}</Txt>
          <View style={{ alignSelf: 'stretch', marginTop: space.sm }}>{choices}</View>
        </Empty>
      ) : null}

      {loaded && all.length > 0 ? (
        <>
          {tools.chips ? <FilterBar list={all} value={filter} onChange={setFilter} /> : null}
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
          {shown.length === 0 ? <Txt small muted>{q ? t('Aucun compte ne correspond à « {q} ».', { q }) : t('Aucun compte ici.')}</Txt>
            : tools.sections ? <Sections list={shown} groups={groups} onOpen={open} forceOpen={!!q || filter !== 'all'}
                selection={selecting ? { selected, onToggle: k => setSelected(s => toggleKey(s, k)), onToggleAll: ks => setSelected(s => toggleSection(s, ks)) } : null} />
            : <Card style={{ paddingVertical: space.xs }}>{shown.map((a, i) => <AccountLine key={akey(a.platform, a.id)} a={a} first={i === 0} onOpen={() => open(a)} />)}</Card>}
          {gone.length ? <Disconnected list={gone} onOpen={open} /> : null}
          <Txt small muted>{t('Pour organiser vos comptes en groupes ou les partager :')} <Txt small bold color={c.primary} onPress={() => router.push('/people')}>{t('Partage')}</Txt></Txt>
        </>
      ) : null}

      {loaded && all.length === 0 && gone.length ? <Disconnected list={gone} onOpen={open} /> : null}
      <TwitchAccountsBlock refreshing={refreshing} />

      {isSuperadmin(me) ? (
        <Card>
          <Txt small bold>{t('Équipe Chapote')}</Txt>
          <Field label={t('Compte géré par la routine Claude')} value={routineName} onChangeText={setRoutineName} placeholder={t('@nom.du.compte')}
            autoCapitalize="none" autoCorrect={false} returnKeyType="done" onSubmitEditing={addRoutine}
            hint={t('Sans connexion officielle : la routine publie les Reels programmés et envoie les chiffres.')} />
          <Button title={t('Ajouter')} loading={busy === 'routine'} disabled={!routineName.trim()} onPress={addRoutine} style={{ alignSelf: 'flex-start' }} />
        </Card>
      ) : null}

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

/** Choix de la plateforme : sa page de connexion s'ouvre, ou le formulaire de l'émission pour un podcast (avec
 *  l'astuce utile pour chacune). */
function PlatformChoices({ config, busy, onPick, first }: { config: Config | null; busy: string | null; onPick: (p: Platform) => void; first?: boolean }) {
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
    </View>
  )
}
