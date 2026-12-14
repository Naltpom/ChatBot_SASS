// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-settings.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker, rubrique Réglages (admins de CM) : sommaire groupé avec l'état de chaque section et liste de ce qui est à
// régler, communs au site et à l'app. Sans interface ; textes en français, traduits par l'écran.
import { DURATIONS, MODEL_LABEL, SAFE_ZONES, STYLE_LABEL, captionHits, durationIndex, fmtSize, fmtUsd, type Platform9x16 } from './clip.ts'
import type { Settings, Status, Tone } from './clip.ts'
import { DERUSH_SUMMARY, type HomePhrase, type TonedPhrase } from './clip-home.ts'

export type SettingsGroup = 'ai' | 'cut' | 'sources' | 'access' | 'server'
export type SettingsSection = 'key' | 'costs' | 'defaults' | 'placement' | 'whisper' | 'youtube' | 'relay' | 'twitch' | 'guests' | 'server'

export const SETTINGS_GROUPS: readonly { id: SettingsGroup; label: string; sections: readonly SettingsSection[] }[] = [
  { id: 'ai', label: 'Intelligence artificielle', sections: ['key', 'costs'] },
  { id: 'cut', label: 'Découpage', sections: ['defaults', 'placement', 'whisper'] },
  { id: 'sources', label: 'Sources', sections: ['youtube', 'relay', 'twitch'] },
  { id: 'access', label: 'Accès', sections: ['guests'] },
  { id: 'server', label: 'Serveur', sections: ['server'] },
]

export const SETTINGS_SECTION_LABEL: Record<SettingsSection, string> = {
  key: 'Clé Anthropic et modèles', costs: 'Dépenses IA', defaults: 'Découpage par défaut', placement: 'Emplacement des sous-titres',
  whisper: 'Transcription', youtube: 'Accès à YouTube', relay: 'Relais par le PC', twitch: 'Streams Twitch', guests: 'Limites des invités',
  server: 'Outils du serveur',
}

const SECTIONS = SETTINGS_GROUPS.flatMap(g => g.sections)
export const parseSettingsSection = (raw: string | null | undefined): SettingsSection | null => SECTIONS.find(s => s === raw) ?? null

/** Langues de la transcription proposées dans les réglages. */
export const WHISPER_LANGS: readonly [string, string][] = [
  ['auto', 'Détection automatique'], ['fr', 'Français'], ['en', 'Anglais'], ['es', 'Espagnol'], ['de', 'Allemand'], ['it', 'Italien'], ['pt', 'Portugais'],
]

/** Ce que le sommaire sait au moment de l'afficher : chaque donnée absente (pas encore lue) donne une ligne sans état. */
export interface SettingsFacts {
  s: Settings
  status?: Status | null
  costs?: { usd: number; calls: number } | null
  storage?: { used_bytes: number; max_bytes: number } | null
}

export interface SectionState { parts: HomePhrase[]; tone: Tone }

const p = (text: string, vars: Record<string, string | number> = {}): HomePhrase => ({ text, vars })
const state = (tone: Tone, ...parts: HomePhrase[]): SectionState => ({ parts, tone })
const PLATFORMS = Object.keys(SAFE_ZONES) as Platform9x16[]

/** Plateformes dont l'interface recouvre les sous-titres réglés. */
export const placementHits = (s: Pick<Settings, 'sub_bottom' | 'sub_side'>): Platform9x16[] =>
  PLATFORMS.filter(x => captionHits(s.sub_bottom, s.sub_side, x))

const relayReady = (s: Pick<Settings, 'pc_url' | 'has_pc_token'>): boolean => !!s.pc_url && s.has_pc_token
const DISK_LOW = 0.1
const STORAGE_FULL = 0.9

