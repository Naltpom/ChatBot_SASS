// TikTok dans la Nouvelle publication (Content Sharing Guidelines) : options du créateur relues à chaque choix du
// compte, pseudo affiché, confidentialité SANS valeur présélectionnée, interactions décochées et grisées si coupées
// chez le créateur, divulgation commerciale, Music Usage Confirmation avant l'envoi.
// Règles (réglages, options de l'API, problèmes, récapitulatif, contenu de marque) : core/composer.ts.
import { Avatar, Loading, Msg } from '../components/ui'
import { TIKTOK_BC_URL, TIKTOK_MUSIC_URL, TIKTOK_PRIVACY } from '../format'
import { t } from '../i18n'
import { TIKTOK_INTERACTIONS, tiktokBadge, tiktokPatch, tiktokPrivacyAllowed, type TikTokOpts } from '../core/composer.ts'
import { Check, OwnText, Section, Thumb, type ComposerUi, type PanelBase, type PanelExtras } from './parts'

export function TikTokPanel({ account, o, ci, busy, set: setRaw, media, common }: PanelBase<TikTokOpts> & Pick<PanelExtras, 'ci' | 'media'>) {
  // Règles des Content Sharing Guidelines appliquées à chaque changement (commun : tiktokPatch).
  const set = (p: Partial<TikTokOpts>) => setRaw(tiktokPatch(o, p))
  if (!ci || ci === 'loading') return <Section title={`TikTok · ${account.name}`}><Loading label={t('Lecture des options du compte TikTok…')} /></Section>
  if ('error' in ci) return <Section title={`TikTok · ${account.name}`}><Msg kind="err">{ci.error}</Msg></Section>
  if (!ci.can_post || !ci.creator) return <Section title={`TikTok · ${account.name}`}><Msg kind="err">{ci.message}</Msg></Section>
  const c = ci.creator
  const direct = o.mode === 'direct'
  const brandedOn = !tiktokPrivacyAllowed(o, 'SELF_ONLY')
  const badge = tiktokBadge(o)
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
          <label className="field">{t('Qui peut voir cette vidéo')}
            <select className="select" value={o.privacy} disabled={busy} onChange={e => set({ privacy: e.target.value })}>
              <option value="" disabled>{t('Choisir…')}</option>
              {c.privacy_level_options.map(p => (
                <option key={p} value={p} disabled={!tiktokPrivacyAllowed(o, p)}>{TIKTOK_PRIVACY[p] ? t(TIKTOK_PRIVACY[p]) : p}</option>
              ))}
            </select>
            {brandedOn && <span className="field-hint">{t("La visibilité d'un contenu de marque ne peut pas être privée.")}</span>}
          </label>
          <fieldset className="row" style={{ gap: 4, columnGap: 20 }}>
            <legend>{t('Autoriser')}</legend>
            {TIKTOK_INTERACTIONS.map(([l, f, cut]) => (
              <Check key={f} label={t(l)} checked={!c[cut] && o[f]} disabled={c[cut] || busy} onChange={v => set({ [f]: v } as Partial<TikTokOpts>)} />
            ))}
          </fieldset>
          {(c.comment_disabled || c.duet_disabled || c.stitch_disabled) && <span className="field-hint">{t('Les options grisées sont désactivées dans les paramètres de votre compte TikTok.')}</span>}
          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }} className="col">
            <Check label={<strong>{t('Divulgation de contenu commercial')}</strong>} checked={o.commercial} disabled={busy}
                   hint={t("Activez si cette vidéo fait la promotion de vous-même, d'une marque, d'un produit ou d'un service.")}
                   onChange={v => set({ commercial: v })} />
            {o.commercial && (
              <div className="col" style={{ paddingLeft: 26, gap: 6 }}>
                <Check label={t('Votre marque')} hint={t('Vous faites la promotion de vous-même ou de votre propre activité.')} checked={o.yourBrand} disabled={busy} onChange={v => set({ yourBrand: v })} />
                <Check label={t('Contenu de marque')} hint={t("Vous faites la promotion d'une autre marque ou d'un tiers.")} checked={o.branded} disabled={busy}
                       onChange={v => set({ branded: v })} />
                {badge ? <Msg>{t(badge)}</Msg>
                  : <span className="field-hint">{t("Vous devez indiquer si votre contenu fait la promotion de vous-même, d'un tiers, ou des deux.")}</span>}
              </div>
            )}
          </div>
        </>
      ) : (
        <p className="small muted" style={{ margin: 0 }}>{t("La vidéo arrivera dans la boîte de réception TikTok du compte : vous terminerez la légende et la publication dans l'app.")}</p>
      )}
      {direct && <Check label={t('Contenu généré par IA')} hint={t('TikTok affiche l’étiquette « Généré par IA ».')} checked={!!o.aigc} disabled={busy} onChange={v => set({ aigc: v })} />}
      {direct && <Thumb media={media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy}
                        note={t('TikTok prend une image de la vidéo : choisissez-la ici (sinon TikTok choisit).')} />}
    </Section>
  )
}

/** Conditions de TikTok à accepter en publiant (contenu de marque : aussi la Branded Content Policy). */
export function TikTokLegal({ branded }: { branded: boolean }) {
  return branded
    ? <>{t('En publiant, vous acceptez la')} <a href={TIKTOK_BC_URL} target="_blank" rel="noreferrer">Branded Content Policy</a>{t(' et la ')}<a href={TIKTOK_MUSIC_URL} target="_blank" rel="noreferrer">Music Usage Confirmation</a>{t(' de TikTok.')}</>
    : <>{t('En publiant, vous acceptez la')} <a href={TIKTOK_MUSIC_URL} target="_blank" rel="noreferrer">Music Usage Confirmation</a>{t(' de TikTok.')}</>
}

export const tiktokUi: ComposerUi<TikTokOpts> = {
  Panel: TikTokPanel,
  legal: { Note: TikTokLegal },
  journey: { Panel: TikTokPanel },
}
