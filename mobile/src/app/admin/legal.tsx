// Administration → Textes légaux (comme cm.chapote.fr/admin/legal) : conditions d'utilisation, confidentialité,
// conditions de vente. Pour chaque texte : version en vigueur, prochaine, suivi (accords, e-mails) et brouillon.
// Rédaction dans une feuille : un brouillon par texte, prérempli avec la version en vigueur, puis « Publier » (numéro
// suivant, plus modifiable ; e-mail à chaque inscrit si coché ; bandeau d'acceptation si demandé).
// Règles : api/src/services/cm_legal.py.
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import {
  deleteLegalDraft, getAdminLegal, publishLegal, saveLegalDraft, type AdminLegal, type DraftFields,
} from '../../lib/api-admin'
import { call } from '../../lib/http'
import { useChangedOrMount } from '../../lib/hooks'
import { locale, t } from '../../lib/i18n'
import { Button, Card, Divider, Field, Msg, Row, Screen, Sheet, Skeleton, Txt } from '../../ui/kit'
import { showDialog } from '../../ui/dialog'
import { space } from '../../ui/theme'
import { useSaved } from '../../features/settings'
import { Bar, Pill, SwitchRow, day, openOnSite, useAdminData } from '../../features/admin/ui'
import { adminCall, adminError } from '../../features/admin/stepup'

const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0)

export default function AdminLegalScreen() {
  const { data, setData, err, setErr, reload, refresh, refreshing } = useAdminData(getAdminLegal)
  const [open, setOpen] = useState<AdminLegal | null>(null)
  const [ok, toast] = useSaved()
  return (
    <View style={{ flex: 1 }}>
      <Screen onRefresh={refresh} refreshing={refreshing}>
        <Txt small muted>{t('Chaque publication prend le numéro suivant et ne se modifie plus. Les inscrits sont prévenus par e-mail.')}</Txt>
        {err ? <><Msg kind="err">{err}</Msg>{!data ? <Button title={t('Réessayer')} icon="refresh" onPress={reload} /> : null}</> : null}
        {!data && !err ? <Skeleton h={160} n={3} /> : null}
        {data?.map(d => {
          const cur = d.versions.find(v => v.version === d.current)
          const next = d.versions.find(v => v.version === d.upcoming)
          return (
            <Card key={d.kind}>
              <Row style={{ justifyContent: 'space-between' }}>
                <Txt bold style={{ flex: 1 }}>{d.title}</Txt>
                {d.current ? <Pill tone="ok">{t('v{n}', { n: d.current })}</Pill> : <Pill tone="muted">{t('Origine')}</Pill>}
              </Row>
              {cur ? <Txt size={12} muted>{t('En vigueur depuis le {date}', { date: day(cur.effective_at, locale()) })}</Txt>
                : <Txt size={12} muted>{t('Texte d’origine du site, aucune version publiée.')}</Txt>}
              {next ? <Pill tone="info">{t('v{n} à partir du {date}', { n: next.version, date: day(next.effective_at, locale()) })}</Pill> : null}
              {[cur, next].filter(v => v !== undefined).map(v => v.audience ? (
                <View key={v.id} style={{ gap: 4 }}>
                  {v.requires_acceptance ? (
                    <>
                      <Txt size={12} muted>{t('v{n} : {a} accords sur {b} ({p} %)', { n: v.version, a: v.accepted || 0, b: v.audience, p: pct(v.accepted || 0, v.audience) })}</Txt>
                      <Bar value={v.accepted || 0} max={v.audience} />
                    </>
                  ) : null}
                  {v.emails ? <Txt size={12} muted>{t('v{v} : e-mails {s} envoyés sur {n}{f}', { v: v.version, s: v.emails.sent, n: v.emails.total,
                    f: v.emails.failed ? t(', {n} en échec', { n: v.emails.failed }) : '' })}</Txt> : null}
                </View>
              ) : null)}
              <Divider />
              {d.draft ? (
                <Row style={{ justifyContent: 'space-between' }}>
                  <Pill tone="warn" dot>{t('Brouillon du {date}', { date: day(d.draft.updated_at, locale()) })}</Pill>
                  <Button small kind="primary" icon="edit" title={t('Continuer')} onPress={() => setOpen(d)} />
                </Row>
              ) : (
                <Row>
                  <Button flex small icon="edit" title={t('Nouvelle version')} onPress={() => setOpen(d)} />
                  {cur ? <Button small kind="ghost" icon="external" title={t('Lire')} onPress={() => openOnSite(new URL(cur.url, 'https://x').pathname)} /> : null}
                </Row>
              )}
            </Card>
          )
        })}
      </Screen>
      <DraftSheet item={open} onClose={() => setOpen(null)} onError={setErr}
        onDone={(list, msg) => { setData(list); setOpen(null); if (msg) showDialog(msg); else ok() }} />
      {toast}
    </View>
  )
}

type Form = { content: string; summary: string; effective_at: string; requires_acceptance: boolean; notify: boolean }

