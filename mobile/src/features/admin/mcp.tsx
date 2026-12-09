// Administration → MCP utilisateur dans l'app : « MCP disponible » d'une personne, réglage MCP d'une ligne de sa fiche
// (sous le réglage App), « MCP par défaut » d'une fonctionnalité et interrupteur global du MCP. Contrat :
// docs/CM_MCP_UTILISATEUR.md ; règles : core/mcp-access.ts et mcp-logic.ts.
import { useState } from 'react'
import { View } from 'react-native'
import { getMcpGlobal, setFeatureDefault, setMcpGlobal, setUserMcp, type AdminFeature, type AdminProfile } from '../../lib/api-admin'
import { locale, t } from '../../lib/i18n'
import { Button, Card, Field, Msg, Seg, Skeleton, Txt } from '../../ui/kit'
import { showDialog } from '../../ui/dialog'
import { space, useTheme } from '../../ui/theme'
import { mcpChoiceOf, mcpDefaultChoice, mcpDefaultValue, mcpLocked, mcpSourceText, type McpDefaultChoice, type McpFeatureState } from '../../core/mcp-access.ts'
import { overrideValue, type OverrideChoice } from '../../core/network-admin.ts'
import {
  MCP_DEFAULT_LABEL, MCP_NOTE_MAX, mcpAccessStateText, mcpDefaultNeedsConfirm, mcpGlobalNote, mcpGlobalStateText, mcpNoteChanged,
} from './mcp-logic'
import { CompactChoice, SwitchRow, dayTime, hairline, useAdminData, type CompactOption } from './ui'
import { adminCall, adminError } from './stepup'

const dated = (s: { text: string; date: string | null }) => t(s.text, s.date ? { date: dayTime(s.date, locale()) } : {})

/** « MCP disponible » d'une personne : éteint, sa fiche ne montre aucun réglage MCP. Rend le profil relu. */
export function UserMcpSwitch({ p, onChanged }: { p: AdminProfile; onChanged: (next: AdminProfile) => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const enabled = !!p.mcp?.enabled
  const change = async (v: boolean) => {
    setBusy(true); setErr('')
    try { onChanged(await adminCall(() => setUserMcp(p.id, v))) }
    catch (e) { setErr(adminError(e)) } finally { setBusy(false) }
  }
  return (
    <Card style={{ padding: space.md, gap: space.sm }}>
      <SwitchRow label={t('MCP disponible')} value={enabled} onChange={change} disabled={busy}
        hint={`${dated(mcpAccessStateText(p.mcp))} · ${t('Allumé, chaque réglage montre aussi son réglage MCP, jamais plus ouvert que l’app.')}`} />
      {err ? <Msg kind="err">{err}</Msg> : null}
    </Card>
  )
}

/** Réglage MCP d'une ligne de la fiche : état et source, grisé quand l'app ferme la fonctionnalité. */
export function McpLine({ s, label, busy, onPick, defaultFirst }: {
  s: McpFeatureState; label: string; busy: boolean; onPick: (enabled: boolean | null) => void; defaultFirst?: boolean
}) {
  const { c } = useTheme()
  const locked = mcpLocked(s)
  const on: CompactOption<OverrideChoice> = { value: 'on', short: '✓', label: t('Activée') }
  const def: CompactOption<OverrideChoice> = { value: 'default', short: t('Déf.'), label: t('Par défaut') }
  const off: CompactOption<OverrideChoice> = { value: 'off', short: '✕', label: t('Désactivée'), danger: true }
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 48, paddingLeft: space.md + space.lg,
      paddingRight: space.md, paddingVertical: 6, borderBottomWidth: hairline, borderColor: c.border }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt size={12} bold color={locked ? c.muted : c.text}>{t('MCP')}</Txt>
        <Txt size={12} muted>{t(...mcpSourceText(s))}</Txt>
        {s.override != null && s.note ? <Txt size={12} muted>{t('Note : {note}', { note: s.note })}</Txt> : null}
      </View>
      <CompactChoice label={t('MCP : {label}', { label })} value={mcpChoiceOf(s)} disabled={busy || locked}
        onChange={v => onPick(overrideValue(v))} options={defaultFirst ? [def, on, off] : [on, def, off]} />
    </View>
  )
}

