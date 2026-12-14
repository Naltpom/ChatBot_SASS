// Pièces communes des panneaux d'options par plateforme de la Nouvelle publication (apps/content/composer/ComposerPage.tsx) et du
// registre du Composer (apps/content/composer/platforms.ts) : forme d'une entrée, props des panneaux, carte, case à cocher,
// texte propre à un réseau, miniature et image de couverture.
import type { ComponentType, ReactNode } from 'react'
import type { Account, Config, CreatorInfo, PostKind } from '../../../api'
import type { MediaLimits } from './compose-kinds'
import { FramePicker, fmtTime as fmtMs } from './FramePicker'
import { locale, t } from '../../../lib/i18n'

export const MB = 1024 * 1024

export type Media = { src: string | null; duration: number | null }
export type Common = { title: string; caption: string }
/** Options du créateur TikTok (relues à chaque choix du compte). */
export type CreatorState = CreatorInfo | 'loading' | { error: string }
/** Réglages communs de l'étape 1 que certains réseaux reprennent. */
export type Kids = '' | 'yes' | 'no'
export interface CommonChoices { kids: Kids; ai: boolean }
/** Image de couverture envoyée à part (couverture Instagram, miniature d'une vidéo YouTube longue). */
export interface CoverImage { url: string | null; fromDrive: boolean; pick: (f: File | null) => void }

/** Ce que tout panneau reçoit (aussi dans les parcours). */
export interface PanelBase<O> { account: Account; o: O; busy: boolean; set: (p: Partial<O>) => void; common: Common }
/** Ce que la Nouvelle publication passe en plus ; chaque panneau prend ce qui lui sert. */
export interface PanelExtras {
  media: Media; ci: CreatorState | undefined; kind: PostKind; config: Config | null; duration: number | null
  mainCaption: string; image: CoverImage
}
export type PanelProps<O> = PanelBase<O> & PanelExtras

/** Contexte des problèmes d'un compte (étape 3, fenêtre de validation). */
export interface ProblemCtx { ci: CreatorState | undefined; duration: number | null; config: Config | null; kind: PostKind; file: File | null; title: string; caption: string
  /** Éléments d'un carrousel (limite propre à chaque réseau : Instagram 10, Threads 20). */
  items?: readonly { name: string; size: number; type?: string }[] }
/** Contexte du récapitulatif d'un compte (fenêtre de validation). */
export interface RecapCtx { kind: PostKind; duration: number | null; config: Config | null; title: string; caption: string; hasCover: boolean }
/** Problème d'un compte dans les parcours (chaque parcours a ses phrases). */
export type JourneyProblem = 'reading' | 'cannot_post' | 'privacy' | 'kids'

/** Entrée d'une plateforme dans le registre du Composer. O : réglages de l'écran pour ce réseau. */
export interface ComposerDef<O> {
  /** Réglages initiaux d'un compte choisi. */
  defaults: (a: Account) => O
  /** Options de cible (format de l'API, ex. brouillon de l'assistant) → réglages de l'écran. */
  fromApi: (v: Record<string, unknown>, base: O) => O
  /** Réglages de l'écran → options de cible de l'API (`kind` : nature ; `hasCover` : image envoyée à part). */
  toApi: (o: O, hasCover: boolean, kind: PostKind) => Record<string, unknown>
  /** Reprend les réglages communs de l'étape 1 (limite d'âge, contenu IA). */
  applyCommon?: (o: O, c: CommonChoices) => O
  /** Limite d'âge lue dans des options de l'API (brouillon de l'assistant). */
  kidsFromApi?: (v: Record<string, unknown>) => 'yes' | 'no' | undefined
  /** La limite d'âge de l'étape 1 est obligatoire avec ce réseau. */
  requiresKids?: boolean
  /** Options du créateur à lire à chaque choix du compte (creatorInfo). */
  needsCreatorInfo?: boolean
  /** L'étape « Réglages » est obligatoire (choix à faire à la main). */
  needsSettings?: (o: O | undefined) => boolean
  /** Problèmes bloquants de ce compte (phrases sans le nom du compte). */
  problems: (o: O, ctx: ProblemCtx) => string[]
  /** Récapitulatif : [libellé, valeur]. */
  recap: (o: O, ctx: RecapCtx) => [string, string][]
  /** Limites des natures image / carrousel que ce réseau impose (la plus large gagne pour l'image). */
  limits?: (config: Config | null) => Partial<MediaLimits>
  /** Panneau d'options (étape 3, fenêtre de validation). */
  Panel: ComponentType<PanelProps<O>>
  /** Conditions du réseau à accepter avant l'envoi (`branded` : contenu de marque choisi). */
  legal?: { Note: ComponentType<{ branded: boolean }>; branded: (o: O | undefined) => boolean }
  /** Parcours d'inscription (planifier, discussion) : panneau proposé et problème à signaler. */
  journey?: {
    Panel: ComponentType<PanelBase<O> & Pick<PanelExtras, 'media' | 'ci'>>
    problem: (o: O, ci: CreatorState | undefined) => JourneyProblem | null
  }
}

