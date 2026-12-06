// Dépenses de Claude : total par modèle et par outil, 30 derniers jours, par personne, et les projets qui ont coûté.
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import { MODEL_LABEL, fmtUsd, type CostUser, type Costs } from '../../../core/clip.ts'
import { costUserLabel } from '../../../core/clip-access.ts'
import { t } from '../../../lib/i18n'
import { Card, H2, Icon, Msg, Row, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { clipError, getCosts } from '../api'
import { CostCard } from '../parts/CostCard'

/** `reload` : changé par l'onglet quand on le tire pour actualiser. */
export function CostsSection({ onOpenJob, reload }: { onOpenJob(id: string): void; reload: number }) {
  const { c } = useTheme()
  const [costs, setCosts] = useState<Costs | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    let live = true
    getCosts().then(r => { if (live) { setCosts(r); setErr('') } }).catch(e => { if (live) setErr(clipError(e)) })
    return () => { live = false }
  }, [reload])

  const days = costs ? Object.entries(costs.days).sort(([a], [b]) => a.localeCompare(b)) : []
  const max = Math.max(0.000001, ...days.map(([, v]) => v))
  return (
    <Card style={{ gap: space.md }}>
      <H2>{t('Dépenses IA (API Anthropic)')}</H2>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!costs && !err ? <Skeleton h={96} /> : null}
      {costs && !costs.total.calls ? <Txt small muted>{t('Aucun appel à Claude pour l’instant.')}</Txt> : null}
      {costs && costs.total.calls ? (
        <>
          <CostCard costs={costs.total} title={t('Total')} />
          {days.length > 1 ? (
            <View accessible accessibilityLabel={t('Dépenses des 30 derniers jours')}
              accessibilityValue={{ text: days.map(([d, v]) => `${d} : ${fmtUsd(v)}`).join(', ') }}
              style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 3, height: 56, padding: 4, borderRadius: radius.md, backgroundColor: c.surface2 }}>
              {days.map(([d, v]) => (
                <View key={d} style={{ flex: 1, minWidth: 3, height: `${Math.max(4, (v / max) * 100)}%`, borderTopLeftRadius: 3, borderTopRightRadius: 3,
                  backgroundColor: c.primary }} />
              ))}
            </View>
          ) : null}
          {costs.users.length > 0 ? <UsersList users={costs.users} /> : null}
          {costs.jobs.length > 0 ? (
            <View accessibilityRole="list" style={{ gap: 2 }}>
              {costs.jobs.map(j => (
                <Pressable key={j.id} onPress={() => onOpenJob(j.id)} accessibilityRole="link"
                  accessibilityLabel={`${j.title || j.id}, ${fmtUsd(j.usd)}`}
                  style={({ pressed }) => ({ minHeight: 44, justifyContent: 'center', paddingHorizontal: 4, borderRadius: radius.sm,
                    backgroundColor: pressed ? c.surface2 : 'transparent' })}>
                  <Row gap={space.sm}>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Txt small numberOfLines={1} color={c.primary}>{j.title || j.id}</Txt>
                      <Txt size={12} muted numberOfLines={1}>{Object.keys(j.by_model).map(m => MODEL_LABEL[m] || m).join(', ')}</Txt>
                    </View>
                    <Txt small bold style={{ fontVariant: ['tabular-nums'] }}>{fmtUsd(j.usd)}</Txt>
                    <Icon name="right" size={16} color={c.muted} />
                  </Row>
                </Pressable>
              ))}
            </View>
          ) : null}
          <Txt size={12} muted>{t('Estimation aux prix publics de l’API (entrée, sortie, cache) ; la facture Anthropic fait foi.')}</Txt>
        </>
      ) : null}
    </Card>
  )
}

function UsersList({ users }: { users: CostUser[] }) {
  return (
    <View style={{ gap: 2 }}>
      <Txt small bold>{t('Par personne')}</Txt>
      <View accessibilityRole="list" style={{ gap: 2 }}>
        {users.map(u => {
          const l = costUserLabel(u)
          const name = 'name' in l ? l.name : t(l.text, l.vars)
          const calls = u.calls > 1 ? t('{n} appels', { n: u.calls }) : t('{n} appel', { n: u.calls })
          return (
            <View key={u.user_id ?? 'aucune'} accessible accessibilityLabel={`${name}, ${calls}, ${fmtUsd(u.usd)}`}
              style={{ minHeight: 44, justifyContent: 'center', paddingHorizontal: 4 }}>
              <Row gap={space.sm}>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Txt small numberOfLines={1}>{name}</Txt>
                  <Txt size={12} muted numberOfLines={1}>{calls}</Txt>
                </View>
                <Txt small bold style={{ fontVariant: ['tabular-nums'] }}>{fmtUsd(u.usd)}</Txt>
              </Row>
            </View>
          )
        })}
      </View>
    </View>
  )
}
