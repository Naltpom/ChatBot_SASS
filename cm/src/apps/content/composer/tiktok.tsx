// TikTok dans la Nouvelle publication (Content Sharing Guidelines) : options du créateur relues à chaque choix du
// compte, pseudo affiché, confidentialité SANS valeur présélectionnée, interactions décochées et grisées si coupées
// chez le créateur, divulgation commerciale, Music Usage Confirmation avant l'envoi. Photo ou carrousel : pas de duo,
// de collage ni de miniature ; la première image sert de couverture et TikTok peut ajouter une musique.
import { Avatar, Loading, Msg } from '../../../ui/ui'
import { fmtDuration, TIKTOK_PRIVACY } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { Check } from '../../../ui/Check'
import { TikTokLegal } from '../../../ui/TikTokLegal'
import { bool, frameAt, num, OwnText, Section, str, Thumb, yesNo, type ComposerDef, type PanelBase, type PanelExtras } from './parts'
import { isImageFile } from './compose-kinds'
import type { PostKind } from '../../../lib/api'

export interface TikTokOpts { mode: 'direct' | 'draft'; privacy: string; comment: boolean; duet: boolean; stitch: boolean
  commercial: boolean; yourBrand: boolean; branded: boolean; text: string; coverMs?: number | null; aigc?: boolean; music?: boolean }

/** Photo seule ou carrousel (TikTok : publication de photos). */
export const isTikTokPhoto = (kind: PostKind | undefined) => kind === 'image' || kind === 'carousel'
export const TIKTOK_PHOTO_MAX = 35
const PHOTO_MAX_BYTES = 20_000_000

