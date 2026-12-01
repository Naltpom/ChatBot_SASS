// YouTube (Shorts) dans la Nouvelle publication : titre, visibilité, catégorie, description, mots-clés, public
// enfant (obligatoire), contenu synthétique, abonnés prévenus.
import { t } from '../i18n'
import { bool, Check, OwnText, Section, str, Thumb, yesNo, type ComposerDef, type Kids, type PanelBase } from './parts'

export interface YouTubeOpts { title: string; description: string; privacy: string; kids: Kids; synthetic: boolean
  category: string; notify: boolean; tags: string }

const YT_CATEGORIES: [string, string][] = [['10', 'Musique'], ['22', 'Personnes et blogs'], ['24', 'Divertissement'], ['27', 'Éducation'], ['26', 'Vie pratique et style']]

export function YouTubePanel({ account, o, busy, set, common }: PanelBase<YouTubeOpts>) {
  return (
    <Section title="YouTube" aside={t('Short sur {name}', { name: account.name })}>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <label className="field grow" style={{ flex: '1 1 220px' }}>{t('Titre YouTube')}
          <input className="input" value={o.title || common.title.slice(0, 100)} maxLength={100} disabled={busy} onChange={e => set({ title: e.target.value === common.title ? '' : e.target.value })} placeholder={t('Le titre de la vidéo')} />
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Visibilité')}
          <select className="select" value={o.privacy} disabled={busy} onChange={e => set({ privacy: e.target.value })}>
            <option value="public">{t('Publique')}</option><option value="unlisted">{t('Non répertoriée')}</option><option value="private">{t('Privée')}</option>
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

export const youtubeComposer: ComposerDef<YouTubeOpts> = {
  defaults: () => ({ title: '', description: '', privacy: 'public', kids: '', synthetic: false, category: '10', notify: true, tags: '' }),
  fromApi: (v, b) => ({ ...b, title: str(v.title) ?? b.title, description: str(v.description) ?? b.description,
    tags: Array.isArray(v.tags) ? (v.tags as unknown[]).map(String).join(', ') : b.tags, privacy: str(v.privacy_status) ?? b.privacy,
    kids: typeof v.made_for_kids === 'boolean' ? (v.made_for_kids ? 'yes' : 'no') : b.kids,
    synthetic: bool(v.synthetic_media) ?? b.synthetic, category: str(v.category_id) ?? b.category }),
  toApi: y => ({
    ...(y.title.trim() ? { title: y.title.trim() } : {}), ...(y.description.trim() ? { description: y.description } : {}),
    tags: y.tags.split(',').map(s => s.trim()).filter(Boolean), privacy_status: y.privacy, made_for_kids: y.kids === 'yes',
    synthetic_media: y.synthetic, category_id: y.category, notify_subscribers: y.notify }),
  // Limite d'âge et contenu synthétique : ceux de l'étape 1.
  applyCommon: (o, { kids, ai }) => ({ ...o, kids, synthetic: ai }),
  kidsFromApi: v => (typeof v.made_for_kids === 'boolean' ? (v.made_for_kids ? 'yes' : 'no') : undefined),
  requiresKids: true,
  problems: (y, { duration, config }) => {
    const out: string[] = []
    if (!y.kids) out.push(t('indiquez si la vidéo est conçue pour les enfants.'))
    if (duration != null && duration > (config?.youtube_max_duration_sec || 180)) out.push(t('vidéo trop longue pour un Short (3 min au plus).'))
    return out
  },
  recap: (y, { title, caption }) => {
    const yv = ({ public: 'Publique', unlisted: 'Non répertoriée', private: 'Privée' } as Record<string, string>)[y.privacy]
    const yc = YT_CATEGORIES.find(([v]) => v === y.category)?.[1]
    return [[t('Titre'), (y.title || title).trim() || '—'], [t('Description'), (y.description || caption).trim() || '—'],
      [t('Visibilité'), yv ? t(yv) : y.privacy],
      [t('Catégorie'), yc ? t(yc) : y.category],
      [t('Pour les enfants'), y.kids ? yesNo(y.kids === 'yes') : t('à indiquer')], [t('Contenu IA'), yesNo(y.synthetic)], [t('Miniature'), t('choisie par YouTube')]]
  },
  Panel: YouTubePanel,
  journey: { Panel: YouTubePanel, problem: o => (o.kids ? null : 'kids') },
}