function DraftSheet({ item, onClose, onDone, onError }: { item: AdminLegal | null; onClose: () => void; onDone: (l: AdminLegal[], msg?: string) => void; onError: (e: string) => void }) {
  const [f, setF] = useState<Form | null>(null)
  const [err, setErr] = useState('')
  const itemChanged = useChangedOrMount(item)
  if (itemChanged) {
    if (item) setErr('')
    const d = item?.draft
    setF(d ? { content: d.content, summary: d.summary || '', effective_at: (d.effective_at || '').slice(0, 10), requires_acceptance: d.requires_acceptance, notify: d.notify } : null)
  }
  useEffect(() => {
    if (!item || item.draft) return
    // Nouveau brouillon : le texte en vigueur (lecture publique), sinon un titre.
    call<{ content: string }>(`/api/cm/legal/${item.kind}`)
      .then(doc => setF({ content: doc.content, summary: '', effective_at: '', requires_acceptance: false, notify: true }))
      .catch(() => setF({ content: `# ${item.title}\n\n`, summary: '', effective_at: '', requires_acceptance: false, notify: true }))
  }, [item])

  const fields = (d: Form): DraftFields => ({ content: d.content, summary: d.summary.trim() || null, requires_acceptance: d.requires_acceptance,
    notify: d.notify, effective_at: /^\d{4}-\d{2}-\d{2}$/.test(d.effective_at) ? d.effective_at : null })
  const save = async () => {
    if (!item || !f) return
    setErr('')
    try { onDone(await adminCall(() => saveLegalDraft(item.kind, fields(f)))) } catch (e) { setErr(adminError(e)) }
  }
  const nextVersion = (item?.versions.reduce((n, v) => Math.max(n, v.version), 0) || 0) + 1
  const publish = () => {
    if (!item || !f) return
    const mail = f.notify ? t('Chaque utilisateur inscrit recevra un e-mail.') : t('Aucun e-mail ne sera envoyé.')
    const accept = f.requires_acceptance ? ` ${t('Un bandeau demandera de l’accepter.')}` : ''
    showDialog(t('Publier la version {n} ?', { n: nextVersion }), `${t('Elle ne pourra plus être modifiée.')} ${mail}${accept}`, [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Publier'), onPress: async () => {
        try {
          await adminCall(() => saveLegalDraft(item.kind, fields(f)))
          onDone(await adminCall(() => publishLegal(item.kind)), t('Version {n} publiée.', { n: nextVersion }))
        } catch (e) { setErr(adminError(e)) }
      } },
    ])
  }
  const remove = () => { if (item?.draft) showDialog(t('Supprimer ce brouillon ?'), undefined, [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Supprimer'), style: 'destructive', onPress: async () => {
      try { onDone(await adminCall(() => deleteLegalDraft(item.kind))) } catch (e) { onError(adminError(e)) }
    } },
  ]) }
  const needSummary = !!f && f.requires_acceptance && !f.summary.trim()
  return (
    <Sheet visible={!!item} title={item ? t('{titre} · v{n}', { titre: item.title, n: nextVersion }) : ''} onClose={onClose}
      footer={f ? (
        <Row>
          <Button flex title={t('Enregistrer')} onPress={save} disabled={!f.content.trim()} />
          <Button flex kind="primary" title={t('Publier v{n}', { n: nextVersion })} onPress={publish} disabled={!f.content.trim() || needSummary} />
        </Row>
      ) : undefined}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!f ? <Skeleton h={200} /> : (
        <>
          <Field label={t('Ce qui change')} hint={t('Résumé affiché dans l’e-mail et le bandeau.')} value={f.summary} onChangeText={v => setF({ ...f, summary: v })} multiline
            error={needSummary ? t('Obligatoire quand on demande d’accepter.') : null} />
          <Field label={t('Date d’entrée en vigueur')} hint={t('AAAA-MM-JJ ; vide : dès la publication.')} value={f.effective_at}
            onChangeText={v => setF({ ...f, effective_at: v })} placeholder="2027-01-01" keyboardType="numbers-and-punctuation" maxLength={10} />
          <SwitchRow label={t('Demander d’accepter')} hint={t('Bandeau « Nos conditions évoluent » sur le site et l’app.')}
            value={f.requires_acceptance} onChange={v => setF({ ...f, requires_acceptance: v })} />
          <SwitchRow label={t('Prévenir par e-mail')} value={f.notify} onChange={v => setF({ ...f, notify: v })} />
          <Field label={t('Texte (Markdown)')} value={f.content} onChangeText={v => setF({ ...f, content: v })} multiline style={{ minHeight: 300 }} />
          <Txt size={12} faint>{t('Version anglaise : sur le site.')}</Txt>
          {item?.draft ? <Button kind="danger" icon="trash" title={t('Supprimer le brouillon')} onPress={remove} /> : null}
          <View style={{ height: space.sm }} />
        </>
      )}
    </Sheet>
  )
}
