// YouTube (Shorts) dans la Nouvelle publication : titre, visibilité, catégorie, description, mots-clés, public
// enfant (obligatoire), contenu synthétique, abonnés prévenus.
// Règles (réglages, options de l'API, problèmes, récapitulatif) : core/composer.ts.
import { t } from '../i18n'
import { YT_CATEGORIES, YT_PRIVACY, type YouTubeOpts } from '../core/composer.ts'
import { Check, OwnText, Section, Thumb, type ComposerUi, type PanelBase } from './parts'

export function YouTubePanel({ account, o, busy, set, common }: PanelBase<YouTubeOpts>) {
  return (
    <Section title="YouTube" aside={t('Short sur {name}', { name: account.name })}>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <label className="field grow" style={{ flex: '1 1 220px' }}>{t('Titre YouTube')}
          <input className="input" value={o.title || common.title.slice(0, 100)} maxLength={100} disabled={busy} onChange={e => set({ title: e.target.value === common.title ? '' : e.target.value })} placeholder={t('Le titre de la vidéo')} />
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Visibilité')}
          <select className="select" value={o.privacy} disabled={busy} onChange={e => set({ privacy: e.target.value })}>
            {YT_PRIVACY.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Catégorie')}
          <select className="select" value={o.category} disabled={busy} onChange={e => set({ category: e.target.value })}>
            {YT_CATEGORIES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </label>
      </div>
      <OwnText label={t('Description YouTube')} value={o.description} common={common.caption} onChange={v => set({ description: v })} busy={busy} max={5000} />
      <label className="field">{t('Mots-clés')}<input className="input" value={o.tags} disabled={busy} onChange={e => set({ tags: e.target.value })} placeholder={t('piano, debussy, partition')} />
        <span className="field-hint">{t('Séparés par des virgules.')}</span></label>
      <fieldset className="row" style={{ gap: 20 }}>
        <legend>{t('Conçue pour les enfants ? (obligatoire)')}</legend>
        <label className="check"><input type="radio" checked={o.kids === 'yes'} onChange={() => set({ kids: 'yes' })} disabled={busy} />{t('Oui')}</label>
        <label className="check"><input type="radio" checked={o.kids === 'no'} onChange={() => set({ kids: 'no' })} disabled={busy} />{t('Non')}</label>
      </fieldset>
      <Check label={t('Contenu modifié ou synthétique réaliste')} hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise).')} checked={o.synthetic} disabled={busy} onChange={v => set({ synthetic: v })} />
      <Check label={t('Prévenir les abonnés')} checked={o.notify} disabled={busy} onChange={v => set({ notify: v })} />
      <Thumb busy={busy} value={null} onChange={() => {}} note={t('YouTube choisit lui-même l’image des Shorts : l’API ne permet pas de la choisir.')} />
    </Section>
  )
}

export const youtubeUi: ComposerUi<YouTubeOpts> = { Panel: YouTubePanel, journey: { Panel: YouTubePanel } }
