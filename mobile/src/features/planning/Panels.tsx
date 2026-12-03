// Options propres à chaque plateforme. Les règles (réglages, contenu de marque TikTok, listes d'options) sont communes
// avec le Composer du site : core/composer.ts.
// TikTok (Content Sharing Guidelines) : pseudo affiché, confidentialité SANS valeur présélectionnée,
// interactions décochées et grisées si coupées chez le créateur, divulgation commerciale.
import type React from 'react'
import { Pressable, View } from 'react-native'
import type { Account } from '../../lib/api'
import { TIKTOK_PRIVACY } from '../../lib/format'
import { locale, t } from '../../lib/i18n'
import { Image } from 'expo-image'
import { Avatar, Button, Field, Icon, Loading, Msg, Row, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import * as ImagePicker from 'expo-image-picker'
import type { PostKind } from '../../lib/api'
import {
  FB_FORMAT_LABEL, THREADS_REPLY_CONTROLS, THREADS_REPLY_LABEL, TIKTOK_INTERACTIONS, YT_CATEGORIES, YT_PRIVACY, threadsText, tiktokBadge, tiktokPatch,
  tiktokPrivacyAllowed, trialMax, type CreatorState, type FacebookOpts, type ThreadsOpts, type TikTokOpts,
  type YouTubeOpts,
} from '../../core/composer.ts'
import { threadsLength } from '../../core/platforms.ts'
import type { InstaOpts, TrialVersion } from './compose'
import { Check, Choice } from './ui'
import { useSession } from '../../lib/session'
import { FramePicker } from './FramePicker'

/** Vidéo de la publication, pour choisir la miniature dans ses images. */
export interface Media { source: string | { uri: string; headers?: Record<string, string> } | null; duration: number | null }
/** Ce qui a été écrit à l'étape 1, repris dans chaque réseau. */
export interface Common { title: string; caption: string }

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

export function TikTokPanel({ account, o, ci, busy, set: setRaw, media, common }: { account: Account; o: TikTokOpts; ci: CreatorState | undefined; busy: boolean
  set: (p: Partial<TikTokOpts>) => void; media?: Media; common: Common }) {
  // Règles des Content Sharing Guidelines appliquées à chaque changement (commun : tiktokPatch).
  const set = (p: Partial<TikTokOpts>) => setRaw(tiktokPatch(o, p))
  if (!ci || ci === 'loading') return <Loading label={t('Lecture des options du compte TikTok…')} />
  if ('error' in ci) return <Msg kind="err">{ci.error}</Msg>
  if (!ci.can_post || !ci.creator) return <Msg kind="err">{ci.message ? t(ci.message) : t('Publication impossible sur ce compte.')}</Msg>
  const cr = ci.creator
  const direct = o.mode === 'direct'
  const brandedOn = !tiktokPrivacyAllowed(o, 'SELF_ONLY')
  const badge = tiktokBadge(o)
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
          <Thumb media={media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy}
            note={t('TikTok prend une image de la vidéo : choisissez-la ci-dessous (sinon TikTok choisit).')} />
          <Choice label={t('Qui peut voir cette vidéo (obligatoire)')} value={o.privacy} disabled={busy} onChange={v => set({ privacy: v })}
            options={cr.privacy_level_options.map(p => [p, TIKTOK_PRIVACY[p] ? t(TIKTOK_PRIVACY[p]) : p] as [string, string])}
            isDisabled={v => !tiktokPrivacyAllowed(o, v)} />
          {brandedOn ? <Txt small muted>{t('La visibilité d’un contenu de marque ne peut pas être privée.')}</Txt> : null}
          <Txt small bold>{t('Autoriser')}</Txt>
          {TIKTOK_INTERACTIONS.map(([l, f, cut]) => (
            <Check key={f} label={t(l)} checked={!cr[cut] && o[f]} disabled={cr[cut] || busy} onChange={v => set({ [f]: v } as Partial<TikTokOpts>)} />
          ))}
          {cr.comment_disabled || cr.duet_disabled || cr.stitch_disabled
            ? <Txt small muted>{t('Les options grisées sont désactivées dans les paramètres de votre compte TikTok.')}</Txt> : null}
          <Check label={t('Divulgation de contenu commercial')} checked={o.commercial} disabled={busy}
            hint={t('Activez si cette vidéo fait la promotion de vous-même, d’une marque, d’un produit ou d’un service.')}
            onChange={v => set({ commercial: v })} />
          {o.commercial ? (
            <View style={{ paddingLeft: 34, gap: 4 }}>
              <Check label={t('Votre marque')} hint={t('Vous faites la promotion de vous-même ou de votre propre activité.')} checked={o.yourBrand} disabled={busy} onChange={v => set({ yourBrand: v })} />
              <Check label={t('Contenu de marque')} hint={t('Vous faites la promotion d’une autre marque ou d’un tiers.')} checked={o.branded} disabled={busy}
                onChange={v => set({ branded: v })} />
              {badge ? <Msg>{t(badge)}</Msg>
                : <Txt small muted>{t('Vous devez indiquer si votre contenu fait la promotion de vous-même, d’un tiers, ou des deux.')}</Txt>}
            </View>
          ) : null}
        </>
      ) : (
        <Txt small muted>{t('La vidéo arrivera dans la boîte de réception TikTok du compte : vous terminerez la légende et la publication dans l’app.')}</Txt>
      )}
    </View>
  )
}

