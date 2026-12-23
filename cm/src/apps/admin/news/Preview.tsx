import { useMemo, useState } from 'react'
import { previewBlock, previewMedia, type NewsFiles } from '../../../core/socle/news-draft.ts'
import { t } from '../../../lib/i18n'
import { Icon, Seg } from '../../../ui/ui'
import { Article, newsDay } from '../../espace/news'
import { fromLocalInput, type NewsForm } from './draft'
import type { Lang } from './MediaSlots'

/** L'article tel qu'il sera lu, dans la langue en cours, sur ordinateur ou dans l'app. */
export function Preview({ form: f, lang, files }: { form: NewsForm; lang: Lang; files: NewsFiles }) {
  const [format, setFormat] = useState<'web' | 'app'>('web')
  const content = useMemo(() => ({
    title: (lang === 'en' && f.title_en.trim()) || f.title.trim() || t('Titre de la nouveauté'),
    lead: (lang === 'en' && f.lead_en.trim()) || f.lead.trim() || null,
    accent: f.accent, cover: previewMedia(f.cover, lang, files), body: '',
    blocks: f.blocks.flatMap(b => previewBlock(b, lang, files) ?? []),
  }), [f, lang, files])
  return (
    <section className="col adm-preview-pane" aria-labelledby="news-prev">
      <div className="field-row">
        <h2 id="news-prev" className="adm-side-title"><Icon name="eye" size={15} />{t('Aperçu de l’article')}</h2>
        <Seg label={t('Format de l’aperçu')} value={format} onChange={setFormat} options={[['web', t('Ordinateur')], ['app', t('App')]]} />
      </div>
      {/* Un lien de l'aperçu quitterait la rédaction sans enregistrer. */}
      <div className={`card adm-news-preview is-${format}`} role="presentation" onClickCapture={e => { if ((e.target as Element).closest('a')) e.preventDefault() }}>
        <Article e={content} format={format} heading="h2" meta={<><span>{newsDay(fromLocalInput(f.date))}</span><span className="news-new">{t('Nouveau')}</span></>} />
      </div>
    </section>
  )
}
