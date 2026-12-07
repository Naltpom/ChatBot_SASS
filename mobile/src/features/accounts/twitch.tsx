// Mes réseaux, rubrique « Twitch » (comme cm/src/pages/AccountsTwitch.tsx) : chaînes dont Clip Maker lit les clips et
// les streams. Twitch ne publie rien, il reste hors de la liste des comptes : connexion, état et déconnexion seulement.
// La connexion se fait dans le navigateur et se termine sur la page de retour du site : la liste se relit quand l'app
// revient au premier plan. Rubrique absente sans Clip Maker ou sans Twitch configuré.
import { useCallback, useEffect, useState } from 'react'
import { AppState, StyleSheet, View } from 'react-native'
import {
  isTwitchAuthorizeUrl, twitchErrorLabel, twitchName, twitchNeedsReconnect, twitchRubric, twitchStatusView, type TwitchAccount, type TwitchAccounts,
} from '../../core/twitch.ts'
import { openAuthorize } from '../../lib/api'
import { disconnectTwitch, getTwitchAccounts, startTwitchOAuth } from '../../lib/api-twitch'
import { t } from '../../lib/i18n'
import { showDialog } from '../../ui/dialog'
import { Avatar, Button, Card, Label, Msg, Skeleton, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { BROWSER_HINT } from './logic'

type Notice = { kind: 'ok' | 'err' | 'info'; text: string }

const errorText = (e: unknown): string => {
  const label = twitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

/** `refreshing` : vrai pendant que l'écran est tiré pour actualiser. */
export function TwitchAccountsBlock({ refreshing }: { refreshing: boolean }) {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState<unknown>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [busy, setBusy] = useState<number | null>(null)
  const [connecting, setConnecting] = useState(false)

  const load = useCallback(() => getTwitchAccounts()
    .then(d => { setData(d); setLoadErr(null) })
    .catch(setLoadErr), [])
  useEffect(() => { load() }, [load])
  useEffect(() => { if (refreshing) load() }, [refreshing, load])
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') load() })
    return () => sub.remove()
  }, [load])

  const rubric = twitchRubric(data, loadErr)
  if (rubric === 'hidden') return null

  const connect = async () => {
    setConnecting(true); setNotice({ kind: 'info', text: t(BROWSER_HINT) })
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
    } catch (e) {
      setNotice({ kind: 'err', text: errorText(e) })
    } finally { setBusy(null) }
  }
  const askRemove = (a: TwitchAccount) => showDialog(
    t('Déconnecter {name} ?', { name: twitchName(a) }),
    t('Clip Maker ne pourra plus lire ses clips ni ses streams. L’autorisation est aussi retirée chez Twitch.'),
    [{ text: t('Annuler'), style: 'cancel' }, { text: t('Déconnecter'), style: 'destructive', onPress: () => { remove(a) } }],
  )

  const locked = busy !== null || connecting
  return (
    <View style={{ gap: space.xs }}>
      <Label>{t('Twitch')}</Label>
      <Txt small muted>{t('Chaînes dont Clip Maker lit les clips et les streams. Vous pouvez en connecter plusieurs et retirer chaque connexion à tout moment.')}</Txt>
      {notice ? <Msg kind={notice.kind}>{notice.text}</Msg> : null}
      {rubric === 'error' ? <Msg kind="err">{errorText(loadErr)}</Msg> : null}
      {rubric === 'loading' ? <Skeleton h={64} /> : null}
      {rubric === 'ready' && data ? (
        <>
          {data.accounts.length === 0
            ? <Txt small muted>{t('Aucune chaîne Twitch connectée.')}</Txt>
            : (
              <Card style={{ paddingVertical: space.xs }}>
                <View accessibilityRole="list" accessibilityLabel={t('Chaînes Twitch connectées')}>
                  {data.accounts.map((a, i) => (
                    <TwitchLine key={a.id} a={a} first={i === 0} busy={busy === a.id} locked={locked}
                      onReconnect={connect} onDisconnect={() => askRemove(a)} />
                  ))}
                </View>
              </Card>
            )}
          <Button icon="external" title={t('Connecter Twitch')} onPress={connect} loading={connecting} disabled={locked}
            style={{ alignSelf: 'flex-start' }} />
        </>
      ) : null}
    </View>
  )
}

/** Une chaîne : avatar, nom, état ; « Reconnecter » quand l'autorisation ne marche plus, puis « Déconnecter ». */
function TwitchLine({ a, first, busy, locked, onReconnect, onDisconnect }: {
  a: TwitchAccount; first: boolean; busy: boolean; locked: boolean; onReconnect(): void; onDisconnect(): void
}) {
  const { c } = useTheme()
  const st = twitchStatusView(a)
  const name = twitchName(a)
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: space.sm, minHeight: 64, paddingVertical: space.sm,
      borderTopWidth: first ? 0 : StyleSheet.hairlineWidth, borderColor: c.border }}>
      <Avatar src={a.profile_image_url} name={name} />
      <View style={{ flex: 1, minWidth: 120 }}>
        <Txt bold numberOfLines={1}>{name}</Txt>
        <Txt small muted numberOfLines={1}>
          <Txt small color={st.tone === 'ok' ? c.ok : c.warn}>{t(st.label)}</Txt>
          {a.login !== name ? ` · ${a.login}` : ''}
        </Txt>
      </View>
      {twitchNeedsReconnect(a) ? (
        <Button small kind="primary" title={t('Reconnecter')} accessibilityLabel={t('Reconnecter {name}', { name })}
          onPress={onReconnect} disabled={locked} />
      ) : null}
      <Button small kind="danger" title={t('Déconnecter')} accessibilityLabel={t('Déconnecter {name}', { name })}
        onPress={onDisconnect} loading={busy} disabled={locked} />
    </View>
  )
}
