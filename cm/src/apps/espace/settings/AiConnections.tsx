// Réglages → IA & MCP, onglet MCP (docs/CM_MCP_UTILISATEUR.md) : lien vers la page publique du connecteur, lien
// « Ajouter à Claude », adresse du connecteur MCP et commande Claude Code à copier, installation dans les autres
// assistants, publication depuis un agent, assistants connectés à révoquer, journal de leurs appels. L'onglet n'est proposé que si l'API le permet
// (ai-settings-logic.ts) ; « MCP disponible » éteint, les connexions restent révocables.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getAiConnections, getAiJournal, revokeAiConnection, revokeAllAiConnections } from './ai-connections-api'
import { ApiError } from '../../../lib/api'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Skeleton } from '../../../ui/ui'
import {
  AGENT_PUBLISH, AGENT_PUBLISH_STEPS, OTHER_ASSISTANTS, agentPublishScript, aiConnectionsView, appendJournal, claudeConnectorLink, connectionAppLines, connectionName,
  cursorInstallLink, durationText, hostLabel, journalStatus, vscodeInstallLink, type AiConnection, type AiConnections, type AiJournalEntry,
} from '../../../core/socle/mcp-access.ts'
import { MCP_CONNECTOR_PAGE } from '../../../core/apps/accueil/landing/mcp-tools.ts'
import { fmtAgo, fmtDayTime } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { connectorTexts, JOURNAL_PAGE, journalError, withoutConnection } from './ai-connections-logic'

type Note = { kind: 'ok' | 'err'; text: string } | null
const COPIED_MS = 1500

/** `label` : ce qui est copié, pour les lecteurs d'écran quand le bouton ne dit que « Copier » ; `text` : libellé qui le
 *  dit déjà. */
function CopyButton({ value, label, text }: { value: string; label?: string; text?: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try { await navigator.clipboard.writeText(value); setCopied(true); window.setTimeout(() => setCopied(false), COPIED_MS) } catch { /* presse-papiers refusé */ }
  }
  return (
    <button type="button" className="btn btn-sm" onClick={copy} aria-label={label ? t('Copier : {label}', { label }) : undefined}>
      <Icon name={copied ? 'check' : 'link'} size={16} />{copied ? t('Copié') : text ?? t('Copier')}
    </button>
  )
}

function CopyLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="col" style={{ gap: 4 }}>
      <span className="small strong">{label}</span>
      <div className="row-nw" style={{ gap: 8 }}>
        <code className="grow ellipsis" title={value}>{value}</code>
        <CopyButton value={value} label={label} />
      </div>
    </div>
  )
}

/** Texte de plusieurs lignes montré en entier, avec son bouton de copie. */
function CopyBlock({ value, text }: { value: string; text: string }) {
  return (
    <div className="col" style={{ gap: 8 }}>
      <pre className="kw-msg" style={{ margin: 0 }}>{value}</pre>
      <span className="sec-start"><CopyButton value={value} text={text} /></span>
    </div>
  )
}

function Connector() {
  const { url, command } = connectorTexts(window.location.origin)
  return (
    <section className="card col set-card" aria-labelledby="t-mcp-add">
      <h2 id="t-mcp-add">{t('Connecter un assistant')}</h2>
      <a className="btn btn-primary sec-start" href={claudeConnectorLink(url)} target="_blank" rel="noopener noreferrer">
        <Icon name="external" size={16} />{t('Ajouter à Claude')}
      </a>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Ouvre claude.ai avec le connecteur déjà rempli : il reste à confirmer.')}</p>
      <CopyLine label={t('Adresse du connecteur')} value={url} />
      <p className="tiny muted" style={{ margin: 0 }}>{t('claude.ai : Paramètres → Connecteurs → « Ajouter un connecteur personnalisé », collez cette adresse, puis autorisez l’accès sur la page de Chapote CM qui s’ouvre.')}</p>
      <CopyLine label={t('Commande Claude Code')} value={command} />
      <p className="tiny muted" style={{ margin: 0 }}>{t('À lancer dans un terminal ; Claude Code ouvre ensuite la page d’autorisation dans votre navigateur.')}</p>
    </section>
  )
}

/** VS Code et Cursor par un lien d'installation ; ChatGPT, Perplexity et Mistral à la main, avec l'adresse copiée sur la
 *  carte du connecteur. */
