// Podcast dans la Nouvelle publication : la cible devient un épisode de l'émission (titre, description, numéros,
// type, contenu explicite). Sans titre ni description propres, l'API reprend le titre et la légende de la publication.
import { DESCRIPTION_MAX, EPISODE_PROBLEM_TEXT, EPISODE_TYPE_LABEL, EPISODE_TYPES, episodeProblems, TITLE_MAX, type EpisodeType } from '../core/podcast.ts'
import { t } from '../i18n'
import { bool, num, OwnText, Section, str, yesNo, type ComposerDef, type PanelBase } from './parts'

/** `explicit` vide : le réglage de l'émission. Numéros gardés en texte tels que saisis. */
export interface PodcastOpts { title: string; description: string; episode: string; season: string; type: EpisodeType; explicit: '' | 'yes' | 'no' }

const number = (s: string): number | null => (s.trim() ? Number(s.trim()) : null)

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
  defaults: () => ({ title: '', description: '', episode: '', season: '', type: 'full', explicit: '' }),
  fromApi: (v, b) => {
    const type = str(v.episode_type)
    const explicit = bool(v.explicit)
    return { ...b, title: str(v.title) ?? b.title, description: str(v.description) ?? b.description,
      episode: num(v.episode_number)?.toString() ?? b.episode, season: num(v.season_number)?.toString() ?? b.season,
      type: type && EPISODE_TYPES.includes(type as EpisodeType) ? type as EpisodeType : b.type,
      explicit: explicit === undefined ? b.explicit : explicit ? 'yes' : 'no' }
  },
  toApi: o => {
    const episode = number(o.episode), season = number(o.season)
    return {
      ...(o.title.trim() ? { title: o.title.trim() } : {}), ...(o.description.trim() ? { description: o.description } : {}),
      ...(episode != null ? { episode_number: episode } : {}), ...(season != null ? { season_number: season } : {}),
      episode_type: o.type, ...(o.explicit ? { explicit: o.explicit === 'yes' } : {}) }
  },
  problems: (o, { title, caption }) => episodeProblems({
    title: o.title || title, description: o.description || caption || title,
    episode_number: number(o.episode), season_number: number(o.season), episode_type: o.type,
  }).map(p => t(EPISODE_PROBLEM_TEXT[p])),
  recap: (o, { title, caption }) => [
    [t('Titre'), (o.title || title).trim() || '—'], [t('Description'), (o.description || caption || title).trim() || '—'],
    ...(o.episode.trim() ? [[t('N° d’épisode'), o.episode.trim()] as [string, string]] : []),
    ...(o.season.trim() ? [[t('Saison'), o.season.trim()] as [string, string]] : []),
    [t('Type d’épisode'), t(EPISODE_TYPE_LABEL[o.type])],
    [t('Contenu explicite'), o.explicit ? yesNo(o.explicit === 'yes') : t('Comme l’émission')],
  ],
  Panel: PodcastPanel,
}