export const yesNo = (b: boolean) => (b ? t('oui') : t('non'))
/** Miniature au récapitulatif : choisie par le réseau, ou l'image de la vidéo à l'instant choisi. */
export const frameAt = (v: number | null | undefined) => (v == null ? t('choisie par le réseau') : t('image à {time}', { time: fmtMs(v / 1000) }))
export const str = (x: unknown) => (typeof x === 'string' ? x : undefined)
export const bool = (x: unknown) => (typeof x === 'boolean' ? x : undefined)
export const num = (x: unknown) => (typeof x === 'number' ? x : undefined)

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

/** Proportion d'une image de couverture : verticale (Reel, Short) ou paysage (vidéo YouTube longue). */
export type ThumbRatio = '9:16' | '16:9'
const PREVIEW: Record<ThumbRatio, { width: number; height: number }> = { '9:16': { width: 54, height: 96 }, '16:9': { width: 128, height: 72 } }

/** Miniature d'un réseau : une image de la vidéo, et (Instagram, YouTube) une image envoyée à part, montrée à la
 *  proportion `ratio`. */
export function Thumb({ media, value, onChange, busy, note, image, ratio = '9:16', imageHint, children }: {
  media?: Media; value?: number | null; onChange?: (ms: number | null) => void; busy: boolean; note: ReactNode
  image?: CoverImage; ratio?: ThumbRatio; imageHint?: ReactNode; children?: ReactNode
}) {
  return (
    <div className="col cm-thumb" style={{ gap: 8, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
      <strong className="small">{t('Miniature')}</strong>
      <span className="field-hint">{note}</span>
      {media && onChange && <FramePicker src={media.src} duration={media.duration} value={value ?? null} onChange={onChange} disabled={busy} />}
      {image && <CoverPick image={image} size={PREVIEW[ratio]} busy={busy} hint={imageHint} />}
      {children}
    </div>
  )
}

function CoverPick({ image, size, busy, hint }: { image: CoverImage; size: { width: number; height: number }; busy: boolean; hint?: ReactNode }) {
  const box = { ...size, borderRadius: 8, flex: 'none' } as const
  return (
    <div className="row-nw" style={{ gap: 12, alignItems: 'center' }}>
      {image.url ? <img src={image.url} alt={t('Image choisie')} width={size.width} height={size.height} style={{ ...box, objectFit: 'cover' }} />
        : <span aria-hidden="true" style={{ ...box, background: 'var(--surface-2)' }} />}
      <div className="col grow" style={{ gap: 6 }}>
        <label className="btn btn-sm" style={{ alignSelf: 'flex-start' }}>
          {image.url ? t('Changer l’image') : t('Choisir une image')}
          <input type="file" accept="image/jpeg,image/png" className="sr-only" disabled={busy} onChange={e => image.pick(e.target.files?.[0] || null)} />
        </label>
        {image.url && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} disabled={busy} onClick={() => image.pick(null)}>{t('Retirer')}</button>}
        {hint && <span className="field-hint">{hint}</span>}
      </div>
    </div>
  )
}
