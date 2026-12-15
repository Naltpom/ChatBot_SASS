// FICHIER COPIÉ depuis shared/cm-core/socle/mcp-access.ts : ne le modifiez pas ici (node shared/sync.mjs).
// MCP utilisateur de cm, commun au site et à l'app : canal mcp des fonctionnalités (fiche d'une personne, réglages
// globaux), interrupteur global et connexions IA de la personne (Réglages → IA & MCP, onglet MCP). Contrat :
// docs/CM_MCP_UTILISATEUR.md. Sans interface ; les textes rendus sont en français, traduits par t() côté site et app
// (liste : MCP_ACCESS_TEXTS).
import { APPS, type AppId } from './apps.ts'
import { overrideChoice, type OverrideChoice } from './network-admin.ts'

/** D'où vient l'état au canal mcp : fermée dans l'app ou ouverte comme dans l'app (`app`), exception mcp de la
 *  personne (`user`), réglage global mcp (`default`). */
export type McpSource = 'app' | 'user' | 'default'
/** État canal mcp d'une fonctionnalité pour une personne. `override` et `note` : son exception mcp, gardée même quand
 *  l'app ferme la fonctionnalité ; `default` : réglage global mcp (null : suit l'app). */
export interface McpFeatureState {
  on: boolean; source: McpSource; override: boolean | null; note: string | null; default: boolean | null
}
/** « MCP disponible » d'une personne (jamais réglé : éteint, sans auteur ni date). */
export interface McpAccess { enabled: boolean; set_by_id: number | null; updated_at: string | null }
/** Interrupteur global du MCP (mode urgence), coupé par défaut. */
export interface McpGlobal { enabled: boolean; note: string | null; set_by_id: number | null; updated_at: string | null }
export type FeatureChannel = 'app' | 'mcp'

export const MCP_TOOL_APPS = ['content', 'community'] as const
export type McpToolApp = typeof MCP_TOOL_APPS[number]
export type McpLevel = 'read' | 'write'

export interface AiConnection {
  id: number; client_name: string | null; redirect_host: string | null; apps: Record<string, McpLevel>
  created_at: string | null; last_used_at: string | null; expires_at: string | null
}
/** `mcp_global_enabled` absent : serveur qui ne l'envoie pas, le MCP est alors ouvert. */
export interface AiConnections { mcp_enabled: boolean; mcp_global_enabled?: boolean; connections: AiConnection[] }
export interface AiJournalEntry {
  id: number; at: string | null; client: string | null; tool: string; status: 'ok' | 'error' | 'denied'
  error_code: string | null; duration_ms: number | null; items: number | null; object: string | null
}

// ---------- Adresses ----------
export const ADMIN_MCP_PATH = '/api/cm/admin/mcp'
export const adminUserMcpPath = (userId: number): string => `/api/cm/admin/users/${userId}/mcp`
const channelQuery = (channel?: FeatureChannel) => (channel === 'mcp' ? '?channel=mcp' : '')
export const adminFeaturePath = (key: string, channel?: FeatureChannel): string =>
  `/api/cm/admin/features/${encodeURIComponent(key)}${channelQuery(channel)}`
export const adminUserFeaturePath = (userId: number, key: string, channel?: FeatureChannel): string =>
  `/api/cm/admin/users/${userId}/features/${encodeURIComponent(key)}${channelQuery(channel)}`
export const aiConnectionsPath = (): string => '/api/cm/ai-connections'
export const aiConnectionPath = (id: number): string => `${aiConnectionsPath()}/${id}`
export function aiJournalPath(cursor?: string | number | null, limit?: number): string {
  const p = new URLSearchParams()
  if (cursor != null && cursor !== '') p.set('cursor', String(cursor))
  if (limit != null) p.set('limit', String(limit))
  const s = p.toString()
  return `${aiConnectionsPath()}/journal${s ? `?${s}` : ''}`
}

// ---------- Canal mcp d'une fonctionnalité ----------
/** Fermée dans l'app : le réglage mcp ne peut rien ouvrir. */
export const mcpLocked = (s: Pick<McpFeatureState, 'on' | 'source'>): boolean => s.source === 'app' && !s.on
export const mcpChoiceOf = (s: Pick<McpFeatureState, 'override'>): OverrideChoice => overrideChoice(s.override)

