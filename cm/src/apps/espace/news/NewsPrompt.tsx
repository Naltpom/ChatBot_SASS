// Fenêtre « Une nouveauté est disponible » : montée par la coque sur toutes les pages, tant que rien n'est lu.
import { Link } from 'react-router-dom'
import { reminderPath, type NewsUnseen } from '../../../core/socle/news.ts'
import { t } from '../../../lib/i18n'
import { Sheet } from '../../../ui/ui'
import { NewsMediaView, toneStyle, useNewsFormat } from './Article'
import { useNewsReminder } from './news'

export default function NewsPrompt({ news, page }: { news: NewsUnseen; page: string }) {
  const format = useNewsFormat()
  const { shown, close } = useNewsReminder(news, page)
  const e = news.latest
  if (!shown || !e) return null
  const count = news.remind ?? 0
  const many = count > 1
  return (
    <Sheet className="news-prompt" labelledBy="news-prompt-kind" describedBy="news-prompt-title" onClose={close}
           title={many ? t('{n} nouveautés sont disponibles', { n: count }) : t('Une nouveauté est disponible')}>
      <div className="news-tone col" style={{ gap: 14, ...toneStyle(e.accent) }}>
        {e.cover && <NewsMediaView media={e.cover} format={format} crop still />}
        <h2 id="news-prompt-title" className="news-title">{e.title}</h2>
        {e.lead && <p className="news-lead">{e.lead}</p>}
      </div>
      <div className="news-prompt-actions">
        <Link to={reminderPath(news)} className="btn btn-primary btn-lg">{many ? t('Voir les nouveautés') : t('Lire l’article')}</Link>
        <button type="button" className="btn btn-ghost" onClick={close}>{t('Plus tard')}</button>
      </div>
    </Sheet>
  )
}
