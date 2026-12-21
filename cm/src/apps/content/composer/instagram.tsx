// Instagram dans la Nouvelle publication. Reel : légende, Reel dans le fil, Reel d'essai (versions montrées d'abord
// aux non-abonnés), couverture (image de la vidéo ou image envoyée à part). Photo et carrousel (2 à 20 photos et
// vidéos) : la légende seulement. Story (photo, ou vidéo de 3 à 60 s) : ni légende ni sticker par l'API.
import type { PostKind } from '../../../lib/api'
import { isImageFile, storyDurationOk } from './compose-kinds'
import { fmtSize } from '../../../lib/format'
import { Icon } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { Check } from '../../../ui/Check'
import { bool, frameAt, MB, num, OwnText, Section, str, Thumb, type ComposerDef, type PanelBase, type PanelExtras } from './parts'

// Reel d'essai (montré d'abord aux non-abonnés) : '' = Reel normal ; versions = vidéos / couvertures / légendes en plus.
export interface TrialVersion { file: File | null; cover: File | null; text: string }
export interface InstaOpts { text: string; feed: boolean; coverMs?: number | null; trial?: '' | 'auto' | 'manual'; versions?: TrialVersion[] }
const TRIAL_MAX = 3   // versions au total, la principale comprise (CM_IG_TRIAL_MAX côté serveur)
// « Essais Instagram sans limite » (Administration → Utilisateurs) : le serveur n'a plus de plafond ; on en garde un
// raisonnable à l'écran (Instagram limite de toute façon le nombre de publications par jour).
const TRIAL_MAX_UNLIMITED = 10

function TrialBox({ o, busy, set, mainCaption }: { o: InstaOpts; busy: boolean; set: (p: Partial<InstaOpts>) => void; mainCaption: string }) {
  const versions = o.versions || []
  const max = useSession().config?.features?.ig_trials_unlimited === true ? TRIAL_MAX_UNLIMITED : TRIAL_MAX
  const put = (i: number, p: Partial<TrialVersion>) => set({ versions: versions.map((v, j) => (j === i ? { ...v, ...p } : v)) })
  return (
    <div className="col" style={{ gap: 10 }}>
      <Check label={t('Reel d’essai : montré d’abord aux non-abonnés')} checked={!!o.trial} disabled={busy}
             hint={t('Pour tester une vidéo sans la montrer à vos abonnés. Chaque version part comme un Reel séparé.')}
             onChange={v => set({ trial: v ? 'auto' : '', versions: v ? versions : [] })} />
      {o.trial && <>
        <fieldset className="col" style={{ gap: 6 }}>
          <legend className="small">{t('Ensuite')}</legend>
          <label className="check"><input type="radio" checked={o.trial === 'auto'} disabled={busy} onChange={() => set({ trial: 'auto' })} />{t('Instagram le partage à mes abonnés s’il marche')}</label>
          <label className="check"><input type="radio" checked={o.trial === 'manual'} disabled={busy} onChange={() => set({ trial: 'manual' })} />{t('Je décide moi-même dans l’app Instagram')}</label>
        </fieldset>
        <p className="small muted" style={{ margin: 0 }}>{t('Version 1 : la vidéo, la couverture et la légende ci-dessus.')}</p>
        {versions.map((v, i) => (
          <div key={i} className="card col" style={{ gap: 10, padding: 14 }}>
            <div className="row-nw" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
              <strong>{t('Version {n}', { n: i + 2 })}</strong>
              <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => set({ versions: versions.filter((_, j) => j !== i) })}>{t('Retirer')}</button>
            </div>
            <label className="field">{t('Vidéo')}
              <input type="file" accept="video/mp4,video/quicktime" disabled={busy} onChange={e => put(i, { file: e.target.files?.[0] || null })} />
              <span className="field-hint">{v.file ? v.file.name : t('Vide : même vidéo que la version 1 (autre couverture ou autre légende).')}</span>
            </label>
            <label className="field">{t('Couverture')}
              <input type="file" accept="image/jpeg,image/png" disabled={busy} onChange={e => put(i, { cover: e.target.files?.[0] || null })} />
              <span className="field-hint">{v.cover ? v.cover.name : t('Vide : même couverture que la version 1.')}</span>
            </label>
            <label className="field">{t('Légende')}
              <textarea className="textarea" rows={3} maxLength={2200} value={v.text} disabled={busy} onChange={e => put(i, { text: e.target.value })} />
            </label>
          </div>
        ))}
        {1 + versions.length < max && (
          <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} disabled={busy}
                  onClick={() => set({ versions: [...versions, { file: null, cover: null, text: o.text || mainCaption }] })}>
            <Icon name="plus" />{t('Ajouter une version d’essai')}
          </button>
        )}
        <span className="field-hint">{t('{max} versions au plus. Comparez leurs vues dans les statistiques, puis gardez la meilleure.', { max })}</span>
      </>}
    </div>
  )
}