/** État d'une section du sommaire. */
export function sectionState(id: SettingsSection, f: SettingsFacts): SectionState {
  const { s } = f
  switch (id) {
    case 'key':
      return s.has_key ? state('ok', p('Clé ajoutée'), p('{model}', { model: MODEL_LABEL[s.model] || s.model })) : state('warn', p('Clé à ajouter'))
    case 'costs':
      if (!f.costs) return state('muted')
      return f.costs.calls ? state('muted', p('{usd} au total', { usd: fmtUsd(f.costs.usd) })) : state('muted', p('Aucune dépense'))
    case 'defaults': {
      if (s.montage_auto && s.has_key) return state('muted', p('Clips + montage'), p(DERUSH_SUMMARY[s.derush || 'none']))
      const di = durationIndex(s.min_sec, s.max_sec)
      return state('muted', s.clips ? p('{n} clips', { n: s.clips }) : p('Nombre auto'),
        di < 0 ? p('{min}–{max} s', { min: s.min_sec, max: s.max_sec }) : p(DURATIONS[di][0]), p(STYLE_LABEL[s.style]))
    }
    case 'placement': {
      const hits = placementHits(s)
      return hits.length
        ? state('warn', p('Sous l’interface de {platforms}', { platforms: hits.map(x => SAFE_ZONES[x].label).join(', ') }))
        : state('ok', p('Hors des zones des applis'))
    }
    case 'whisper': {
      const lang = WHISPER_LANGS.find(([k]) => k === s.language)?.[1]
      return state('muted', p('{model}', { model: s.whisper_model }), ...(lang ? [p(lang)] : []), p('{n} min au plus', { n: s.max_source_min }))
    }
    case 'youtube':
      if (s.has_cookies && s.has_proxy) return state('ok', p('Cookies et proxy'))
      if (s.has_cookies) return state('ok', p('Cookies enregistrés'))
      if (s.has_proxy) return state('ok', p('Proxy enregistré'))
      return state(relayReady(s) ? 'muted' : 'warn', p('Ni cookies ni proxy'))
    case 'relay':
      if (!relayReady(s)) return state('muted', p('Non configuré'))
      return state('ok', p('Configuré'), ...(s.pc_always ? [p('Toujours par le PC')] : []))
    case 'twitch': {
      if (!f.storage) return state('muted')
      const ratio = f.storage.max_bytes ? f.storage.used_bytes / f.storage.max_bytes : 0
      return state(ratio >= STORAGE_FULL ? 'warn' : 'muted',
        p('{used} sur {max}', { used: fmtSize(f.storage.used_bytes) || '0 Mo', max: fmtSize(f.storage.max_bytes) }))
    }
    case 'guests':
      return state('muted', p(s.guest_projects_day > 1 ? '{n} projets par jour' : '1 projet par jour', { n: s.guest_projects_day }),
        p('{n} min par jour', { n: s.guest_minutes_day }))
    case 'server': {
      if (!f.status) return state('muted')
      if (!f.status.ready) return state('danger', p('Outils manquants'))
      return state('ok', p('Prêt'), ...(f.status.disk ? [p('{n} Go libres', { n: f.status.disk.free_gb })] : []))
    }
  }
}

export interface SettingsAlert extends TonedPhrase { section: SettingsSection }

/** Ce qui est à régler, du plus grave au moins grave, avec la section où le faire. */
export function settingsAlerts(f: SettingsFacts): SettingsAlert[] {
  const { s, status, storage } = f
  const out: SettingsAlert[] = []
  if (status && !status.ready) out.push({ section: 'server', tone: 'danger', text: 'Outils manquants sur le serveur : reconstruisez l’image de l’API.', vars: {} })
  if (!s.has_key) {
    out.push({ section: 'key', tone: 'warn', text: 'Clé Anthropic à ajouter : sans elle, les moments sont choisis aux pics d’audience, sans IA.', vars: {} })
  }
  if (!s.has_cookies && !s.has_proxy && !relayReady(s)) {
    out.push({ section: 'youtube', tone: 'warn', text: 'YouTube peut refuser le serveur : ajoutez des cookies, un proxy ou le relais du PC.', vars: {} })
  }
  if (status?.disk && status.disk.total_gb > 0 && status.disk.free_gb / status.disk.total_gb < DISK_LOW) {
    out.push({ section: 'server', tone: 'warn', text: 'Disque du serveur presque plein : {n} Go libres.', vars: { n: status.disk.free_gb } })
  }
  if (storage && storage.max_bytes > 0 && storage.used_bytes / storage.max_bytes >= STORAGE_FULL) {
    out.push({ section: 'twitch', tone: 'warn', text: 'Copies des streams presque pleines : {used} sur {max}.',
      vars: { used: fmtSize(storage.used_bytes), max: fmtSize(storage.max_bytes) } })
  }
  return out
}

/** Titre de l'alerte en tête des réglages. */
export const alertsTitle = (n: number): HomePhrase => (n > 1 ? p('{n} points à régler', { n }) : p('1 point à régler'))
