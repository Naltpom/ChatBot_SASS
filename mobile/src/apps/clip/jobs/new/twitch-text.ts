// Message d'une erreur Twitch de Clip Maker : libellé du code connu, sinon le message reçu.
import { clipTwitchErrorLabel } from '../../../../core/apps/clip/jobs/clip-twitch.ts'
import { t } from '../../../../lib/i18n'

export const twitchErrorText = (e: unknown): string => {
  const label = clipTwitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}
