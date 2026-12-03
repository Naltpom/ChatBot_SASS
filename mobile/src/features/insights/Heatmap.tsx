// Meilleurs moments pour publier : vues moyennes par jour × tranche de 3 h (heure du téléphone).
import { useMemo } from 'react'
import { View } from 'react-native'
import type { DetailedStats } from '../../lib/api'
import { short } from '../../lib/format'
import { Txt } from '../../ui/kit'
import { useTheme } from '../../ui/theme'
import { DOW, DOW_LONG, heatmap, SLOTS } from './logic'
import type { SlotGrid } from '../../core/stats.ts'
import { t } from '../../lib/i18n'

/** `grid` : carte déjà calculée par l'écran (elle sert aussi à « À retenir ») ; sinon calculée ici. */
export function Heatmap({ posts, grid }: { posts: DetailedStats['posts']; grid?: SlotGrid }) {
  const { c } = useTheme()
  const own = useMemo(() => (grid ? null : heatmap(posts)), [posts, grid])
  const h = grid ?? own!
  if (h.empty) return <Txt small muted>{t('La carte se remplit dès que des vidéos avec des vues sont relevées sur la période.')}</Txt>
  const b = h.best
  const bestText = b ? t('{day} entre {from} h et {to} h', { day: t(DOW_LONG[b.d]), from: b.s * 3, to: b.s * 3 + 3 }) : ''
  const avgText = b ? t('{n} vues en moyenne', { n: short(Math.round(b.avg)) }) : ''
  return (
    <View style={{ gap: 10 }}>
      {b ? <Txt small>{t('Meilleur créneau :')} <Txt small bold>{bestText}</Txt> · {avgText}.</Txt> : null}
      <View accessible accessibilityRole="image"
        accessibilityLabel={`${t('Vues moyennes par jour et par tranche de 3 heures.')}${b ? ` ${t('Meilleur créneau :')} ${bestText}, ${avgText}.` : ''}`}
        style={{ gap: 3 }}>
        <View style={{ flexDirection: 'row', gap: 3 }}>
          <View style={{ width: 30 }} />
          {SLOTS.map(s => <Txt key={s} size={10} muted center style={{ flex: 1 }}>{t(s)}</Txt>)}
        </View>
        {h.grid.map((row, d) => (
          <View key={d} style={{ flexDirection: 'row', gap: 3, alignItems: 'center' }}>
            <Txt size={11} muted style={{ width: 30 }}>{t(DOW[d])}</Txt>
            {row.map((cell, s) => (
              <View key={s} style={{ flex: 1, aspectRatio: 1.3, borderRadius: 5, backgroundColor: c.surface2, overflow: 'hidden' }}>
                {cell.n ? <View style={{ flex: 1, backgroundColor: c.primary, opacity: cell.level }} /> : null}
              </View>
            ))}
          </View>
        ))}
      </View>
      <Txt small muted>{t('Heure de publication dans votre fuseau. Plus la case est foncée, plus les vidéos publiées à ce moment ont été vues.')}</Txt>

    </View>
  )
}