export function YouTubePanel({ o, busy, set, common }: { o: YouTubeOpts; busy: boolean; set: (p: Partial<YouTubeOpts>) => void; common: Common }) {
  const title = o.title || common.title.slice(0, 100)
  return (
    <View style={{ gap: space.sm }}>
      <Field label={t('Titre YouTube')} value={title} maxLength={100} editable={!busy} onChangeText={v => set({ title: v === common.title ? '' : v })}
        placeholder={t('Le titre de la vidéo')} hint={`${title.length} / 100`} />
      <Choice label={t('Visibilité')} value={o.privacy} disabled={busy} onChange={v => set({ privacy: v })} options={YT_PRIVACY.map(([v, l]) => [v, t(l)] as [string, string])} />
      <Choice label={t('Catégorie')} value={o.category} disabled={busy} onChange={v => set({ category: v })} options={YT_CATEGORIES.map(([v, l]) => [v, t(l)] as [string, string])} />
      <OwnText label={t('Description YouTube')} value={o.description} common={common.caption} onChange={v => set({ description: v })} busy={busy} max={5000} />
      <Field label={t('Mots-clés')} value={o.tags} editable={!busy} onChangeText={v => set({ tags: v })} placeholder={t('piano, debussy, partition')} hint={t('Séparés par des virgules.')} autoCapitalize="none" />
      <Choice label={t('Conçue pour les enfants ? (obligatoire)')} value={o.kids} disabled={busy} onChange={v => set({ kids: v })} options={[['yes', t('Oui')], ['no', t('Non')]]} />
      <Check label={t('Contenu modifié ou synthétique réaliste')} hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise).')} checked={o.synthetic} disabled={busy} onChange={v => set({ synthetic: v })} />
      <Check label={t('Prévenir les abonnés')} checked={o.notify} disabled={busy} onChange={v => set({ notify: v })} />
      <Txt small bold>{t('Miniature')}</Txt>
      <Txt size={12} muted>{t('YouTube choisit lui-même l’image des Shorts : l’API ne permet pas de la choisir.')}</Txt>
    </View>
  )
}

