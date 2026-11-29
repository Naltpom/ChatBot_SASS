// Comptes (comme cm/src/pages/Accounts.tsx) : une action principale « Connecter un compte », un bloc
// « À traiter » seulement s'il y a quelque chose à faire, puis la liste de TOUS mes comptes (le filtre
// « Afficher » est ignoré), triée : à traiter d'abord, puis plateforme et nom. Les outils de liste apparaissent
// selon le nombre de comptes (features/accounts/logic.ts). Une ligne ouvre la fiche du compte
// (account-sheet/[key]) où se font ses actions ; les groupes et le partage se gèrent dans Partage.
// La connexion d'un compte passe par la page web de cm.chapote.fr, ouverte dans le navigateur : la liste est
// relue au retour dans l'app. Chaque action sur un compte vise l'espace du compte (a.org_id).
import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AppState, Pressable, View } from 'react-native'
import {
  addRoutineAccount, getAccountRequests, getTransfers, openAuthorize, startOAuth, syncAccount, PLATFORM_LABEL, PLATFORMS, type Platform,
} from '../lib/api'
import { getAllAccounts, isSuperadmin, type ManagedAccount } from '../lib/api-comptes'
import { useLoad, useRole, useSession } from '../lib/session'
import { Button, Card, Empty, Field, Icon, Msg, PlatformLogo, Row, Screen, SearchField, Sheet, Skeleton, Txt } from '../ui/kit'
import { space, useTheme } from '../ui/theme'
import { AccountLine, FilterBar, Sections, TodoBlock } from '../features/accounts/components'
import { GiveAccessSheet } from '../features/people/components'
import { patchNotifSettings } from '../lib/api-notifications'
import {
  BROWSER_HINT, CONNECT_HINT, akey, applyFilter, bulkTargets, connectEnabled, listTools, parseAccountKey, sortAccounts, toggleKey, toggleSection,
  type Filter,
} from '../features/accounts/logic'
import { useDebounced } from '../features/library/hooks'
import { t } from '../lib/i18n'

type Flash = { kind: 'err' | 'ok' | 'info'; text: string } | null

