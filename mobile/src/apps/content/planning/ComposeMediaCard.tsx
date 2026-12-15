// Nouvelle publication, étape 1 : carte du média (vidéo du téléphone ou de la bibliothèque, image, son, éléments du
// carrousel, story, document PDF), boutons pour le choisir et aide sur les formats acceptés.
import { Image } from 'expo-image'
import { useVideoPlayer, VideoView } from 'expo-video'
import { useEffect, useRef, useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { getHideUnavailableKinds, saveHideUnavailableKinds, type Account, type Asset, type Config, type PostKind } from '../../../lib/api'
import { fmtDuration, fmtSize } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { hidePrefMemory } from '../../../core/apps/content/composer/post-kinds-prefs.ts'
import { Button, Icon, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { kindCards } from './compose'
import { DOCUMENT_MAX_BYTES, isVideoFile } from './compose-files'
import type { PickedVideo } from './compose-pickers'
import { KindChoice } from './KindChoice'
import { KindInfoSheet } from './KindInfoSheet'
import { apiUrl } from './media'
import { isThreadsTextKind } from './threads-kind'

function LocalPreview({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, p => { p.muted = true })
  return <VideoView player={player} nativeControls contentFit="contain" accessibilityLabel={t('Aperçu de la vidéo')}
    style={{ width: '100%', height: 320, borderRadius: radius.md, backgroundColor: '#000' }} />
}

/** Story (photo ou vidéo, avec son aperçu) ou document PDF choisi. */
function AttachmentPreview({ file, story }: { file: PickedVideo; story: boolean }) {
  const { c } = useTheme()
  const video = isVideoFile(file)
  const facts = [file.size ? fmtSize(file.size) : t('taille inconnue'), ...(video ? [fmtDuration(file.duration)] : [])].join(' · ')
  if (!story) return (
    <Row gap={space.md}>
      <View style={{ width: 56, height: 56, borderRadius: radius.sm, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
        <Icon name="file" size={24} color={c.muted} />
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
        <Txt bold numberOfLines={2}>{file.name}</Txt>
        <Txt size={12} muted>{facts}</Txt>
      </View>
    </Row>
  )
  return (
    <>
      <Txt bold numberOfLines={1}>{file.name}</Txt>
      <Txt size={12} muted>{facts}</Txt>
      {video ? <LocalPreview key={file.uri} uri={file.uri} />
        : <Image source={{ uri: file.uri }} style={{ width: '100%', height: 320, borderRadius: radius.md, backgroundColor: c.surface2 }} contentFit="contain" accessibilityLabel={t('Photo choisie')} />}
    </>
  )
}

const hidePref = hidePrefMemory()

/** Types indisponibles masqués (préférence du compte, commune au site et à l'app) : appliqués tout de suite,
 *  enregistrés en arrière-plan. */
function useHideUnavailableKinds(): [boolean, () => void] {
  const user = useSession().me?.id ?? 0
  const [hide, setHide] = useState(() => hidePref.initial(user))
  const touched = useRef(false)
  useEffect(() => {
    let alive = true
    getHideUnavailableKinds()
      .then(h => { const read = alive ? hidePref.read(user, h, touched.current) : null; if (read !== null) setHide(read) })
      // Lecture impossible : le dernier choix connu reste affiché.
      .catch(() => {})
    return () => { alive = false }
  }, [user])
  const toggle = () => {
    touched.current = true
    const next = !hide
    setHide(hidePref.choose(user, next))
    // Enregistrement raté : le choix reste appliqué ici, la prochaine lecture redonne celui du serveur.
    saveHideUnavailableKinds(next).catch(() => {})
  }
  return [hide, toggle]
}

export function ComposeMediaCard({
  kinds, ready, onKind, kind, accounts, video, asset, image, sound, items, attachment, minItems, maxItems, hasMedia, busy, libraryEnabled, config, org, headers,
  onPickVideo, onPickImage, onPickSound, onPickItems, onPickAttachment, onLibrary, onRemoveItem,
}: {
  /** Natures que la personne peut choisir (offeredKinds) ; les autres natures de la grille sont grisées. */
  kinds: PostKind[]
  /** Comptes chargés ; avant, aucune carte n'est grisée ni masquée. */
  ready: boolean
  onKind: (k: PostKind) => void
  kind: PostKind
  /** Comptes de la personne : motif d'un type grisé, et liste de la fenêtre (i) d'un type. */
  accounts: Account[]
  video: PickedVideo | null
  asset: Asset | null
  image: PickedVideo | null
  sound: PickedVideo | null
  items: PickedVideo[]
  /** Fichier d'une story ou d'un document. */
  attachment: PickedVideo | null
  minItems: number
  maxItems: number
  /** Le média est choisi (toujours vrai pour un texte). */
  hasMedia: boolean
  busy: boolean
  /** Bibliothèque proposée (robot du Drive actif). */
  libraryEnabled: boolean
  config: Config | null
  org: number | null
  headers: Record<string, string> | null
  onPickVideo: () => void
  onPickImage: () => void
  onPickSound: () => void
  onPickItems: () => void
  /** Choisir le fichier d'une story ou d'un document. */
  onPickAttachment: () => void
  onLibrary: () => void
  onRemoveItem: (index: number) => void
}) {
  const { c } = useTheme()
  const [infoKind, setInfoKind] = useState<PostKind>(kind)
  const [infoOpen, setInfoOpen] = useState(false)
  const [hideOff, toggleHideOff] = useHideUnavailableKinds()
  const offered = ready ? kinds : null
  const all = kindCards(config, accounts, offered, false, kind)
  const cards = hideOff ? kindCards(config, accounts, offered, true, kind) : all
  const textOnly = kind === 'text' || isThreadsTextKind(kind)
  const maxUpload = config ? fmtSize(config.max_upload_bytes) : t('1 Go')
  const pickers = kind === 'story' ? (
    <Button icon="upload" title={attachment ? t('Autre fichier') : t('Choisir une photo ou une vidéo')} disabled={busy} onPress={onPickAttachment} />
  ) : kind === 'document' ? (
    <Button icon="upload" title={attachment ? t('Autre document') : t('Choisir un document PDF')} disabled={busy} onPress={onPickAttachment} />
  ) : kind === 'audio' ? (
    <Button icon="mic" title={sound ? t('Autre son') : t('Choisir un son')} disabled={busy} onPress={onPickSound} />
  ) : kind === 'image' ? (
    <Button icon="upload" title={image ? t('Autre image') : t('Choisir une image')} disabled={busy} onPress={onPickImage} />
  ) : kind === 'carousel' ? (
    items.length < maxItems ? <Button icon="plus" title={items.length ? t('Ajouter des fichiers') : t('Choisir les images ou vidéos')} disabled={busy} onPress={onPickItems} /> : null
  ) : textOnly ? null : (
    <Row gap={space.sm}>
      {libraryEnabled ? <Button icon="layers" title={t('Bibliothèque')} disabled={busy} onPress={onLibrary} style={{ flex: 1 }} /> : null}
      <Button icon="upload" title={video ? t('Autre fichier') : t('Fichier')} disabled={busy} onPress={onPickVideo} style={{ flex: 1 }} />
    </Row>
  )
  const mediaHint = kind === 'story' ? t('Story (Instagram, Facebook) : une photo ou une vidéo de 3 à 60 s, verticale de préférence. Visible 24 h, sans légende ni sticker.')
    : kind === 'document' ? t('Un PDF de {max} et 300 pages au plus, publié sur LinkedIn. Le titre de la publication devient le titre du document.', { max: fmtSize(DOCUMENT_MAX_BYTES) })
    : kind === 'audio' ? t('MP3 ou M4A, gardé tel quel : un épisode de podcast, {max} au plus.', { max: maxUpload })
    : kind === 'image' ? t('JPEG ou PNG, 8 Mo au plus (10 Mo pour une Page Facebook). Threads et Pages Facebook.')
    : kind === 'carousel' ? t('De {min} à {max} images ou vidéos, dans l’ordre choisi. Threads seulement.', { min: minItems, max: maxItems })
    : kind === 'text' ? t('Publication texte, sans image ni vidéo : Threads et Pages Facebook. Écrivez-la ci-dessous.')
    : isThreadsTextKind(kind) ? t('Sans image ni vidéo, Threads seulement : saisie ci-dessous.')
    : t('MP4 ou MOV, vertical ou horizontal, {max} au plus', { max: maxUpload })

  return (
    <>
      {all.length > 1 ? (
        <KindChoice label={t('Type de publication')} cards={cards} value={kind} disabled={busy} onChange={onKind}
          hidden={all.some(c => c.off) ? hideOff : null} onToggleHidden={toggleHideOff}
          onInfo={k => { setInfoKind(k); setInfoOpen(true) }} />
      ) : null}
      <KindInfoSheet visible={infoOpen} kind={infoKind} config={config} accounts={accounts} onClose={() => setInfoOpen(false)} />
      <View style={{ backgroundColor: c.surface, borderRadius: radius.lg, padding: space.lg, gap: space.md, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
        {kind === 'story' || kind === 'document' ? (attachment ? <AttachmentPreview file={attachment} story={kind === 'story'} /> : null)
        : kind === 'audio' ? (sound ? (
          <Row gap={space.md}>
            <View style={{ width: 56, height: 56, borderRadius: radius.sm, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
              <Icon name="mic" size={24} color={c.muted} />
            </View>
            <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
              <Txt bold numberOfLines={2}>{sound.name}</Txt>
              <Txt size={12} muted>{sound.size ? fmtSize(sound.size) : t('taille inconnue')}</Txt>
            </View>
          </Row>
        ) : null) : kind === 'image' ? (image ? (
          <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
            <Image source={{ uri: image.uri }} style={{ width: 96, height: 128, borderRadius: radius.sm, backgroundColor: c.surface2 }} contentFit="cover" accessibilityLabel={t('Image choisie')} />
            <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
              <Txt bold numberOfLines={2}>{image.name}</Txt>
              <Txt size={12} muted>{image.size ? fmtSize(image.size) : t('taille inconnue')}</Txt>
            </View>
          </Row>
        ) : null) : kind === 'carousel' ? (items.length ? (
          <View style={{ gap: space.sm }}>
            <Txt small bold>{t('{n} / {max} éléments', { n: items.length, max: maxItems })}</Txt>
            {items.map((it, i) => (
              <Row key={`${it.uri}-${i}`} gap={space.sm}>
                {(it.mime || '').startsWith('video/')
                  ? <View style={{ width: 40, height: 52, borderRadius: 6, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}><Icon name="video" size={18} color={c.faint} /></View>
                  : <Image source={{ uri: it.uri }} style={{ width: 40, height: 52, borderRadius: 6, backgroundColor: c.surface2 }} contentFit="cover" accessible={false} />}
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Txt small bold numberOfLines={1}>{i + 1}. {it.name}</Txt>
                  <Txt size={12} muted>{it.size ? fmtSize(it.size) : t('taille inconnue')}{it.duration ? ` · ${fmtDuration(it.duration)}` : ''}</Txt>
                </View>
                <Pressable onPress={() => onRemoveItem(i)} disabled={busy} accessibilityRole="button"
                  accessibilityLabel={t('Retirer {name}', { name: it.name })} style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}>
                  <Icon name="close" size={18} color={c.muted} />
                </Pressable>
              </Row>
            ))}
          </View>
        ) : null) : textOnly ? null : asset ? (
          <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
            <View style={{ width: 72, height: 104, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden' }}>
              {asset.thumbnail && headers ? <Image source={{ uri: apiUrl(asset.thumbnail, org), headers }} style={{ width: 72, height: 104 }} contentFit="cover" /> : null}
            </View>
            <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
              <Txt bold numberOfLines={2}>{asset.name}</Txt>
              <Txt small muted>{fmtDuration(asset.duration_sec)}{asset.size ? ` · ${fmtSize(asset.size)}` : ''}</Txt>
              <Txt small muted numberOfLines={1}>{asset.source_name}{asset.folder ? ` / ${asset.folder}` : ''}</Txt>
            </View>
          </Row>
        ) : video ? (
          <>
            <Txt bold numberOfLines={1}>{video.name}</Txt>
            <Txt size={12} muted>{video.size ? fmtSize(video.size) : t('taille inconnue')} · {fmtDuration(video.duration)}</Txt>
            <LocalPreview key={video.uri} uri={video.uri} />
          </>
        ) : null}
        {pickers}
        {!hasMedia || textOnly || kind === 'carousel' ? <Txt size={12} muted center>{mediaHint}</Txt> : null}
      </View>
    </>
  )
}