function OtherAssistants() {
  const { url } = connectorTexts(window.location.origin)
  return (
    <section className="card col set-card" aria-labelledby="t-mcp-others">
      <h2 id="t-mcp-others">{t('Autres assistants')}</h2>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <a className="btn" href={vscodeInstallLink(url)}><Icon name="external" size={16} />{t('Installer dans {app}', { app: 'VS Code (Copilot)' })}</a>
        <a className="btn" href={cursorInstallLink(url)}><Icon name="external" size={16} />{t('Installer dans {app}', { app: 'Cursor' })}</a>
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>{t('S’ouvre dans l’application installée sur cet ordinateur.')}</p>
      <p className="small muted" style={{ margin: 0 }}>{t('Pour les assistants suivants, copiez l’adresse du connecteur avec le bouton de la carte ci-dessus.')}</p>
      <ul className="list">
        {OTHER_ASSISTANTS.map(a => (
          <li key={a.id}>
            <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
              <span className="strong">{a.name}</span>
              <span className="tiny muted">{t(a.steps)}</span>
            </span>
            <a className="btn btn-sm" href={a.url} target="_blank" rel="noopener noreferrer" aria-label={t('Ouvrir {app}', { app: a.name })}>
              <Icon name="external" size={16} />{t('Ouvrir')}
            </a>
          </li>
        ))}
      </ul>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Gemini et DeepSeek n’acceptent pas encore de connecteur personnalisé.')}</p>
    </section>
  )
}

/** Un agent avec un shell envoie lui-même le fichier par les liens signés ; une IA de chat donne une adresse publique. */
function AgentPublish() {
  const { url } = connectorTexts(window.location.origin)
  return (
    <section className="card col set-card" aria-labelledby="t-mcp-agent">
      <h2 id="t-mcp-agent">{t(AGENT_PUBLISH.title)}</h2>
      <p className="tiny muted" style={{ margin: 0 }}>{t(AGENT_PUBLISH.intro)}</p>
      <ol className="list">
        {AGENT_PUBLISH_STEPS.map(s => (
          <li key={s.tool}>
            <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
              <code className="small">{s.tool}</code>
              <span className="tiny muted">{t(s.text)}</span>
            </span>
          </li>
        ))}
      </ol>
      <details className="fold-plain">
        <summary className="small strong">{t(AGENT_PUBLISH.script)}</summary>
        <div style={{ marginTop: 8 }}><CopyBlock value={agentPublishScript(url, t)} text={t(AGENT_PUBLISH.copyScript)} /></div>
      </details>
      <h3 className="small strong" style={{ margin: 0 }}>{t(AGENT_PUBLISH.chatTitle)}</h3>
      <p className="tiny muted" style={{ margin: 0 }}>{t(AGENT_PUBLISH.chat)}</p>
      <CopyBlock value={t(AGENT_PUBLISH.prompt)} text={t(AGENT_PUBLISH.copyPrompt)} />
    </section>
  )
}

function ConnectionRow({ c, busy, onRevoke }: { c: AiConnection; busy: boolean; onRevoke: (c: AiConnection) => void }) {
  const host = c.redirect_host ? hostLabel(c.redirect_host, t) : null
  const dates = [
    c.created_at && t('Créée le {date}', { date: fmtDayTime(c.created_at) }),
    c.last_used_at ? t('dernier usage {ago}', { ago: fmtAgo(c.last_used_at) }) : t('jamais utilisée'),
  ].filter(Boolean).join(' · ')
  return (
    <li>
      <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
        <span className="strong ellipsis">{connectionName(c, t)}</span>
        {host && <span className="tiny muted ellipsis">{host}</span>}
        <span className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          {connectionAppLines(c).map(a => <span key={a.app} className="chip chip-sm">{t('{app} : {level}', { app: a.name, level: t(a.level) })}</span>)}
        </span>
        <span className="tiny muted">{dates}</span>
      </span>
      <button type="button" className="btn btn-sm btn-ghost btn-danger" disabled={busy} onClick={() => onRevoke(c)}>{t('Révoquer')}</button>
    </li>
  )
}

function JournalRow({ e }: { e: AiJournalEntry }) {
  const st = journalStatus(e.status)
  const err = journalError(e)
  const dur = e.duration_ms != null ? t(...durationText(e.duration_ms, locale())) : null
  const meta = [e.at && fmtDayTime(e.at), e.client, e.object && t('objet {object}', { object: e.object }), dur]
  return (
    <li>
      <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
        <span className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          <span className={`chip chip-sm status-${st.tone}`}>{t(st.text)}</span>
          <code className="ellipsis">{e.tool}</code>
        </span>
        <span className="tiny muted">{meta.filter(Boolean).join(' · ')}</span>
        {err && <span className={`tiny status-${st.tone}`}>{t(err)}</span>}
      </span>
    </li>
  )
}

