// Web : pas de widget. Même extension que layouts.ios.tsx et layouts.android.tsx, sinon Metro, qui essaie chaque
// plateforme d'une extension avant de passer à la suivante, prendrait ce fichier .ts avant la version .android.tsx.
import type { WidgetSet } from './layouts.types.ts'

export const WIDGETS: WidgetSet = { UpcomingPosts: null, Comments: null, Audience: null, LastVideo: null, NewPost: null }
