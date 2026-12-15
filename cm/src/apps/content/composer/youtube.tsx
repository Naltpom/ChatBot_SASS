// YouTube dans la Nouvelle publication : Short, ou vidéo longue si le serveur l'accepte (au choix jusqu'à la limite des
// Shorts, imposée au-delà ; miniature choisie). Titre,
// visibilité, description, mots-clés, public enfant (obligatoire), options de YouTube Studio, sous-titres envoyés une
// fois la publication créée. Règles et conversions : youtube-options.ts et core/youtube.ts.
import { type Account } from '../../../lib/api'
import { getPost, putCaptions } from '../api'
import {
  categoryLabel, formatAsked, formatChoices, licenseLabel, visibilityLabel, YT_DESCRIPTION_MAX_BYTES, YT_FORMAT_HINT, YT_FORMATS, YT_TITLE_MAX,
  YT_VISIBILITIES, type YouTubeFormat, type YouTubeFormatChoice,
} from '../../../core/socle/youtube.ts'
import { t } from '../../../lib/i18n'
import { OwnText, Section, Thumb, yesNo, type ComposerDef, type PanelBase, type PanelExtras } from './parts'
import { YouTubeStudioFields } from './YouTubeStudioFields'
import { isLongUpload, parsePlaylists, problemsOf, youtubeDefaults, youtubeFromApi, youtubeToApi, type CaptionPick, type YouTubeOpts } from './youtube-options'

export type { YouTubeOpts } from './youtube-options'

// L'heure de sortie est celle de la publication : la visibilité « planifiée » de YouTube n'est pas proposée ici.
const VISIBILITIES = YT_VISIBILITIES.filter(([k]) => k !== 'scheduled')

type YouTubePanelProps = PanelBase<YouTubeOpts> & Pick<PanelExtras, 'media'> & Partial<Pick<PanelExtras, 'config' | 'duration' | 'image'>>

