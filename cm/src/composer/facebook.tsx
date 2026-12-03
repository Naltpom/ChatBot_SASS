// Page Facebook dans la Nouvelle publication : texte, et pour une vidéo son format (Reel de 3 à 90 s ou vidéo
// classique) et son titre ; lien pour un texte seul.
// Règles (réglages, options de l'API, problèmes, récapitulatif) : core/composer.ts.
import { facebookFormat, KIND_LABEL } from '../core/compose-kinds.ts'
import type { FacebookOpts } from '../core/composer.ts'
import { t } from '../i18n'
import { OwnText, Section, type ComposerUi, type PanelBase, type PanelExtras } from './parts'

function FacebookPanel({ account, o, busy, set, common, kind, config, duration }: PanelBase<FacebookOpts> & Pick<PanelExtras, 'kind' | 'config' | 'duration'>) {
  const reelMax = config?.facebook_reel_max_sec || 90
  const auto = facebookFormat('auto', duration, reelMax)
  return (
    <Section title="Facebook" aside={t('{kind} sur la Page {name}', { kind: t(KIND_LABEL[kind]), name: account.name })}>
      <OwnText label={t('Texte Facebook')} value={o.description} common={common.caption} onChange={v => set({ description: v })} busy={busy}
               max={config?.facebook_description_max || 5000} />
      {kind === 'video' && (
        <>
          <label className="field">{t('Format')}
            <select className="select" value={o.format} disabled={busy} onChange={e => set({ format: e.target.value as FacebookOpts['format'] })}>
              <option value="auto">{auto === 'reel' ? t('Automatique (ici : Reel)') : auto === 'video' ? t('Automatique (ici : vidéo classique)') : t('Automatique')}</option>
              <option value="reel">{t('Reel')}</option>
              <option value="video">{t('Vidéo classique')}</option>
            </select>
            <span className="field-hint">{t('Automatique : Reel si la vidéo dure de 3 à {max} s, sinon vidéo classique.', { max: reelMax })}</span>
          </label>
          <label className="field">{t('Titre de la vidéo (facultatif)')}
            <input className="input" value={o.title} maxLength={255} disabled={busy} onChange={e => set({ title: e.target.value })} placeholder={common.title} />
          </label>
        </>
      )}
      {kind === 'text' && (
        <label className="field">{t('Lien (facultatif)')}
          <input className="input" type="url" value={o.link} disabled={busy} onChange={e => set({ link: e.target.value })} placeholder="https://…" />
          <span className="field-hint">{t('Un texte, un lien, ou les deux.')}</span>
        </label>
      )}
    </Section>
  )
}

export const facebookUi: ComposerUi<FacebookOpts> = { Panel: FacebookPanel }
