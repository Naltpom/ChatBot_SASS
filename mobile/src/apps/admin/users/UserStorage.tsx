// Administration → profil d'une personne, onglet « Stockage » : espace occupé par ses tiroirs, quota effectif,
// exception au quota par défaut (poser, modifier, retirer) et courbe par jour. Les données se chargent dans la page
// (useUserStorage) : l'en-tête et le libellé de l'onglet en montrent le résumé.
import { useCallback, useEffect, useRef, useState } from 'react'
import { View } from 'react-native'
import { deleteStorageQuota, getStorageOverview, getStorageQuotas, setStorageQuota, type AdminProfile } from '../api'
import { t } from '../../../lib/i18n'
import { Button, Card, Field, Label, Msg, Skeleton, Txt } from '../../../ui/kit'
import { showDialog } from '../../../ui/dialog'
import { effectiveQuota, gbInput, lastTotal, parseGb, storageTone, usedPercent } from '../../../core/socle/storage.ts'
import type { AdminStorageQuota } from '../../../core/socle/types.ts'
import { Bar, StorageCurve, confirmStorageQuota, quotaSize, size, useStorageSeries, useToneColor } from '../ui'
import { adminCall, adminError } from '../../espace/settings'

type StorageMsg = { kind: 'ok' | 'err'; text: string } | null

/** Stockage de la personne et brouillon de son exception ; `reload` relit tout, brouillon compris. */
export function useUserStorage(p: Pick<AdminProfile, 'id' | 'email'>) {
  const series = useStorageSeries(p.id)
  const [def, setDef] = useState<number | null | undefined>(undefined)
  const [exc, setExc] = useState<AdminStorageQuota | null | undefined>(undefined)
  const [draft, setDraft] = useState('')
  const [note, setNote] = useState('')
  const [msg, setMsg] = useState<StorageMsg>(null)
  const seq = useRef(0)
  const pick = (x: AdminStorageQuota | null) => { setExc(x); setDraft(gbInput(x?.quota_bytes)); setNote(x?.note ?? '') }
  const load = useCallback(() => {
    // L'adresse arrive avec le profil : sans elle, la recherche rendrait des exceptions d'autres personnes.
    if (!p.email) return Promise.resolve()
    const n = ++seq.current
    // Pas de route pour une seule personne : la recherche par adresse rend son exception, s'il y en a une.
    return Promise.all([adminCall(getStorageOverview), adminCall(() => getStorageQuotas({ q: p.email }))])
      .then(([o, page]) => {
        if (n !== seq.current) return
        setMsg(null); setDef(o.default_quota_bytes)
        const x = page.items.find(i => i.user_id === p.id) ?? null
        setExc(x); setDraft(gbInput(x?.quota_bytes)); setNote(x?.note ?? '')
      })
      .catch(e => { if (n === seq.current) setMsg({ kind: 'err', text: adminError(e) }) })
  }, [p.id, p.email])
  useEffect(() => { load() }, [load])

  const used = series.data ? lastTotal(series.data) : null
  const eff = def === undefined || exc === undefined ? null : effectiveQuota(exc, def)
  const percent = used != null && eff ? usedPercent(used, eff.bytes) : null
  const reload = () => { series.reload(); return load() }
  return { series, def, exc, draft, setDraft, note, setNote, msg, setMsg, pick, used, eff, percent, reload }
}

export function UserStorage({ p, s }: { p: AdminProfile; s: ReturnType<typeof useUserStorage> }) {
  const color = useToneColor()
  const { def, exc, draft, note, msg, setMsg, pick, used, eff, percent } = s
  const bytes = parseGb(draft)
  const changed = bytes !== undefined && (!exc || bytes !== exc.quota_bytes || note.trim() !== (exc.note ?? ''))

  const save = async () => {
    setMsg(null)
    if (bytes === undefined) { setMsg({ kind: 'err', text: t('Saisissez un nombre de Go positif (100 000 au plus), ou laissez vide.') }); return }
    try {
      if (!await confirmStorageQuota(effectiveQuota(exc, def).bytes, bytes, p.id)) return
      pick(await adminCall(() => setStorageQuota(p.id, bytes, note.trim() || null)))
      setMsg({ kind: 'ok', text: t('Exception enregistrée.') })
    } catch (e) { setMsg({ kind: 'err', text: adminError(e) }) }
  }
  const remove = () => showDialog(t('Retirer l’exception'), t('Retirer l’exception ? Le quota par défaut ({quota}) s’appliquera.', { quota: quotaSize(def) }), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Retirer l’exception'), style: 'destructive', onPress: async () => {
      setMsg(null)
      try {
        if (!await confirmStorageQuota(effectiveQuota(exc, def).bytes, def, p.id)) return
        await adminCall(() => deleteStorageQuota(p.id))
        pick(null); setMsg({ kind: 'ok', text: t('Exception retirée : le quota par défaut s’applique.') })
      } catch (e) { setMsg({ kind: 'err', text: adminError(e) }) }
    } },
  ])

  return (
    <>
      <View style={{ gap: 2 }}>
        <Label>{t('Stockage des médias')}</Label>
        <Txt size={12} muted>{t('Ses tiroirs, ceux des équipes dont la personne est propriétaire compris.')}</Txt>
      </View>
      <Card>
        {!eff && !msg ? <Skeleton h={60} /> : null}
        {eff ? (
          <>
            <Txt bold>
              {used == null ? '—' : eff.bytes
                ? t('{used} sur {ceiling} ({percent} %)', { used: size(used), ceiling: size(eff.bytes), percent: percent ?? 0 })
                : t('{used} · sans limite', { used: size(used) })}
            </Txt>
            {used != null && eff.bytes ? <Bar value={used} max={eff.bytes} color={color(storageTone(percent))} /> : null}
            <Txt size={12} muted>
              {t('Quota effectif : {quota}', { quota: quotaSize(eff.bytes) })} · {eff.source === 'exception' ? t('exception') : t('quota par défaut')}
            </Txt>
            <Field label={exc ? t('Exception au quota (Go)') : t('Poser une exception (Go)')} value={draft} placeholder={t('sans limite')}
              keyboardType="decimal-pad" inputMode="decimal" error={bytes === undefined ? t('Nombre de Go positif, ou vide.') : null}
              hint={t('Vide ou 0 = sans limite. Sans exception, le quota par défaut s’applique ({quota}).', { quota: quotaSize(def) })}
              onChangeText={v => { setMsg(null); s.setDraft(v) }} />
            <Field label={t('Note (facultative)')} value={note} maxLength={300} onChangeText={v => { setMsg(null); s.setNote(v) }} />
          </>
        ) : null}
        {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
        {eff ? (
          <>
            <Button kind="primary" icon="check" title={t('Enregistrer l’exception')} onPress={save} disabled={!changed} />
            {exc ? <Button kind="danger" title={t('Retirer l’exception')} onPress={remove} /> : null}
          </>
        ) : null}
      </Card>
      <Card>
        <Label>{t('Espace occupé par jour')}</Label>
        <StorageCurve {...s.series} title={t('Espace occupé par jour : {name}', { name: p.name || p.email })} />
      </Card>
    </>
  )
}
