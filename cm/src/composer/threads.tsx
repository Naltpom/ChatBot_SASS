// Threads dans la Nouvelle publication : texte (500 caractères, un emoji compte pour plusieurs), qui peut répondre,
// sujet, lien (texte seul), texte alternatif (image, carrousel), partage en story Instagram (crossreshare_to_ig).
// Règles (réglages, options de l'API, problèmes, récapitulatif) : core/composer.ts.
import { KIND_LABEL } from '../core/compose-kinds.ts'
import { THREADS_REPLY_CONTROLS, THREADS_REPLY_LABEL, type ReplyControl, type ThreadsOpts } from '../core/composer.ts'
import { threadsLength } from '../core/platforms.ts'
import { t } from '../i18n'
import { Check, OwnText, Section, type ComposerUi, type PanelBase, type PanelExtras } from './parts'

function ThreadsPanel({ account, o, busy, set, common, kind, config }: PanelBase<ThreadsOpts> & Pick<PanelExtras, 'kind' | 'config'>) {
  const max = config?.threads_text_max || 500
  const used = threadsLength(o.text || common.caption || common.title)
  const shareScope = !(account.missing_scopes || []).includes('threads_share_to_instagram')
  return (
    <Section title="Threads" aside={t('{kind} sur {name}', { kind: t(KIND_LABEL[kind]), name: account.name })}>
      <OwnText label={t('Texte Threads')} value={o.text} common={common.caption || common.title} onChange={v => set({ text: v })} busy={busy} max={2200} />
      <span className="field-hint" style={{ marginTop: -8, color: used > max ? 'var(--danger)' : undefined }}>
        {t('{n} / {max} pour Threads (un emoji compte pour plusieurs caractères, 5 liens au plus).', { n: used, max })}
      </span>
      <label className="field">{t('Qui peut répondre')}
        <select className="select" value={o.reply} disabled={busy} onChange={e => set({ reply: e.target.value as ReplyControl })}>
          {THREADS_REPLY_CONTROLS.map(v => <option key={v} value={v}>{t(THREADS_REPLY_LABEL[v])}</option>)}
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

export const threadsUi: ComposerUi<ThreadsOpts> = { Panel: ThreadsPanel }