/** Parcours (sans `config` ni `image`) : ni miniature à choisir, ni playlists, ni sous-titres. */
export function YouTubePanel({ account, o, busy, set, common, media, config, duration, image }: YouTubePanelProps) {
  const d = duration ?? media.duration
  const long = isLongUpload({ duration: d, config, format: o.format })
  return (
    <Section title="YouTube" aside={long ? t('Vidéo sur {name}', { name: account.name }) : t('Short sur {name}', { name: account.name })}>
      <FormatField name={`yt-format-${account.id}`} format={o.format} choice={formatChoices(d, config)} disabled={busy} onChange={format => set({ format })} />
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <label className="field grow" style={{ flex: '1 1 220px' }}>{t('Titre YouTube')}
          <input className="input" value={o.title || common.title.slice(0, YT_TITLE_MAX)} maxLength={YT_TITLE_MAX} disabled={busy} onChange={e => set({ title: e.target.value === common.title ? '' : e.target.value })} placeholder={t('Le titre de la vidéo')} />
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Visibilité')}
          <select className="select" value={o.visibility} disabled={busy} onChange={e => set({ visibility: e.target.value as YouTubeOpts['visibility'] })}>
            {VISIBILITIES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </label>
      </div>
      <OwnText label={t('Description YouTube')} value={o.description} common={common.caption} onChange={v => set({ description: v })} busy={busy} max={YT_DESCRIPTION_MAX_BYTES} />
      <label className="field">{t('Mots-clés')}<input className="input" value={o.tags} disabled={busy} onChange={e => set({ tags: e.target.value })} placeholder={t('piano, debussy, partition')} />
        <span className="field-hint">{t('Séparés par des virgules.')}</span></label>
      <fieldset className="row" style={{ gap: 20 }}>
        <legend>{t('Conçue pour les enfants ? (obligatoire)')}</legend>
        <label className="check"><input type="radio" checked={o.kids === 'yes'} onChange={() => set({ kids: 'yes' })} disabled={busy} />{t('Oui')}</label>
        <label className="check"><input type="radio" checked={o.kids === 'no'} onChange={() => set({ kids: 'no' })} disabled={busy} />{t('Non')}</label>
      </fieldset>
      <YouTubeStudioFields o={o} set={set} busy={busy} playlistsOn={config?.features?.youtube_playlists === true} captionsOn={config?.features?.youtube_captions === true} />
      {long && image
        ? <Thumb busy={busy} image={image} ratio="16:9" note={t('Une image en 16:9, sinon YouTube choisit une image de la vidéo.')}
                 imageHint={t('JPEG ou PNG, 1280 × 720 conseillé. Même image pour toute la publication, couverture Instagram comprise.')} />
        : <Thumb busy={busy} note={long ? t('Choisie par YouTube dans la vidéo.') : t('YouTube choisit lui-même l’image des Shorts : l’API ne permet pas de la choisir.')} />}
    </Section>
  )
}

/** Short ou vidéo, quand les deux sont possibles (ou qu'un Short trop long est à corriger) ; rien sinon. */
export function FormatField({ name, format, choice, disabled, hint, onChange }: {
  name: string; format: YouTubeFormat; choice: YouTubeFormatChoice; disabled: boolean
  /** Remplace la règle de YouTube (champ figé). */
  hint?: string
  onChange: (f: YouTubeFormat) => void
}) {
  if (!formatAsked(format, choice)) return null
  const value = format === 'long' ? 'long' : 'short'
  return (
    <fieldset className="col" style={{ gap: 4 }}>
      <legend>{t('Format')}</legend>
      <div className="row" style={{ gap: 20 }}>
        {YT_FORMATS.map(([f, l]) => (
          <label key={f} className="check"><input type="radio" name={name} checked={value === f} disabled={disabled} onChange={() => onChange(f)} />{t(l)}</label>
        ))}
      </div>
      <span className="field-hint">{t(hint ?? YT_FORMAT_HINT)}</span>
    </fieldset>
  )
}

/** Sous-titres choisis pour chaque compte YouTube, envoyés à sa cible une fois la publication créée. Rend la phrase à
 *  montrer si des fichiers n'ont pas pu partir (la publication, elle, est enregistrée), sinon null. */
export async function sendCaptions(postId: number, picks: readonly { accountId: number; captions: readonly CaptionPick[] }[]): Promise<string | null> {
  if (!picks.some(p => p.captions.length)) return null
  try {
    const { targets } = await getPost(postId)
    for (const tg of targets) {
      if (tg.platform !== 'youtube') continue
      for (const c of picks.find(p => p.accountId === tg.account_id)?.captions || []) await putCaptions(tg.id, c.language.trim(), c.file)
    }
    return null
  } catch (e) {
    return t('Publication enregistrée, sans les sous-titres : {detail}', { detail: (e as Error).message })
  }
}

const textOr = (own: string, common: string) => (own || common).trim() || '—'

export const youtubeComposer: ComposerDef<YouTubeOpts> = {
  defaults: (a: Account) => youtubeDefaults(a.long_uploads),
  fromApi: youtubeFromApi,
  toApi: y => youtubeToApi(y),
  // Limite d'âge et contenu synthétique : ceux de l'étape 1.
  applyCommon: (o, { kids, ai }) => ({ ...o, kids, synthetic: ai }),
  kidsFromApi: v => (typeof v.made_for_kids === 'boolean' ? (v.made_for_kids ? 'yes' : 'no') : undefined),
  requiresKids: true,
  problems: (y, { duration, config }) => problemsOf(y, { duration, config }).map(p => t(p)),
  recap: (y, { title, caption, duration, config, hasCover }) => {
    const long = isLongUpload({ duration, config, format: y.format })
    const playlists = parsePlaylists(y.playlistText)
    return [[t('Format'), long ? t('Vidéo') : t('Short')], [t('Titre'), textOr(y.title, title)], [t('Description'), textOr(y.description, caption)],
      [t('Visibilité'), t(visibilityLabel(y.visibility))], [t('Catégorie'), t(categoryLabel(y.category))], [t('Licence'), t(licenseLabel(y.license))],
      [t('Pour les enfants'), y.kids ? yesNo(y.kids === 'yes') : t('à indiquer')], [t('Contenu IA'), yesNo(y.synthetic)],
      [t('Miniature'), long && hasCover ? t('image choisie') : t('choisie par YouTube')],
      ...(playlists.length ? [[t('Playlists'), playlists.map(p => ('id' in p ? p.id : p.title)).join(', ')] as [string, string]] : []),
      ...(y.captions.length ? [[t('Sous-titres'), y.captions.map(c => c.language.trim() || '?').join(', ')] as [string, string]] : []),
      ...(y.firstComment.trim() ? [[t('Premier commentaire'), y.firstComment.trim()] as [string, string]] : [])]
  },
  Panel: YouTubePanel,
  journey: { Panel: YouTubePanel, problem: o => (o.kids ? null : 'kids') },
}
