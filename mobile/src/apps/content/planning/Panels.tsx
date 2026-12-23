// Options propres à chaque plateforme (mêmes règles que le Composer du site).
// TikTok (Content Sharing Guidelines) : pseudo affiché, confidentialité SANS valeur présélectionnée,
// interactions décochées et grisées si coupées chez le créateur, divulgation commerciale.
import type React from 'react'
import { Pressable, View } from 'react-native'
import type { Account, Config } from '../../../lib/api'
import { TIKTOK_PRIVACY } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { Image } from 'expo-image'
import { Avatar, Button, Field, Icon, Loading, Msg, Row, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import * as ImagePicker from 'expo-image-picker'
import type { PostKind } from '../../../lib/api'
import {
  FB_FORMAT_LABEL, THREADS_REPLY_CONTROLS, THREADS_REPLY_LABEL, TRIAL_MAX, YT_CATEGORIES, YT_PRIVACY, threadsLength, threadsText,
  type CreatorState, type FacebookOpts, type InstaOpts, type ThreadsOpts, type TikTokOpts, type TrialVersion, type YouTubeOpts,
} from './compose'
import {
  chosenFormat, formatAsked, formatChoices, YT_DESCRIPTION_MAX_BYTES, YT_FORMAT_HINT, YT_FORMATS, YT_TITLE_MAX,
  type YouTubeFormat, type YouTubeFormatChoice, type YouTubeVisibility,
} from '../../../core/socle/youtube.ts'
import { YouTubeStudioFields } from './YouTubeStudioFields'
import { Check } from '../../../ui/choices'
import { Choice } from './ui'
import { useSession } from '../../../lib/session'
import { DESCRIPTION_MAX, EPISODE_TYPE_LABEL, EPISODE_TYPES, TITLE_MAX } from '../../../core/apps/content/composer/podcast.ts'
import type { PodcastOpts } from '../../../lib/platforms'
import { FramePicker } from './FramePicker'
import { isThreadsTextKind } from './threads-kind'
import { isTikTokPhoto } from '../../../lib/platforms'

/** Vidéo de la publication, pour choisir la miniature dans ses images. */
export interface Media { source: string | { uri: string; headers?: Record<string, string> } | null; duration: number | null }
/** Ce qui a été écrit à l'étape 1, repris dans chaque réseau. */
export interface Common { title: string; caption: string }
/** Image de couverture envoyée à part, commune à la publication (`fromDrive` : trouvée à côté de la vidéo dans le Drive). */
export interface CoverPick { uri: string | null; pick: () => void; remove: () => void; fromDrive?: boolean }

/** Miniature propre à un réseau : une image de la vidéo (et, pour Instagram, une image envoyée à part). */
function Thumb({ media, value, onChange, busy, note, children }: {
  media?: Media; value: number | null | undefined; onChange: (ms: number | null) => void; busy: boolean; note: string; children?: React.ReactNode
}) {
  return (
    <View style={{ gap: 8 }}>
      <Txt small bold>{t('Miniature')}</Txt>
      <Txt size={12} muted>{note}</Txt>
      {media ? <FramePicker source={media.source} duration={media.duration} value={value ?? null} onChange={onChange} disabled={busy} /> : null}
      {children}
    </View>
  )
}

/** Texte propre à une plateforme, déjà rempli avec le texte commun de l'étape 1 (modifié ici : seulement pour ce réseau). */
function OwnText({ value, common, onChange, busy, label, max, count = x => x.length, placeholder }: { value: string; common: string; onChange: (v: string) => void; busy: boolean; label: string; max: number
  /** Longueur comptée par le réseau (Threads : un emoji compte pour plusieurs caractères). */
  count?: (s: string) => number; placeholder?: string }) {
  const { c } = useTheme()
  const shown = value || common
  const own = !!value && value !== common
  return (
    <View style={{ gap: 6 }}>
      <Field label={label} value={shown} onChangeText={v => onChange(v === common ? '' : v)} maxLength={max} editable={!busy} multiline
        placeholder={placeholder || t('Le texte sous la vidéo')} hint={t(own ? '{n} / {max} · propre à ce réseau' : '{n} / {max} · le texte commun', { n: count(shown).toLocaleString(locale()), max: max.toLocaleString(locale()) })} />
      {own ? (
        <Pressable onPress={() => onChange('')} disabled={busy} accessibilityRole="button" style={{ minHeight: 36, justifyContent: 'center' }}>
          <Txt small bold color={c.accent}>{t('Reprendre le texte commun')}</Txt>
        </Pressable>
      ) : null}
    </View>
  )
}

export const TIKTOK_COVER_WARNING = 'L’API TikTok ne permet pas d’envoyer sa propre couverture. Au moment de la publication, cm ajoute cette image à la toute fin de la vidéo et la choisit comme couverture : elle peut se voir un court instant quand la vidéo tourne en boucle.'

export function TikTokPanel({ account, o, ci, busy, set, media, common, image, kind }: { account: Account; o: TikTokOpts; ci: CreatorState | undefined; busy: boolean
  set: (p: Partial<TikTokOpts>) => void; media?: Media; common: Common; image?: CoverPick; kind?: PostKind }) {
  if (!ci || ci === 'loading') return <Loading label={t('Lecture des options du compte TikTok…')} />
  if ('error' in ci) return <Msg kind="err">{ci.error}</Msg>
  if (!ci.can_post || !ci.creator) return <Msg kind="err">{ci.message ? t(ci.message) : t('Publication impossible sur ce compte.')}</Msg>
  const cr = ci.creator
  const direct = o.mode === 'direct'
  const brandedOn = direct && o.commercial && o.branded
  const photo = isTikTokPhoto(kind)
  const allowed = photo ? [['Commentaires', 'comment', cr.comment_disabled] as const]
    : [['Commentaires', 'comment', cr.comment_disabled], ['Duos', 'duet', cr.duet_disabled], ['Collages', 'stitch', cr.stitch_disabled]] as const
  return (
    <View style={{ gap: space.sm }}>
      <Row gap={8}><Avatar src={cr.avatar_url} name={cr.nickname} size={28} /><Txt small muted numberOfLines={1} style={{ flex: 1 }}>{t('Publié sur {name}', { name: cr.nickname || cr.username || account.name })}</Txt></Row>
      {account.can_draft && account.can_direct ? (
        <Choice label={t('Mode')} value={o.mode} disabled={busy} onChange={v => set({ mode: v })}
          options={[['direct', t('Publication directe')], ['draft', t('Brouillon dans l’app')]]} />
      ) : null}
      {direct ? (
        <>
          <OwnText label={t('Légende TikTok')} value={o.text} common={common.caption || common.title} onChange={v => set({ text: v })} busy={busy} max={2200} />
          <Check label={t('Contenu généré par IA')} hint={t('TikTok affiche l’étiquette « Généré par IA ».')} checked={!!o.aigc} disabled={busy} onChange={v => set({ aigc: v })} />
          {photo ? <Txt small muted>{t('La première image sert de couverture sur TikTok.')}</Txt> : null}
          {!photo ? <Thumb media={image?.uri ? undefined : media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy}
            note={image?.uri ? t('Image importée : c’est elle qui sert de couverture.') : t('TikTok prend une image de la vidéo : choisissez-la ci-dessous (sinon TikTok choisit), ou importez une image.')}>
            {image ? <CoverRow image={image} busy={busy} hint={t('JPEG ou PNG, 8 Mo au plus. Même image pour toute la publication, couverture Instagram comprise.')} /> : null}
            {image?.uri ? <Msg>{t(TIKTOK_COVER_WARNING)}</Msg> : null}
          </Thumb> : null}
          <Choice label={photo ? t('Qui peut voir cette publication (obligatoire)') : t('Qui peut voir cette vidéo (obligatoire)')} value={o.privacy} disabled={busy} onChange={v => set({ privacy: v })}
            options={cr.privacy_level_options.map(p => [p, TIKTOK_PRIVACY[p] ? t(TIKTOK_PRIVACY[p]) : p] as [string, string])}
            isDisabled={v => v === 'SELF_ONLY' && brandedOn} />
          {brandedOn ? <Txt small muted>{t('La visibilité d’un contenu de marque ne peut pas être privée.')}</Txt> : null}
          <Txt small bold>{t('Autoriser')}</Txt>
          {allowed.map(([l, f, off]) => (
            <Check key={f} label={t(l)} checked={!off && o[f]} disabled={off || busy} onChange={v => set({ [f]: v } as Partial<TikTokOpts>)} />
          ))}
          {photo ? <Check label={t('Ajouter une musique')} hint={t('TikTok choisit une musique pour vos photos.')} checked={!!o.music} disabled={busy} onChange={v => set({ music: v })} /> : null}
          {cr.comment_disabled || (!photo && (cr.duet_disabled || cr.stitch_disabled))
            ? <Txt small muted>{t('Les options grisées sont désactivées dans les paramètres de votre compte TikTok.')}</Txt> : null}
          <Check label={t('Divulgation de contenu commercial')} checked={o.commercial} disabled={busy}
            hint={t('Activez si cette vidéo fait la promotion de vous-même, d’une marque, d’un produit ou d’un service.')}
            onChange={v => set(v ? { commercial: true } : { commercial: false, yourBrand: false, branded: false })} />
          {o.commercial ? (
            <View style={{ paddingLeft: 34, gap: 4 }}>
              <Check label={t('Votre marque')} hint={t('Vous faites la promotion de vous-même ou de votre propre activité.')} checked={o.yourBrand} disabled={busy} onChange={v => set({ yourBrand: v })} />
              <Check label={t('Contenu de marque')} hint={t('Vous faites la promotion d’une autre marque ou d’un tiers.')} checked={o.branded} disabled={busy}
                onChange={v => set({ branded: v, ...(v && o.privacy === 'SELF_ONLY' ? { privacy: '' } : {}) })} />
              {o.branded ? <Msg>{photo ? t('Votre publication sera étiquetée « Partenariat rémunéré ».') : t('Votre vidéo sera étiquetée « Partenariat rémunéré ».')}</Msg>
                : o.yourBrand ? <Msg>{photo ? t('Votre publication sera étiquetée « Contenu promotionnel ».') : t('Votre vidéo sera étiquetée « Contenu promotionnel ».')}</Msg>
                : <Txt small muted>{t('Vous devez indiquer si votre contenu fait la promotion de vous-même, d’un tiers, ou des deux.')}</Txt>}
            </View>
          ) : null}
        </>
      ) : (
        <Txt small muted>{photo ? t('Les photos arriveront dans la boîte de réception TikTok du compte : vous terminerez la publication dans l’app.')
          : t('La vidéo arrivera dans la boîte de réception TikTok du compte : vous terminerez la légende et la publication dans l’app.')}</Txt>
      )}
    </View>
  )
}

/** YouTube : format (Short ou vidéo, quand les deux sont possibles), textes, visibilité, catégorie, public, réglages de
 *  Studio ; miniature choisie pour une vidéo longue (YouTube choisit celle d'un Short). */
export function YouTubePanel({ o, busy, set, common, config, duration, cover }: { o: YouTubeOpts; busy: boolean; set: (p: Partial<YouTubeOpts>) => void
  common: Common; config: Config | null; duration: number | null; cover: CoverPick }) {
  const title = o.title || common.title.slice(0, YT_TITLE_MAX)
  const choice = formatChoices(duration, config)
  return (
    <View style={{ gap: space.sm }}>
      <YouTubeFormatField format={o.format} choice={choice} disabled={busy} onChange={format => set({ format })} />
      <Field label={t('Titre YouTube')} value={title} maxLength={YT_TITLE_MAX} editable={!busy} onChangeText={v => set({ title: v === common.title ? '' : v })}
        placeholder={t('Le titre de la vidéo')} hint={`${title.length} / ${YT_TITLE_MAX}`} />
      <Choice label={t('Visibilité')} value={o.visibility} disabled={busy} onChange={v => set({ visibility: v })}
        options={YT_PRIVACY.map(([v, l]) => [v, t(l)] as [YouTubeVisibility, string])} />
      <Choice label={t('Catégorie')} value={o.category} disabled={busy} onChange={v => set({ category: v })} options={YT_CATEGORIES.map(([v, l]) => [v, t(l)] as [string, string])} />
      <OwnText label={t('Description YouTube')} value={o.description} common={common.caption} onChange={v => set({ description: v })} busy={busy} max={YT_DESCRIPTION_MAX_BYTES} />
      <Field label={t('Mots-clés')} value={o.tags} editable={!busy} onChangeText={v => set({ tags: v })} placeholder={t('piano, debussy, partition')} hint={t('Séparés par des virgules.')} autoCapitalize="none" />
      <Choice label={t('Conçue pour les enfants ? (obligatoire)')} value={o.kids} disabled={busy} onChange={v => set({ kids: v })} options={[['yes', t('Oui')], ['no', t('Non')]]} />
      <Check label={t('Contenu modifié ou synthétique réaliste')} hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise).')} checked={o.synthetic} disabled={busy} onChange={v => set({ synthetic: v })} />
      <Check label={t('Prévenir les abonnés')} checked={o.notify} disabled={busy} onChange={v => set({ notify: v })} />
      <YouTubeStudioFields o={o} busy={busy} set={set} playlists={!!config?.features?.youtube_playlists} />
      <Txt small bold>{t('Miniature')}</Txt>
      {chosenFormat(o.format, choice) === 'long' ? <YouTubeThumb cover={cover} busy={busy} />
        : <Txt size={12} muted>{t('YouTube choisit lui-même l’image des Shorts : l’API ne permet pas de la choisir.')}</Txt>}
    </View>
  )
}