const MCP_LOCKED_TEXT = 'Fermée dans l’app : fermée aussi pour le MCP'
const MCP_SOURCE_TEXTS = {
  locked: MCP_LOCKED_TEXT,
  lockedKeptOn: `${MCP_LOCKED_TEXT} (exception MCP gardée : activée)`,
  lockedKeptOff: `${MCP_LOCKED_TEXT} (exception MCP gardée : désactivée)`,
  userOn: 'Exception MCP : activée pour cette personne',
  userOff: 'Exception MCP : désactivée pour cette personne',
  defaultOn: 'Réglage MCP global : activée pour tous',
  defaultOff: 'Réglage MCP global : désactivée pour tous',
  app: 'Comme dans l’app : activée',
} as const

/** Phrase qui dit d'où vient l'état mcp (texte et valeurs pour t()). */
export function mcpSourceText(s: Pick<McpFeatureState, 'on' | 'source' | 'override'>): [string, Record<string, string>] {
  const T = MCP_SOURCE_TEXTS
  if (mcpLocked(s)) return [s.override == null ? T.locked : s.override ? T.lockedKeptOn : T.lockedKeptOff, {}]
  if (s.source === 'user') return [s.on ? T.userOn : T.userOff, {}]
  if (s.source === 'default') return [s.on ? T.defaultOn : T.defaultOff, {}]
  return [T.app, {}]
}

/** « MCP par défaut » d'une fonctionnalité : suit l'app, ouvert ou fermé pour tous. */
export type McpDefaultChoice = 'app' | 'on' | 'off'
export const mcpDefaultChoice = (v: boolean | null | undefined): McpDefaultChoice => (v == null ? 'app' : v ? 'on' : 'off')
export const mcpDefaultValue = (c: McpDefaultChoice): boolean | null => (c === 'on' ? true : c === 'off' ? false : null)
/** Libellés courts : le téléphone les affiche en trois segments côte à côte. */
export const MCP_DEFAULT_LABEL: Readonly<Record<McpDefaultChoice, string>> = { app: 'Suit l’app', on: 'Ouvert', off: 'Fermé' }

const MCP_DEFAULT_CONFIRM_MESSAGE = '« {name} » : ce réglage MCP vaut pour toutes les personnes sans exception MCP ; il n’ouvre jamais ce que l’app ferme.'
const MCP_DEFAULT_CONFIRM = {
  on: { title: 'Ouvrir le MCP pour tout le monde ?', message: MCP_DEFAULT_CONFIRM_MESSAGE, label: 'Ouvrir pour tous', danger: false },
  off: { title: 'Fermer le MCP pour tout le monde ?', message: MCP_DEFAULT_CONFIRM_MESSAGE, label: 'Fermer pour tous', danger: true },
} as const
export interface McpDefaultConfirm { title: string; message: string; label: string; danger: boolean }
/** Confirmation d'un « MCP par défaut » ouvert ou fermé pour tous (`message` : valeur `{name}`, le nom de la
 *  fonctionnalité) ; null : suivre l'app, sans question. */
export const mcpDefaultConfirm = (c: McpDefaultChoice): McpDefaultConfirm | null => (c === 'app' ? null : MCP_DEFAULT_CONFIRM[c])

// ---------- Interrupteur global ----------
/** Longueur maximale de la note de l'interrupteur global (comme l'API). */
export const MCP_NOTE_MAX = 300
/** Note de l'interrupteur global telle qu'envoyée : vide, elle est effacée. */
export const mcpGlobalNote = (draft: string): string | null => draft.trim().slice(0, MCP_NOTE_MAX) || null

/** Onglet MCP de Réglages → IA & MCP : absent (404 de l'API, ou ni « MCP disponible » ni connexion), « MCP disponible »
 *  éteint pour la personne, MCP coupé pour tous, ou utilisable. L'état de la personne passe avant la coupure globale :
 *  rouvrir le MCP pour tous ne lui rendrait pas l'accès. */
export type AiConnectionsView = 'hidden' | 'user_off' | 'paused' | 'ready'
export function aiConnectionsView(r: AiConnections | null | undefined): AiConnectionsView {
  if (!r || (!r.mcp_enabled && r.connections.length === 0)) return 'hidden'
  if (!r.mcp_enabled) return 'user_off'
  return r.mcp_global_enabled === false ? 'paused' : 'ready'
}