export function TikTokPanel({ account, o, ci, busy, set, media, common, image, kind }: PanelBase<TikTokOpts> & Pick<PanelExtras, 'ci' | 'media'> & Partial<Pick<PanelExtras, 'image' | 'kind'>>) {
  if (!ci || ci === 'loading') return <Section title={`TikTok · ${account.name}`}><Loading label={t('Lecture des options du compte TikTok…')} /></Section>
  if ('error' in ci) return <Section title={`TikTok · ${account.name}`}><Msg kind="err">{ci.error}</Msg></Section>
  if (!ci.can_post || !ci.creator) return <Section title={`TikTok · ${account.name}`}><Msg kind="err">{ci.message}</Msg></Section>
  const c = ci.creator
  const direct = o.mode === 'direct'
  const brandedOn = direct && o.commercial && o.branded
  const photo = isTikTokPhoto(kind)
  const allowed = photo ? [['Commentaires', 'comment', c.comment_disabled] as const]
    : [['Commentaires', 'comment', c.comment_disabled], ['Duos', 'duet', c.duet_disabled], ['Collages', 'stitch', c.stitch_disabled]] as const
  return (
    <Section title="TikTok" aside={<span className="row" style={{ gap: 8 }}><Avatar src={c.avatar_url} name={c.nickname} />{t('Publié sur {name}', { name: c.nickname || c.username })}</span>}>
      {account.can_draft && account.can_direct && (
        <fieldset className="row" style={{ gap: 16 }}>
          <legend>{t('Mode')}</legend>
          <label className="check"><input type="radio" checked={direct} onChange={() => set({ mode: 'direct' })} disabled={busy} />{t('Publication directe')}</label>
          <label className="check"><input type="radio" checked={!direct} onChange={() => set({ mode: 'draft' })} disabled={busy} />{t("Brouillon dans l'app TikTok")}</label>
        </fieldset>
      )}
      {direct ? (
        <>
          <OwnText label={t('Légende TikTok')} value={o.text} common={common.caption || common.title} onChange={v => set({ text: v })} busy={busy} max={2200} />
          <label className="field">{photo ? t('Qui peut voir cette publication') : t('Qui peut voir cette vidéo')}
            <select className="select" value={o.privacy} disabled={busy} onChange={e => set({ privacy: e.target.value })}>
              <option value="" disabled>{t('Choisir…')}</option>
              {c.privacy_level_options.map(p => (
                <option key={p} value={p} disabled={p === 'SELF_ONLY' && brandedOn}>{TIKTOK_PRIVACY[p] ? t(TIKTOK_PRIVACY[p]) : p}</option>
              ))}
            </select>
            {brandedOn && <span className="field-hint">{t("La visibilité d'un contenu de marque ne peut pas être privée.")}</span>}
          </label>
          <fieldset className="row" style={{ gap: 4, columnGap: 20 }}>
            <legend>{t('Autoriser')}</legend>
            {allowed.map(([l, f, off]) => (
              <Check key={f} label={t(l)} checked={!off && o[f]} disabled={off || busy} onChange={v => set({ [f]: v } as Partial<TikTokOpts>)} />
            ))}
          </fieldset>
          {photo && <Check label={t('Ajouter une musique')} hint={t('TikTok choisit une musique pour vos photos.')} checked={!!o.music} disabled={busy} onChange={v => set({ music: v })} />}
          {(c.comment_disabled || (!photo && (c.duet_disabled || c.stitch_disabled))) && <span className="field-hint">{t('Les options grisées sont désactivées dans les paramètres de votre compte TikTok.')}</span>}
          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }} className="col">
            <Check label={<strong>{t('Divulgation de contenu commercial')}</strong>} checked={o.commercial} disabled={busy}
                   hint={t("Activez si cette vidéo fait la promotion de vous-même, d'une marque, d'un produit ou d'un service.")}
                   onChange={v => set(v ? { commercial: true } : { commercial: false, yourBrand: false, branded: false })} />
            {o.commercial && (
              <div className="col" style={{ paddingLeft: 26, gap: 6 }}>
                <Check label={t('Votre marque')} hint={t('Vous faites la promotion de vous-même ou de votre propre activité.')} checked={o.yourBrand} disabled={busy} onChange={v => set({ yourBrand: v })} />
                <Check label={t('Contenu de marque')} hint={t("Vous faites la promotion d'une autre marque ou d'un tiers.")} checked={o.branded} disabled={busy}
                       onChange={v => set({ branded: v, ...(v && o.privacy === 'SELF_ONLY' ? { privacy: '' } : {}) })} />
                {o.branded ? <Msg>{photo ? t('Votre publication sera étiquetée « Partenariat rémunéré ».') : t('Votre vidéo sera étiquetée « Partenariat rémunéré ».')}</Msg>
                  : o.yourBrand ? <Msg>{photo ? t('Votre publication sera étiquetée « Contenu promotionnel ».') : t('Votre vidéo sera étiquetée « Contenu promotionnel ».')}</Msg>
                  : <span className="field-hint">{t("Vous devez indiquer si votre contenu fait la promotion de vous-même, d'un tiers, ou des deux.")}</span>}
              </div>
            )}
          </div>
        </>
      ) : (
        <p className="small muted" style={{ margin: 0 }}>{photo ? t("Les photos arriveront dans la boîte de réception TikTok du compte : vous terminerez la publication dans l'app.")
          : t("La vidéo arrivera dans la boîte de réception TikTok du compte : vous terminerez la légende et la publication dans l'app.")}</p>
      )}
      {direct && <Check label={t('Contenu généré par IA')} hint={t('TikTok affiche l’étiquette « Généré par IA ».')} checked={!!o.aigc} disabled={busy} onChange={v => set({ aigc: v })} />}
      {direct && photo && <p className="small muted" style={{ margin: 0 }}>{t('La première image sert de couverture sur TikTok.')}</p>}
      {direct && !photo && <Thumb media={image?.url ? undefined : media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy} image={image}
                        note={image?.url ? t('Image importée : c’est elle qui sert de couverture.') : t('TikTok prend une image de la vidéo : choisissez-la ici (sinon TikTok choisit), ou importez une image.')}
                        imageHint={t('JPEG ou PNG, 8 Mo au plus. Même image pour toute la publication, couverture Instagram comprise.')}>
                   {image?.url && <Msg>{t(TIKTOK_COVER_WARNING)}</Msg>}
                 </Thumb>}
    </Section>
  )
}

/** Conditions de TikTok à accepter en publiant (contenu de marque : aussi la Branded Content Policy). */

export const TIKTOK_COVER_WARNING = 'L’API TikTok ne permet pas d’envoyer sa propre couverture. Au moment de la publication, cm ajoute cette image à la toute fin de la vidéo et la choisit comme couverture : elle peut se voir un court instant quand la vidéo tourne en boucle.'