/** Reel d'essai : montré d'abord aux non-abonnés ; versions en plus (vidéo, couverture, légende ; vides = étape 1). */
function TrialBox({ o, busy, set, mainCaption }: { o: InstaOpts; busy: boolean; set: (p: Partial<InstaOpts>) => void; mainCaption: string }) {
  const versions = o.versions || []
  // « Essais Instagram sans limite » : le serveur n'a plus de plafond ; on en garde un raisonnable à l'écran.
  const max = trialMax(useSession().config)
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

export function InstaPanel({ o, busy, set, media, common, image, canTrial = true }: { o: InstaOpts; busy: boolean; set: (p: Partial<InstaOpts>) => void
  media?: Media; common: Common; image: { uri: string | null; pick: () => void; remove: () => void; fromDrive?: boolean }; canTrial?: boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ gap: space.sm }}>
      <OwnText label={t('Légende Instagram')} value={o.text} common={common.caption} onChange={v => set({ text: v })} busy={busy} max={2200} />
      <Field label={t('Collaborateurs (facultatif)')} value={o.collaborators || ''} editable={!busy} onChangeText={v => set({ collaborators: v })}
        placeholder={t('@pseudo1, @pseudo2')} autoCapitalize="none" autoCorrect={false} hint={t('3 pseudos au plus : ils reçoivent une invitation de collaboration.')} />
      <Check label={t('Afficher aussi le Reel dans le fil')} checked={o.feed} disabled={busy} onChange={v => set({ feed: v })} />
      {canTrial ? <TrialBox o={o} busy={busy} set={set} mainCaption={common.caption} /> : null}
      <Thumb media={image.uri ? undefined : media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy}
        note={image.uri ? t('Image envoyée à part : c’est elle qui sert de couverture.')
          : `${t('Une image de la vidéo, ou une autre image ci-dessous.')}${image.fromDrive ? ` ${t('Image trouvée à côté de la vidéo dans le Drive : utilisée si vous ne choisissez rien.')}` : ''}`}>
        <Row gap={space.md} style={{ alignItems: 'center' }}>
          {image.uri ? <Image source={{ uri: image.uri }} style={{ width: 54, height: 96, borderRadius: 8 }} contentFit="cover" accessibilityLabel={t('Image de couverture choisie')} />
            : <View style={{ width: 54, height: 96, borderRadius: 8, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}><Icon name="upload" size={18} color={c.faint} /></View>}
          <View style={{ flex: 1, gap: 6 }}>
            <Button small title={image.uri ? t('Changer l’image') : t('Choisir une autre image')} disabled={busy} onPress={image.pick} style={{ alignSelf: 'flex-start' }} />
            {image.uri ? <Button small kind="ghost" title={t('Retirer')} disabled={busy} onPress={image.remove} style={{ alignSelf: 'flex-start' }} /> : null}
            <Txt size={12} muted>{t('JPEG ou PNG, 8 Mo au plus. Même image pour tous les comptes Instagram de la publication.')}</Txt>
          </View>
        </Row>
      </Thumb>
    </View>
  )
}

/** Threads : texte (500 caractères au plus ; vide = la légende commune, sinon le titre), qui peut répondre, sujet,
 *  lien joint pour une publication texte, texte alternatif d'une image ou d'un carrousel, partage en story Instagram
 *  (shareScope : permission accordée). */
export function ThreadsPanel({ o, busy, set, common, kind, max = 500, shareScope = true }: { o: ThreadsOpts; busy: boolean; set: (p: Partial<ThreadsOpts>) => void
  common: Common; kind: PostKind; max?: number; shareScope?: boolean }) {
  const { c } = useTheme()
  const sent = threadsText(o, common.caption, common.title)
  return (
    <View style={{ gap: space.sm }}>
      <OwnText label={t('Texte Threads')} value={o.text} common={common.caption || common.title} onChange={v => set({ text: v })} busy={busy}
        max={Math.max(max, 2200)} count={threadsLength} placeholder={t('Le texte de la publication')} />
      {threadsLength(sent) > max ? <Txt small color={c.danger}>{t('Threads accepte {max} caractères au plus (un emoji en compte plusieurs).', { max })}</Txt> : null}
      <Choice label={t('Qui peut répondre')} value={o.reply} disabled={busy} onChange={v => set({ reply: v })}
        options={THREADS_REPLY_CONTROLS.map(v => [v, t(THREADS_REPLY_LABEL[v])] as [ThreadsOpts['reply'], string])} />
      <Field label={t('Sujet (facultatif)')} value={o.topic} editable={!busy} onChangeText={v => set({ topic: v.replace(/^#/, '') })} maxLength={50}
        placeholder={t('Ex. : piano')} autoCapitalize="none" hint={t('Un seul sujet, sans « # », « . » ni « & ».')} />
      {kind === 'text' ? (
        <Field label={t('Lien (facultatif)')} value={o.link} editable={!busy} onChangeText={v => set({ link: v })} placeholder="https://…"
          autoCapitalize="none" autoCorrect={false} keyboardType="url" hint={t('Joint à la publication, avec son aperçu.')} />
      ) : null}
      {kind === 'image' || kind === 'carousel' ? (
        <Field label={t('Texte alternatif (facultatif)')} value={o.alt} editable={!busy} onChangeText={v => set({ alt: v })} maxLength={1000}
          hint={t('Décrit l’image pour les personnes qui ne la voient pas.')} />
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
