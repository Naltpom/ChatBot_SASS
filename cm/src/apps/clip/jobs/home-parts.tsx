// Clip Maker : pièces communes des rubriques Nouveau, Projets et Réglages (réglages du lancement, limites, mémoire de
// l'appareil, logos de source, section repliable, retour d'enregistrement).
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Icon, Msg, type IconName } from '../../../ui/ui'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { useAdmin } from '../../../pages/admin/shared'
import { locale, t } from '../../../lib/i18n'
import { APPS } from '../../../core/socle/apps.ts'
import type { QuotaLine } from '../../../core/apps/clip/jobs/clip-access.ts'
import { agoUnit, type HomePhrase } from '../../../core/apps/clip/jobs/clip-home.ts'
import * as api from '../api'
import type { LaunchSettings, Settings as AdminSettings } from '../api'

export const CLIP_ROOT = APPS.clip.siteHome

/** Valeur gardée sur l'appareil ; navigation privée : rien n'est lu ni écrit. */
export const stored = (key: string): string | null => { try { return localStorage.getItem(key) } catch { return null } }
export const store = (key: string, value: string) => { try { localStorage.setItem(key, value) } catch { /* navigation privée */ } }

/** « il y a 3 heures », « hier » : écart calculé par la règle commune, mis en mots par la langue de l'interface. */
export function relTime(atMs: number, nowMs: number): string {
  const { value, unit } = agoUnit(atMs, nowMs)
  return new Intl.RelativeTimeFormat(locale(), { numeric: 'auto' }).format(-value, unit)
}

/** Phrases traduites puis jointes par « · ». */
export const joinPhrases = (parts: HomePhrase[]): string => parts.map(p => t(p.text, p.vars)).join(' · ')

/** Réglages du lancement, droits et limites (GET /settings), relus à chaque ouverture et par `reload`. */
export function useLaunchSettings() {
  const run = useAdmin()
  const [s, setS] = useState<LaunchSettings | null>(null)
  const reload = useCallback(() => { run(api.getSettings).then(setS).catch(() => {}) }, [run])
  useEffect(reload, [reload])
  return [s, reload] as const
}

/** Ligne d'une limite : rouge ou orange en message, sinon en petit texte. */
export function QuotaNote({ line }: { line: QuotaLine }) {
  const text = t(line.text, line.vars)
  return line.tone === 'muted' ? <span className="small muted">{text}</span> : <Msg kind={line.tone === 'danger' ? 'err' : 'info'}>{text}</Msg>
}

/** Logo d'une source de vidéo : YouTube, Twitch, fichier, autre lien. */
export function SourceLogo({ source, size = 20 }: { source: 'youtube' | 'twitch' | 'file' | 'link'; size?: number }) {
  if (source === 'youtube') return <PlatformLogo platform="youtube" size={size} />
  if (source === 'twitch') {
    return (
      <svg className="pc-logo-twitch" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
        <path fill="currentColor" d="M4.3 2 3 5.4v14h4.7V22h2.6l2.6-2.6h3.9L22 14.2V2H4.3Zm15.7 11.3-3 3h-4.7l-2.6 2.6v-2.6h-4V3.8H20v9.5ZM17.4 7v5.2h-1.8V7h1.8Zm-4.8 0v5.2h-1.8V7h1.8Z" />
      </svg>
    )
  }
  return <Icon name={source === 'file' ? 'upload' : 'link'} size={size} />
}

/** Section repliable (`<details>`) : titre, résumé de ce qui est choisi (ou ce qui bloque, `alert`), chevron ; le
 *  contenu s'ouvre dessous. */
export function Fold({ icon, title, summary, alert, children }: {
  icon: IconName; title: string; summary: string; alert?: string; children: ReactNode
}) {
  return (
    <details className="pc-fold">
      <summary>
        <Icon name={icon} />
        <span className="pc-fold-text">
          <span className="pc-fold-title">{title}</span>
          {alert ? <span className="pc-fold-sum pc-fold-alert">{alert}</span> : summary && <span className="pc-fold-sum">{summary}</span>}
        </span>
        <Icon name="down" size={16} />
      </summary>
      <div className="pc-fold-body">{children}</div>
    </details>
  )
}

export type Notice = { kind: 'ok' | 'err'; text: string }

/** Retour d'enregistrement affiché juste sous le contrôle concerné. */
export function SaveNote({ note }: { note: Notice | null | undefined }) {
  if (!note) return null
  return (
    <span className={`pc-save-note ${note.kind === 'ok' ? 'ok' : 'err'}`} role={note.kind === 'err' ? 'alert' : 'status'}>
      {note.kind === 'ok' && <Icon name="check" size={14} />}{note.text}
    </span>
  )
}

export type SettingsPatch = Parameters<typeof api.saveSettings>[0]
/** Enregistre un changement des réglages ; `at` désigne le contrôle sous lequel s'affiche le retour. */
export type SaveSettings = (patch: SettingsPatch, at: string, ok?: string) => Promise<boolean>
export interface SectionProps { s: AdminSettings; save: SaveSettings; note: (at: string) => Notice | undefined }

/** Carte d'une section des réglages, titrée, ancre `pc-sec-<id>`. */
export function SettingsCard({ id, title, lead, children }: { id: string; title: string; lead?: ReactNode; children: ReactNode }) {
  return (
    <section className="card col pc-set-card" id={`pc-sec-${id}`} aria-labelledby={`pc-sec-${id}-h`}>
      <h2 id={`pc-sec-${id}-h`} className="pc-h2">{title}</h2>
      {lead && <p className="small muted">{lead}</p>}
      {children}
    </section>
  )
}
