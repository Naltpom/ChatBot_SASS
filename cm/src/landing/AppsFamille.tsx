// Apps de la famille Chapote CM, lues dans le registre du lanceur : noms, couleurs, icônes et accès viennent de APPS,
// pour que l'accueil montre les mêmes apps que le menu « Tes apps ».
import type { ReactNode } from 'react'
import { AppMark } from '../components/Launcher'
import { APP_IDS, APPS, type AppDef, type AppId } from '../core/apps.ts'
import { t } from '../i18n'

export default function AppsFamille({ shot }: { shot: ReactNode }) {
  const pitch: Record<AppId, string> = {
    content: t('Planifie et publie sur tous tes comptes, puis suis tes statistiques.'),
    community: t('Les commentaires de tes comptes au même endroit, rangés par étiquettes.'),
    clip: t('Découpe une vidéo longue en clips courts, prêts à publier.'),
    chain: t('Des automatisations « Quand, Et si, Alors ».'),
  }
  const access: Record<AppDef['access'], string> = {
    members: t('Inclus'),
    invited: t('Sur invitation'),
    cm_admins: t('Équipe Chapote'),
  }
  return (
    <section id="apps" className="lp-sec" aria-labelledby="lp-apps">
      <div className="lp-wrap">
        <h2 id="lp-apps">{t('Toutes tes apps, sous un seul compte.')}</h2>
        <p className="lp-sub">
          {t('{content} et {community} sont ouverts à chaque compte. Les autres apps s’ajoutent au même menu.', {
            content: APPS.content.name, community: APPS.community.name,
          })}
        </p>
        <div className="lp-feat lp-rv">
          <ul className="lp-apps">
            {APP_IDS.map(id => (
              <li key={id}>
                <AppMark id={id} size={44} />
                <span className="lp-app-txt">
                  <span className="lp-app-head">
                    <b>{APPS[id].name}</b>
                    <span className="lp-app-acces" data-acces={APPS[id].access}>{access[APPS[id].access]}</span>
                  </span>
                  <span className="lp-app-pitch">{pitch[id]}</span>
                </span>
              </li>
            ))}
          </ul>
          <div className="lp-shot">{shot}</div>
        </div>
      </div>
    </section>
  )
}