export default function Accounts() {
  const router = useRouter()
  const { c } = useTheme()
  const { org, config, groups, reloadGroups, me } = useSession()
  const { canAdmin } = useRole()
  const accounts = useLoad(() => getAllAccounts(), [], 'accounts.all')
  const transfers = useLoad(() => getTransfers().catch(() => null), [], 'accounts.transfers')
  const requests = useLoad(() => getAccountRequests().catch(() => null), [], 'accounts.requests')
  const [msg, setMsg] = useState<Flash>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [browserHint, setBrowserHint] = useState(false)
  const [adding, setAdding] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const [input, setInput] = useState('')
  const q = useDebounced(input.trim(), 200)
  const [routineName, setRoutineName] = useState('')
  const [refreshing, setRefreshing] = useState(false)

  // Où connecter un nouveau compte : l'espace où j'agis si je l'administre, sinon le mien.
  const home = canAdmin ? org : null
  const all = useMemo(() => sortAccounts(accounts.data || []), [accounts.data])
  const tools = listTools(all.length)
  const shown = useMemo(() => applyFilter(all, tools.chips ? filter : 'all', tools.search ? q : ''), [all, filter, q, tools.chips, tools.search])
  const open = (a: ManagedAccount) => router.push({ pathname: '/account-sheet/[key]', params: { key: akey(a.platform, a.id) } })
  // Sélection en lot (≥ 50 comptes, spec §1.1), comme le site : actualiser, donner accès, notifications.
  const [selecting, setSelecting] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(() => new Set())
  const [sharing, setSharing] = useState<string[] | null>(null)
  const stopSelecting = () => { setSelecting(false); setSelected(new Set()) }
  const bulk = bulkTargets(selected, all)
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
  }, [reconnect]) // eslint-disable-line react-hooks/exhaustive-deps

  const reloadAll = () => { accounts.reload(); transfers.reload(); requests.reload(); reloadGroups() }
  // Retour depuis la fiche d'un compte (déconnecté, changé de propriétaire…) : la liste est relue.
  const focused = useRef(false)
  useFocusEffect(useCallback(() => {
    if (focused.current) { accounts.reload(); transfers.reload() }
    focused.current = true
  }, [])) // eslint-disable-line react-hooks/exhaustive-deps
  // Retour dans l'app (après la connexion d'un compte dans le navigateur) : tout est relu.
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') { accounts.reload(); transfers.reload(); requests.reload() } })
    return () => sub.remove()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const connect = async (p: Platform, where: number | null = home) => {
    setBusy(p); setMsg(null); setBrowserHint(true); setAdding(false)
    try { await openAuthorize((await startOAuth(p, where)).authorize_url) }
    catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(null); reloadAll() }
  }
  // Équipe Chapote seulement : compte Instagram géré par la routine Claude (sans connexion officielle).
  const addRoutine = async () => {
    if (!routineName.trim()) return
    setBusy('routine'); setMsg(null)
    try {
      await addRoutineAccount(home, routineName.trim())
      setRoutineName(''); setMsg({ kind: 'ok', text: t('Compte ajouté : la routine publiera les Reels programmés et enverra les chiffres.') }); reloadAll()
    } catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) } finally { setBusy(null) }
  }

  const loaded = !!accounts.data
  const choices = <PlatformChoices config={config} busy={busy} first={loaded && all.length === 0} onPick={p => connect(p)} />
  return (
    <Screen refreshing={refreshing} onRefresh={async () => { setRefreshing(true); reloadAll(); setTimeout(() => setRefreshing(false), 600) }}>
      <Txt muted>{t('Les comptes où Chapote publie et lit vos commentaires.')}</Txt>
      {loaded && all.length > 0 ? <Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => setAdding(true)} /> : null}
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      {browserHint ? <Msg>{t(BROWSER_HINT)}</Msg> : null}
      {accounts.error ? <Msg kind="err">{accounts.error}</Msg> : null}

      <TodoBlock accounts={all} transfers={transfers.data} requests={requests.data} home={home} busy={busy}
        onOpen={open} onReconnect={a => connect(a.platform, a.org_id ?? null)} onShowAll={tools.chips ? () => setFilter('todo') : undefined}
        onChanged={(text, err) => { setMsg(err ? { kind: 'err', text: err } : { kind: 'ok', text: text || '' }); reloadAll() }} />

      {!loaded && accounts.loading ? <Skeleton h={64} n={4} /> : null}
      {loaded && all.length === 0 ? (
        <Empty title={t('Connectez votre premier compte')} icon="users">
          <Txt muted center small>{t('Chapote publie vos vidéos et lit vos commentaires sur TikTok, YouTube et Instagram. Choisissez la plateforme : sa page de connexion s’ouvre.')}</Txt>
          <View style={{ alignSelf: 'stretch', marginTop: space.sm }}>{choices}</View>
        </Empty>
      ) : null}

      {loaded && all.length > 0 ? (
        <>
          {tools.chips ? <FilterBar list={all} value={filter} onChange={setFilter} /> : null}
          {tools.search ? <SearchField value={input} onChangeText={setInput} placeholder={t('Rechercher un compte')} /> : null}
          {tools.sections ? <Button small icon="check" style={{ alignSelf: 'flex-start' }} title={selecting ? t('Annuler la sélection') : t('Sélectionner')}
            onPress={() => (selecting ? stopSelecting() : setSelecting(true))} /> : null}
          {selecting ? (
            <Card>
              <Txt bold>{selected.size > 1 ? t('{n} sélectionnés', { n: selected.size }) : t('{n} sélectionné', { n: selected.size })}</Txt>
              <Row wrap>
                <Button small icon="refresh" title={t('Actualiser les chiffres')} disabled={!bulk.refresh.length || busy === 'bulk'} onPress={bulkRefresh} />
                <Button small icon="share" title={t('Donner accès')} disabled={!bulk.share.length} onPress={() => setSharing(bulk.share.map(a => akey(a.platform, a.id)))} />
                <Button small icon="bell" title={t('Seulement l’important')} disabled={!bulk.notify.length || busy === 'bulk'} onPress={() => bulkNotify('important')} />
                <Button small title={t('Aucune notification')} disabled={!bulk.notify.length || busy === 'bulk'} onPress={() => bulkNotify('none')} />
              </Row>
            </Card>
          ) : null}
          {shown.length === 0 ? <Txt small muted>{q ? t('Aucun compte ne correspond à « {q} ».', { q }) : t('Aucun compte ici.')}</Txt>
            : tools.sections ? <Sections list={shown} groups={groups} onOpen={open} forceOpen={!!q || filter !== 'all'}
                selection={selecting ? { selected, onToggle: k => setSelected(s => toggleKey(s, k)), onToggleAll: ks => setSelected(s => toggleSection(s, ks)) } : null} />
            : <Card style={{ paddingVertical: space.xs }}>{shown.map((a, i) => <AccountLine key={akey(a.platform, a.id)} a={a} first={i === 0} onOpen={() => open(a)} />)}</Card>}
          <Txt small muted>{t('Pour organiser vos comptes en groupes ou les partager :')} <Txt small bold color={c.primary} onPress={() => router.push('/people')}>{t('Partage')}</Txt></Txt>
        </>
      ) : null}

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
      {sharing ? <GiveAccessSheet initialAccounts={sharing} onClose={() => setSharing(null)}
        onDone={text => { setSharing(null); stopSelecting(); setMsg({ kind: 'ok', text }); reloadAll() }} /> : null}
    </Screen>
  )
}

/** Choix de la plateforme : sa page de connexion s'ouvre (avec l'astuce utile pour chacune). */
function PlatformChoices({ config, busy, onPick, first }: { config: Parameters<typeof connectEnabled>[0]; busy: string | null; onPick: (p: Platform) => void; first?: boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ gap: space.sm }}>
      {PLATFORMS.map(p => {
        const on = connectEnabled(config, p)
        return (
          <Pressable key={p} disabled={!on || busy === p} onPress={() => onPick(p)} accessibilityRole="button"
            accessibilityLabel={t('Connecter un compte {plateforme}', { plateforme: PLATFORM_LABEL[p] })} accessibilityState={{ disabled: !on }}
            style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, borderRadius: 14,
              backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, opacity: !on ? 0.5 : pressed ? 0.7 : 1 })}>
            <PlatformLogo platform={p} size={28} />
            <View style={{ flex: 1 }}>
              <Txt bold>{PLATFORM_LABEL[p]}</Txt>
              {first && on && p === 'tiktok' ? null : <Txt small muted>{on ? t(CONNECT_HINT[p]) : p === 'instagram' ? t('Connexion officielle bientôt (validation Meta)') : t('Module indisponible')}</Txt>}
            </View>
            {on ? <Icon name="right" size={18} color={c.muted} /> : null}
          </Pressable>
        )
      })}
    </View>
  )
}