export const tiktokComposer: ComposerDef<TikTokOpts> = {
  defaults: a => ({ mode: a.can_direct === false ? 'draft' : 'direct', privacy: '', comment: false, duet: false, stitch: false, commercial: false, yourBrand: false, branded: false, text: '' }),
  fromApi: (v, b) => ({ ...b, mode: v.mode === 'draft' ? 'draft' : b.mode, privacy: str(v.privacy_level) ?? b.privacy,
    comment: bool(v.allow_comment) ?? b.comment, duet: bool(v.allow_duet) ?? b.duet, stitch: bool(v.allow_stitch) ?? b.stitch,
    text: str(v.caption) ?? str(v.title) ?? b.text, coverMs: num(v.cover_timestamp_ms) ?? b.coverMs, aigc: bool(v.is_aigc) ?? b.aigc,
    music: bool(v.auto_add_music) ?? b.music }),
  toApi: (tk, hasCover, kind) => ({
    mode: tk.mode, privacy_level: tk.mode === 'direct' ? tk.privacy : null, allow_comment: tk.comment,
    ...(isTikTokPhoto(kind) ? (tk.mode === 'direct' && tk.music ? { auto_add_music: true } : {}) : { allow_duet: tk.duet, allow_stitch: tk.stitch }),
    brand_organic: tk.commercial && tk.yourBrand, brand_content: tk.commercial && tk.branded,
    ...(tk.mode === 'direct' && !isTikTokPhoto(kind) && tk.coverMs != null ? { cover_timestamp_ms: tk.coverMs } : {}),
    ...(tk.mode === 'direct' && !isTikTokPhoto(kind) && hasCover ? { cover_image: true } : {}),
    ...(tk.mode === 'direct' && tk.aigc ? { is_aigc: true } : {}),
    ...(tk.text.trim() ? { title: tk.text } : {}) }),
  applyCommon: (o, { ai }) => ({ ...o, aigc: ai }),
  needsCreatorInfo: true,
  // Publication directe : la visibilité se choisit à la main.
  needsSettings: o => o?.mode === 'direct',
  problems: (tk, { ci, duration, kind, items }) => {
    const out: string[] = []
    if (ci === 'loading') out.push(t('options du compte en cours de lecture…'))
    else if (!ci || 'error' in ci) out.push(t('options du compte TikTok illisibles.'))
    else if (!ci.can_post) out.push(ci.message || t('publication impossible sur ce compte.'))
    else {
      const max = Math.min(ci.creator?.max_video_post_duration_sec || 600, 600)
      if (!isTikTokPhoto(kind) && duration != null && duration > max) out.push(t('vidéo trop longue ({max} au plus sur ce compte).', { max: fmtDuration(max) }))
      if (kind === 'carousel' && items?.some(f => !isImageFile(f))) out.push(t('photos seulement dans un carrousel TikTok (pas de vidéo).'))
      if (kind === 'carousel' && items && items.length > TIKTOK_PHOTO_MAX) out.push(t('{max} photos au plus dans un carrousel TikTok.', { max: TIKTOK_PHOTO_MAX }))
      if (tk.mode === 'direct' && !tk.privacy) out.push(isTikTokPhoto(kind) ? t('choisissez qui peut voir la publication.') : t('choisissez qui peut voir la vidéo.'))
      if (tk.mode === 'direct' && tk.commercial && !tk.yourBrand && !tk.branded) out.push(t("indiquez si le contenu fait votre promotion, celle d'un tiers, ou les deux."))
    }
    return out
  },
  recap: (tk, { caption, title, hasCover, kind }) => {
    const photo = isTikTokPhoto(kind)
    if (tk.mode === 'draft') return [[t('Mode'), t('brouillon dans l’app TikTok')], [t('Légende'), t('à écrire dans l’app')]]
    return [[t('Légende'), (tk.text || caption || title).trim() || '—'], [t('Visibilité'), tk.privacy ? (TIKTOK_PRIVACY[tk.privacy] ? t(TIKTOK_PRIVACY[tk.privacy]) : tk.privacy) : t('à choisir')],
      [t('Autorisés'), [tk.comment && t('commentaires'), !photo && tk.duet && t('duos'), !photo && tk.stitch && t('collages')].filter(Boolean).join(', ') || t('rien')],
      photo ? [t('Musique'), yesNo(!!tk.music)] : [t('Miniature'), hasCover ? t('image importée, ajoutée à la fin de la vidéo') : frameAt(tk.coverMs)], [t('Contenu IA'), yesNo(!!tk.aigc)],
      ...(tk.commercial ? [[t('Contenu commercial'), [tk.yourBrand && t('votre marque'), tk.branded && t('contenu de marque')].filter(Boolean).join(' + ') || t('à préciser')] as [string, string]] : [])]
  },
  // Photos ouvertes par le serveur seulement (post_kinds) : sinon, rien n'élargit les limites des autres réseaux.
  limits: config => ({
    ...(config?.post_kinds?.image?.includes('tiktok') ? { imageMax: PHOTO_MAX_BYTES } : {}),
    ...(config?.post_kinds?.carousel?.includes('tiktok') ? { carouselMax: TIKTOK_PHOTO_MAX, carouselImageMax: PHOTO_MAX_BYTES } : {}),
  }),
  Panel: TikTokPanel,
  legal: { Note: TikTokLegal, branded: o => !!(o?.mode === 'direct' && o.commercial && o.branded) },
  journey: {
    // Parcours et séries de clips : pas d'image de couverture à envoyer.
    Panel: ({ account, o, ci, busy, set, media, common }) => <TikTokPanel account={account} o={o} ci={ci} busy={busy} set={set} media={media} common={common} />,
    problem: (o, ci) => {
      if (!ci || ci === 'loading') return 'reading'
      if ('error' in ci || !ci.can_post) return 'cannot_post'
      if (o.mode === 'direct' && !o.privacy) return 'privacy'
      return null
    },
  },
}
