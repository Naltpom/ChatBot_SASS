// Webhook d'une automatisation (/chain/:id) et secrets du tiroir (/chain) : lignes du journal des appels, jeton et
// secret montrés une seule fois, adresses à coller, liste des secrets. Types et chemins : ../../../core/apps/chain/rules/chain-hooks.ts.
import type { CardTone, Definition, Rule } from '../../../core/apps/chain/rules/chain.ts'
import {
  HOOK_BODY_MAX, HOOK_CALLS_PAGE, HOOK_TRIGGER, hookPublicPath, tokenUrl,
  type ChainSecret, type Hook, type HookCall, type HookMode, type HookSecrets,
} from '../../../core/apps/chain/rules/chain-hooks.ts'
import type { Translate } from '../../../core/socle/planning-actions.ts'
import type { FormatDate } from './journal-logic.ts'

export type FormatNumber = (n: number) => string

const TEXT = {
  bytes: '{n} o',
  kilobytes: '{n} Ko',
  tooLarge: 'plus de {n} Ko',
  status: '{code} · {label}',
  run: 'exécution n° {id}',
  other: 'refusé',
}
const STATUS_TEXT: Record<number, string> = {
  202: 'accepté',
  401: 'signature ou identifiant d’événement refusé',
  404: 'webhook coupé, automatisation inactive ou jeton refusé',
  409: 'déjà reçu',
  413: 'corps trop gros',
  422: 'données refusées',
  429: 'trop d’appels',
}
export const MODE_TEXT: Record<HookMode, { label: string; help: string }> = {
  token: {
    label: 'Jeton',
    help: 'Pour un bouton de Stream Deck ou un outil simple : l’adresse avec ?token= s’appelle en POST seulement (pas en GET).',
  },
  signed: {
    label: 'Signature',
    help: 'Pour un outil qui sait signer : en-têtes X-Chapote-Timestamp, X-Chapote-Signature (sha256=HMAC du secret sur « horodatage.corps ») et X-Chapote-Event-Id, jamais rejoué.',
  },
}
export const HOOK_MODES: readonly HookMode[] = ['token', 'signed']

export const hasHookTrigger = (def: Definition): boolean => def.trigger?.key === HOOK_TRIGGER

const REFUSED_TEXT = {
  blocked: 'Automatisation bloquée : ses appels sont refusés.',
  stopped: 'Automatisation arrêtée : ses appels sont refusés.',
  off: 'Automatisation inactive : ses appels sont refusés.',
}
/** Avertissement quand l'API refuse les appels du webhook (automatisation pas active) ; null sinon. */
export function refusedText(rule: Pick<Rule, 'enabled' | 'status'>): string | null {
  if (rule.status === 'blocked' || rule.status === 'stopped') return REFUSED_TEXT[rule.status]
  return rule.enabled && rule.status === 'active' ? null : REFUSED_TEXT.off
}

export function sizeText(bytes: number, t: Translate, num: FormatNumber): string {
  if (bytes > HOOK_BODY_MAX) return t(TEXT.tooLarge, { n: num(HOOK_BODY_MAX / 1024) })
  if (bytes < 1024) return t(TEXT.bytes, { n: num(bytes) })
  return t(TEXT.kilobytes, { n: num(Math.round(bytes / 102.4) / 10) })
}

export interface CallView {
  id: number
  at: string
  status: string
  tone: CardTone
  size: string
  /** Exécution lancée par l'appel ; null pour un appel refusé ou qui n'a rien lancé tout de suite. */
  runId: number | null
  run: string | null
}

export function callView(call: HookCall, t: Translate, fmt: FormatDate, num: FormatNumber): CallView {
  const ok = call.status >= 200 && call.status < 300
  return {
    id: call.id,
    at: fmt(call.at),
    status: t(TEXT.status, { code: call.status, label: t(STATUS_TEXT[call.status] ?? TEXT.other) }),
    tone: ok ? 'ok' : 'danger',
    size: sizeText(call.bytes, t, num),
    runId: call.run_id,
    run: call.run_id === null ? null : t(TEXT.run, { id: call.run_id }),
  }
}

/** Page suivante ajoutée à la liste ; un id déjà présent est écarté par précaution, une clé répétée casserait la liste
 *  rendue par React. */
export function appendCalls(list: HookCall[], page: HookCall[]): HookCall[] {
  const seen = new Set(list.map(c => c.id))
  return [...list, ...page.filter(c => !seen.has(c.id))]
}
export const nextCallsBefore = (list: HookCall[]): number | undefined => list.at(-1)?.id
export const hasMoreCalls = (page: HookCall[]): boolean => page.length === HOOK_CALLS_PAGE

export type CopyState = 'idle' | 'copied' | 'failed'
const COPY_TEXT = {
  copy: 'Copier',
  copied: 'Copié',
  copyLabel: 'Copier : {label}',
  copiedLabel: 'Copié : {label}',
  failed: 'Copie impossible : sélectionnez le texte.',
}
/** Bouton de copie : texte, nom accessible qui suit l'état, et message d'échec. */
export function copyView(state: CopyState, label: string, t: Translate): { text: string; ariaLabel: string; error: string | null } {
  const done = state === 'copied'
  return {
    text: t(done ? COPY_TEXT.copied : COPY_TEXT.copy),
    ariaLabel: t(done ? COPY_TEXT.copiedLabel : COPY_TEXT.copyLabel, { label }),
    error: state === 'failed' ? t(COPY_TEXT.failed) : null,
  }
}

/** Adresse avec le jeton pour un outil qui ne sait pas ajouter d'en-tête, appelée en POST. */
export function streamDeckUrl(hook: Hook, token: string): string {
  const path = hookPublicPath(hook.public_id)
  if (hook.url.endsWith(path)) return tokenUrl(hook.url.slice(0, -path.length), hook.public_id, token)
  return `${hook.url}?token=${encodeURIComponent(token)}`
}

/** Jeton, secret et adresse avec le jeton, montrés une seule fois ; null une fois fermés. */
export type Shown = (HookSecrets & { streamDeckUrl: string }) | null

/** Réponse de création ou de régénération séparée en webhook à garder (sans jeton ni secret) et secrets à montrer. */
export function splitSecrets(res: Hook & HookSecrets): { hook: Hook; shown: NonNullable<Shown> } {
  const { token, secret, ...hook } = res
  return { hook, shown: { token, secret, streamDeckUrl: streamDeckUrl(hook, token) } }
}
/** Fermeture du bloc « montré une seule fois » : rien n'en reste dans l'état. */
export const closeShown = (): Shown => null

export const sortSecrets = (list: ChainSecret[]): ChainSecret[] => [...list].sort((a, b) => a.name.localeCompare(b.name))
/** Secret ajouté ou remplacé, renvoyé par l'API. */
export const upsertSecret = (list: ChainSecret[], s: ChainSecret): ChainSecret[] =>
  sortSecrets([...list.filter(x => x.name !== s.name), s])
export const removeSecret = (list: ChainSecret[], name: string): ChainSecret[] => list.filter(x => x.name !== name)

export const HOOKS_LOGIC_TEXTS: readonly string[] = [
  ...Object.values(TEXT), ...Object.values(STATUS_TEXT), ...Object.values(MODE_TEXT).flatMap(m => [m.label, m.help]),
  ...Object.values(REFUSED_TEXT), ...Object.values(COPY_TEXT),
]
