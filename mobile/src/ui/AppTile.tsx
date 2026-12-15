// Carré de couleur d'une app avec son icône, et ce que fait chaque app.
import { View } from 'react-native'
import { APPS, type AppId } from '../core/socle/apps.ts'
import { Icon } from './kit'

/** Ce que fait chaque app, sous son nom. */
export const APP_HINT: Record<AppId, string> = {
  content: 'Planning, publication et statistiques',
  community: 'Commentaires, messages et mots-clés',
  clip: 'Montage de vidéos courtes',
  chain: 'Automatisations',
}

/** Carré de couleur de l'app avec son icône. */
export function AppTile({ id, size = 36 }: { id: AppId; size?: number }) {
  const app = APPS[id]
  return (
    <View style={{ width: size, height: size, borderRadius: size * 0.28, backgroundColor: app.color, alignItems: 'center', justifyContent: 'center' }}>
      <Icon name={app.icon} size={Math.round(size * 0.55)} color="#fff" />
    </View>
  )
}
