// Podcast dans la Nouvelle publication : la cible devient un épisode de l'émission (titre, description, numéros,
// type, contenu explicite). Réglages et contrôles : podcast-options.ts.
import { DESCRIPTION_MAX, EPISODE_TYPE_LABEL, EPISODE_TYPES, TITLE_MAX, type EpisodeType } from '../../../core/apps/content/composer/podcast.ts'
import { t } from '../../../lib/i18n'
import { OwnText, Section, type ComposerDef, type PanelBase } from './parts'
import { podcastDefaults, podcastFromApi, podcastProblems, podcastRecap, podcastToApi, type PodcastOpts } from './podcast-options'

export type { PodcastOpts } from './podcast-options'

function PodcastPanel({ account, o, busy, set, common }: PanelBase<PodcastOpts>) {
  return (
    <Section title="Podcast" aside={t('Épisode de {name}', { name: account.name })}>
      <label className="field">{t('Titre de l’épisode')}
        <input className="input" value={o.title || common.title.slice(0, TITLE_MAX)} maxLength={TITLE_MAX} disabled={busy}
               onChange={e => set({ title: e.target.value === common.title ? '' : e.target.value })} />
      </label>
      <OwnText label={t('Description de l’épisode')} value={o.description} common={common.caption || common.title} onChange={v => set({ description: v })} busy={busy} max={DESCRIPTION_MAX} />
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <label className="field" style={{ flex: '1 1 120px' }}>{t('N° d’épisode')}
          <input className="input" inputMode="numeric" value={o.episode} disabled={busy} onChange={e => set({ episode: e.target.value })} placeholder={t('Facultatif.')} />
        </label>
        <label className="field" style={{ flex: '1 1 120px' }}>{t('Saison')}
          <input className="input" inputMode="numeric" value={o.season} disabled={busy} onChange={e => set({ season: e.target.value })} placeholder={t('Facultatif.')} />
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Type d’épisode')}
          <select className="select" value={o.type} disabled={busy} onChange={e => set({ type: e.target.value as EpisodeType })}>
            {EPISODE_TYPES.map(v => <option key={v} value={v}>{t(EPISODE_TYPE_LABEL[v])}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Contenu explicite')}
          <select className="select" value={o.explicit} disabled={busy} onChange={e => set({ explicit: e.target.value as PodcastOpts['explicit'] })}>
            <option value="">{t('Comme l’émission')}</option><option value="yes">{t('Oui')}</option><option value="no">{t('Non')}</option>
          </select>
        </label>
      </div>
    </Section>
  )
}

export const podcastComposer: ComposerDef<PodcastOpts> = {
  defaults: podcastDefaults,
  fromApi: podcastFromApi,
  toApi: podcastToApi,
  problems: (o, { title, caption }) => podcastProblems(o, { title, caption }).map(k => t(k)),
  recap: (o, { title, caption }) => podcastRecap(o, { title, caption }, t),
  Panel: PodcastPanel,
}