/** « MCP par défaut » d'une fonctionnalité ; ouvert ou fermé pour tous après confirmation. */
export function McpDefaultSetting({ f, value, onSaved, onError }: {
  f: Pick<AdminFeature, 'key' | 'label'>; value: boolean | null | undefined; onSaved: (key: string, value: boolean | null) => void
  onError: (e: string) => void
}) {
  const current = mcpDefaultChoice(value)
  const set = (c: McpDefaultChoice) => {
    if (c === current) return
    const apply = async () => {
      try { onSaved(f.key, (await adminCall(() => setFeatureDefault(f.key, mcpDefaultValue(c), 'mcp'))).default) }
      catch (e) { onError(adminError(e)) }
    }
    if (!mcpDefaultNeedsConfirm(c)) { apply(); return }
    showDialog(c === 'on' ? t('Ouvrir le MCP pour tout le monde ?') : t('Fermer le MCP pour tout le monde ?'),
      t('« {label} » : ce réglage MCP vaut pour toutes les personnes sans exception MCP ; il n’ouvre jamais ce que l’app ferme.', { label: f.label }), [
        { text: t('Annuler'), style: 'cancel' }, { text: t('Confirmer'), onPress: () => { apply() } },
      ])
  }
  return (
    <View style={{ gap: 4 }}>
      <Txt size={12} bold>{t('MCP par défaut')}</Txt>
      <Seg label={t('MCP par défaut : {label}', { label: f.label })} value={current} onChange={set}
        options={(['app', 'on', 'off'] as const).map(k => [k, t(MCP_DEFAULT_LABEL[k])])} />
    </View>
  )
}

/** Interrupteur global du MCP (mode urgence) : coupé, aucun assistant IA n'agit plus ; les connexions sont gardées. */
export function McpGlobalCard() {
  const { data: g, setData, err: loadErr } = useAdminData(getMcpGlobal)
  const [draft, setDraft] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const note = draft ?? g?.note ?? ''
  const save = async (enabled: boolean) => {
    setBusy(true); setErr('')
    try { setData(await adminCall(() => setMcpGlobal(enabled, mcpGlobalNote(note)))); setDraft(null) }
    catch (e) { setErr(adminError(e)) } finally { setBusy(false) }
  }
  const toggle = (v: boolean) => {
    if (v) { save(true); return }
    showDialog(t('Couper le MCP pour tout le monde ?'),
      t('Plus aucun assistant IA ne pourra agir sur cm jusqu’à ce que vous le rallumiez. Les connexions sont gardées : rien à refaire ensuite.'), [
        { text: t('Annuler'), style: 'cancel' }, { text: t('Couper'), style: 'destructive', onPress: () => { save(false) } },
      ])
  }
  return (
    <Card>
      <Txt bold size={16}>{t('MCP de Chapote CM')}</Txt>
      <Txt size={12} muted>{t('Interrupteur d’urgence des assistants IA, pour tout le monde.')}</Txt>
      {loadErr ? <Msg kind="err">{loadErr}</Msg> : null}
      {!g && !loadErr ? <Skeleton h={60} /> : null}
      {g ? (
        <>
          <SwitchRow label={t('MCP ouvert')} hint={dated(mcpGlobalStateText(g))} value={g.enabled} onChange={toggle} disabled={busy} />
          <Field label={t('Note')} value={note} placeholder={t('Pourquoi (facultatif)')} maxLength={MCP_NOTE_MAX} multiline
            hint={t('{n} / {max} caractères.', { n: note.length, max: MCP_NOTE_MAX })} onChangeText={v => { setErr(''); setDraft(v) }} />
          {err ? <Msg kind="err">{err}</Msg> : null}
          <Button icon="check" title={t('Enregistrer la note')} onPress={() => save(g.enabled)} disabled={busy || !mcpNoteChanged(g, note)} />
        </>
      ) : null}
    </Card>
  )
}