function Journal() {
  const [items, setItems] = useState<AiJournalEntry[] | null>(null)
  const [next, setNext] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    getAiJournal(null, JOURNAL_PAGE).then(p => { setItems(p.items); setNext(p.next) }).catch(e => setErr((e as Error).message))
  }, [])
  const more = async (cursor: string) => {
    setBusy(true); setErr('')
    try { const p = await getAiJournal(cursor, JOURNAL_PAGE); setItems(l => appendJournal(l ?? [], p.items)); setNext(p.next) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <section className="card col set-card" aria-labelledby="t-mcp-log">
      <h2 id="t-mcp-log">{t('Journal des appels')}</h2>
      {items == null && !err ? <Skeleton h={48} n={2} /> : items?.length === 0 ? (
        <p className="small muted" style={{ margin: 0 }}>{t('Aucun appel pour l’instant.')}</p>
      ) : items && <ul className="list">{items.map(e => <JournalRow key={e.id} e={e} />)}</ul>}
      {err && <Msg kind="err">{err}</Msg>}
      {next && <button type="button" className="btn btn-sm btn-ghost sec-start" disabled={busy} onClick={() => more(next)}>{t('Afficher plus')}</button>}
    </section>
  )
}

function useConnections() {
  const [data, setData] = useState<AiConnections | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [missing, setMissing] = useState(false)
  useEffect(() => {
    getAiConnections().then(r => { if (r) setData(r); else setMissing(true) }).catch(e => setLoadErr((e as Error).message))
  }, [])
  return { data, setData, loadErr, missing }
}

/** `onHidden` : la rubrique MCP n'existe pas (404) ; AiSettings retire alors l'onglet, sans quitter celui qui est ouvert. */
export default function AiConnectionsSettings({ onHidden }: { onHidden: () => void }) {
  const { data, setData, loadErr, missing } = useConnections()
  useEffect(() => { if (missing) onHidden() }, [missing, onHidden])
  const [note, setNote] = useState<Note>(null)
  const [busy, setBusy] = useState(false)
  const view = data ? aiConnectionsView(data) : null
  const run = async (fn: () => Promise<string>) => {
    setNote(null); setBusy(true)
    try { setNote({ kind: 'ok', text: await fn() }) } catch (e) { setNote({ kind: 'err', text: (e as Error).message }) } finally { setBusy(false) }
  }
  const revoke = async (c: AiConnection) => {
    const name = connectionName(c, t)
    if (!await confirmDialog({ message: t('Révoquer « {name} » ? Cet assistant perdra l’accès à Chapote CM ; il faudra l’autoriser de nouveau pour le reconnecter.', { name }), confirmLabel: t('Révoquer'), danger: true })) return
    run(async () => {
      try { await revokeAiConnection(c.id) } catch (e) { if (!(e instanceof ApiError && e.status === 404)) throw e }
      setData(d => d && withoutConnection(d, c.id))
      return t('Connexion « {name} » révoquée.', { name })
    })
  }
  const revokeAll = async () => {
    if (!await confirmDialog({ message: t('Révoquer toutes vos connexions IA ? Les assistants connectés perdront l’accès à Chapote CM.'), confirmLabel: t('Tout révoquer'), danger: true })) return
    run(async () => {
      const r = await revokeAllAiConnections()
      setData(d => d && withoutConnection(d))
      return r.revoked === 1 ? t('1 connexion révoquée.') : t('{n} connexions révoquées.', { n: r.revoked })
    })
  }
  if (missing) return null
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{t('Les assistants IA (Claude…) que vous avez autorisés à utiliser Chapote CM pour vous.')}</p>
      <Link to={MCP_CONNECTOR_PAGE} className="small sec-start">{t('Ce que l’assistant peut faire')} →</Link>
      {note && <Msg kind={note.kind}>{note.text}</Msg>}
      {loadErr && <Msg kind="err">{loadErr}</Msg>}
      {view === 'paused' && <Msg kind="info">{t('MCP temporairement coupé pour tous : vos assistants ne peuvent rien faire pour l’instant. Vos connexions sont gardées.')}</Msg>}
      {view === 'user_off' && <Msg kind="info">{t('Le MCP n’est pas disponible pour votre compte : vos assistants ne peuvent plus rien faire. Vous pouvez révoquer leurs connexions.')}</Msg>}
      {view === 'ready' && <><Connector /><OtherAssistants /><AgentPublish /></>}
      {!data && !loadErr ? <Skeleton h={56} n={2} /> : data && (
        <section className="card col set-card" aria-labelledby="t-mcp-list">
          <h2 id="t-mcp-list">{t('Assistants connectés · {n}', { n: data.connections.length })}</h2>
          {data.connections.length === 0 ? <p className="small muted" style={{ margin: 0 }}>{t('Aucun assistant connecté.')}</p> : (
            <ul className="list">{data.connections.map(c => <ConnectionRow key={c.id} c={c} busy={busy} onRevoke={revoke} />)}</ul>
          )}
          {data.connections.length > 1 && <button type="button" className="btn sec-start" disabled={busy} onClick={revokeAll}><Icon name="trash" size={16} />{t('Tout révoquer')}</button>}
        </section>
      )}
      {data && <Journal />}
    </>
  )
}