/** Apps confiées à une connexion, Content puis Community, une app inconnue ensuite dans l'ordre reçu. */
export function connectionApps(c: Pick<AiConnection, 'apps'>): { app: string; level: McpLevel }[] {
  const known = MCP_TOOL_APPS.filter(a => a in c.apps)
  const others = Object.keys(c.apps).filter(a => !(MCP_TOOL_APPS as readonly string[]).includes(a))
  return [...known, ...others].map(app => ({ app, level: c.apps[app] }))
}

/** Texte français et ses valeurs, prêts pour t(). */
export type McpText = [string, Record<string, string | number>]
/** t() du site ou de l'app, pour les fonctions qui mêlent textes traduits et valeurs de l'API montrées telles quelles. */
export type Translate = (text: string, values?: Record<string, string | number>) => string

const SUMMARY_TEXTS = { none: 'Aucune connexion', one: '1 connexion', many: '{n} connexions' } as const
/** Ligne de la rubrique sur le sommaire des Réglages ; null quand la rubrique est absente. */
export function aiConnectionsSummary(view: AiConnectionsView, count: number): McpText | null {
  if (view === 'hidden') return null
  if (view === 'paused') return [journalErrorText('mcp_global_off'), {}]
  if (view === 'user_off') return [journalErrorText('mcp_off'), {}]
  if (count === 0) return [SUMMARY_TEXTS.none, {}]
  return count === 1 ? [SUMMARY_TEXTS.one, {}] : [SUMMARY_TEXTS.many, { n: count }]
}

const NO_NAME = 'Assistant sans nom'
/** Nom de l'assistant, valeur de l'API montrée telle quelle ; seul le repli passe par `tr`. */
export const connectionName = (c: Pick<AiConnection, 'client_name'>, tr: Translate): string => c.client_name?.trim() || tr(NO_NAME)

const LOOPBACK = 'Une application de cet ordinateur ({host})'
const LOOPBACK_RE = /^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/i
/** Hôte de retour d'une connexion, montré tel quel ; la boucle locale est un programme de l'ordinateur de la personne
 *  (Claude Code), dite par `tr`. */
export function hostLabel(host: string, tr: Translate): string {
  return LOOPBACK_RE.test(host) ? tr(LOOPBACK, { host }) : host
}

export const LEVEL_TEXT: Readonly<Record<McpLevel, string>> = { read: 'Lecture seule', write: 'Lecture et actions' }
const isAppId = (a: string): a is AppId => Object.hasOwn(APPS, a)
/** Apps confiées et leur niveau, dans l'ordre de connectionApps : nom de l'app (identifiant d'une app inconnue) et
 *  niveau à traduire. */
export function connectionAppLines(c: Pick<AiConnection, 'apps'>): { app: string; name: string; level: string }[] {
  return connectionApps(c).map(({ app, level }) => ({ app, name: isAppId(app) ? APPS[app].name : app, level: LEVEL_TEXT[level] ?? level }))
}

export type JournalTone = 'ok' | 'danger' | 'warn' | 'muted'
export const JOURNAL_STATUS: Readonly<Record<AiJournalEntry['status'], { text: string; tone: JournalTone }>> = {
  ok: { text: 'Réussi', tone: 'ok' },
  error: { text: 'Erreur', tone: 'danger' },
  denied: { text: 'Refusé', tone: 'warn' },
}
/** Statut d'un appel du journal ; valeur inconnue : le texte reçu, en gris. */
export const journalStatus = (s: string): { text: string; tone: JournalTone } =>
  Object.hasOwn(JOURNAL_STATUS, s) ? JOURNAL_STATUS[s as AiJournalEntry['status']] : { text: s, tone: 'muted' }

const DURATION_TEXTS = { ms: '{n} ms', s: '{n} s' } as const
/** Durée d'un appel : millisecondes sous la seconde, sinon secondes à une décimale écrites dans la langue `loc`. */
export function durationText(ms: number, loc: string): McpText {
  const rounded = Math.round(ms)
  if (rounded < 1000) return [DURATION_TEXTS.ms, { n: rounded }]
  return [DURATION_TEXTS.s, { n: (ms / 1000).toLocaleString(loc, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) }]
}

/** Pages du journal mises bout à bout, sans doublon si une ligne revient d'une page à l'autre. */
export function appendJournal(current: AiJournalEntry[], page: AiJournalEntry[]): AiJournalEntry[] {
  const seen = new Set(current.map(e => e.id))
  return [...current, ...page.filter(e => !seen.has(e.id))]
}