/** Ce qui part sur ce compte, selon la nature (en-tête du panneau). */
function asideOf(kind: PostKind | undefined, account: PanelBase<InstaOpts>['account']): string {
  if (kind === 'image') return t('Photo sur {name}', { name: account.name })
  if (kind === 'carousel') return t('Carrousel sur {name}', { name: account.name })
  if (kind === 'story') return t('Story sur {name}', { name: account.name })
  return account.mode === 'routine' ? t('Reel publié par la routine sur {name}', { name: account.name }) : t('Reel sur {name}', { name: account.name })
}

export function InstaPanel({ account, o, busy, set, media, common, image, mainCaption, kind }: PanelBase<InstaOpts> & Pick<PanelExtras, 'media' | 'image' | 'mainCaption'> & { kind?: PostKind }) {
  if (kind === 'story') return (
    <Section title="Instagram" aside={asideOf(kind, account)}>
      <p className="small muted" style={{ margin: 0 }}>
        {t('La story reste visible 24 h. Instagram ne permet ni légende ni sticker (lien, sondage, lieu, mention) par une application : ajoutez-les depuis l’app Instagram si besoin.')}
      </p>
    </Section>
  )
  if (kind === 'image' || kind === 'carousel') return (
    <Section title="Instagram" aside={asideOf(kind, account)}>
      <OwnText label={t('Légende Instagram')} value={o.text} common={common.caption} onChange={v => set({ text: v })} busy={busy} max={2200} />
      {kind === 'carousel' && <span className="field-hint">{t('Instagram recadre toutes les images du carrousel comme la première.')}</span>}
    </Section>
  )
  return (
    <Section title="Instagram" aside={asideOf(kind, account)}>
      <OwnText label={t('Légende Instagram')} value={o.text} common={common.caption} onChange={v => set({ text: v })} busy={busy} max={2200} />
      <Check label={t('Afficher aussi le Reel dans le fil')} checked={o.feed} disabled={busy} onChange={v => set({ feed: v })} />
      {account.mode !== 'routine' && <TrialBox o={o} busy={busy} set={set} mainCaption={mainCaption} />}
      <Thumb media={image.url ? undefined : media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy}
             note={image.url ? t('Image envoyée à part : c’est elle qui sert de couverture.')
               : <>{t('Une image de la vidéo, ou une autre image ci-dessous.')}{image.fromDrive ? <> {t('Image trouvée à côté de la vidéo dans le Drive : utilisée si vous ne choisissez rien.')}</> : null}</>}>
        <div className="row-nw" style={{ gap: 12, alignItems: 'center' }}>
          {image.url ? <img src={image.url} alt={t('Image de couverture choisie')} style={{ width: 54, height: 96, objectFit: 'cover', borderRadius: 8, flex: 'none' }} />
            : <span aria-hidden="true" style={{ width: 54, height: 96, borderRadius: 8, background: 'var(--surface-2)', flex: 'none' }} />}
          <div className="col grow" style={{ gap: 6 }}>
            <label className="btn btn-sm" style={{ alignSelf: 'flex-start' }}>
              {image.url ? t('Changer l’image') : t('Choisir une autre image')}
              <input type="file" accept="image/jpeg,image/png" className="sr-only" disabled={busy} onChange={e => image.pick(e.target.files?.[0] || null)} />
            </label>
            {image.url && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} disabled={busy} onClick={() => image.pick(null)}>{t('Retirer')}</button>}
            <span className="field-hint">{t('JPEG ou PNG, 8 Mo au plus. Même image pour tous les comptes Instagram de la publication.')}</span>
          </div>
        </div>
      </Thumb>
    </Section>
  )
}