/** Short ou vidéo, quand les deux sont possibles (ou qu'un Short trop long est à corriger) ; rien sinon. */
export function YouTubeFormatField({ format, choice, disabled, hint, onChange }: {
  format: YouTubeFormat; choice: YouTubeFormatChoice; disabled: boolean
  /** Remplace la règle de YouTube (champ figé). */
  hint?: string
  onChange: (f: YouTubeFormat) => void
}) {
  if (!formatAsked(format, choice)) return null
  return (
    <View style={{ gap: 4 }}>
      <Choice label={t('Format')} value={format === 'long' ? 'long' : 'short'} disabled={disabled} onChange={onChange}
        options={YT_FORMATS.map(([f, l]) => [f, t(l)] as [YouTubeFormat, string])} />
      <Txt size={12} muted>{t(hint ?? YT_FORMAT_HINT)}</Txt>
    </View>
  )
}

/** Miniature d'une vidéo YouTube longue : l'image de couverture de la publication, au format 16:9. */
function YouTubeThumb({ cover, busy }: { cover: CoverPick; busy: boolean }) {
  const { c } = useTheme()
  return (
    <Row gap={space.md} style={{ alignItems: 'center' }}>
      {cover.uri ? <Image source={{ uri: cover.uri }} style={{ width: 128, height: 72, borderRadius: 8 }} contentFit="cover" accessibilityLabel={t('Miniature choisie')} />
        : <View style={{ width: 128, height: 72, borderRadius: 8, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}><Icon name="upload" size={18} color={c.faint} /></View>}
      <View style={{ flex: 1, gap: 6 }}>
        <Button small title={cover.uri ? t('Changer l’image') : t('Choisir une image')} disabled={busy} onPress={cover.pick} style={{ alignSelf: 'flex-start' }} />
        {cover.uri ? <Button small kind="ghost" title={t('Retirer')} disabled={busy} onPress={cover.remove} style={{ alignSelf: 'flex-start' }} /> : null}
        <Txt size={12} muted>{cover.uri || !cover.fromDrive
          ? t('Image 16:9 (1280 × 720 conseillé), JPEG ou PNG. Même image que la couverture Instagram de la publication.')
          : t('Image trouvée à côté de la vidéo dans le Drive : utilisée si vous ne choisissez rien.')}</Txt>
      </View>
    </Row>
  )
}

/** Reel d'essai : montré d'abord aux non-abonnés ; versions en plus (vidéo, couverture, légende ; vides = étape 1). */
function TrialBox({ o, busy, set, mainCaption }: { o: InstaOpts; busy: boolean; set: (p: Partial<InstaOpts>) => void; mainCaption: string }) {
  const versions = o.versions || []
  // « Essais Instagram sans limite » : le serveur n'a plus de plafond ; on en garde un raisonnable à l'écran.
  const max = useSession().config?.features?.ig_trials_unlimited === true ? 10 : TRIAL_MAX
  const put = (i: number, p: Partial<TrialVersion>) => set({ versions: versions.map((v, j) => (j === i ? { ...v, ...p } : v)) })
  const pick = async (i: number, kind: 'videos' | 'images') => {
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: [kind], allowsEditing: false, quality: kind === 'images' ? 0.9 : 1 }).catch(() => null)
    const a = r && !r.canceled ? r.assets?.[0] : null
    if (!a) return
    if (kind === 'videos') put(i, { video: { uri: a.uri, name: a.fileName || `version-${i + 2}.mp4`, size: a.fileSize || 0 } })
    else put(i, { cover: { uri: a.uri, mime: a.mimeType === 'image/png' ? 'image/png' : 'image/jpeg' } })
  }
  return (
    <View style={{ gap: space.sm }}>
      <Check label={t('Reel d’essai : montré d’abord aux non-abonnés')} checked={!!o.trial} disabled={busy}
        hint={t('Pour tester une vidéo sans la montrer à vos abonnés. Chaque version part comme un Reel séparé.')}
        onChange={v => set({ trial: v ? 'auto' : '', versions: v ? versions : [] })} />
      {o.trial ? <>
        <Choice label={t('Ensuite')} value={o.trial} disabled={busy} onChange={v => set({ trial: v as 'auto' | 'manual' })}
          options={[['auto', t('Instagram le partage à mes abonnés s’il marche')], ['manual', t('Je décide moi-même dans l’app Instagram')]]} />
        <Txt size={12} muted>{t('Version 1 : la vidéo, la couverture et la légende ci-dessus.')}</Txt>
        {versions.map((v, i) => (
          <View key={i} style={{ gap: space.sm, padding: space.md, borderRadius: 14, borderWidth: 1, borderColor: 'rgba(0,0,0,0.08)' }}>
            <Row gap={space.sm} style={{ justifyContent: 'space-between', alignItems: 'center' }}>
              <Txt bold>{t('Version {n}', { n: i + 2 })}</Txt>
              <Button small kind="ghost" title={t('Retirer')} disabled={busy} onPress={() => set({ versions: versions.filter((_, j) => j !== i) })} />
            </Row>
            <Button small icon="upload" title={v.video ? v.video.name : t('Vidéo')} disabled={busy} onPress={() => pick(i, 'videos')} style={{ alignSelf: 'flex-start' }} />
            <Txt size={12} muted>{v.video ? t('Autre vidéo pour cette version.') : t('Vide : même vidéo que la version 1 (autre couverture ou autre légende).')}</Txt>
            <Row gap={space.sm} style={{ alignItems: 'center' }}>
              {v.cover ? <Image source={{ uri: v.cover.uri }} style={{ width: 40, height: 72, borderRadius: 6 }} contentFit="cover" accessibilityLabel={t('Couverture')} /> : null}
              <Button small title={v.cover ? t('Changer l’image') : t('Couverture')} disabled={busy} onPress={() => pick(i, 'images')} />
            </Row>
            <Field label={t('Légende')} value={v.text} onChangeText={x => put(i, { text: x })} maxLength={2200} editable={!busy} multiline />
          </View>
        ))}
        {1 + versions.length < max
          ? <Button small icon="plus" title={t('Ajouter une version d’essai')} disabled={busy} style={{ alignSelf: 'flex-start' }}
              onPress={() => set({ versions: [...versions, { video: null, cover: null, text: o.text || mainCaption }] })} /> : null}
        <Txt size={12} muted>{t('{max} versions au plus. Comparez leurs vues dans les statistiques, puis gardez la meilleure.', { max })}</Txt>
      </> : null}
    </View>
  )
}

