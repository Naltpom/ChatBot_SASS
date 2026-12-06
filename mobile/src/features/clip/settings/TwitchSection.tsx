// Réglages → « Twitch » : chaînes connectées (Clip Maker lit leurs clips et leurs streams), connexion et déconnexion,
// récupération des nouveaux streams par chaîne et place prise par leurs copies sur le serveur. La connexion se fait
// dans le navigateur et se termine sur la page de retour du site : la liste se relit quand l'app revient au premier plan.
import { useCallback, useEffect, useState } from 'react'
import { AppState, View } from 'react-native'
import {
  TWITCH_ERROR_LABEL, isTwitchAuthorizeUrl, twitchName, twitchStatusView, type TwitchAccount, type TwitchAccounts,
} from '../../../core/twitch.ts'
import { accountCopiesLine, clipTwitchErrorLabel, fetchSwitch, storageLine, type TwitchStorage, type TwitchStorageAccount } from '../../../core/clip-twitch.ts'
import { openAuthorize } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { showDialog } from '../../../ui/dialog'
import { Avatar, Button, Card, H2, Msg, Row, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { Pill, SwitchRow } from '../../admin/ui'
import { disconnectTwitch, getTwitchAccounts, setTwitchFetch, startTwitchOAuth, twitchStorage } from '../api'

type Notice = { kind: 'ok' | 'err'; text: string }

const errorText = (e: unknown): string => {
  const label = clipTwitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

/** `reload` : changé par l'onglet quand on le tire pour actualiser. */
export function TwitchSection({ reload }: { reload: number }) {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [notice, setNotice] = useState<Notice | null>(null)
  const [busy, setBusy] = useState<number | null>(null)
  const [connecting, setConnecting] = useState(false)
  const [storage, setStorage] = useState<TwitchStorage | null>(null)
  const [saving, setSaving] = useState<number | null>(null)

  const load = useCallback(() => {
    twitchStorage().then(setStorage).catch(e => setNotice({ kind: 'err', text: errorText(e) }))
    return getTwitchAccounts()
      .then(d => { setData(d); setLoadErr('') })
      .catch(e => setLoadErr(errorText(e)))
  }, [])
  useEffect(() => { load() }, [load, reload])
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') load() })
    return () => sub.remove()
  }, [load])

  const connect = async () => {
    setNotice(null); setConnecting(true)
    try {
      const { authorize_url } = await startTwitchOAuth()
      if (!isTwitchAuthorizeUrl(authorize_url)) throw new Error(t('Adresse de connexion Twitch inattendue.'))
      await openAuthorize(authorize_url)
    } catch (e) {
      setNotice({ kind: 'err', text: errorText(e) })
    } finally { setConnecting(false) }
    await load()
  }
  const remove = async (a: TwitchAccount) => {
    setBusy(a.id); setNotice(null)
    try {
      await disconnectTwitch(a.id)
      setData(d => (d ? { ...d, accounts: d.accounts.filter(x => x.id !== a.id) } : d))
      setNotice({ kind: 'ok', text: t('Chaîne Twitch déconnectée.') })
      twitchStorage().then(setStorage).catch(() => {})
    } catch (e) {
      setNotice({ kind: 'err', text: errorText(e) })
    } finally { setBusy(null) }
  }
  const setFetch = async (a: TwitchAccount, fetch: boolean) => {
    setSaving(a.id); setNotice(null)
    try {
      const entry = await setTwitchFetch(a.id, fetch)
      setStorage(s => (s ? { ...s, accounts: [...s.accounts.filter(x => x.account_id !== a.id), entry] } : s))
    } catch (e) {
      setNotice({ kind: 'err', text: errorText(e) })
    } finally { setSaving(null) }
  }
  const askRemove = (a: TwitchAccount) => showDialog(
    t('Déconnecter {name} ?', { name: twitchName(a) }),
    t('Clip Maker ne pourra plus lire ses clips ni ses streams. L’autorisation est aussi retirée chez Twitch.'),
    [{ text: t('Annuler'), style: 'cancel' }, { text: t('Déconnecter'), style: 'destructive', onPress: () => { remove(a) } }],
  )

  return (
    <Card style={{ gap: space.md }}>
      <H2>{t('Twitch')}</H2>
      <Txt small muted>{t('Connectez votre chaîne Twitch : Clip Maker pourra lire ses clips et ses streams. La connexion se retire à tout moment.')}</Txt>
      {notice ? <Msg kind={notice.kind}>{notice.text}</Msg> : null}
      {loadErr ? <Msg kind="err">{loadErr}</Msg> : null}
      {!data && !loadErr ? <Skeleton h={56} /> : null}
      {data && !data.enabled ? <Msg>{t(TWITCH_ERROR_LABEL.twitch_disabled)}</Msg> : null}
      {data?.enabled ? (
        <>
          {data.accounts.length === 0
            ? <Txt small muted>{t('Aucune chaîne Twitch connectée.')}</Txt>
            : (
              <View accessibilityRole="list" accessibilityLabel={t('Chaînes Twitch connectées')} style={{ gap: space.sm }}>
                {data.accounts.map(a => (
                  <TwitchRow key={a.id} a={a} busy={busy === a.id} onDisconnect={() => askRemove(a)}
                    store={storage?.accounts.find(x => x.account_id === a.id)} saving={saving === a.id} onFetch={on => { setFetch(a, on) }} />
                ))}
              </View>
            )}
          {storage && data.accounts.length > 0 ? <StorageLine s={storage} /> : null}
          <Button kind="primary" icon="external" title={t('Connecter Twitch')} onPress={connect}
            loading={connecting} disabled={busy !== null || connecting} />
        </>
      ) : null}
    </Card>
  )
}

