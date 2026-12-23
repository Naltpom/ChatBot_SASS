import { NEWS_COLOR_LABEL, NEWS_COLORS, type NewsColor } from '../../../core/socle/news.ts'
import { t } from '../../../lib/i18n'
import { toneStyle } from '../../espace/news'

/** Pastilles de couleur. `value` absent : chaque pastille agit sur la sélection, sans état choisi. */
export function Swatches({ label, value, onPick }: { label: string; value?: NewsColor | null; onPick: (c: NewsColor | null) => void }) {
  return (
    <div className="adm-swatches" role="group" aria-label={label}>
      {NEWS_COLORS.map(c => (
        <button key={c} type="button" className="news-tone" style={toneStyle(c)} title={t(NEWS_COLOR_LABEL[c])} aria-label={t(NEWS_COLOR_LABEL[c])}
                aria-pressed={value === undefined ? undefined : value === c} onClick={() => onPick(value === c ? null : c)} />
      ))}
    </div>
  )
}
