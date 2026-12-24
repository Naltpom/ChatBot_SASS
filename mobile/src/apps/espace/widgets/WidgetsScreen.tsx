// Réglages → Widgets : ce que chaque widget montre, comment l'ajouter à l'écran d'accueil, et les comptes qu'il suit
// (les mêmes pour tous, ou un choix propre à un widget), et les chiffres du widget Audience. Le choix reste sur ce téléphone ; « Actualiser » renvoie tout
// de suite les chiffres aux widgets posés.
import { useEffect, useMemo, useState } from 'react'
import { Platform, Pressable, Switch, View } from 'react-native'
import { PLATFORM_LABEL } from '../../../core/socle/platforms.ts'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import type { Account } from '../../../lib/api'
import { Avatar, Button, Card, Divider, Icon, Label, Msg, Screen, Seg, Sheet, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import {
  AUDIENCE_LABEL, AUDIENCE_MAX, AUDIENCE_STATS, DATA_WIDGETS, DEFAULT_PREFS, refKey,
  type AccountRef, type AudienceStat, type WidgetName, type WidgetPrefs,
} from './logic.ts'
import { loadPrefs, refreshWidgets, savePrefs, widgetsAvailable } from './sync'

const ABOUT: Record<WidgetName, { title: string; text: string }> = {
  UpcomingPosts: { title: 'Prochaines publications', text: 'Les 3 prochaines publications programmées, et un bouton pour en programmer une.' },
  Comments: { title: 'Commentaires', text: 'Le nombre de commentaires à traiter et les derniers reçus.' },
  Audience: { title: 'Audience', text: 'Jusqu’à 3 chiffres au choix (abonnés, vues, j’aime, vidéos), avec l’évolution depuis hier.' },
  LastVideo: { title: 'Dernière vidéo', text: 'Votre dernière vidéo face à vos précédentes au même âge : mieux, moins bien ou comme d’habitude.' },
  NewPost: { title: 'Nouvelle publication', text: 'Ouvre directement l’écran pour programmer une vidéo.' },
}
const ORDER: WidgetName[] = ['UpcomingPosts', 'Comments', 'Audience', 'LastVideo', 'NewPost']

type Mode = 'all' | 'same' | 'custom'
/** Ce que la feuille modifie : le choix commun (`null`) ou celui d'un widget. */
type Editing = { name: WidgetName | null } | null

function summary(list: AccountRef[] | null | undefined, inherit: boolean): string {
  if (list === undefined) return inherit ? t('Comme les autres widgets') : t('Tous mes comptes')
  if (list === null || list.length === 0) return t('Tous mes comptes')
  return list.length === 1 ? t('1 compte') : t('{n} comptes', { n: list.length })
}

export default function WidgetsScreen() {
  const { c } = useTheme()
  const { accounts } = useSession()
  const [prefs, setPrefs] = useState<WidgetPrefs>(DEFAULT_PREFS)
  const [editing, setEditing] = useState<Editing>(null)
  const [statsOpen, setStatsOpen] = useState(false)
  const [state, setState] = useState<'idle' | 'busy' | 'ok' | 'err'>('idle')
  useEffect(() => { loadPrefs().then(setPrefs).catch(() => {}) }, [])

  const update = async (next: WidgetPrefs) => {
    setPrefs(next)
    await savePrefs(next).catch(() => {})
    refreshWidgets().catch(() => {})
  }
  const refresh = async () => {
    setState('busy')
    setState(await refreshWidgets().catch(() => false) ? 'ok' : 'err')
  }

  if (!widgetsAvailable()) {
    return <Screen><Msg>{t('Les widgets s’ajoutent depuis l’app Chapote CM sur Android et iPhone.')}</Msg></Screen>
  }

  const current = editing ? (editing.name ? prefs.perWidget[editing.name] : prefs.accounts) : undefined
  const change = (list: AccountRef[] | null | undefined) => {
    if (!editing) return
    if (editing.name === null) return update({ ...prefs, accounts: list ?? null })
    const name = editing.name
    const perWidget = Object.fromEntries(Object.entries(prefs.perWidget).filter(([k]) => k !== name))
    if (list !== undefined) perWidget[name] = list ?? []
    return update({ ...prefs, perWidget })
  }

  return (
    <Screen>
      <Card>
        <Txt bold>{t('Ajouter un widget')}</Txt>
        <Txt small muted>{Platform.OS === 'ios'
          ? t('Touchez longuement l’écran d’accueil, puis « Modifier » et « Ajouter des widgets » : cherchez Chapote CM.')
          : t('Touchez longuement l’écran d’accueil, puis « Widgets » : cherchez Chapote CM et faites glisser celui de votre choix.')}</Txt>
        {Platform.OS === 'ios' ? <Txt small muted>{t('Sur l’écran verrouillé aussi : prochaine publication, commentaires à traiter, nouvelle publication.')}</Txt> : null}
      </Card>

      <Label>{t('Comptes suivis')}</Label>
      <Card>
        <Row icon="users" label={t('Tous les widgets')} value={summary(prefs.accounts, false)} onPress={() => setEditing({ name: null })} />
      </Card>

      <Label>{t('Widgets')}</Label>
      <Card>
        {ORDER.map((name, i) => (
          <View key={name}>
            {i ? <Divider /> : null}
            <View style={{ gap: 2, paddingVertical: space.sm }}>
              <Txt bold>{t(ABOUT[name].title)}</Txt>
              <Txt small muted>{t(ABOUT[name].text)}</Txt>
              {DATA_WIDGETS.includes(name) ? (
                <Pressable onPress={() => setEditing({ name })} accessibilityRole="button" accessibilityLabel={t('Comptes de ce widget')}
                  style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 6, paddingTop: 6, opacity: pressed ? 0.6 : 1 })}>
                  <Icon name="users" size={14} color={c.accent} />
                  <Txt small bold color={c.accent}>{summary(prefs.perWidget[name], true)}</Txt>
                </Pressable>
              ) : null}
              {name === 'Audience' ? (
                <Pressable onPress={() => setStatsOpen(true)} accessibilityRole="button" accessibilityLabel={t('Chiffres affichés')}
                  style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 6, paddingTop: 6, opacity: pressed ? 0.6 : 1 })}>
                  <Icon name="chart" size={14} color={c.accent} />
                  <Txt small bold color={c.accent}>{prefs.audienceStats.map(s => t(AUDIENCE_LABEL[s])).join(' · ')}</Txt>
                </Pressable>
              ) : null}
            </View>
          </View>
        ))}
      </Card>

      <Button icon="refresh" title={t('Actualiser les widgets')} loading={state === 'busy'} onPress={refresh} />
      {state === 'ok' ? <Msg kind="ok">{t('Widgets à jour.')}</Msg> : null}
      {state === 'err' ? <Msg kind="err">{t('Actualisation impossible : vérifiez votre connexion.')}</Msg> : null}
      <Txt small faint>{t('Les widgets s’actualisent quand vous ouvrez ou quittez l’app, et en arrière-plan quand le téléphone le permet (environ toutes les 30 minutes sur Android, moins souvent sur iPhone).')}</Txt>

      <AccountsSheet visible={!!editing} inherit={!!editing?.name} value={current} accounts={accounts}
        title={editing?.name ? t(ABOUT[editing.name].title) : t('Tous les widgets')} onChange={change} onClose={() => setEditing(null)} />
      <StatsSheet visible={statsOpen} value={prefs.audienceStats} onChange={audienceStats => update({ ...prefs, audienceStats })}
        onClose={() => setStatsOpen(false)} />
    </Screen>
  )
}

