// « Nouveau », source Twitch : chaîne, Clips ou Streams ; clips faits par tout le monde en grille de vignettes à cocher
// (un projet par clip, 10 au plus), la barre « n clips choisis · Continuer » étant posée en bas par l'onglet. Règles
// dans core/apps/clip/jobs/clip-twitch.ts ; la connexion des chaînes se fait dans Mes réseaux.
import { useCallback, useState } from 'react'
import { Pressable, ScrollView, StyleSheet, View } from 'react-native'
import { Image } from 'expo-image'
import { useRouter } from 'expo-router'
import { fmtCount, fmtTime } from '../../../../core/apps/clip/jobs/clip.ts'
import { TWITCH_ERROR_LABEL, twitchName } from '../../../../core/socle/twitch.ts'
import {
  TWITCH_CLIPS_FULL, TWITCH_CLIPS_MAX, TWITCH_DEFAULT_PERIOD, TWITCH_PERIODS, canCheckClip, type TwitchClip, type TwitchLaunch, type TwitchPeriod,
} from '../../../../core/apps/clip/jobs/clip-twitch.ts'
import { t } from '../../../../lib/i18n'
import { Avatar, Button, Empty, Icon, Msg, Row, Skeleton, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { twitchClips } from '../../api'
import { ChoiceChip, ChoiceSeg, TOUCH_MIN } from '../parts/Choice'
import { fmtDay } from './twitch-date'
import { TwitchVideos } from './TwitchVideos'
import { usePages } from './usePages'
import type { TwitchHome } from './useTwitchHome'

export function TwitchPanel({ tw, maxMin, blocked, onLaunch, onOpenJob }: {
  tw: TwitchHome; maxMin: number; blocked: boolean; onLaunch(l: TwitchLaunch): void; onOpenJob(id: string): void
}) {
  const router = useRouter()
  const { data, account } = tw
  if (tw.err) return <Msg kind="err">{tw.err}</Msg>
  if (!data) return <Skeleton h={120} />
  if (!account) {
    return (
      <Empty icon="video" title={t('Aucune chaîne Twitch connectée')}
        action={<Button kind="primary" icon="users" title={t('Connecter Twitch')} onPress={() => router.push('/accounts')} />}>
        {t('Connectez votre chaîne dans Mes réseaux pour faire des clips verticaux de ses clips et de vos streams.')}
      </Empty>
    )
  }
  return (
    <View style={{ gap: space.md }} accessibilityLabel={t('Twitch')}>
      <Row gap={space.md}>
        <Avatar src={account.profile_image_url} name={twitchName(account)} size={40} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt size={12} muted>{t('Chaîne')}</Txt>
          <Txt bold numberOfLines={1}>{twitchName(account)}</Txt>
        </View>
        <Button kind="ghost" title={t('Mes réseaux')} onPress={() => router.push('/accounts')} />
      </Row>
      {data.accounts.length > 1 ? (
        <Row gap={space.sm} wrap>
          {data.accounts.map(a => <ChoiceChip key={a.id} label={twitchName(a)} selected={a.id === account.id} onPress={() => tw.choose(a.id)} />)}
        </Row>
      ) : null}
      {account.status !== 'ok' ? <Msg kind="err">{t(TWITCH_ERROR_LABEL.twitch_reconnect)}</Msg> : null}
      <ChoiceSeg label={t('Contenus Twitch')} value={tw.view} options={[['clips', t('Clips')], ['videos', t('Streams')]]} onChange={tw.setView} />
      {tw.view === 'clips'
        ? <ClipsView key={account.id} accountId={account.id} picked={tw.picked} blocked={blocked} onToggle={tw.toggle} onOpenJob={onOpenJob} />
        : <TwitchVideos key={account.id} account={account} maxMin={maxMin} blocked={blocked}
            onLaunch={(video, start, end) => onLaunch({ kind: 'vod', account_id: account.id, video, start, end })} />}
    </View>
  )
}

/** Barre fixe du bas : nombre de clips cochés et « Continuer ». */
export function TwitchBar({ count, blocked, onContinue }: { count: number; blocked: boolean; onContinue(): void }) {
  const { c } = useTheme()
  return (
    <View accessibilityLabel={t('Clips choisis')}
      style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingHorizontal: space.lg, paddingVertical: space.sm,
        borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, backgroundColor: c.surface }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt bold>{count === 0 ? t('Aucun clip choisi') : count === 1 ? t('1 clip choisi') : t('{n} clips choisis', { n: count })}</Txt>
        <Txt size={12} muted numberOfLines={1}>
          {count >= TWITCH_CLIPS_MAX ? t(TWITCH_CLIPS_FULL) : t('Un projet par clip · {max} au plus', { max: TWITCH_CLIPS_MAX })}
        </Txt>
      </View>
      <Button kind="primary" title={t('Continuer')} disabled={!count || blocked} onPress={onContinue} />
    </View>
  )
}

