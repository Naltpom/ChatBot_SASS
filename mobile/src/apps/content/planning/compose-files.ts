// Story et document de la Nouvelle publication : un seul fichier choisi sur le téléphone et envoyé tel quel. Le fichier
// est contrôlé d'après le référentiel des types (core/apps/content/composer/post-kinds.ts) : sa nature à l'étape 1, puis pour chaque compte
// les formats, la durée et le poids que son réseau accepte. Textes : clés i18n, valeurs déjà écrites (modèles).
import type { PostKind } from '../../../lib/api'
import { POST_KIND_RULES, type LimitValue } from '../../../core/apps/content/composer/post-kinds.ts'
import type { MediaFile } from '../../../lib/platforms.ts'

/** Natures faites d'un seul fichier : une story (photo ou vidéo) ou un document PDF. */
export const ATTACHMENT_KINDS = ['story', 'document'] as const satisfies readonly PostKind[]
export type AttachmentKind = (typeof ATTACHMENT_KINDS)[number]
export const isAttachmentKind = (k: PostKind): k is AttachmentKind => (ATTACHMENT_KINDS as readonly PostKind[]).includes(k)

export interface AttachedFile extends MediaFile { size: number; duration: number | null }

/** Fichier choisi, rattaché au type pour lequel il l'a été : une photo de story n'est pas un document. */
export interface KindFile<F> { kind: PostKind; file: F }
/** Le fichier du type affiché ; null si le type a changé depuis le choix, ou s'il ne prend pas de fichier joint. */
export const attachmentFor = <F>(picked: KindFile<F> | null, kind: PostKind): F | null =>
  (picked && picked.kind === kind && isAttachmentKind(kind) ? picked.file : null)

/** Format d'un fichier, nommé comme dans le référentiel : d'après son type MIME, sinon son extension. */
const FORMATS: [string, RegExp, RegExp][] = [
  ['JPEG', /^image\/jpe?g$/, /\.jpe?g$/i], ['PNG', /^image\/png$/, /\.png$/i], ['WebP', /^image\/webp$/, /\.webp$/i],
  ['GIF', /^image\/gif$/, /\.gif$/i], ['MP4', /^video\/mp4$/, /\.(mp4|m4v)$/i], ['MOV', /^video\/quicktime$/, /\.mov$/i],
  ['WebM', /^video\/webm$/, /\.webm$/i], ['PDF', /^application\/pdf$/, /\.pdf$/i],
]
const VIDEO_FORMATS = ['MP4', 'MOV', 'WebM']

export function fileFormat(f: MediaFile): string | null {
  const mime = (f.mime || '').toLowerCase()
  return (FORMATS.find(([, m]) => m.test(mime)) ?? FORMATS.find(([, , ext]) => ext.test(f.name)))?.[0] ?? null
}
export const isVideoFile = (f: MediaFile) => VIDEO_FORMATS.includes(fileFormat(f) ?? '')

/** Formats acceptés pour cette nature par au moins un réseau du référentiel. */
export function kindFormats(kind: AttachmentKind): string[] {
  return [...new Set(POST_KIND_RULES.filter(r => r.kind === kind).flatMap(r => (Array.isArray(r.limits.formats) ? r.limits.formats as string[] : [])))]
}

/** Ce qui manque ou ne va pas dans le fichier lui-même (étape 1), avant tout réseau ; null : rien. */
export function attachmentProblem(kind: AttachmentKind, file: MediaFile | null): string | null {
  const ok = !!file && kindFormats(kind).includes(fileFormat(file) ?? '')
  if (kind === 'story') return !file ? 'Choisissez une photo ou une vidéo.' : ok ? null : 'Story : une photo (JPEG, PNG, WebP) ou une vidéo (MP4, MOV).'
  return !file ? 'Choisissez un document PDF.' : ok ? null : 'Document PDF seulement.'
}

const upper = (v: LimitValue | undefined): number | null =>
  typeof v === 'number' ? v : Array.isArray(v) && typeof v[0] === 'number' ? (v[1] as number | null) : null
const lower = (v: LimitValue | undefined): number | null => (Array.isArray(v) && typeof v[0] === 'number' ? v[0] : null)

/** Poids maximal d'un document PDF (LinkedIn). */
export const DOCUMENT_MAX_BYTES = upper(POST_KIND_RULES.find(r => r.kind === 'document' && r.platform === 'linkedin')?.limits.max_bytes) ?? 100 * 1024 ** 2

type Fmt = (n: number) => string

/** Problèmes du fichier sur un réseau (sans le nom du compte) : format, durée d'une vidéo, poids. Couple absent du
 *  référentiel ou fichier pas encore choisi : rien (l'étape 1 et le choix des comptes le disent déjà). */
export function attachmentAccountProblems(kind: AttachmentKind, platform: string, file: AttachedFile | null,
  fmtDuration: Fmt, fmtSize: Fmt): string[] {
  const rule = POST_KIND_RULES.find(r => r.kind === kind && r.platform === platform)
  const format = file && fileFormat(file)
  if (!rule || !file || !format) return []
  const l = rule.limits, out: string[] = []
  const formats = Array.isArray(l.formats) ? l.formats as string[] : null
  if (formats && !formats.includes(format)) out.push(`format ${format} refusé sur ce réseau (${formats.join(', ')} seulement).`)
  const video = VIDEO_FORMATS.includes(format)
  const min = lower(l.duration_sec), max = upper(l.duration_sec)
  if (video && file.duration != null && ((min != null && file.duration < min) || (max != null && file.duration > max))) {
    out.push(min != null && max != null ? `vidéo de ${fmtDuration(min)} à ${fmtDuration(max)} sur ce réseau.`
      : max != null ? `vidéo de ${fmtDuration(max)} au plus sur ce réseau.` : `vidéo de ${fmtDuration(min ?? 0)} au moins sur ce réseau.`)
  }
  const isImage = !video && kind === 'story'
  const maxBytes = upper(isImage ? l.image_max_bytes : l.max_bytes)
  if (maxBytes != null && file.size > maxBytes) {
    out.push(isImage ? `image trop lourde (${fmtSize(maxBytes)} au plus sur ce réseau).` : `fichier trop lourd (${fmtSize(maxBytes)} au plus sur ce réseau).`)
  }
  return out
}