export const mcpConnectorUrl = (origin: string): string => `${origin.replace(/\/+$/, '')}/mcp`
export const claudeCodeCommand = (url: string): string => `claude mcp add --transport http cm ${url}`
/** Lien qui ouvre claude.ai sur l'ajout d'un connecteur personnalisé déjà rempli ; il reste à confirmer. Le nom est un
 *  nom propre, jamais traduit. */
export const claudeConnectorLink = (connectorUrl: string, name = 'Chapote CM'): string =>
  `https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=${encodeURIComponent(name)}&connectorUrl=${encodeURIComponent(connectorUrl)}`

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
/** base64 standard, avec « = », du texte encodé en UTF-8 ; écrit ici car btoa refuse tout caractère hors Latin-1. */
export function base64Text(text: string): string {
  const bytes = new TextEncoder().encode(text)
  let out = ''
  for (let i = 0; i < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | ((bytes[i + 1] ?? 0) << 8) | (bytes[i + 2] ?? 0)
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63]
    out += i + 1 < bytes.length ? B64[(n >> 6) & 63] : '='
    out += i + 2 < bytes.length ? B64[n & 63] : '='
  }
  return out
}

/** Nom du serveur MCP dans la configuration de l'éditeur : identifiant technique, jamais traduit. */
const MCP_SERVER_NAME = 'chapote-cm'
/** Installation en un clic dans VS Code (format « vscode:mcp/install?{json-configuration} »). */
export const vscodeInstallLink = (url: string, name = MCP_SERVER_NAME): string =>
  `vscode:mcp/install?${encodeURIComponent(JSON.stringify({ name, type: 'http', url }))}`
/** Installation en un clic dans Cursor : configuration JSON en base64 dans `config`. */
export const cursorInstallLink = (url: string, name = MCP_SERVER_NAME): string =>
  `cursor://anysphere.cursor-deeplink/mcp/install?name=${encodeURIComponent(name)}&config=${encodeURIComponent(base64Text(JSON.stringify({ url })))}`

/** Assistant qui accepte un connecteur MCP personnalisé ajouté à la main : nom propre jamais traduit, page d'accueil et
 *  étapes à traduire, l'adresse du connecteur étant copiée depuis la carte du connecteur. */
export interface OtherAssistant { id: 'chatgpt' | 'perplexity' | 'mistral'; name: string; url: string; steps: string }
export const OTHER_ASSISTANTS: readonly OtherAssistant[] = [
  { id: 'chatgpt', name: 'ChatGPT', url: 'https://chatgpt.com',
    steps: 'Paramètres → Applis et connecteurs → Créer (mode développeur selon l’offre), collez l’adresse, authentification OAuth.' },
  { id: 'perplexity', name: 'Perplexity', url: 'https://www.perplexity.ai',
    steps: 'Offres payantes : Paramètres → Connecteurs → Connecteur distant personnalisé, collez l’adresse.' },
  { id: 'mistral', name: 'Mistral (Le Chat)', url: 'https://chat.mistral.ai',
    steps: 'Connecteurs → Connecteur MCP personnalisé, collez l’adresse, authentification OAuth 2.1.' },
]

// ---------- Publier depuis un agent ----------
/** Carte « Publier depuis un agent » du site, de l'app et de la page publique : textes à traduire. */
export const AGENT_PUBLISH = {
  title: 'Publier depuis un agent',
  intro: 'Un agent qui a la vidéo sur son disque et un shell (Claude Code…) la publie lui-même par le connecteur : il crée la publication, envoie le fichier, puis la valide.',
  script: 'Exemple pour un agent avec un shell',
  copyScript: 'Copier l’exemple',
  chatTitle: 'Depuis claude.ai ou une autre IA de chat',
  chat: 'Sans shell, donnez l’adresse https publique de la vidéo : Chapote CM la télécharge, puis la programme seul.',
  prompt: 'Programme la vidéo https://exemple.fr/clip.mp4 sur mon compte Instagram demain à 18 h, avec la légende « Les coulisses du tournage ». Montre-moi le résumé avant de l’envoyer.',
  copyPrompt: 'Copier la demande',
} as const

