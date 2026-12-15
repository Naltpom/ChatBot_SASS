// « Nouveau », Twitch → Streams : streams, temps forts et vidéos importées de la chaîne, état de leur copie sur le
// serveur et échéance d'effacement, puis passage à découper.
import { useCallback, useState } from 'react'
import { StyleSheet, View } from 'react-native'
import { Image } from 'expo-image'
import {
  TWITCH_TYPE_LABEL, checkPassage, copyView, defaultPassage, expiryLine, fmtClock, videoExpiry, videoUsable, type TwitchVideo,
} from '../../../../core/apps/clip/jobs/clip-twitch.ts'
import type { TwitchAccount } from '../../../../core/socle/twitch.ts'
import { t } from '../../../../lib/i18n'
import { Button, Divider, Empty, Field, Msg, Row, Skeleton, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { Pill, useToneColor } from '../../../../ui/pill'
import { twitchVideos } from '../../api'
import { fmtDay } from './twitch-date'
import { usePages } from './usePages'

export function TwitchVideos({ account, maxMin, blocked, onLaunch }: {
  account: TwitchAccount; maxMin: number; blocked: boolean; onLaunch(v: TwitchVideo, start: number, end: number): void
}) {
  const fetch = useCallback((after: string | null) => twitchVideos(account.id, after), [account.id])
  const { page, busy, err, more } = usePages(fetch)
  const [open, setOpen] = useState<string | null>(null)
  return (
    <View style={{ gap: space.md }}>
      <Txt small muted>{t('Streams, temps forts et vidéos importées. Un stream est effacé par Twitch après 7 jours (60 pour une chaîne partenaire) : le serveur en garde une copie si la récupération est allumée dans Réglages.')}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!page && !err ? <Skeleton h={96} n={3} /> : null}
      {page && !page.items.length ? <Empty icon="video" title={t('Aucun stream sur cette chaîne')} /> : null}
      {page && page.items.length ? (
        <View style={{ gap: space.md }} accessibilityLabel={t('Streams Twitch')}>
          {page.items.map((v, i) => (
            <View key={v.id} style={{ gap: space.md }}>
              {i > 0 ? <Divider /> : null}
              <VideoRow v={v} broadcasterType={account.broadcaster_type} open={open === v.id} maxMin={maxMin} blocked={blocked}
                onToggle={() => setOpen(o => (o === v.id ? null : v.id))} onLaunch={(s, e) => onLaunch(v, s, e)} />
            </View>
          ))}
        </View>
      ) : null}
      {page?.cursor ? <Button title={busy ? t('Chargement…') : t('Plus de streams')} onPress={more} disabled={busy} /> : null}
    </View>
  )
}

function VideoRow({ v, broadcasterType, open, maxMin, blocked, onToggle, onLaunch }: {
  v: TwitchVideo; broadcasterType: string; open: boolean; maxMin: number; blocked: boolean; onToggle(): void; onLaunch(start: number, end: number): void
}) {
  const { c } = useTheme()
  const cv = copyView(v.copy)
  const exp = v.copy.state === 'ready' ? null : expiryLine(videoExpiry(v, broadcasterType))
  const usable = videoUsable(v)
  const tone = useToneColor()
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: 'row', gap: space.md }}>
        <View style={{ width: 112, aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
          {v.thumbnail_url ? <Image source={{ uri: v.thumbnail_url }} style={StyleSheet.absoluteFill} contentFit="cover" /> : null}
          <View style={{ position: 'absolute', right: 4, bottom: 4, backgroundColor: 'rgba(0,0,0,0.75)', borderRadius: 4, paddingHorizontal: 4 }}>
            <Txt size={11} bold color="#fff">{fmtClock(v.duration)}</Txt>
          </View>
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
          <Txt small bold numberOfLines={2}>{v.title || t('Stream sans titre')}</Txt>
          <Txt size={12} muted numberOfLines={1}>{`${t(TWITCH_TYPE_LABEL[v.type] ?? TWITCH_TYPE_LABEL.archive)} · ${fmtDay(v.created_at)}`}</Txt>
          {v.live ? <Pill tone="danger" dot>{t('En direct')}</Pill> : <Txt size={12} color={tone(cv.tone)}>{t(cv.text, cv.vars)}</Txt>}
          {exp ? <Txt size={12} color={tone(exp.tone)}>{t(exp.text, exp.vars)}</Txt> : null}
          {cv.note ? <Txt size={12} muted>{cv.note}</Txt> : null}
          {v.has_job ? <Txt size={12} muted>{t('Déjà un projet sur ce stream')}</Txt> : null}
        </View>
      </View>
      <Button icon="clock" title={t('Choisir un passage')} disabled={!usable.ok} onPress={onToggle} style={{ alignSelf: 'flex-start' }} />
      {!usable.ok ? <Txt size={12} muted>{t(usable.reason)}</Txt> : null}
      {open && usable.ok ? <PassageForm video={v} maxMin={maxMin} blocked={blocked} onNext={onLaunch} /> : null}
    </View>
  )
}

function PassageForm({ video, maxMin, blocked, onNext }: { video: TwitchVideo; maxMin: number; blocked: boolean; onNext(start: number, end: number): void }) {
  const { c } = useTheme()
  const [value, setValue] = useState(() => defaultPassage(video.duration, maxMin))
  const check = checkPassage(value, { maxMin, duration: video.duration })
  return (
    <View style={{ gap: space.sm }} accessibilityLabel={t('Passage du stream')}>
      <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
        <Field label={t('Début')} value={value.start} onChangeText={start => setValue(p => ({ ...p, start }))} placeholder="m:ss"
          keyboardType="numbers-and-punctuation" autoCorrect={false} autoCapitalize="none" style={{ flex: 1 }} />
        <Field label={t('Fin')} value={value.end} onChangeText={end => setValue(p => ({ ...p, end }))} placeholder="m:ss"
          keyboardType="numbers-and-punctuation" autoCorrect={false} autoCapitalize="none" style={{ flex: 1 }} />
      </Row>
      {!check.ok ? <Txt small color={c.danger}>{t(check.text, check.vars)}</Txt> : null}
      <Txt size={12} muted>{t('m:ss ou h:mm:ss · {max} min au plus · stream de {duration}', { max: maxMin, duration: fmtClock(video.duration) })}</Txt>
      <Button kind="primary" title={t('Continuer')} disabled={!check.ok || blocked} onPress={() => { if (check.ok) onNext(check.start, check.end) }} />
    </View>
  )
}
