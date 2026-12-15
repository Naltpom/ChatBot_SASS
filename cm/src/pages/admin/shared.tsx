// Pièces communes des pages d'administration : l'accès (superadmin, re-vérification), la navigation entre
// rubriques, l'en-tête, les pastilles d'état, la bulle « Enregistré » et le réglage MCP des lignes du profil. Toute
// lecture ou écriture passe par `useAdmin()` : si l'API répond 403 `twofa_session_required` (session ouverte par un
// appareil de confiance, sans second facteur), la fenêtre de re-vérification commune (apps/espace/settings/StepUp.tsx) s'ouvre,
// puis l'appel est rejoué. Une seule fenêtre à la fois, même si plusieurs appels la demandent.
import { createContext, useContext, useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { ApiError } from '../../api'
import { useStepUp } from '../../apps/espace/settings/StepUp'
import { Icon, type IconName } from '../../ui/ui'
import { t } from '../../lib/i18n'
import { APPS } from '../../core/socle/apps.ts'
import { MCP_NOTE_MAX, mcpChoiceOf, mcpLocked, mcpSourceText, type McpFeatureState } from '../../core/socle/mcp-access.ts'
import type { OverrideChoice } from '../../core/socle/network-admin.ts'
import { mcpNoteValue, mcpPickValue } from './users-logic'
import '../../admin.css'

type Run = <T>(fn: () => Promise<T>) => Promise<T>
const Ctx = createContext<Run>(fn => fn())
/** Appel de l'API d'administration, avec re-vérification si l'API la demande. */
export const useAdmin = () => useContext(Ctx)

export const needsSetup = (e: unknown) => e instanceof ApiError && e.message === 'twofa_setup_required'

/** Message d'une erreur de l'administration, en clair. */
export function errorText(e: unknown): string {
  if (needsSetup(e)) return t('L’administration demande la vérification en deux étapes : activez-la dans Réglages → Sécurité et connexion.')
  return (e as Error)?.message || t('Erreur')
}

export function AdminGate({ children }: { children: ReactNode }) {
  const { guard, dialog } = useStepUp()
  return (
    <Ctx.Provider value={guard}>
      {children}
      {dialog}
    </Ctx.Provider>
  )
}

/** Rubriques de l'administration, dans l'ordre des onglets et du tableau de bord. */
export const SECTIONS: { to: string; label: string; short: string; icon: IconName; tone: string }[] = [
  { to: '/admin/diffusion', label: 'Diffusion par plateforme', short: 'Diffusion par plateforme', icon: 'calendar', tone: 'var(--g-blue)' },
  { to: '/admin/notifications', label: 'Niveaux des notifications', short: 'Notifications', icon: 'bell', tone: 'var(--g-orange)' },
  { to: '/admin/legal', label: 'Textes légaux', short: 'Textes légaux', icon: 'shield', tone: 'var(--g-indigo)' },
  { to: '/admin/nouveautes', label: 'Nouveautés', short: 'Nouveautés', icon: 'star', tone: 'var(--g-amber)' },
  { to: '/admin/utilisateurs', label: 'Utilisateurs', short: 'Utilisateurs', icon: 'users', tone: 'var(--g-teal)' },
  { to: '/admin/user-stories', label: 'User stories', short: 'User stories', icon: 'list', tone: 'var(--g-purple)' },
  { to: '/admin/fonctionnalites', label: 'Fonctionnalités par plateforme', short: 'Fonctionnalités', icon: 'grid', tone: 'var(--g-teal)' },
  { to: '/admin/vision', label: 'Notre vision : réseaux à venir', short: 'Vision', icon: 'trend', tone: 'var(--g-blue)' },
  { to: '/admin/rgpd', label: 'RGPD : effacer un compte', short: 'RGPD', icon: 'shield', tone: 'var(--g-red, var(--danger))' },
  { to: APPS.clip.siteHome, label: 'Clip Maker', short: 'Clip Maker', icon: 'video', tone: 'var(--g-pink, var(--g-purple))' },
  { to: '/admin/automates', label: 'Catalogue des automates', short: 'Automates', icon: 'bolt', tone: 'var(--g-amber)' },
  { to: '/admin/chain', label: 'Chain Maker : briques et plans', short: 'Chain Maker', icon: 'layers', tone: 'var(--g-indigo)' },
]

/** Onglets des rubriques, en haut de chaque page de l'administration (défilent sur téléphone). */
export function AdminTabs() {
  return (
    <nav className="adm-tabs" aria-label={t('Rubriques de l’administration')}>
      <NavLink to="/admin" end className="adm-tab"><Icon name="grid" size={16} />{t('Vue d’ensemble')}</NavLink>
      {SECTIONS.map(s => <NavLink key={s.to} to={s.to} className="adm-tab"><Icon name={s.icon} size={16} />{t(s.short)}</NavLink>)}
    </nav>
  )
}

/** Carré d'icône coloré d'une rubrique. */
export function SectionIcon({ icon, tone, size = 40 }: { icon: IconName; tone: string; size?: number }) {
  return <span className="adm-ico" style={{ '--tone': tone, width: size, height: size } as CSSProperties}><Icon name={icon} size={Math.round(size * 0.48)} /></span>
}

/** En-tête d'une page d'administration (sur téléphone, le titre est déjà dans la barre du haut). */
export function AdminHead({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="page-head adm-head">
      <div className="adm-head-text"><h1>{title}</h1>{children && <p>{children}</p>}</div>
      {action && <div className="adm-head-action">{action}</div>}
    </div>
  )
}

/** Lien de retour d'un éditeur vers sa liste (fil d'Ariane) ; sur téléphone, la flèche de la barre du haut fait de même. */
export function BackTo({ to, label }: { to: string; label: string }) {
  return (
    <nav className="adm-crumbs only-desktop" aria-label={t('Fil d’Ariane')}>
      <Link to="/admin">{t('Administration')}</Link><Icon name="right" size={14} /><Link to={to}>{label}</Link>
    </nav>
  )
}

export type Tone = 'ok' | 'warn' | 'danger' | 'muted' | 'info' | 'primary' | 'purple'
const TONES: Record<Tone, string> = {
  ok: 'var(--ok)', warn: 'var(--warn)', danger: 'var(--danger)', muted: 'var(--muted)',
  info: 'var(--g-blue)', primary: 'var(--primary)', purple: 'var(--g-purple)',
}
export const toneColor = (tone: Tone) => TONES[tone]

/** Pastille d'état colorée (« Publiée », « Brouillon », « En cours »…). */
export function Pill({ tone = 'muted', dot, children, title }: { tone?: Tone; dot?: boolean; children: ReactNode; title?: string }) {
  return <span className="adm-pill" style={{ '--tone': TONES[tone] } as CSSProperties} title={title}>{dot && <i aria-hidden="true" />}{children}</span>
}

/** Barre de progression fine, avec son libellé lu par les lecteurs d'écran. */
export function Progress({ value, max, tone = 'primary', label }: { value: number; max: number; tone?: Tone; label: string }) {
  const pct = max ? Math.min(100, Math.round((value / max) * 100)) : 0
  return (
    <span className="adm-progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value}>
      <span style={{ width: `${pct}%`, background: TONES[tone] }} />
    </span>
  )
}

/** Préférence d'affichage gardée dans ce navigateur (vue tableau ou liste…) ; sans stockage, la valeur par défaut. */
export function useLocalPref<T extends string>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    try { return (localStorage.getItem(key) as T) || initial } catch { return initial }
  })
  return [v, (next: T) => { setV(next); try { localStorage.setItem(key, next) } catch { /* navigation privée */ } }]
}

