// Pièces communes des panneaux d'options par plateforme de la Nouvelle publication (pages/Composer.tsx) et du
// registre des panneaux (composer/platforms.ts) : forme d'une entrée, props des panneaux, carte, case à cocher,
// texte propre à un réseau, miniature. Les règles (réglages, options de l'API, problèmes, récapitulatif) sont
// communes au site et à l'app : core/composer.ts.
import type { ComponentType, ReactNode } from 'react'
import type { Account, Config, PostKind } from '../api'
import { FramePicker } from '../components/FramePicker'
import type { CreatorState } from '../core/composer.ts'
import { locale, t } from '../i18n'

export type { CreatorState } from '../core/composer.ts'

export type Media = { src: string | null; duration: number | null }
export type Common = { title: string; caption: string }
/** Image de couverture envoyée à part (Instagram). */
export interface CoverImage { url: string | null; fromDrive: boolean; pick: (f: File | null) => void }

/** Ce que tout panneau reçoit (aussi dans les parcours). */
export interface PanelBase<O> { account: Account; o: O; busy: boolean; set: (p: Partial<O>) => void; common: Common }
/** Ce que la Nouvelle publication passe en plus ; chaque panneau prend ce qui lui sert. */
export interface PanelExtras {
  media: Media; ci: CreatorState | undefined; kind: PostKind; config: Config | null; duration: number | null
  mainCaption: string; image: CoverImage
}
export type PanelProps<O> = PanelBase<O> & PanelExtras

/** Interface d'une plateforme dans le registre des panneaux. O : réglages de l'écran pour ce réseau. */
export interface ComposerUi<O> {
  /** Panneau d'options (étape 3, fenêtre de validation). */
  Panel: ComponentType<PanelProps<O>>
  /** Conditions du réseau à accepter avant l'envoi (`branded` : contenu de marque choisi, règle commune). */
  legal?: { Note: ComponentType<{ branded: boolean }> }
  /** Parcours d'inscription (planifier, discussion) : panneau proposé (le problème à signaler est commun :
   *  composerRules(p).journeyProblem). */
  journey?: { Panel: ComponentType<PanelBase<O> & Pick<PanelExtras, 'media' | 'ci'>> }
}

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="card col" style={{ gap: 14 }}>
      <div className="card-head"><h2>{title}</h2>{aside && <span className="muted small row-nw" style={{ gap: 8 }}>{aside}</span>}</div>
      {children}
    </section>
  )
}

export function Check({ label, checked, onChange, disabled, hint }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; hint?: ReactNode }) {
  return (
    <label className={`check${disabled ? ' disabled' : ''}`}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)} />
      <span>{label}{hint && <><br /><span className="field-hint">{hint}</span></>}</span>
    </label>
  )
}

/** Texte propre à un réseau, déjà rempli avec le texte commun (modifié ici : seulement pour ce réseau). */
export function OwnText({ label, value, common, onChange, busy, max }: { label: string; value: string; common: string; onChange: (v: string) => void; busy: boolean; max: number }) {
  const shown = value || common
  const own = !!value && value !== common
  return (
    <label className="field">{label}
      <textarea className="textarea" value={shown} maxLength={max} disabled={busy} onChange={e => onChange(e.target.value === common ? '' : e.target.value)}
                placeholder={t('Le texte sous la vidéo')} />
      <span className="field-hint">{shown.length.toLocaleString(locale())} / {max.toLocaleString(locale())} · {own ? <>{t('propre à ce réseau')} · <button type="button" className="linkbtn" onClick={() => onChange('')} disabled={busy}>{t('reprendre le texte commun')}</button></> : t('le texte commun')}</span>
    </label>
  )
}

/** Miniature d'un réseau : une image de la vidéo (Instagram : ou une image envoyée à part). */
export function Thumb({ media, value, onChange, busy, note, children }: { media?: Media; value: number | null | undefined; onChange: (ms: number | null) => void; busy: boolean; note: ReactNode; children?: ReactNode }) {
  return (
    <div className="col cm-thumb" style={{ gap: 8, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
      <strong className="small">{t('Miniature')}</strong>
      <span className="field-hint">{note}</span>
      {media && <FramePicker src={media.src} duration={media.duration} value={value ?? null} onChange={onChange} disabled={busy} />}
      {children}
    </div>
  )
}
