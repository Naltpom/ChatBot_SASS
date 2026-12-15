// Nouvelle publication, étape 2 : comptes choisis, jour et heure (communs ou par compte), et ce qui est déjà prévu
// ce jour-là sur ces comptes.
import { Pressable, StyleSheet, View } from 'react-native'
import { PLATFORM_LABEL, type Account, type PostKind } from '../../../lib/api'
import { locale, t } from '../../../lib/i18n'
import type { Opts } from '../../../lib/platforms'
import { composerUi } from '../../../lib/platforms-ui'
import { Avatar, Button, Empty, Icon, Loading, Row, Seg, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { accKey, type Nearby } from './compose'
import { DateParts } from './DateParts'
import { Check } from '../../../ui/choices'
import { Section } from './ui'

/** Ce qui est choisi pour un compte, en quelques mots (registre : lib/platforms-ui.tsx, summary). */
const summaryOf = (a: Account, o: Opts | undefined, kind: PostKind): string => (o ? composerUi(a.platform).summary(o, kind) : PLATFORM_LABEL[a.platform])

export function ComposeTargetsStep({
  loading, noAccount, chosen, opts, kind, title, busy, when, onWhen, at, onAt, sameTime, onSameTime, times, onTime, timeOf,
  showNearby, nearby, close, onPick, onRemove, onConnect,
}: {
  /** Comptes en cours de chargement (première lecture). */
  loading: boolean
  /** Aucun compte connecté. */
  noAccount: boolean
  chosen: Account[]
  opts: Record<string, Opts>
  kind: PostKind
  title: string
  busy: boolean
  when: 'now' | 'at'
  onWhen: (v: 'now' | 'at') => void
  at: Date
  onAt: (d: Date) => void
  sameTime: boolean
  onSameTime: (v: boolean) => void
  times: Record<string, Date>
  onTime: (key: string, d: Date) => void
  timeOf: (key: string) => Date
  showNearby: boolean
  nearby: Record<string, Nearby[]>
  /** Noms des comptes où une autre vidéo part à moins d'une heure. */
  close: string[]
  onPick: () => void
  onRemove: (key: string) => void
  onConnect: () => void
}) {
  const { c } = useTheme()
  const n = chosen.length
  return (
    <>
      {loading ? <Loading /> : null}
      {noAccount ? (
        <Empty title={t('Connectez un compte pour publier')} icon="plus"
          action={<Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={onConnect} />}>
          {t('Une publication part sur un ou plusieurs comptes TikTok, YouTube, Instagram, Threads ou Pages Facebook. Connectez-en un, puis revenez ici.')}
        </Empty>
      ) : null}
      <Section title={n ? t('Comptes · {n}', { n }) : t('Comptes')} aside={n ? <Button small kind="ghost" title={t('Modifier')} disabled={busy} onPress={onPick} /> : undefined}>
        {!n ? <Button kind="secondary" icon="plus" title={t('Choisir les comptes')} onPress={onPick} /> : null}
        {chosen.map(a => {
          const k = accKey(a)
          return (
            <Row key={k} gap={space.md} style={{ borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.sm }}>
              <Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={36} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt bold numberOfLines={1}>{a.name || PLATFORM_LABEL[a.platform]}</Txt>
                <Txt small muted numberOfLines={1}>{summaryOf(a, opts[k], kind)}</Txt>
              </View>
              <Pressable onPress={() => onRemove(k)} disabled={busy} accessibilityRole="button" accessibilityLabel={t('Retirer {name}', { name: a.name || PLATFORM_LABEL[a.platform] })}
                style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}>
                <Icon name="close" size={18} color={c.muted} />
              </Pressable>
            </Row>
          )
        })}
      </Section>

      <Section title={t('Quand')}>
        <Seg label={t('Quand')} value={when} onChange={v => !busy && onWhen(v)} options={[['at', t('Planifier')], ['now', t('Tout de suite')]]} />
        {when === 'at' ? (
          <>
            {sameTime ? <DateParts value={at} onChange={onAt} disabled={busy} /> : null}
            {n > 1 ? <Check label={t('Même jour et heure pour tous les comptes')} checked={sameTime} onChange={onSameTime} disabled={busy} /> : null}
            {!sameTime ? chosen.map(a => (
              <DateParts key={accKey(a)} label={`${a.name || ''} (${PLATFORM_LABEL[a.platform]})`} value={times[accKey(a)] || at} disabled={busy}
                onChange={d => onTime(accKey(a), d)} />
            )) : null}
          </>
        ) : <Txt small muted>{t('La publication part dès que la vidéo est envoyée.')}</Txt>}
      </Section>

      {showNearby ? (
        <Section title={t('Déjà prévu ce jour-là')}>
          {close.length ? (
            <Txt small color={c.warn}>{t('À moins d’1 h d’une autre vidéo sur {accounts} : les réseaux montrent moins deux vidéos trop proches.', { accounts: close.join(', ') })}</Txt>
          ) : null}
          {chosen.map(a => {
            const k = accKey(a), list = nearby[k] || [], mine = timeOf(k)
            return (
              <View key={k} style={{ gap: 4, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.sm }}>
                <Row gap={6}><Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={20} /><Txt small bold numberOfLines={1} style={{ flex: 1 }}>{a.name || PLATFORM_LABEL[a.platform]}</Txt></Row>
                {[...list.map(x => ({ at: x.at, title: x.title, warn: x.minutes < 60, me: false })), { at: mine, title: title.trim() || t('Cette vidéo'), warn: false, me: true }]
                  .sort((x, y) => x.at.getTime() - y.at.getTime())
                  .map((x, i) => (
                    <Row key={i} gap={space.sm}>
                      <Txt small bold color={x.me ? c.primary : x.warn ? c.warn : c.muted} style={{ width: 48 }}>
                        {x.at.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })}
                      </Txt>
                      <Txt small numberOfLines={1} style={{ flex: 1 }} color={x.me ? c.primary : c.text}>{x.me ? t('{title} (celle-ci)', { title: x.title }) : x.title === 'Sans titre' ? t('Sans titre') : x.title}</Txt>
                    </Row>
                  ))}
                {!list.length ? <Txt size={12} muted>{t('Rien d’autre ce jour-là.')}</Txt> : null}
              </View>
            )
          })}
        </Section>
      ) : null}
    </>
  )
}