/** Ctrl+S / ⌘+S dans un éditeur : enregistre au lieu d'ouvrir « Enregistrer la page ». */
export function useSaveShortcut(fn: () => void, enabled = true) {
  useEffect(() => {
    if (!enabled) return
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') { e.preventDefault(); fn() }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [fn, enabled])
}

const MCP_CHOICES: [OverrideChoice, string][] = [['default', 'Par défaut'], ['on', 'Activée'], ['off', 'Désactivée']]

/** Réglage MCP d'une ligne du profil (accès d'app, fonctionnalité, réseau, nature) : choix, état effectif, source et
 *  note de l'exception. Fermée dans l'app : grisé, l'exception gardée reste visible dans la source. `onPut` n'envoie
 *  qu'au canal mcp. Sans état reçu du serveur : un tiret. */
export function McpCell({ s, name, disabled, onPut }: {
  s: McpFeatureState | null | undefined; name: string; disabled: boolean; onPut: (enabled: boolean | null, note?: string | null) => void
}) {
  if (!s) return <td className="muted">—</td>
  const c = mcpChoiceOf(s)
  const locked = mcpLocked(s)
  const [text, vars] = mcpSourceText(s)
  return (
    <td>
      <div className="col" style={{ gap: 6, alignItems: 'flex-start' }}>
        <div className="adm-seg" role="group" aria-label={t('MCP : {name}', { name })}>
          {MCP_CHOICES.map(([v, l]) => (
            <button key={v} type="button" className={v === 'off' ? 'deny' : undefined} aria-pressed={c === v} disabled={disabled || locked}
                    onClick={() => { const next = mcpPickValue(s, v); if (next !== undefined) onPut(next) }}>{t(l)}</button>
          ))}
        </div>
        <span className={`adm-pf-state${s.on ? ' on' : ''}`}>{t(s.on ? 'Activée' : 'Désactivée')}</span>
        <span className="adm-pf-src">{t(text, vars)}</span>
        {c !== 'default' && !locked && (
          <input key={`${s.override}-${s.note ?? ''}`} type="text" className="input adm-pf-note" maxLength={MCP_NOTE_MAX}
                 defaultValue={s.note || ''} placeholder={t('Note (facultative)')} aria-label={t('Note MCP pour « {name} »', { name })}
                 onBlur={e => { const note = mcpNoteValue(s, e.target.value); if (note !== undefined) onPut(s.override, note) }} />
        )}
      </div>
    </td>
  )
}
