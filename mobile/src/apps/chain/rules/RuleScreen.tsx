// Une automatisation : état, interrupteur et journal de ses exécutions, des plus récentes aux plus anciennes. Relue à
// chaque retour sur l'écran (éditeur, site).
import { Stack, useFocusEffect, useRouter } from 'expo-router'
import { useCallback, useRef, useState } from 'react'
import { View } from 'react-native'
import { getChainCatalog, getChainRule, getChainRuleRuns, reactivateChainRule, setChainRuleEnabled } from '../api'
import { fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { Button, Card, Empty, H2, Msg, Row, Screen, Skeleton, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { Pill, SwitchRow } from '../../../ui/pill'
import { RUNS_PAGE, failureReason, ruleCard, runStatusLabel, type Catalog, type Rule, type Run } from '../../../core/apps/chain/rules/chain.ts'
import { runTone, RunSheet } from './RunSheet'

function RunRow({ run, catalog, onOpen }: { run: Run; catalog: Catalog; onOpen: () => void }) {
  const { c } = useTheme()
  const status = runStatusLabel(run.status, run.reason_code, t)
  const reason = failureReason(run.status, run.error ?? run.reason_code, catalog, t)
  const date = fmtDateTime(run.started_at)
  return (
    <Card onPress={onOpen} accessibilityLabel={`${status}. ${date}`} style={{ gap: space.xs }}>
      <Row gap={space.sm}>
        <Pill tone={runTone(run.status)} dot>{status}</Pill>
        <Txt small muted style={{ flex: 1, minWidth: 0 }} numberOfLines={1}>{date}</Txt>
        <Txt size={12} muted>{t('Version {v}', { v: run.rule_version })}</Txt>
      </Row>
      {run.status === 'waiting' && run.resume_at ? <Txt size={12} muted>{t('Reprise prévue : {date}', { date: fmtDateTime(run.resume_at) })}</Txt> : null}
      {reason ? <Txt size={12} color={c.danger} numberOfLines={2}>{reason}</Txt> : null}
    </Card>
  )
}

export function RuleScreen({ id }: { id: number }) {
  const router = useRouter()
  const { c } = useTheme()
  const [rule, setRule] = useState<Rule | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [runs, setRuns] = useState<Run[] | null>(null)
  const [more, setMore] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [opened, setOpened] = useState<Run | null>(null)
  const [asked, setAsked] = useState<boolean | null>(null)
  const [err, setErr] = useState('')
  const [actionErr, setActionErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const seq = useRef(0)
  const valid = Number.isInteger(id) && id > 0

  const load = useCallback(async () => {
    if (!valid) return
    const n = ++seq.current
    try {
      const [r, cat, list] = await Promise.all([getChainRule(id), getChainCatalog(), getChainRuleRuns(id)])
      if (n === seq.current) { setRule(r); setCatalog(cat); setRuns(list); setMore(list.length === RUNS_PAGE); setErr('') }
    } catch (e) { if (n === seq.current) setErr((e as Error)?.message || t('Chargement impossible')) }
  }, [id, valid])
  useFocusEffect(useCallback(() => { load() }, [load]))
  const refresh = async () => { setRefreshing(true); try { await load() } finally { setRefreshing(false) } }

  const loadMore = async () => {
    const last = runs?.at(-1)
    if (!last) return
    const n = seq.current
    setLoadingMore(true)
    try {
      const page = await getChainRuleRuns(id, last.id)
      if (n === seq.current) { setRuns(list => [...(list ?? []), ...page]); setMore(page.length === RUNS_PAGE); setActionErr('') }
    } catch (e) { setActionErr((e as Error)?.message || t('Chargement impossible')) } finally { setLoadingMore(false) }
  }

  const act = (p: Promise<Rule>) => p.then(r => { setRule(r); setActionErr('') })
    .catch((e: Error) => setActionErr(e?.message || t('Erreur')))
  const toggle = (on: boolean) => {
    setAsked(on)
    act(setChainRuleEnabled(id, on)).finally(() => setAsked(null))
  }

  if (!valid) return <Screen><Msg kind="err">{t('Automatisation introuvable.')}</Msg></Screen>
  const card = rule && catalog ? ruleCard(rule, catalog, t) : null

  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      {rule ? <Stack.Screen options={{ title: rule.title }} /> : null}
      {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={load} /></> : null}
      {!card && !err ? <Skeleton h={140} n={2} /> : null}
      {rule && catalog && card ? (
        <>
          <Card style={{ gap: space.xs }}>
            <Row gap={space.sm}>
              <Pill tone={card.tone} dot>{card.label}</Pill>
              <Txt size={12} muted>{t('Version {v}', { v: rule.version })}</Txt>
            </Row>
            <Txt small muted>{card.summary}</Txt>
            {card.reason ? <Txt small color={c.danger}>{card.reason}</Txt> : null}
            {card.muted ? <Txt size={12} muted>{card.muted}</Txt> : null}
            {card.trial ? <Txt size={12} muted>{card.trial}</Txt> : null}
            {card.trialStale ? <Txt size={12} color={c.warn}>{t('Essai fait sur une autre version')}</Txt> : null}
            <SwitchRow label={t('Automatisation active')} value={asked ?? card.checked} disabled={card.toggleDisabled || asked !== null}
              onChange={toggle} />
            {card.toggleHint ? <Txt size={12} muted>{card.toggleHint}</Txt> : null}
            <Row gap={space.sm} wrap>
              {card.reactivable ? <Button small icon="refresh" title={t('Réactiver')} onPress={() => act(reactivateChainRule(id))} /> : null}
              <Button small icon="edit" title={t('Modifier')}
                onPress={() => router.push({ pathname: '/chain/edit', params: { id: String(id) } } as never)} />
            </Row>
            {actionErr ? <Msg kind="err">{actionErr}</Msg> : null}
          </Card>
          <H2>{t('Exécutions')}</H2>
          {runs && !runs.length ? (
            <Empty title={t('Aucune exécution')} icon="bolt">{t('Le journal se remplit à chaque déclenchement.')}</Empty>
          ) : null}
          <View style={{ gap: space.sm }}>
            {runs?.map(r => <RunRow key={r.id} run={r} catalog={catalog} onOpen={() => setOpened(r)} />)}
          </View>
          {more ? <Button small icon="down" title={t('Plus anciennes')} loading={loadingMore} onPress={loadMore} style={{ alignSelf: 'center' }} /> : null}
          <RunSheet run={opened} catalog={catalog} onClose={() => setOpened(null)} />
        </>
      ) : null}
    </Screen>
  )
}