function Row({ icon, label, value, onPress }: { icon: 'users'; label: string; value: string; onPress: () => void }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: space.sm, opacity: pressed ? 0.6 : 1 })}>
      <Icon name={icon} size={18} color={c.muted} />
      <View style={{ flex: 1 }}>
        <Txt bold>{label}</Txt>
        <Txt small muted>{value}</Txt>
      </View>
      <Icon name="right" size={16} color={c.muted} />
    </Pressable>
  )
}

/** `value` : undefined = comme les autres widgets (choix d'un widget seulement), null = tous mes comptes, sinon la
 *  liste. Un widget réglé sur « Tous mes comptes » garde une liste vide (pour ne pas suivre le choix commun). */
function AccountsSheet({ visible, inherit, value, accounts, title, onChange, onClose }: {
  visible: boolean; inherit: boolean; value: AccountRef[] | null | undefined; accounts: Account[]; title: string
  onChange: (list: AccountRef[] | null | undefined) => void; onClose: () => void
}) {
  const list = value && value.length ? value : null
  const mode: Mode = value === undefined && inherit ? 'same' : list ? 'custom' : 'all'
  const chosen = useMemo(() => new Set((list ?? []).map(refKey)), [list])
  const options: [Mode, string][] = inherit
    ? [['same', t('Comme les autres')], ['all', t('Tous')], ['custom', t('Choisir')]]
    : [['all', t('Tous')], ['custom', t('Choisir')]]
  const setMode = (m: Mode) => {
    if (m === 'same') onChange(undefined)
    else if (m === 'all') onChange(null)
    else onChange(accounts.slice(0, 1).map(a => ({ org: a.org_id ?? null, platform: a.platform, id: a.id })))
  }
  const toggle = (a: Account, on: boolean) => {
    const rest = (list ?? []).filter(r => refKey(r) !== refKey(a))
    const next = on ? [...rest, { org: a.org_id ?? null, platform: a.platform, id: a.id }] : rest
    onChange(next.length ? next : null)
  }
  return (
    <Sheet visible={visible} title={title} onClose={onClose}>
      <Seg value={mode} options={options} onChange={setMode} label={t('Comptes suivis')} />
      {mode === 'all' ? <Txt small muted>{t('Tous les comptes de mon espace, y compris ceux ajoutés plus tard.')}</Txt> : null}
      {mode === 'same' ? <Txt small muted>{t('Ce widget suit les comptes choisis pour tous les widgets.')}</Txt> : null}
      {mode === 'custom' ? accounts.map(a => (
        <View key={refKey(a)} style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: 6 }}>
          <Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={32} />
          <View style={{ flex: 1, minWidth: 0 }}>
            <Txt numberOfLines={1}>{a.name || PLATFORM_LABEL[a.platform]}</Txt>
            <Txt small muted numberOfLines={1}>{a.owner ? `${PLATFORM_LABEL[a.platform]} · ${a.owner}` : PLATFORM_LABEL[a.platform]}</Txt>
          </View>
          <Switch value={chosen.has(refKey(a))} onValueChange={on => toggle(a, on)} accessibilityLabel={a.name || PLATFORM_LABEL[a.platform]} />
        </View>
      )) : null}
    </Sheet>
  )
}

/** Au moins un chiffre, au plus AUDIENCE_MAX, dans l'ordre de la liste. */
function StatsSheet({ visible, value, onChange, onClose }: {
  visible: boolean; value: AudienceStat[]; onChange: (stats: AudienceStat[]) => void; onClose: () => void
}) {
  const toggle = (stat: AudienceStat, on: boolean) => {
    const next = AUDIENCE_STATS.filter(s => (s === stat ? on : value.includes(s)))
    if (next.length) onChange(next)
  }
  return (
    <Sheet visible={visible} title={t('Audience')} onClose={onClose}>
      <Txt small muted>{t('Choisissez jusqu’à {n} chiffres à afficher.', { n: AUDIENCE_MAX })}</Txt>
      {AUDIENCE_STATS.map(stat => {
        const on = value.includes(stat)
        return (
          <View key={stat} style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: 6 }}>
            <Txt style={{ flex: 1 }}>{t(AUDIENCE_LABEL[stat])}</Txt>
            <Switch value={on} disabled={on ? value.length === 1 : value.length >= AUDIENCE_MAX}
              onValueChange={v => toggle(stat, v)} accessibilityLabel={t(AUDIENCE_LABEL[stat])} />
          </View>
        )
      })}
    </Sheet>
  )
}