/** Étapes de l'agent, dans l'ordre : outil du connecteur (ou commande) montré tel quel, rôle à traduire. */
export const AGENT_PUBLISH_STEPS: readonly { tool: string; text: string }[] = [
  { tool: 'content_list_accounts', text: 'Choisit le compte où publier.' },
  { tool: 'content_create_media_post', text: 'Crée la publication avec le nom et la taille du fichier, et reçoit ses liens d’envoi, valables 2 h.' },
  { tool: 'curl -X PUT', text: 'Envoie le fichier en morceaux de 8 Mio, dans l’ordre, puis la couverture si besoin.' },
  { tool: 'content_submit_post', text: 'Valide : le fichier est vérifié pour chaque réseau, puis programmé à son heure.' },
  { tool: 'content_get_post', text: 'Suit l’état de la publication sur chaque réseau.' },
]

const AGENT_SCRIPT_TEXTS = {
  connect: 'Brancher le connecteur, une fois :',
  accounts: 'content_list_accounts : identifiant du compte visé (account).',
  create: 'content_create_media_post avec le nom et la taille exacte du fichier (wc -c < clip.mp4) :',
  links: 'Réponse : post_id, parts_url et cover_url, valables 2 h.',
  parts: 'Morceaux de 8 Mio, dans l’ordre ; leur numéro, à partir de 0, remplace index dans parts_url.',
  cover: 'Couverture facultative : JPEG ou PNG, 8 Mo au plus.',
  submit: 'content_submit_post : vérifie le fichier et programme la publication ; rien ne part avant.',
  follow: 'content_get_post : état de la publication sur chaque réseau.',
} as const

/** Exemple complet à copier pour un agent avec un shell (bash ou zsh) : les commentaires passent par `tr`, les
 *  commandes et les paramètres des outils restent tels quels. */
export function agentPublishScript(connectorUrl: string, tr: Translate): string {
  const T = AGENT_SCRIPT_TEXTS
  const say = (text: string) => `# ${tr(text)}`
  return [
    say(T.connect),
    claudeCodeCommand(connectorUrl),
    say(T.accounts),
    say(T.create),
    '#   {"title": "clip", "kind": "video", "file": {"name": "clip.mp4", "size": 52428800},',
    '#    "targets": [{"account": "instagram:…", "scheduled_at": "…T18:00:00+01:00", "options": {"caption": "…"}}]}',
    say(T.links),
    "PARTS_URL='<parts_url>'",
    "COVER_URL='<cover_url>'",
    say(T.parts),
    'split -b 8388608 -d -a 4 clip.mp4 part_',
    'i=0',
    'for f in part_*; do',
    '  curl -sf -X PUT -H \'Content-Type: application/octet-stream\' --data-binary "@$f" "${PARTS_URL/\\{index\\}/$i}" || break',
    '  i=$((i + 1))',
    'done',
    say(T.cover),
    'curl -sf -X PUT -H \'Content-Type: application/octet-stream\' --data-binary @cover.jpg "$COVER_URL"',
    say(T.submit),
    '#   {"post_id": …}',
    say(T.follow),
  ].join('\n')
}

const JOURNAL_ERROR_TEXT = new Map<string, string>([
  ['mcp_off', 'MCP non disponible pour ce compte'],
  ['mcp_global_off', 'MCP temporairement coupé pour tous'],
  ['waitlist', 'Compte en liste d’attente'],
  ['scope', 'Action non accordée à cette connexion'],
  ['app_off', 'App fermée aux assistants IA pour ce compte'],
  ['feature_off', 'Fonctionnalité fermée pour ce compte'],
])
/** Texte d'un code d'erreur du journal ; code inconnu : le code tel quel, que t() rend inchangé. */
export const journalErrorText = (code: string): string => JOURNAL_ERROR_TEXT.get(code) ?? code

/** Textes rendus par ce module, à traduire par le site et l'app. */
export const MCP_ACCESS_TEXTS: readonly string[] = [
  ...Object.values(MCP_SOURCE_TEXTS), ...JOURNAL_ERROR_TEXT.values(), ...Object.values(MCP_DEFAULT_LABEL),
  ...Object.values(MCP_DEFAULT_CONFIRM).flatMap(c => [c.title, c.label]), MCP_DEFAULT_CONFIRM_MESSAGE,
  ...Object.values(SUMMARY_TEXTS), NO_NAME, LOOPBACK, ...Object.values(LEVEL_TEXT),
  ...Object.values(JOURNAL_STATUS).map(s => s.text), ...Object.values(DURATION_TEXTS), ...OTHER_ASSISTANTS.map(a => a.steps),
  ...Object.values(AGENT_PUBLISH), ...AGENT_PUBLISH_STEPS.map(s => s.text), ...Object.values(AGENT_SCRIPT_TEXTS),
]
