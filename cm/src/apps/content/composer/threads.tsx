// Threads dans la Nouvelle publication : texte (500 caractères, un emoji compte pour plusieurs), qui peut répondre,
// sujet, lien (texte seul), texte alternatif (image, carrousel), partage en story Instagram (crossreshare_to_ig).
// Pas de texte propre au compte pour le sondage, le texte long et le fil.
import { fmtDuration, fmtSize } from '../../../lib/format'
import { isWebpFile, KIND_LABEL, linkOk, topicOk } from './compose-kinds'
import { threadsLength } from '../../../core/socle/platforms'
import { isThreadsTextKind } from '../../../core/apps/content/composer/threads-kinds'
import { t } from '../../../lib/i18n'
import { Check } from '../../../ui/Check'
import { bool, MB, OwnText, Section, str, type ComposerDef, type PanelBase, type PanelExtras } from './parts'

export type ReplyControl = 'everyone' | 'accounts_you_follow' | 'mentioned_only' | 'parent_post_author_only' | 'followers_only'
export interface ThreadsOpts { text: string; reply: ReplyControl; topic: string; link: string; alt: string; igStory?: boolean }
const REPLY_CONTROLS: [ReplyControl, string][] = [
  ['everyone', 'Tout le monde'], ['followers_only', 'Vos abonnés'], ['accounts_you_follow', 'Les profils que vous suivez'],
  ['mentioned_only', 'Les profils mentionnés'], ['parent_post_author_only', 'Personne (vous seul)'],
]

