// « Partager en story » d'un reel Instagram publié : l'API officielle ne sait pas publier une story qui renvoie
// vers un reel, alors on ouvre le reel dans Instagram et la personne fait ✈️ → « Ajouter à votre story » (la vraie
// carte cliquable). Instagram ne laisse aucune appli choisir le compte actif : on rappelle le @compte avant, sinon
// le reel partirait dans la story du compte ouvert. Notification « Story à faire » : api/src/services/cm_push.py.
import { Linking } from 'react-native'
import { t } from '../../lib/i18n'
import { showDialog } from '../../ui/dialog'

/** Lien d'un reel ou d'un post Instagram (le seul qu'on ouvre ici). */
export const isInstagramUrl = (url?: string | null): url is string =>
  !!url && /^https:\/\/(www\.)?instagram\.com\//i.test(url)

/** Rappelle le compte puis ouvre le reel dans Instagram. `account` : « @nom » ou le nom du compte. */
export function openStory(url: string, account?: string | null) {
  const who = account ? (account.startsWith('@') ? account : `@${account}`) : null
  showDialog(
    t('Partager en story'),
    who
      ? t('Instagram va s’ouvrir sur le reel. Vérifiez que vous êtes bien sur {account} (appui long sur votre photo de profil pour changer de compte), puis ✈️ → « Ajouter à votre story ».', { account: who })
      : t('Instagram va s’ouvrir sur le reel. Vérifiez que vous êtes sur le bon compte, puis ✈️ → « Ajouter à votre story ».'),
    [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Ouvrir Instagram'), onPress: () => { Linking.openURL(url).catch(() => showDialog(t('Lien impossible à ouvrir'), url)) } },
    ])
}