function ClipsView({ accountId, picked, blocked, onToggle, onOpenJob }: {
  accountId: number; picked: TwitchClip[]; blocked: boolean; onToggle(c: TwitchClip): void; onOpenJob(id: string): void
}) {
  const [period, setPeriod] = useState<TwitchPeriod>(TWITCH_DEFAULT_PERIOD)
  return (
    <View style={{ gap: space.md }}>
      <Txt small muted>{t('Faits par tout le monde, du plus vu au moins vu.')}</Txt>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel={t('Période')} style={{ marginHorizontal: -space.lg }}
        contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
        {TWITCH_PERIODS.map(([k, label]) => <ChoiceChip key={k} label={t(label)} selected={period === k} onPress={() => setPeriod(k)} />)}
      </ScrollView>
      <ClipsGrid key={period} accountId={accountId} period={period} picked={picked.map(p => p.id)} blocked={blocked}
        onToggle={onToggle} onOpenJob={onOpenJob} />
    </View>
  )
}

const pairs = <T,>(items: readonly T[]): T[][] => Array.from({ length: Math.ceil(items.length / 2) }, (_, i) => items.slice(i * 2, i * 2 + 2))

function ClipsGrid({ accountId, period, picked, blocked, onToggle, onOpenJob }: {
  accountId: number; period: TwitchPeriod; picked: string[]; blocked: boolean; onToggle(c: TwitchClip): void; onOpenJob(id: string): void
}) {
  const fetch = useCallback((after: string | null) => twitchClips(accountId, period, after), [accountId, period])
  const { page, busy, err, more } = usePages(fetch)
  return (
    <>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!page && !err ? <Skeleton h={140} n={2} /> : null}
      {page && !page.items.length ? <Empty icon="video" title={t('Aucun clip sur cette période')}>{t('Choisissez une période plus longue.')}</Empty> : null}
      {page && page.items.length ? (
        <View style={{ gap: space.md }} accessibilityLabel={t('Clips Twitch')}>
          {pairs(page.items).map(row => (
            <View key={row[0].id} style={{ flexDirection: 'row', gap: space.md }}>
              {row.map(c => (
                <ClipTile key={c.id} clip={c} on={picked.includes(c.id)} can={!blocked && canCheckClip(picked, c.id)}
                  onToggle={() => onToggle(c)} onOpenJob={onOpenJob} />
              ))}
              {row.length === 1 ? <View style={{ flex: 1 }} /> : null}
            </View>
          ))}
        </View>
      ) : null}
      {page?.cursor ? <Button title={busy ? t('Chargement…') : t('Plus de clips')} onPress={more} disabled={busy} /> : null}
    </>
  )
}

function ClipTile({ clip, on, can, onToggle, onOpenJob }: { clip: TwitchClip; on: boolean; can: boolean; onToggle(): void; onOpenJob(id: string): void }) {
  const { c } = useTheme()
  const title = clip.title || t('Clip sans titre')
  const jobId = clip.job_id
  return (
    <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
      <Pressable onPress={onToggle} disabled={!can && !on} accessibilityRole="checkbox" accessibilityLabel={title}
        accessibilityState={{ checked: on, disabled: !can && !on }}
        style={({ pressed }) => ({ gap: 4, opacity: !can && !on ? 0.5 : pressed ? 0.75 : 1 })}>
        <View style={{ aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2,
          borderWidth: 2, borderColor: on ? c.primary : 'transparent' }}>
          {clip.thumbnail_url ? <Image source={{ uri: clip.thumbnail_url }} style={StyleSheet.absoluteFill} contentFit="cover" /> : null}
          <View style={{ position: 'absolute', left: 6, top: 6, width: 26, height: 26, borderRadius: 7, borderWidth: 2,
            borderColor: on ? c.primary : '#fff', backgroundColor: on ? c.primary : 'rgba(0,0,0,0.35)', alignItems: 'center', justifyContent: 'center' }}>
            {on ? <Icon name="check" size={16} color={c.onPrimary} /> : null}
          </View>
          <View style={{ position: 'absolute', right: 4, bottom: 4, backgroundColor: 'rgba(0,0,0,0.75)', borderRadius: 4, paddingHorizontal: 4 }}>
            <Txt size={11} bold color="#fff">{fmtTime(clip.duration)}</Txt>
          </View>
        </View>
        <Txt small bold numberOfLines={2}>{title}</Txt>
        <Txt size={12} muted numberOfLines={1}>{`${t('{n} vues', { n: fmtCount(clip.views) })} · ${fmtDay(clip.created_at)}`}</Txt>
        {clip.creator_name ? <Txt size={12} muted numberOfLines={1}>{t('Clip de {name}', { name: clip.creator_name })}</Txt> : null}
      </Pressable>
      {jobId ? (
        <Pressable onPress={() => onOpenJob(jobId)} accessibilityRole="link"
          style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 4, minHeight: TOUCH_MIN, opacity: pressed ? 0.6 : 1 })}>
          <Icon name="layers" size={13} color={c.primary} />
          <Txt size={12} color={c.primary} numberOfLines={1} style={{ flexShrink: 1 }}>{t('Déjà un projet · ouvrir')}</Txt>
        </Pressable>
      ) : null}
    </View>
  )
}
