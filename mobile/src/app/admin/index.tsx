// Administration de la plateforme (admins de CM), comme cm.chapote.fr/admin : une tuile par rubrique avec son état.
// Les autres personnes n'y arrivent pas (pas de ligne dans Réglages) ; l'API refuse de toute façon (403).
// Re-vérification par le second facteur à la première ouverture (features/admin/stepup.tsx).
import { useRouter } from 'expo-router'
import type { ReactNode } from 'react'
import { Pressable, View } from 'react-native'
import { getAdminDashboard } from '../../lib/api-admin'
import { PLATFORM_LABEL, type Platform } from '../../lib/api'
import { locale, t } from '../../lib/i18n'
import { useSession } from '../../lib/session'
import { isSuperadmin } from '../../lib/api-accounts'
import { openHref } from '../../lib/nav-logic'
import { Button, Empty, Icon, Msg, Row, Screen, Skeleton, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { STORY_STATUSES, STORY_STATUS_LABEL, STORY_STATUS_TONE, storiesActive } from '../../features/admin/logic'
import { Pill, SECTIONS, SectionIcon, StackBar, day, openOnSite, useAdminData, useToneColor } from '../../features/admin/ui'

function Tile({ k, metric, unit, children }: { k: string; metric?: ReactNode; unit?: string; children?: ReactNode }) {
  const { c } = useTheme()
  const router = useRouter()
  const s = SECTIONS.find(x => x.key === k)
  if (!s) return null
  return (
    <Pressable onPress={() => (s.web ? openOnSite(s.to) : openHref(router, s.to, false))} accessibilityRole="button" accessibilityLabel={t(s.label)}
      style={({ pressed }) => ({ backgroundColor: c.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: c.border, padding: space.lg,
        gap: space.sm, opacity: pressed ? 0.75 : 1 })}>
      <Row gap={space.md}>
        <SectionIcon icon={s.icon} color={s.color} />
        <Txt bold style={{ flex: 1 }} numberOfLines={2}>{t(s.label)}</Txt>
        <Icon name={s.web ? 'external' : 'right'} size={16} color={c.muted} />
      </Row>
      {metric != null ? (
        <Row gap={6} style={{ alignItems: 'baseline' }}>
          <Txt size={28} bold>{metric}</Txt>{unit ? <Txt small muted>{unit}</Txt> : null}
        </Row>
      ) : null}
      {children}
    </Pressable>
  )
}

export default function AdminHome() {
  const { me } = useSession()
  const router = useRouter()
  const tone = useToneColor()
  const { data: d, err, reload, refresh, refreshing } = useAdminData(getAdminDashboard)
  if (!isSuperadmin(me)) return <Screen><Empty title={t('Page introuvable')} icon="shield">{t('Réservé aux admins de CM.')}</Empty></Screen>
  const n = d?.notifications
  const ch = d?.changelog
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Txt muted small>{t('Réglages de la plateforme : ils valent pour tous les utilisateurs de Chapote CM.')}</Txt>
      <Row>
        <Button flex small icon="plus" title={t('User story')} kind="primary" onPress={() => router.push('/admin/story/new' as never)} />
        <Button flex small icon="plus" title={t('Nouveauté')} onPress={() => router.push('/admin/news?new=1' as never)} />
      </Row>
      {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={reload} /></> : null}
      {!d && !err ? <Skeleton h={120} n={5} /> : null}
      {d && n && ch ? (
        <View style={{ gap: space.md }}>
          <Tile k="stories" metric={storiesActive(d.stories)} unit={t('à faire')}>
            <StackBar parts={STORY_STATUSES.map(s => ({ value: d.stories[s] || 0, color: tone(STORY_STATUS_TONE[s]) }))} />
            <Row wrap gap={10}>
              {STORY_STATUSES.filter(s => d.stories[s]).map(s => (
                <Row key={s} gap={4}><View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: tone(STORY_STATUS_TONE[s]) }} />
                  <Txt size={12} muted>{t(STORY_STATUS_LABEL[s])} <Txt size={12} bold>{d.stories[s]}</Txt></Txt></Row>
              ))}
            </Row>
          </Tile>
          <Tile k="news" metric={ch.published} unit={ch.published > 1 ? t('publiées') : t('publiée')}>
            <Row wrap gap={6}>
              {ch.last ? <Txt small muted>{t('Dernière le {date}', { date: day(ch.last, locale()) })}</Txt> : null}
              {ch.drafts > 0 ? <Pill tone="muted" dot>{ch.drafts > 1 ? t('{n} brouillons', { n: ch.drafts }) : t('1 brouillon')}</Pill> : null}
            </Row>
          </Tile>
          <Tile k="users" metric={d.users?.total} unit={d.users ? t('membres') : undefined}>
            {d.users ? (
              <Row wrap gap={6}>
                {d.users.waitlist > 0 ? <Pill tone="warn" dot>{t('{n} en liste d’attente', { n: d.users.waitlist })}</Pill> : null}
                {d.users.overrides > 0 ? <Pill tone="info">{d.users.overrides > 1 ? t('{n} exceptions', { n: d.users.overrides }) : t('1 exception')}</Pill> : null}
                {!d.users.waitlist && !d.users.overrides ? <Txt small muted>{t('Aucune exception')}</Txt> : null}
              </Row>
            ) : null}
          </Tile>
          <Tile k="diffusion">
            {d.diffusion?.manual.length
              ? <Pill tone="warn" dot>{t('À la main : {platforms}', { platforms: d.diffusion.manual.map(p => PLATFORM_LABEL[p as Platform] || p).join(', ') })}</Pill>
              : <Txt small muted>{t('Publication programmée partout')}</Txt>}
          </Tile>
          <Tile k="notifications" metric={n.types} unit={t('types')}>
            {n.overridden
              ? <Pill tone="warn" dot>{n.overridden > 1 ? t('{n} niveaux modifiés', { n: n.overridden }) : t('1 niveau modifié')}</Pill>
              : <Txt small muted>{t('Tous au niveau du catalogue')}</Txt>}
          </Tile>
          <Tile k="legal">
            {d.legal.map(l => (
              <Row key={l.kind} style={{ justifyContent: 'space-between' }}>
                <Txt small style={{ flex: 1 }} numberOfLines={1}>{l.title}</Txt>
                <Row gap={4}>
                  {l.current ? <Pill tone="ok">{t('v{n}', { n: l.current })}</Pill> : <Pill tone="muted">{t('Origine')}</Pill>}
                  {l.upcoming ? <Pill tone="info">{t('v{n} à venir', { n: l.upcoming })}</Pill> : null}
                  {l.draft ? <Pill tone="warn" dot>{t('Brouillon')}</Pill> : null}
                </Row>
              </Row>
            ))}
          </Tile>
          <Tile k="rgpd"><Txt small muted>{t('Effacer tout ce que Chapote garde sur un compte réseau (demande à rgpd@chapote.fr).')}</Txt></Tile>
          <Tile k="proto-cut"><Txt small muted>{t('Prototype : une vidéo longue devient des clips verticaux sous-titrés (Whisper, Claude, rendu 9:16).')}</Txt></Tile>
        </View>
      ) : null}
    </Screen>
  )
}