export const instagramComposer: ComposerDef<InstaOpts> = {
  defaults: () => ({ text: '', feed: true }),
  fromApi: (v, b) => ({ ...b, text: str(v.caption) ?? b.text, feed: bool(v.share_to_feed) ?? b.feed, coverMs: num(v.thumb_offset_ms) ?? b.coverMs,
    trial: v.trial === 'auto' || v.trial === 'manual' ? v.trial : b.trial }),
  // Story : rien (ni légende ni réglage) ; photo et carrousel : la légende ; Reel : tous ses réglages.
  toApi: (i, hasCover, kind) => (kind === 'story' ? {} : kind === 'image' || kind === 'carousel'
    ? (i.text.trim() ? { caption: i.text } : {})
    : { share_to_feed: i.feed,
      ...(i.coverMs != null && !hasCover ? { thumb_offset_ms: i.coverMs } : {}), ...(i.text.trim() ? { caption: i.text } : {}),
      ...(i.trial ? { trial: i.trial } : {}) }),
  problems: (_, { duration, config, kind, file, items }) => {
    const imgMax = config?.instagram_image_max_bytes || 8 * MB
    const tooBig = t('image trop lourde ({max} au plus sur Instagram).', { max: fmtSize(imgMax) })
    if (kind === 'image') return file && file.size > imgMax ? [tooBig] : []
    if (kind === 'carousel') {
      const out: string[] = [], max = config?.instagram_carousel_max || 20
      if (items && items.length > max) out.push(t('un carrousel Instagram compte {max} éléments au plus.', { max }))
      if (items?.some(f => isImageFile(f) && f.size > imgMax)) out.push(tooBig)
      return out
    }
    if (kind === 'story') {
      if (!file) return []
      if (isImageFile(file)) return file.size > imgMax ? [tooBig] : []
      const max = config?.instagram_story_max_sec || 60
      return [...(!storyDurationOk(duration, max) ? [t('une story vidéo dure de 3 à {max} s.', { max })] : []),
        ...(file.size > 100 * MB ? [t('vidéo de story trop lourde (100 Mo au plus).')] : [])]
    }
    return duration != null && (duration < 3 || duration > (config?.instagram_max_duration_sec || 900)) ? [t('un Reel dure de 3 s à 15 min.')] : []
  },
  recap: (i, { caption, hasCover, kind }) => kind === 'story'
    ? [[t('Nature'), t('Story (24 h, sans légende)')]]
    : kind === 'image' || kind === 'carousel'
      ? [[t('Nature'), kind === 'image' ? t('Photo') : t('Carrousel')], [t('Légende'), (i.text || caption).trim() || '—']]
      : [[t('Légende'), (i.text || caption).trim() || '—'], [t('Fil'), i.feed ? t('Reel + fil') : t('Reel seulement')],
    [t('Couverture'), hasCover ? t('image envoyée à part') : frameAt(i.coverMs)],
    ...(i.trial ? [[t('Reel d’essai'), `${t('{n} version(s), montrées d’abord aux non-abonnés', { n: 1 + (i.versions || []).length })} · ${i.trial === 'auto' ? t('partage automatique s’il marche') : t('partage depuis Instagram')}`] as [string, string]] : [])],
  // Photo (8 Mo) et carrousel (20 éléments, images de 8 Mo).
  limits: config => ({ imageMax: config?.instagram_image_max_bytes || 8 * MB, carouselMax: config?.instagram_carousel_max || 20,
    carouselImageMax: config?.instagram_image_max_bytes || 8 * MB }),
  Panel: InstaPanel,
}
