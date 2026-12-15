// Pastilles d'état et barres de progression des écrans de gestion (administration, Clip Maker).
import type { CSSProperties, ReactNode } from 'react'
import './admin.css'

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
