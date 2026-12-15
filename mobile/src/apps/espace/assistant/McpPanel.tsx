// Réglages → IA & MCP, onglet MCP (apps/espace/assistant/AiSettingsScreen.tsx, docs/CM_MCP_UTILISATEUR.md) : assistants IA reliés au MCP de
// cm. Selon l'état de la personne (aiConnectionsView) :
// - ready : adresse du connecteur et commande Claude Code à copier, autres assistants, publication depuis un agent ;
// - paused : bandeau « MCP temporairement coupé pour tous », connexions gardées ;
// - user_off : « MCP disponible » éteint pour la personne, connexions encore révocables ;
// - hidden (404 de l'API, ou ni MCP ni connexion) : `onHidden`, l'écran retire l'onglet.
// Puis le lien vers la page publique du connecteur (outils, sécurité), ouverte dans le navigateur, les connexions
// (révoquer une ou toutes, avec confirmation) et le journal des appels, page par page.
import { useCallback, useEffect, useState } from 'react'
import { RefreshControl, View } from 'react-native'
import * as WebBrowser from 'expo-web-browser'
import { aiConnectionsView, appendJournal, connectionName, type AiConnection, type AiConnections, type AiJournalEntry } from '../../../core/socle/mcp-access.ts'
import { MCP_CONNECTOR_PAGE } from '../../../core/apps/accueil/landing/mcp-tools.ts'
import { getAiConnections, getAiJournal, revokeAiConnection, revokeAllAiConnections } from '../../../lib/api-ai-connections'
import { API_URL, ApiError } from '../../../lib/http'
import { t } from '../../../lib/i18n'
import { AgentPublishCard, ConnectionsCard, ConnectorCard, JournalRow, OtherAssistantsCard } from './parts'
import { revokedText } from './logic'
import { Button, Label, Msg, SCREEN_MAX_WIDTH, Skeleton, Txt } from '../../../ui/kit'
import { CellDivider, List } from '../../../ui/list'
import { space, useTheme } from '../../../ui/theme'
import { showDialog } from '../../../ui/dialog'

type Journal = { items: AiJournalEntry[]; next: string | null }
const errorText = (e: unknown) => (e as Error)?.message || t('Erreur')

export function McpPanel({ onHidden }: { onHidden: () => void }) {
  const { c } = useTheme()
  // undefined : pas encore lu ; null : rubrique absente (404).
  const [data, setData] = useState<AiConnections | null | undefined>(undefined)
  const [journal, setJournal] = useState<Journal | null>(null)
  const [more, setMore] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)

  const loadConnections = useCallback(() => getAiConnections().then(r => { setData(r); return r }), [])
  const load = useCallback(() => loadConnections()
    .then(r => (r ? getAiJournal(null).then(p => setJournal({ items: p.items, next: p.next })) : undefined))
    .catch(e => setMsg({ kind: 'err', text: errorText(e) }))
    .finally(() => setRefreshing(false)), [loadConnections])
  useEffect(() => { load() }, [load])

  const view = data === undefined ? null : aiConnectionsView(data)
  useEffect(() => { if (view === 'hidden') onHidden() }, [view, onHidden])

  const showMore = () => {
    const next = journal?.next
    if (!next || more) return
    setMore(true)
    getAiJournal(next)
      .then(p => setJournal(j => ({ items: appendJournal(j?.items ?? [], p.items), next: p.next })))
      .catch(e => setMsg({ kind: 'err', text: errorText(e) }))
      .finally(() => setMore(false))
  }
  const run = (fn: () => Promise<string>) => {
    setMsg(null)
    fn().then(text => setMsg({ kind: 'ok', text })).catch(e => setMsg({ kind: 'err', text: errorText(e) }))
  }
  const revoke = (conn: AiConnection) => showDialog(
    t('Révoquer « {nom} » ?', { nom: connectionName(conn, t) }),
    t('Cet assistant ne pourra plus agir sur votre compte. Pour le relier de nouveau, il faudra refaire l’autorisation.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Révoquer'), style: 'destructive', onPress: () => run(async () => {
        // Déjà révoquée ailleurs : le but est atteint, la liste relue la retire.
        try { await revokeAiConnection(conn.id) } catch (e) { if (!(e instanceof ApiError && e.status === 404)) throw e }
        await loadConnections()
        return t(...revokedText(1))
      }) },
    ])
  const connections = data?.connections ?? []
  const revokeAll = () => showDialog(t('Révoquer toutes les connexions ?'),
    t('{n} assistants ne pourront plus agir sur votre compte.', { n: connections.length }), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Tout révoquer'), style: 'destructive', onPress: () => run(async () => {
        const r = await revokeAllAiConnections()
        await loadConnections()
        return t(...revokedText(r.revoked))
      }) },
    ])

  const header = (
    <View style={{ gap: space.md, paddingBottom: space.sm }}>
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      {view === 'paused' ? (
        <Msg kind="warn">
          <View style={{ gap: 2 }}>
            <Txt small bold color={c.warn}>{t('MCP temporairement coupé pour tous')}</Txt>
            <Txt small color={c.warn}>{t('Vos assistants IA ne peuvent rien faire pour l’instant. Vos connexions sont gardées et remarcheront à la réouverture.')}</Txt>
          </View>
        </Msg>
      ) : null}
      {view === 'user_off' ? <Msg>{t('Le MCP n’est pas disponible pour votre compte : vos assistants IA ne peuvent plus agir. Vous pouvez encore révoquer leurs connexions.')}</Msg> : null}
      {view === 'ready' ? <><ConnectorCard origin={API_URL} /><OtherAssistantsCard /><AgentPublishCard origin={API_URL} /></> : null}
      <Button small kind="ghost" icon="external" title={t('Ce que l’assistant peut faire')}
        onPress={() => { WebBrowser.openBrowserAsync(`${API_URL}${MCP_CONNECTOR_PAGE}`).catch(() => {}) }} />
      <ConnectionsCard connections={data ? connections : null} onRevoke={revoke} onRevokeAll={revokeAll} />
      <Label>{t('Journal des appels')}</Label>
      {journal && journal.items.length === 0 ? <Txt small muted>{t('Aucun appel pour l’instant.')}</Txt> : null}
      {data && !journal ? <Skeleton h={56} n={3} /> : null}
    </View>
  )
  const items = journal?.items ?? []
  return (
    <List
      style={{ flex: 1, backgroundColor: c.bg }}
      data={items}
      keyExtractor={e => String(e.id)}
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ padding: space.lg, paddingBottom: 48, width: '100%', maxWidth: SCREEN_MAX_WIDTH, alignSelf: 'center' }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load() }} tintColor={c.muted} />}
      renderItem={({ item, index }) => (
        <>
          <JournalRow entry={item} />
          <CellDivider last={index === items.length - 1} />
        </>
      )}
      ListHeaderComponent={header}
      ListFooterComponent={journal?.next ? (
        <View style={{ paddingTop: space.md }}>
          <Button small kind="ghost" title={t('Afficher plus')} loading={more} onPress={showMore} />
        </View>
      ) : undefined}
    />
  )
}
