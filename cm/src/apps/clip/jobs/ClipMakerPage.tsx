// Clip Maker (/clip-maker, app Clip) : une vidéo longue → des clips verticaux sous-titrés.
// Rubriques selon les droits (core/apps/clip/jobs/clip-access.ts), choisies par le menu de Clip de la coque (`?onglet=`) : « Nouveau »
// (NewTab.tsx), « Projets » (Jobs.tsx), « Réglages » pour les admins de CM (Settings.tsx). Sur ordinateur la barre de
// gauche porte ces rubriques, sur téléphone la barre d'onglets du bas. La page d'un projet est ClipMakerJob.tsx.
import { useSearchParams } from 'react-router-dom'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { clipRights, clipTabOf } from '../../../core/apps/clip/jobs/clip-access.ts'
import { useLaunchSettings } from './home-parts'
import { TAB_LEAD, TAB_TITLE } from './home-texts'
import JobsTab from './Jobs'
import NewTab from './NewTab'
import SettingsTab from './Settings'
import './clip.css'
import './home.css'
import '../../../pages/settings/notifications.css'   // interrupteur .nt-switch

export default function ClipMaker() {
  const [params] = useSearchParams()
  const { me } = useSession()
  const [settings] = useLaunchSettings()
  // Onglet choisi par la règle du menu de Clip (home-nav.ts) : `access` ne sert qu'aux sources de « Nouveau ».
  const menuRights = clipRights({ appsClip: true, admin: me?.is_superadmin })
  const tab = clipTabOf(params.get('onglet'), menuRights)
  const rights = clipRights({ appsClip: true, admin: me?.is_superadmin, access: settings?.access })
  return (
    <div className="pc pc-home" data-tab={tab}>
      <div className="page-head">
        <div className="adm-head-text"><h1>{t(TAB_TITLE[tab])}</h1><p>{t(TAB_LEAD[tab])}</p></div>
      </div>
      {tab === 'nouveau' && <NewTab settings={settings} rights={rights} />}
      {tab === 'projets' && <JobsTab />}
      {tab === 'reglages' && <SettingsTab />}
    </div>
  )
}
