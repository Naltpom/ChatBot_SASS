// Détail d'une exécution : statut et raison, version de l'automatisation qui a tourné, puis chaque étape avec la version
// de sa brique, ses tentatives, ses données reçues et son résultat.
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { getChainRun } from '../../lib/chain-api'
import { fmtDateTime } from '../../lib/format'
import { t } from '../../lib/i18n'
import { Card, Msg, Row, Sheet, Skeleton, Txt } from '../../ui/kit'
import { space } from '../../ui/theme'
import { Pill } from '../admin/ui'
import type { Tone } from '../admin/logic'
import { reasonLabel, runStatusLabel, type Catalog, type Run, type RunStatus, type Step } from '../../core/chain.ts'

const TONE: Record<RunStatus, Tone> = {
  running: 'info', waiting: 'warn', succeeded: 'ok', failed: 'danger', skipped: 'muted', cancelled: 'muted',
}
export const runTone = (status: string): Tone => TONE[status as RunStatus] ?? 'muted'

export const brickLabel = (catalog: Catalog, key: string) => catalog.bricks.find(b => b.key === key)?.label ?? key

/** Raison d'un échec ou d'une attente ; celle d'une étape ignorée est déjà dans son statut. */
const extraReason = (status: string, reason: string | null) =>
  reason && status !== 'skipped' ? reasonLabel(reason, t) : null

function Data({ label, value }: { label: string; value: unknown }) {
  if (value === null || value === undefined) return null
  if (typeof value === 'object' && !Array.isArray(value) && !Object.keys(value).length) return null
  return (
    <View style={{ gap: 2 }}>
      <Txt size={12} muted>{label}</Txt>
      <Txt selectable size={12} style={{ fontFamily: 'monospace' }}>{JSON.stringify(value, null, 2)}</Txt>
    </View>
  )
}

function StepCard({ step, n, catalog }: { step: Step; n: number; catalog: Catalog }) {
  const reason = extraReason(step.status, step.reason_code)
  return (
    <Card style={{ gap: space.xs }}>
      <Row gap={space.sm}>
        <Txt bold style={{ flex: 1, minWidth: 0 }}>{`${n}. ${brickLabel(catalog, step.brick_key)}`}</Txt>
        <Pill tone={runTone(step.status)} dot>{runStatusLabel(step.status, step.reason_code, t)}</Pill>
      </Row>
      <Txt size={12} muted>{t('Brique {key}, version {v}', { key: step.brick_key, v: step.brick_version })}</Txt>
      {reason ? <Txt small muted>{reason}</Txt> : null}
      {step.attempts > 1 ? <Txt size={12} muted>{t('{n} tentatives', { n: step.attempts })}</Txt> : null}
      {step.started_at ? <Txt size={12} muted>{t('Début : {date}', { date: fmtDateTime(step.started_at) })}</Txt> : null}
      {step.finished_at ? <Txt size={12} muted>{t('Fin : {date}', { date: fmtDateTime(step.finished_at) })}</Txt> : null}
      <Data label={t('Données reçues')} value={step.input} />
      <Data label={t('Résultat')} value={step.output} />
    </Card>
  )
}

export function RunSheet({ run, catalog, onClose }: { run: Run | null; catalog: Catalog; onClose: () => void }) {
  const [detail, setDetail] = useState<Run | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    setDetail(null); setErr('')
    if (!run) return
    let live = true
    getChainRun(run.id)
      .then(d => { if (live) setDetail(d) })
      .catch((e: Error) => { if (live) setErr(e?.message || t('Chargement impossible')) })
    return () => { live = false }
  }, [run])
  const r = detail ?? run
  const reason = r ? extraReason(r.status, r.reason_code) : null
  return (
    <Sheet visible={!!run} title={t('Exécution')} onClose={onClose}>
      {r ? (
        <>
          <View style={{ gap: space.xs }}>
            <Pill tone={runTone(r.status)} dot>{runStatusLabel(r.status, r.reason_code, t)}</Pill>
            {reason ? <Txt small muted>{reason}</Txt> : null}
            <Txt small>{t('Déclencheur : {x}', { x: brickLabel(catalog, r.trigger_key) })}</Txt>
            <Txt small muted>{t('Version {v} de l’automatisation', { v: r.rule_version })}</Txt>
            {r.parent_run_id ? <Txt small muted>{t('Lancée par l’exécution {id}', { id: r.parent_run_id })}</Txt> : null}
            <Txt size={12} muted>{t('Début : {date}', { date: fmtDateTime(r.started_at) })}</Txt>
            {r.finished_at ? <Txt size={12} muted>{t('Fin : {date}', { date: fmtDateTime(r.finished_at) })}</Txt> : null}
            {r.status === 'waiting' && r.resume_at ? <Txt size={12} muted>{t('Reprise prévue : {date}', { date: fmtDateTime(r.resume_at) })}</Txt> : null}
          </View>
          {r.error ? <Msg kind="err">{r.error}</Msg> : null}
          {err ? <Msg kind="err">{err}</Msg> : null}
          {!detail && !err ? <Skeleton h={90} n={2} /> : null}
          {detail?.steps?.length ? detail.steps.map((s, i) => <StepCard key={`${s.idx}-${i}`} step={s} n={i + 1} catalog={catalog} />) : null}
          {detail && !detail.steps?.length ? <Txt small muted>{t('Aucune étape lancée.')}</Txt> : null}
        </>
      ) : null}
    </Sheet>
  )
}
