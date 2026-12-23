import { NEWS_BLOCK_LABEL, type EditedBlock, type NewsBlockType, type NewsDraftBlock, type NewsFiles, type NewsSlot } from '../../../core/socle/news-draft.ts'
import type { NewsFile } from '../../../core/socle/news.ts'
import { t } from '../../../lib/i18n'
import { Icon, Seg, type IconName } from '../../../ui/ui'
import { MediaSlots, type Lang } from './MediaSlots'
import { RichField } from './RichField'
import { Swatches } from './Swatches'

export const BLOCK_ICON: Record<NewsBlockType, IconName> = { heading: 'text', text: 'menu', media: 'image', steps: 'list', callout: 'info', button: 'link' }
export interface BlockActions { change: (patch: Partial<NewsDraftBlock>) => void; move: (by: -1 | 1) => void; duplicate: () => void; remove: () => void }

interface FieldsProps { b: EditedBlock; lang: Lang; files: NewsFiles; change: BlockActions['change']; onFile: (slot: NewsSlot, f: NewsFile | null) => void }

function Line({ label, value, max, onChange }: { label: string; value: string | null | undefined; max: number; onChange: (v: string) => void }) {
  return <label className="field">{label}<input className="input" value={value ?? ''} maxLength={max} onChange={e => onChange(e.target.value)} /></label>
}

function Fields({ b, lang, files, change, onFile }: FieldsProps) {
  const en = lang === 'en'
  const hint = en ? t('Vide : les utilisateurs en anglais lisent le français.') : undefined
  const text = 'text' in b ? (en ? b.text_en : b.text) ?? '' : ''
  const setText = (v: string) => change(en ? { text_en: v } : { text: v })
  switch (b.type) {
    case 'heading': return <>
      <Line label={t('Titre de la partie')} value={text} max={160} onChange={setText} />
      <Swatches label={t('Couleur')} value={b.color ?? null} onPick={color => change({ color })} />
    </>
    case 'text': return <RichField label={t('Texte')} value={text} onChange={setText} hint={hint} />
    case 'steps': return <RichField label={t('Étapes')} value={text} onChange={setText} hint={t('Une étape par ligne, numérotées toutes seules.')} />
    case 'callout': return <>
      <Seg label={t('Style de l’encadré')} value={b.tone} onChange={tone => change({ tone })}
           options={[['info', t('Information')], ['success', t('Bonne nouvelle')], ['warning', t('Attention')]]} />
      <Line label={t('Titre de l’encadré')} value={en ? b.title_en : b.title} max={160} onChange={v => change(en ? { title_en: v } : { title: v })} />
      <RichField label={t('Texte')} value={text} onChange={setText} hint={hint} />
    </>
    case 'media': return <>
      <MediaSlots slots={b.media} lang={lang} files={files} onChange={onFile} />
      <div className="adm-tools">
        <Seg label={t('Largeur')} value={b.size} onChange={size => change({ size })} options={[['full', t('Pleine largeur')], ['center', t('Centré')]]} />
        <Seg label={t('Lecture des vidéos')} value={b.playback} onChange={playback => change({ playback })} options={[['loop', t('En boucle, sans son')], ['player', t('Lecteur avec son')]]} />
      </div>
      <Line label={t('Légende')} value={en ? b.caption_en : b.caption} max={300} onChange={v => change(en ? { caption_en: v } : { caption: v })} />
      <Line label={t('Description pour les lecteurs d’écran')} value={en ? b.alt_en : b.alt} max={300} onChange={v => change(en ? { alt_en: v } : { alt: v })} />
    </>
    case 'button': return <>
      <Line label={t('Texte du bouton')} value={en ? b.label_en : b.label} max={60} onChange={v => change(en ? { label_en: v } : { label: v })} />
      <Line label={t('Lien du bouton (/comptes ou https://…)')} value={b.href} max={500} onChange={href => change({ href })} />
    </>
  }
}

export function BlockEditor({ index, count, actions, ...fields }: Omit<FieldsProps, 'change'> & { index: number; count: number; actions: BlockActions }) {
  const label = t(NEWS_BLOCK_LABEL[fields.b.type])
  const action = (icon: IconName, name: string, onClick: () => void, disabled = false) => (
    <button type="button" className="btn btn-ghost btn-sm icon-btn" aria-label={name} title={name} disabled={disabled} onClick={onClick}><Icon name={icon} size={18} /></button>
  )
  return (
    <section className="adm-block" aria-label={t('{type}, bloc {n} sur {total}', { type: label, n: index + 1, total: count })}>
      <div className="adm-block-head">
        <span><Icon name={BLOCK_ICON[fields.b.type]} size={16} />{label}</span>
        {action('up', t('Monter'), () => actions.move(-1), index === 0)}
        {action('down', t('Descendre'), () => actions.move(1), index === count - 1)}
        {action('copy', t('Dupliquer'), actions.duplicate)}
        {action('trash', t('Supprimer'), actions.remove)}
      </div>
      <Fields {...fields} change={actions.change} />
    </section>
  )
}