function StorageLine({ s }: { s: TwitchStorage }) {
  const { c } = useTheme()
  const line = storageLine(s)
  const pct = Math.round(line.ratio * 100)
  return (
    <View style={{ gap: 6 }}>
      <View accessibilityRole="progressbar" accessibilityLabel={t('Place prise par les copies des streams')} accessibilityValue={{ min: 0, max: 100, now: pct }}
        style={{ height: 8, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden' }}>
        <View style={{ width: `${pct}%`, height: '100%', backgroundColor: line.ratio >= 0.9 ? c.warn : c.primary }} />
      </View>
      <Txt small muted>{t(line.text, line.vars)}</Txt>
    </View>
  )
}

function TwitchRow({ a, busy, onDisconnect, store, saving, onFetch }: {
  a: TwitchAccount; busy: boolean; onDisconnect(): void; store?: TwitchStorageAccount; saving: boolean; onFetch(on: boolean): void
}) {
  const st = twitchStatusView(a)
  const name = twitchName(a)
  const copies = store ? accountCopiesLine(store) : null
  const sw = store ? fetchSwitch(store) : null
  return (
    <View style={{ gap: 4 }}>
      <Row gap={space.sm}>
        <Avatar src={a.profile_image_url} name={name} size={36} />
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Txt small bold numberOfLines={1}>{name}</Txt>
          {a.login !== name ? <Txt size={12} muted numberOfLines={1}>{a.login}</Txt> : null}
          <Pill tone={st.tone} dot>{t(st.label)}</Pill>
        </View>
        <Button small kind="danger" title={t('Déconnecter')} accessibilityLabel={t('Déconnecter {name}', { name })}
          onPress={onDisconnect} loading={busy} />
      </Row>
      {sw ? (
        <SwitchRow label={t('Récupérer les nouveaux streams')} value={sw.on} onChange={onFetch} disabled={saving || sw.disabled}
          hint={[sw.note ? t(sw.note) : '', copies ? t(copies.text, copies.vars) : ''].filter(Boolean).join('\n') || null} />
      ) : null}
    </View>
  )
}
