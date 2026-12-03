// Bouton FR / EN du module TikTok (langue mémorisée dans le navigateur, cf. i18n.ts).
import { Seg } from '../../ui'
import { useTtLang } from './i18n'

export function LangSwitch() {
  const { lang, setLang } = useTtLang()
  return (
    <span data-testid="tiktok-lang" aria-label="Langue / Language">
      <Seg small value={lang} onChange={v => setLang(v === 'en' ? 'en' : 'fr')}
           options={[{ value: 'fr', label: 'FR' }, { value: 'en', label: 'EN' }]} />
    </span>
  )
}
