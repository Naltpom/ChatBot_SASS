// Pièces de Réglages → IA & MCP, onglet MCP : lien « Ajouter à Claude » et adresse du connecteur à copier, autres assistants,
// publication depuis un agent, liste des connexions, ligne du journal.
import * as Clipboard from 'expo-clipboard'
import { useEffect, useState } from 'react'
import { Linking, View } from 'react-native'
import {
  AGENT_PUBLISH, AGENT_PUBLISH_STEPS, OTHER_ASSISTANTS, agentPublishScript, claudeCodeCommand, claudeConnectorLink,
  connectionAppLines, connectionName, hostLabel, journalErrorText, journalStatus, mcpConnectorUrl, type AiConnection,
  type AiJournalEntry,
} from '../../../core/socle/mcp-access.ts'
import { fmtAgo, fmtDateTime } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { Button, Card, Divider, Label, Row, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { canRevokeAll, journalDetails } from './logic'

const COPIED_MS = 1800

function CopyBlock({ title, value, button, copied, onCopy }: { title: string; value: string; button: string; copied: boolean; onCopy: () => void }) {
  const { c } = useTheme()
  return (
    <View style={{ gap: space.xs }}>
      <Txt small bold>{title}</Txt>
      <View style={{ backgroundColor: c.surface2, borderRadius: radius.sm, padding: space.sm }}>
        <Txt selectable size={13} style={{ fontFamily: 'monospace' }}>{value}</Txt>
      </View>
      <Button small icon={copied ? 'check' : 'copy'} title={copied ? t('Copié') : button} onPress={onCopy} />
    </View>
  )
}

/** Lien « Ajouter à Claude », adresse du connecteur (`origin` : adresse de cm servie à l'app) et commande Claude Code,
 *  chacune à copier. */
export function ConnectorCard({ origin }: { origin: string }) {
  const url = mcpConnectorUrl(origin)
  const command = claudeCodeCommand(url)
  const [copied, setCopied] = useState<'url' | 'command' | null>(null)
  useEffect(() => {
    if (!copied) return
    const tm = setTimeout(() => setCopied(null), COPIED_MS)
    return () => clearTimeout(tm)
  }, [copied])
  const copy = (key: 'url' | 'command', text: string) => { Clipboard.setStringAsync(text).then(() => setCopied(key)).catch(() => {}) }
  return (
    <Card>
      <Label>{t('Relier un assistant IA')}</Label>
      <Button kind="primary" icon="external" title={t('Ajouter à Claude')}
        onPress={() => { Linking.openURL(claudeConnectorLink(url)).catch(() => {}) }} />
      <Txt size={12} muted>{t('Ouvre claude.ai avec le connecteur déjà rempli : il reste à confirmer.')}</Txt>
      <Txt small muted>{t('Dans claude.ai ou un autre assistant compatible MCP, ajoutez un connecteur personnalisé avec cette adresse. Chapote vous demande ensuite quelles apps lui confier, en lecture ou en écriture.')}</Txt>
      <CopyBlock title={t('Adresse du connecteur')} value={url} button={t('Copier l’adresse')} copied={copied === 'url'} onCopy={() => copy('url', url)} />
      <CopyBlock title={t('Commande Claude Code')} value={command} button={t('Copier la commande')} copied={copied === 'command'} onCopy={() => copy('command', command)} />
      <Txt size={12} muted>{t('Lancez la commande dans un terminal, puis autorisez la connexion dans le navigateur qui s’ouvre.')}</Txt>
    </Card>
  )
}

/** Un agent avec un shell envoie lui-même le fichier par les liens signés ; une IA de chat donne une adresse publique.
 *  `origin` : adresse de cm servie à l'app. */
export function AgentPublishCard({ origin }: { origin: string }) {
  const script = agentPublishScript(mcpConnectorUrl(origin), t)
  const prompt = t(AGENT_PUBLISH.prompt)
  const [copied, setCopied] = useState<'script' | 'prompt' | null>(null)
  useEffect(() => {
    if (!copied) return
    const tm = setTimeout(() => setCopied(null), COPIED_MS)
    return () => clearTimeout(tm)
  }, [copied])
  const copy = (key: 'script' | 'prompt', text: string) => { Clipboard.setStringAsync(text).then(() => setCopied(key)).catch(() => {}) }
  return (
    <Card>
      <Label>{t(AGENT_PUBLISH.title)}</Label>
      <Txt small muted>{t(AGENT_PUBLISH.intro)}</Txt>
      {AGENT_PUBLISH_STEPS.map((s, i) => (
        <View key={s.tool} style={{ gap: 2 }}>
          <Txt size={13} bold style={{ fontFamily: 'monospace' }}>{`${i + 1}. ${s.tool}`}</Txt>
          <Txt size={12} muted>{t(s.text)}</Txt>
        </View>
      ))}
      <CopyBlock title={t(AGENT_PUBLISH.script)} value={script} button={t(AGENT_PUBLISH.copyScript)} copied={copied === 'script'}
        onCopy={() => copy('script', script)} />
      <Divider />
      <Txt bold>{t(AGENT_PUBLISH.chatTitle)}</Txt>
      <Txt size={12} muted>{t(AGENT_PUBLISH.chat)}</Txt>
      <CopyBlock title={t('Exemple de demande')} value={prompt} button={t(AGENT_PUBLISH.copyPrompt)} copied={copied === 'prompt'}
        onCopy={() => copy('prompt', prompt)} />
    </Card>
  )
}

/** ChatGPT, Perplexity et Mistral à la main, avec l'adresse copiée sur la carte du connecteur ; VS Code et Cursor sont
 *  des applis d'ordinateur, installées depuis le site. */
export function OtherAssistantsCard() {
  return (
    <Card>
      <Label>{t('Autres assistants')}</Label>
      <Txt small muted>{t('Copiez l’adresse du connecteur ci-dessus, puis ajoutez-la dans l’assistant :')}</Txt>
      {OTHER_ASSISTANTS.map((a, i) => (
        <View key={a.id} style={{ gap: space.sm }}>
          {i > 0 ? <Divider /> : null}
          <Row gap={space.md} style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
            <View style={{ flex: 1, gap: 4 }}>
              <Txt bold>{a.name}</Txt>
              <Txt size={12} muted>{t(a.steps)}</Txt>
            </View>
            <Button small icon="external" title={t('Ouvrir')} accessibilityLabel={t('Ouvrir {app}', { app: a.name })}
              onPress={() => { Linking.openURL(a.url).catch(() => {}) }} />
          </Row>
        </View>
      ))}
      <Txt size={12} muted>{t('VS Code et Cursor : depuis le site, sur ordinateur.')}</Txt>
      <Txt size={12} muted>{t('Gemini et DeepSeek n’acceptent pas encore de connecteur personnalisé.')}</Txt>
    </Card>
  )
}

function Badge({ label, color }: { label: string; color?: string }) {
  const { c } = useTheme()
  return <View style={{ backgroundColor: c.surface2, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2 }}><Txt size={12} color={color}>{label}</Txt></View>
}

function ConnectionRow({ conn, onRevoke }: { conn: AiConnection; onRevoke: () => void }) {
  const used = conn.last_used_at ? t('Dernier usage {quand}', { quand: fmtAgo(conn.last_used_at) }) : t('Jamais utilisée')
  const created = conn.created_at ? t('Créée {quand}', { quand: fmtAgo(conn.created_at) }) : ''
  return (
    <Row gap={space.md} style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
      <View style={{ flex: 1, gap: 4 }}>
        <Txt bold numberOfLines={1}>{connectionName(conn, t)}</Txt>
        {conn.redirect_host ? <Txt size={12} muted numberOfLines={1}>{hostLabel(conn.redirect_host, t)}</Txt> : null}
        <Row gap={6} wrap>
          {connectionAppLines(conn).map(a => <Badge key={a.app} label={t('{app} : {niveau}', { app: a.name, niveau: t(a.level) })} />)}
        </Row>
        <Txt size={12} muted>{created ? t('{creee} · {usage}', { creee: created, usage: used }) : used}</Txt>
      </View>
      <Button small kind="danger" title={t('Révoquer')} onPress={onRevoke} />
    </Row>
  )
}

/** Connexions de la personne (null : pas encore lues), chacune révocable, « Tout révoquer » à partir de deux. */
export function ConnectionsCard({ connections, onRevoke, onRevokeAll }:
  { connections: AiConnection[] | null; onRevoke: (conn: AiConnection) => void; onRevokeAll: () => void }) {
  return (
    <Card>
      <Label>{connections ? t('Connexions · {n}', { n: connections.length }) : t('Connexions')}</Label>
      {!connections ? <Skeleton h={64} n={2} /> : connections.length === 0 ? <Txt small muted>{t('Aucun assistant relié pour l’instant.')}</Txt> : (
        connections.map((conn, i) => (
          <View key={conn.id} style={{ gap: space.sm }}>
            {i > 0 ? <Divider /> : null}
            <ConnectionRow conn={conn} onRevoke={() => onRevoke(conn)} />
          </View>
        ))
      )}
      {connections && canRevokeAll(connections.length) ? <Button icon="logout" title={t('Révoquer toutes les connexions')} onPress={onRevokeAll} /> : null}
    </Card>
  )
}

export function JournalRow({ entry }: { entry: AiJournalEntry }) {
  const { c } = useTheme()
  const status = journalStatus(entry.status)
  const color = { ok: c.ok, danger: c.danger, warn: c.warn, muted: c.muted }[status.tone]
  const details = journalDetails(entry, t, locale())
  return (
    <View style={{ gap: 2, paddingVertical: space.sm }}>
      <Row gap={space.sm} style={{ justifyContent: 'space-between' }}>
        <Txt bold numberOfLines={1} style={{ flex: 1, fontFamily: 'monospace' }}>{entry.tool}</Txt>
        <Badge label={t(status.text)} color={color} />
      </Row>
      {entry.at ? <Txt size={12} muted>{fmtDateTime(entry.at)}</Txt> : null}
      {details ? <Txt size={12} muted>{details}</Txt> : null}
      {entry.error_code ? <Txt size={12} color={c.danger}>{t(journalErrorText(entry.error_code))}</Txt> : null}
    </View>
  )
}
