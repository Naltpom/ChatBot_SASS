import { NEWS_COLOR_HEX, type NewsColor } from '../../../core/socle/news.ts'
import { useTheme } from '../../../ui/theme'

/** Couleur d'un article ou d'un mot dans le thème affiché ; sans choix, l'accent de l'app. */
export function useTone(): (color: NewsColor | null | undefined) => string {
  const { c, dark } = useTheme()
  return color => color ? NEWS_COLOR_HEX[color][dark ? 'dark' : 'light'] : c.primary
}
