// Profil LinkedIn dans la Nouvelle publication : texte (3 000 caractères), qui peut voir la publication, texte
// alternatif d'une image ; vidéo MP4 de 3 s à 30 min ; images JPEG ou PNG (pas de WebP), 2 à 20 dans un carrousel,
// sans vidéo ; document PDF (100 Mo, 300 pages vérifiées par l'API) dont le titre est celui de la publication.
import { fmtDuration, fmtSize } from '../../../lib/format'
import { isImageFile, isVideoFile, isWebpFile, KIND_LABEL } from './compose-kinds'
import { t } from '../../../lib/i18n'
import { MB, OwnText, Section, str, type ComposerDef, type PanelBase, type PanelExtras } from './parts'

export type LinkedInVisibility = 'PUBLIC' | 'CONNECTIONS'
export interface LinkedInOpts { text: string; visibility: LinkedInVisibility; alt: string }
const VISIBILITIES: [LinkedInVisibility, string][] = [['PUBLIC', 'Tout le monde'], ['CONNECTIONS', 'Vos relations']]
const visibilityLabel = (v: LinkedInVisibility) => t(VISIBILITIES.find(([x]) => x === v)?.[1] || 'Tout le monde')

const textMax = (config: PanelExtras['config']) => config?.linkedin_text_max || 3000
const imageMax = (config: PanelExtras['config']) => config?.linkedin_image_max_bytes || 10 * MB
const documentMax = (config: PanelExtras['config']) => config?.linkedin_document_max_bytes || 100 * MB
const isMp4 = (f: { type?: string; name: string }) => (f.type ? f.type === 'video/mp4' : f.name.toLowerCase().endsWith('.mp4'))

function LinkedInPanel({ account, o, busy, set, common, kind, config }: PanelBase<LinkedInOpts> & Pick<PanelExtras, 'kind' | 'config'>) {
  return (
    <Section title="LinkedIn" aside={t('{kind} sur {name}', { kind: t(KIND_LABEL[kind]), name: account.name })}>
      <OwnText label={t('Texte LinkedIn')} value={o.text} common={common.caption || common.title} onChange={v => set({ text: v })} busy={busy}
               max={textMax(config)} />
      <label className="field">{t('Visible par')}
        <select className="select" value={o.visibility} disabled={busy} onChange={e => set({ visibility: e.target.value as LinkedInVisibility })}>
          {VISIBILITIES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
        </select>
      </label>
      {kind === 'document' && (
        <p className="small muted" style={{ margin: 0 }}>{t('Titre du document : {title}', { title: common.title.trim() || '—' })}</p>
      )}
      {kind === 'image' && (
        <label className="field">{t('Texte alternatif (facultatif)')}
          <input className="input" value={o.alt} maxLength={1000} disabled={busy} onChange={e => set({ alt: e.target.value })} />
          <span className="field-hint">{t('Décrit l’image pour les personnes qui ne la voient pas.')}</span>
        </label>
      )}
    </Section>
  )
}

export const linkedinComposer: ComposerDef<LinkedInOpts> = {
  defaults: () => ({ text: '', visibility: 'PUBLIC', alt: '' }),
  fromApi: (v, b) => ({ ...b, text: str(v.text) ?? str(v.caption) ?? b.text, alt: str(v.alt_text) ?? b.alt,
    visibility: v.visibility === 'PUBLIC' || v.visibility === 'CONNECTIONS' ? v.visibility : b.visibility }),
  toApi: (li, _, kind) => ({ visibility: li.visibility, ...(li.text.trim() ? { text: li.text } : {}),
    ...(kind === 'image' && li.alt.trim() ? { alt_text: li.alt.trim() } : {}) }),
  problems: (li, { kind, file, duration, config, caption, title, items }) => {
    const out: string[] = [], max = textMax(config), text = li.text || caption || title
    if (text.length > max) out.push(t('texte trop long ({max} caractères au plus).', { max }))
    if (kind === 'text' && !text.trim()) out.push(t('écrivez le texte de la publication.'))
    if (kind === 'video') {
      const maxSec = config?.linkedin_max_duration_sec || 1800
      if (file && isVideoFile(file) && !isMp4(file)) out.push(t('vidéo MP4 seulement sur LinkedIn.'))
      if (duration != null && (duration < 3 || duration > maxSec)) out.push(t('une vidéo LinkedIn dure de 3 s à {max}.', { max: fmtDuration(maxSec) }))
    }
    if (kind === 'document' && file && file.size > documentMax(config)) out.push(t('document trop lourd ({max} au plus sur LinkedIn).', { max: fmtSize(documentMax(config)) }))
    if (kind === 'image' && file && file.size > imageMax(config)) out.push(t('image trop lourde ({max} au plus sur LinkedIn).', { max: fmtSize(imageMax(config)) }))
    if (kind === 'carousel') {
      const carouselMax = config?.linkedin_carousel_max || 20
      if (items?.some(f => !isImageFile(f))) out.push(t('photos seulement dans un post à plusieurs photos (pas de vidéo).'))
      if (items && items.length > carouselMax) out.push(t('{max} images au plus dans un post LinkedIn.', { max: carouselMax }))
    }
    if ((kind === 'image' && file && isWebpFile(file)) || (kind === 'carousel' && items?.some(isWebpFile))) out.push(t('images JPEG ou PNG seulement sur LinkedIn (pas de WebP).'))
    return out
  },
  recap: (li, { kind, caption, title }) => [[t('Nature'), t(KIND_LABEL[kind])], [t('Texte'), (li.text || caption || title).trim() || '—'],
    [t('Visible par'), visibilityLabel(li.visibility)],
    ...(kind === 'document' ? [[t('Titre du document'), title.trim() || '—'] as [string, string]] : []),
    ...(kind === 'image' && li.alt.trim() ? [[t('Texte alternatif'), li.alt.trim()] as [string, string]] : [])],
  limits: config => ({ imageMax: imageMax(config), carouselMax: config?.linkedin_carousel_max || 20, carouselImageMax: imageMax(config) }),
  Panel: LinkedInPanel,
}