function ThreadsPanel({ account, o, busy, set, common, kind, config }: PanelBase<ThreadsOpts> & Pick<PanelExtras, 'kind' | 'config'>) {
  const max = config?.threads_text_max || 500
  const used = threadsLength(o.text || common.caption || common.title)
  const shareScope = !(account.missing_scopes || []).includes('threads_share_to_instagram')
  return (
    <Section title="Threads" aside={t('{kind} sur {name}', { kind: t(KIND_LABEL[kind]), name: account.name })}>
      {!isThreadsTextKind(kind) && <>
        <OwnText label={t('Texte Threads')} value={o.text} common={common.caption || common.title} onChange={v => set({ text: v })} busy={busy} max={2200} />
        <span className="field-hint" style={{ marginTop: -8, color: used > max ? 'var(--danger)' : undefined }}>
          {t('{n} / {max} pour Threads (un emoji compte pour plusieurs caractères, 5 liens au plus).', { n: used, max })}
        </span>
      </>}
      <label className="field">{t('Qui peut répondre')}
        <select className="select" value={o.reply} disabled={busy} onChange={e => set({ reply: e.target.value as ReplyControl })}>
          {REPLY_CONTROLS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
        </select>
      </label>
      <label className="field">{t('Sujet (facultatif)')}
        <input className="input" value={o.topic} maxLength={51} disabled={busy} onChange={e => set({ topic: e.target.value })} placeholder={t('cuisine')} />
        <span className="field-hint">{t('Un seul sujet, sans « # » : 50 caractères au plus, sans point ni « & ».')}</span>
      </label>
      {kind === 'text' && (
        <label className="field">{t('Lien (facultatif)')}
          <input className="input" type="url" value={o.link} disabled={busy} onChange={e => set({ link: e.target.value })} placeholder="https://…" />
          <span className="field-hint">{t('Montré en aperçu sous le texte.')}</span>
        </label>
      )}
      {(kind === 'image' || kind === 'carousel') && (
        <label className="field">{t('Texte alternatif (facultatif)')}
          <input className="input" value={o.alt} maxLength={1000} disabled={busy} onChange={e => set({ alt: e.target.value })} />
          <span className="field-hint">{t('Décrit l’image pour les personnes qui ne la voient pas.')}</span>
        </label>
      )}
      <Check label={t('Partager aussi en story Instagram')} checked={!!o.igStory} disabled={busy} onChange={v => set({ igStory: v })}
             hint={shareScope ? t('Threads crée une story sur le compte Instagram relié à ce profil.')
               : t('Reconnectez ce profil Threads en acceptant le partage sur Instagram, sinon la story ne sera pas créée.')} />
    </Section>
  )
}

export const threadsComposer: ComposerDef<ThreadsOpts> = {
  defaults: () => ({ text: '', reply: 'everyone', topic: '', link: '', alt: '', igStory: false }),
  fromApi: (v, b) => {
    const rc = str(v.reply_control)
    return { ...b, text: str(v.text) ?? str(v.caption) ?? b.text, topic: str(v.topic_tag) ?? b.topic, link: str(v.link) ?? b.link,
      alt: str(v.alt_text) ?? b.alt, reply: rc && REPLY_CONTROLS.some(([x]) => x === rc) ? rc as ReplyControl : b.reply,
      igStory: bool(v.crossreshare_to_ig) ?? b.igStory }
  },
  toApi: (th, _, kind) => ({ reply_control: th.reply, ...(th.text.trim() && !isThreadsTextKind(kind) ? { text: th.text } : {}),
    ...(th.topic.trim() ? { topic_tag: th.topic.trim().replace(/^#/, '') } : {}),
    ...(kind === 'text' && th.link.trim() ? { link: th.link.trim() } : {}),
    ...((kind === 'image' || kind === 'carousel') && th.alt.trim() ? { alt_text: th.alt.trim() } : {}),
    ...(th.igStory ? { crossreshare_to_ig: true } : {}) }),
  problems: (th, { kind, file, duration, config, caption, title, items }) => {
    const out: string[] = [], max = config?.threads_text_max || 500
    if (!isThreadsTextKind(kind) && threadsLength(th.text || caption || title) > max) out.push(t('texte trop long ({max} caractères au plus, un emoji compte pour plusieurs).', { max }))
    if (!topicOk(th.topic)) out.push(t('sujet invalide (50 caractères au plus, sans point ni « & »).'))
    if (kind === 'text' && !linkOk(th.link)) out.push(t('lien invalide (adresse complète, commençant par https://).'))
    const maxSec = config?.threads_max_duration_sec || 300
    if (kind === 'video' && duration != null && duration > maxSec) out.push(t('vidéo trop longue ({max} au plus sur Threads).', { max: fmtDuration(maxSec) }))
    if (kind === 'image' && file && file.size > (config?.threads_image_max_bytes || 8 * MB)) out.push(t('image trop lourde ({max} au plus sur Threads).', { max: fmtSize(config?.threads_image_max_bytes || 8 * MB) }))
    // WebP : Instagram seulement.
    if ((kind === 'image' && file && isWebpFile(file)) || (kind === 'carousel' && items?.some(isWebpFile))) out.push(t('images JPEG ou PNG seulement sur Threads (pas de WebP).'))
    return out
  },
  recap: (th, { kind, caption, title }) => [[t('Nature'), t(KIND_LABEL[kind])], [t('Texte'), ((isThreadsTextKind(kind) ? '' : th.text) || caption || title).trim() || '—'],
    [t('Qui peut répondre'), t(REPLY_CONTROLS.find(([v]) => v === th.reply)?.[1] || 'Tout le monde')],
    ...(th.topic.trim() ? [[t('Sujet'), th.topic.trim().replace(/^#/, '')] as [string, string]] : []),
    ...(kind === 'text' && th.link.trim() ? [[t('Lien'), th.link.trim()] as [string, string]] : []),
    ...((kind === 'image' || kind === 'carousel') && th.alt.trim() ? [[t('Texte alternatif'), th.alt.trim()] as [string, string]] : [])],
  // Image (8 Mo) et carrousel (seulement Threads : 20 éléments, images de 8 Mo).
  limits: config => ({ imageMax: config?.threads_image_max_bytes || 8 * MB, carouselMax: config?.threads_carousel_max || 20,
    carouselImageMax: config?.threads_image_max_bytes || 8 * MB }),
  Panel: ThreadsPanel,
}
