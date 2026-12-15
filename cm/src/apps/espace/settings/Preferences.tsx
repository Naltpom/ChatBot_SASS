// Réglages → Préférences : langue, thème, couleur de l'app (mêmes choix que dans l'app). La langue et la couleur
// sont enregistrées sur le compte (le site et l'app les reprennent) ; le thème ne vaut que pour cet appareil.
import { useEffect, useState } from 'react'
import { Seg } from '../../../ui/ui'
import { LANGS, t, type LangPref } from '../../../lib/i18n'
import { getAppearance, PALETTES, setAppearance, THEMES, type Palette, type ThemePref } from '../../../lib/palette'
import { SetHead, useSaved } from './shared'

export default function Preferences() {
  const [look, setLook] = useState(getAppearance)
  const [ok, toast] = useSaved()
  useEffect(() => {
    const sync = () => setLook(getAppearance())
    window.addEventListener('cm-appearance', sync)
    return () => window.removeEventListener('cm-appearance', sync)
  }, [])
  const pick = (change: { palette?: Palette; theme?: ThemePref; language?: LangPref }) => { setLook(l => ({ ...l, ...change })); setAppearance(change).then(ok) }

  return (
    <>
      <SetHead title={t('Préférences')} />
      <section className="card col set-card" aria-labelledby="t-lang">
        <h2 id="t-lang">{t('Langue')}</h2>
        <Seg<LangPref> label={t('Langue')} value={look.language} onChange={v => pick({ language: v })} options={LANGS.map(l => [l.id, t(l.label)])} />
        <p className="tiny muted" style={{ margin: 0 }}>{t('Aussi pour les notifications et les e-mails. Automatique : celle de votre navigateur.')}</p>
      </section>

      <section className="card col set-card" aria-labelledby="t-theme">
        <h2 id="t-theme">{t('Thème')}</h2>
        <Seg<ThemePref> label={t('Thème')} value={look.theme} onChange={v => pick({ theme: v })} options={THEMES.map(th => [th.id, t(th.label)])} />
        <p className="tiny muted" style={{ margin: 0 }}>{t('Sur cet appareil seulement. Automatique : clair ou sombre comme l’appareil.')}</p>
      </section>

      <section className="card col set-card" aria-labelledby="t-color">
        <h2 id="t-color">{t('Couleur de l’app')}</h2>
        <div className="look-pick" role="radiogroup" aria-labelledby="t-color">
          {PALETTES.map(p => (
            <button key={p.id} type="button" role="radio" aria-checked={look.palette === p.id} onClick={() => pick({ palette: p.id })}>
              <span className="sw" style={{ background: p.color }} aria-hidden="true" />
              <span className="strong">{t(p.label)}</span>
              {p.id === 'warm' && <span className="tiny muted">{t('Par défaut')}</span>}
            </button>
          ))}
        </div>
        <p className="tiny muted" style={{ margin: 0 }}>{t('La même sur le site et dans l’app. Sur Android, l’app propose l’icône assortie.')}</p>
      </section>
      {toast}
    </>
  )
}
