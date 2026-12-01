// Page Facebook dans la Nouvelle publication : texte, et pour une vidéo son format (Reel de 3 à 90 s ou vidéo
// classique) et son titre ; lien pour un texte seul.
import { fmtSize } from '../format'
import { facebookFormat, KIND_LABEL, linkOk } from '../compose-kinds'
import { t } from '../i18n'
import { MB, OwnText, Section, str, type ComposerDef, type PanelBase, type PanelExtras } from './parts'

export interface FacebookOpts { description: string; title: string; format: 'auto' | 'reel' | 'video'; link: string }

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

export const facebookComposer: ComposerDef<FacebookOpts> = {
  defaults: () => ({ description: '', title: '', format: 'auto', link: '' }),
  fromApi: (v, b) => ({ ...b, description: str(v.description) ?? str(v.caption) ?? b.description, title: str(v.title) ?? b.title,
    link: str(v.link) ?? b.link, format: v.format === 'reel' || v.format === 'video' || v.format === 'auto' ? v.format : b.format }),
  toApi: (fb, _, kind) => ({ ...(fb.description.trim() ? { description: fb.description } : {}),
    ...(kind === 'video' ? { format: fb.format, ...(fb.title.trim() ? { title: fb.title.trim() } : {}) } : {}),
    ...(kind === 'text' && fb.link.trim() ? { link: fb.link.trim() } : {}) }),
  problems: (fb, { kind, file, duration, config, caption }) => {
    const out: string[] = [], max = config?.facebook_description_max || 5000
    if ((fb.description || caption).length > max) out.push(t('texte trop long ({max} caractères au plus).', { max }))
    if (kind === 'text' && !(fb.description || caption).trim() && !fb.link.trim()) out.push(t('écrivez un texte ou donnez un lien.'))
    if (kind === 'text' && !linkOk(fb.link)) out.push(t('lien invalide (adresse complète, commençant par https://).'))
    const reelMax = config?.facebook_reel_max_sec || 90
    if (kind === 'video' && fb.format === 'reel' && duration != null && (duration < 3 || duration > reelMax)) out.push(t('un Reel Facebook dure de 3 s à {max} s.', { max: reelMax }))
    if (kind === 'image' && file && file.size > (config?.facebook_image_max_bytes || 10 * MB)) out.push(t('image trop lourde ({max} au plus sur Facebook).', { max: fmtSize(config?.facebook_image_max_bytes || 10 * MB) }))
    return out
  },
  recap: (fb, { kind, duration, config, caption }) => {
    const f = facebookFormat(fb.format, duration, config?.facebook_reel_max_sec || 90)
    return [[t('Nature'), t(KIND_LABEL[kind])], [t('Texte'), (fb.description || caption).trim() || '—'],
      ...(kind === 'video' ? [[t('Format'), f === 'reel' ? t('Reel') : f === 'video' ? t('Vidéo classique') : t('Reel de 3 à 90 s, sinon vidéo')] as [string, string]] : []),
      ...(kind === 'video' && fb.title.trim() ? [[t('Titre'), fb.title.trim()] as [string, string]] : []),
      ...(kind === 'text' && fb.link.trim() ? [[t('Lien'), fb.link.trim()] as [string, string]] : [])]
  },
  // Image : 10 Mo au plus.
  limits: config => ({ imageMax: config?.facebook_image_max_bytes || 10 * MB }),
  Panel: FacebookPanel,
}