/** Image de couverture envoyée à part : aperçu, choix et retrait. */
function CoverRow({ image, busy, hint }: { image: CoverPick; busy: boolean; hint: string }) {
  const { c } = useTheme()
  return (
    <Row gap={space.md} style={{ alignItems: 'center' }}>
      {image.uri ? <Image source={{ uri: image.uri }} style={{ width: 54, height: 96, borderRadius: 8 }} contentFit="cover" accessibilityLabel={t('Image de couverture choisie')} />
        : <View style={{ width: 54, height: 96, borderRadius: 8, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}><Icon name="upload" size={18} color={c.faint} /></View>}
      <View style={{ flex: 1, gap: 6 }}>
        <Button small title={image.uri ? t('Changer l’image') : t('Choisir une autre image')} disabled={busy} onPress={image.pick} style={{ alignSelf: 'flex-start' }} />
        {image.uri ? <Button small kind="ghost" title={t('Retirer')} disabled={busy} onPress={image.remove} style={{ alignSelf: 'flex-start' }} /> : null}
        <Txt size={12} muted>{hint}</Txt>
      </View>
    </Row>
  )
}

export function InstaPanel({ o, busy, set, media, common, image, canTrial = true }: { o: InstaOpts; busy: boolean; set: (p: Partial<InstaOpts>) => void
  media?: Media; common: Common; image: CoverPick; canTrial?: boolean }) {
  return (
    <View style={{ gap: space.sm }}>
      <OwnText label={t('Légende Instagram')} value={o.text} common={common.caption} onChange={v => set({ text: v })} busy={busy} max={2200} />
      <Field label={t('Collaborateurs (facultatif)')} value={o.collaborators} editable={!busy} onChangeText={v => set({ collaborators: v })}
        placeholder={t('@pseudo1, @pseudo2')} autoCapitalize="none" autoCorrect={false} hint={t('3 pseudos au plus : ils reçoivent une invitation de collaboration.')} />
      <Check label={t('Afficher aussi le Reel dans le fil')} checked={o.feed} disabled={busy} onChange={v => set({ feed: v })} />
      {canTrial ? <TrialBox o={o} busy={busy} set={set} mainCaption={common.caption} /> : null}
      <Thumb media={image.uri ? undefined : media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy}
        note={image.uri ? t('Image envoyée à part : c’est elle qui sert de couverture.')
          : `${t('Une image de la vidéo, ou une autre image ci-dessous.')}${image.fromDrive ? ` ${t('Image trouvée à côté de la vidéo dans le Drive : utilisée si vous ne choisissez rien.')}` : ''}`}>
        <CoverRow image={image} busy={busy} hint={t('JPEG ou PNG, 8 Mo au plus. Même image pour tous les comptes Instagram de la publication.')} />
      </Thumb>
    </View>
  )
}

/** Threads : texte (500 caractères au plus ; vide = la légende commune, sinon le titre), qui peut répondre, sujet,
 *  lien joint pour une publication texte, partage en story Instagram (shareScope : permission accordée). */
export function ThreadsPanel({ o, busy, set, common, kind, max = 500, shareScope = true }: { o: ThreadsOpts; busy: boolean; set: (p: Partial<ThreadsOpts>) => void
  common: Common; kind: PostKind; max?: number; shareScope?: boolean }) {
  const { c } = useTheme()
  const sent = threadsText(o, common.caption, common.title)
  // Sondage, texte long, fil : la légende commune est la question, le texte affiché ou le premier post de chaque compte.
  const own = !isThreadsTextKind(kind)
  return (
    <View style={{ gap: space.sm }}>
      {own ? (
        <OwnText label={t('Texte Threads')} value={o.text} common={common.caption || common.title} onChange={v => set({ text: v })} busy={busy}
          max={Math.max(max, 2200)} count={threadsLength} placeholder={t('Le texte de la publication')} />
      ) : null}
      {own && threadsLength(sent) > max ? <Txt small color={c.danger}>{t('Threads accepte {max} caractères au plus (un emoji en compte plusieurs).', { max })}</Txt> : null}
      <Choice label={t('Qui peut répondre')} value={o.replyControl} disabled={busy} onChange={v => set({ replyControl: v })}
        options={THREADS_REPLY_CONTROLS.map(v => [v, t(THREADS_REPLY_LABEL[v])] as [string, string])} />
      <Field label={t('Sujet (facultatif)')} value={o.topicTag} editable={!busy} onChangeText={v => set({ topicTag: v.replace(/^#/, '') })} maxLength={50}
        placeholder={t('Ex. : piano')} autoCapitalize="none" hint={t('Un seul sujet, sans « # », « . » ni « & ».')} />
      {kind === 'text' ? (
        <Field label={t('Lien (facultatif)')} value={o.link} editable={!busy} onChangeText={v => set({ link: v })} placeholder="https://…"
          autoCapitalize="none" autoCorrect={false} keyboardType="url" hint={t('Joint à la publication, avec son aperçu.')} />
      ) : null}
      <Check label={t('Partager aussi en story Instagram')} checked={!!o.igStory} disabled={busy} onChange={v => set({ igStory: v })}
        hint={shareScope ? t('Threads crée une story sur le compte Instagram relié à ce profil.')
          : t('Reconnectez ce profil Threads en acceptant le partage sur Instagram, sinon la story ne sera pas créée.')} />
    </View>
  )
}

/** Page Facebook : description (vide = la légende commune), titre et format d'une vidéo, lien d'une publication texte. */
export function FacebookPanel({ o, busy, set, common, kind, max = 5000 }: { o: FacebookOpts; busy: boolean; set: (p: Partial<FacebookOpts>) => void
  common: Common; kind: PostKind; max?: number }) {
  return (
    <View style={{ gap: space.sm }}>
      <OwnText label={t('Description Facebook')} value={o.description} common={common.caption} onChange={v => set({ description: v })} busy={busy} max={max}
        placeholder={t('Le texte de la publication')} />
      {kind === 'video' ? (
        <>
          <Field label={t('Titre (facultatif)')} value={o.title} editable={!busy} onChangeText={v => set({ title: v })} maxLength={255}
            placeholder={t('Le titre de la vidéo')} hint={t('Seulement pour une vidéo classique (pas un Reel).')} />
          <Choice label={t('Format')} value={o.format} disabled={busy} onChange={v => set({ format: v })}
            options={(['auto', 'reel', 'video'] as const).map(v => [v, t(FB_FORMAT_LABEL[v])] as [FacebookOpts['format'], string])} />
        </>
      ) : null}
      {kind === 'text' ? (
        <Field label={t('Lien (facultatif)')} value={o.link} editable={!busy} onChangeText={v => set({ link: v })} placeholder="https://…"
          autoCapitalize="none" autoCorrect={false} keyboardType="url" hint={t('Une publication texte demande un texte ou un lien.')} />
      ) : null}
    </View>
  )
}

/** Podcast : l'épisode de l'émission (titre et description : sinon ceux de la publication), numéros, type, contenu
 *  explicite (vide : le réglage de l'émission). */
export function PodcastPanel({ o, busy, set, common }: { o: PodcastOpts; busy: boolean; set: (p: Partial<PodcastOpts>) => void; common: Common }) {
  return (
    <View style={{ gap: space.sm }}>
      <Field label={t('Titre de l’épisode')} value={o.title || common.title.slice(0, TITLE_MAX)} editable={!busy} maxLength={TITLE_MAX}
        onChangeText={v => set({ title: v === common.title ? '' : v })} />
      <OwnText label={t('Description de l’épisode')} value={o.description} common={common.caption || common.title} onChange={v => set({ description: v })}
        busy={busy} max={DESCRIPTION_MAX} placeholder={t('Le texte de la publication')} />
      <Row gap={space.sm}>
        <View style={{ flex: 1 }}>
          <Field label={t('N° d’épisode')} value={o.episode} editable={!busy} keyboardType="number-pad" onChangeText={v => set({ episode: v })} placeholder={t('Facultatif.')} />
        </View>
        <View style={{ flex: 1 }}>
          <Field label={t('Saison')} value={o.season} editable={!busy} keyboardType="number-pad" onChangeText={v => set({ season: v })} placeholder={t('Facultatif.')} />
        </View>
      </Row>
      <Choice label={t('Type d’épisode')} value={o.type} disabled={busy} onChange={v => set({ type: v })}
        options={EPISODE_TYPES.map(v => [v, t(EPISODE_TYPE_LABEL[v])] as [PodcastOpts['type'], string])} />
      <Choice label={t('Contenu explicite')} value={o.explicit} disabled={busy} onChange={v => set({ explicit: v })}
        options={[['', t('Comme l’émission')], ['yes', t('Oui')], ['no', t('Non')]]} />
    </View>
  )
}
