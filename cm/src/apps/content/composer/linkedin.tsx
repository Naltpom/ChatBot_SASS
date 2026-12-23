// Profil LinkedIn dans la Nouvelle publication : texte (3 000 caractères), qui peut voir la publication, texte
// alternatif d'une image ; vidéo MP4 de 3 s à 30 min ; images JPEG ou PNG (pas de WebP), 2 à 20 dans un carrousel,
// sans vidéo ; document PDF (100 Mo, 300 pages vérifiées par l'API) dont le titre est celui de la publication ; texte
// avec un lien et son aperçu (titre et description écrits ici : LinkedIn ne lit pas la page) ; sondage dont la question
// (140 caractères) et les choix sont ceux de la saisie commune, ouvert 1, 3, 7 ou 14 jours.
import { fmtDuration, fmtSize } from '../../../lib/format'
import { isImageFile, isVideoFile, isWebpFile, KIND_LABEL, linkOk } from './compose-kinds'
import { t } from '../../../lib/i18n'
import { MB, OwnText, Section, str, type ComposerDef, type PanelBase, type PanelExtras } from './parts'

export type LinkedInVisibility = 'PUBLIC' | 'CONNECTIONS'
export type LinkedInPollDuration = 'ONE_DAY' | 'THREE_DAYS' | 'SEVEN_DAYS' | 'FOURTEEN_DAYS'
export interface LinkedInOpts { text: string; visibility: LinkedInVisibility; alt: string; link?: string; linkTitle?: string; linkDescription?: string
  pollDuration?: LinkedInPollDuration }
const DURATIONS: [LinkedInPollDuration, string][] = [['ONE_DAY', '1 jour'], ['THREE_DAYS', '3 jours'], ['SEVEN_DAYS', '1 semaine'], ['FOURTEEN_DAYS', '2 semaines']]
const durationLabel = (d: LinkedInPollDuration | undefined) => t(DURATIONS.find(([x]) => x === (d || 'THREE_DAYS'))?.[1] || '3 jours')
export const LINKEDIN_POLL_QUESTION_MAX = 140
export const LINKEDIN_POLL_CHOICE_MAX = 30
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
      {kind === 'text' && (
        <div className="col" style={{ gap: 10, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
          <label className="field">{t('Lien avec aperçu (facultatif)')}
            <input className="input" type="url" value={o.link || ''} disabled={busy} placeholder="https://…" onChange={e => set({ link: e.target.value })} />
            <span className="field-hint">{t('LinkedIn affiche une carte cliquable sous le texte. Il ne lit pas la page : écrivez son titre ici.')}</span>
          </label>
          {!!o.link?.trim() && (
            <>
              <label className="field">{t('Titre de l’aperçu')}
                <input className="input" value={o.linkTitle || ''} maxLength={200} disabled={busy} placeholder={common.title} onChange={e => set({ linkTitle: e.target.value })} />
              </label>
              <label className="field">{t('Description de l’aperçu (facultatif)')}
                <input className="input" value={o.linkDescription || ''} maxLength={300} disabled={busy} onChange={e => set({ linkDescription: e.target.value })} />
              </label>
            </>
          )}
        </div>
      )}
      {kind === 'poll' && (
        <label className="field">{t('Durée du sondage')}
          <select className="select" value={o.pollDuration || 'THREE_DAYS'} disabled={busy} onChange={e => set({ pollDuration: e.target.value as LinkedInPollDuration })}>
            {DURATIONS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
          <span className="field-hint">{t('La question et les choix sont ceux du sondage ci-dessus ; le texte LinkedIn s’affiche au-dessus.')}</span>
        </label>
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
    link: str(v.link) ?? b.link, linkTitle: str(v.link_title) ?? b.linkTitle, linkDescription: str(v.link_description) ?? b.linkDescription,
    pollDuration: DURATIONS.some(([d]) => d === v.poll_duration) ? v.poll_duration as LinkedInPollDuration : b.pollDuration,
    visibility: v.visibility === 'PUBLIC' || v.visibility === 'CONNECTIONS' ? v.visibility : b.visibility }),
  toApi: (li, _, kind) => ({ visibility: li.visibility, ...(li.text.trim() ? { text: li.text } : {}),
    ...(kind === 'image' && li.alt.trim() ? { alt_text: li.alt.trim() } : {}),
    ...(kind === 'text' && li.link?.trim() ? { link: li.link.trim(), ...(li.linkTitle?.trim() ? { link_title: li.linkTitle.trim() } : {}),
      ...(li.linkDescription?.trim() ? { link_description: li.linkDescription.trim() } : {}) } : {}),
    ...(kind === 'poll' ? { poll_duration: li.pollDuration || 'THREE_DAYS' } : {}) }),
  problems: (li, { kind, file, duration, config, caption, title, items }) => {
    const out: string[] = [], max = textMax(config), text = li.text || caption || title
    if (text.length > max) out.push(t('texte trop long ({max} caractères au plus).', { max }))
    if (kind === 'text' && !text.trim()) out.push(t('écrivez le texte de la publication.'))
    if (kind === 'text' && !linkOk(li.link || '')) out.push(t('lien invalide (adresse complète en https://).'))
    if (kind === 'poll' && caption.trim().length > LINKEDIN_POLL_QUESTION_MAX) out.push(t('question du sondage trop longue ({max} caractères au plus sur LinkedIn).', { max: LINKEDIN_POLL_QUESTION_MAX }))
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
    ...(kind === 'image' && li.alt.trim() ? [[t('Texte alternatif'), li.alt.trim()] as [string, string]] : []),
    ...(kind === 'text' && li.link?.trim() ? [[t('Lien'), li.link.trim()] as [string, string], [t('Titre de l’aperçu'), (li.linkTitle || title).trim() || '—'] as [string, string]] : []),
    ...(kind === 'poll' ? [[t('Durée du sondage'), durationLabel(li.pollDuration)] as [string, string]] : [])],
  limits: config => ({ imageMax: imageMax(config), carouselMax: config?.linkedin_carousel_max || 20, carouselImageMax: imageMax(config) }),
  Panel: LinkedInPanel,
}
