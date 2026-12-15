// Retour d'une connexion TikTok / YouTube / Instagram / Drive ouvert directement dans l'app (lien
// Android /<plateforme>/callback sur cm.chapote.fr ou chapote.fr) : l'échange du code se fait avec la session de
// l'app, puis on revient à l'écran d'où la connexion a été lancée.
// Reconnexion en lot en cours (core/apps/espace/accounts/reconnect.ts) : le résultat est noté dans la file ; l'écran
// Comptes enchaîne avec le compte suivant au retour.
// Instagram ou Threads refusé par Meta pendant la phase de test : étapes pour accepter l'invitation de testeur, pseudo
// à envoyer aux admins (apps/espace/accounts/tester-help.tsx) ; une erreur rendue par Meta au retour leur est signalée.
import { useLocalSearchParams, useRouter } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { useEffect, useRef, useState } from 'react'
import { ActivityIndicator, Platform as RN, View } from 'react-native'
import { ApiError, requestAccount, exchangeDriveOAuth, exchangeOAuth, openAuthorize, PLATFORM_LABEL, reportTesterFailure, startOAuth, type Platform } from '../../../lib/api'
import { useSession } from '../../../lib/session'
import { Button, H1, Msg, Screen, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { t } from '../../../lib/i18n'
import { current, finished, recordFailure, recordReturn } from '../../../core/apps/espace/accounts/reconnect.ts'
import { loadQueue, saveQueue } from './reconnect-store'
import { compteConnecte, connexionEchec } from '../../../lib/analytics'
import { callbackPage } from '../../../lib/oauth-return-logic'
import { askTesterUsername, callbackReport, isTesterPlatform, testerHelpFor, type ConnectFailure } from '../../../core/apps/espace/accounts/meta-testers.ts'
import { TesterHelp } from './tester-help'

type P = Platform | 'drive'
const LABEL = (p: P) => (p === 'drive' ? 'Google Drive' : PLATFORM_LABEL[p])

/** Contenu du state (JWT signé par le serveur : lu ici seulement pour savoir à qui il appartient). */
function stateClaims(state: string): { sub?: string; app?: string } {
  try {
    const b64 = state.split('.')[1].replaceAll('-', '+').replaceAll('_', '/')
    return JSON.parse(globalThis.atob(b64 + '==='.slice((b64.length + 3) % 4)))
  } catch { return {} }
}

export default function OAuthReturn() {
  const q = useLocalSearchParams<Record<string, string>>()
  const p = (q.platform || 'youtube') as P   // ancien lien de retour sans ?platform : YouTube (compatibilité)
  const router = useRouter()
  const { me, refresh } = useSession()
  const [err, setErr] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [claim, setClaim] = useState<string | null>(null)
  const [queued, setQueued] = useState<string | null>(null)
  const [failure, setFailure] = useState<ConnectFailure>(() => ({ callbackError: q.error, callbackErrorCode: q.error_code }))
  const once = useRef(false)
  const { code, state, error } = q
  const urlErr = error || !code || !state
    ? error === 'access_denied' ? t('Vous avez refusé l’accès : aucun compte n’a été connecté.')
      : t('Connexion {plateforme} interrompue ({raison}).', { plateforme: LABEL(p), raison: q.error_description || error || t('réponse incomplète') })
    : null
  const shownErr = err ?? (me ? urlErr : null)

  const back = () => (router.canGoBack() ? router.back() : router.replace('/'))
  const openOnWeb = async () => {
    const qs = new URLSearchParams(q as Record<string, string>)
    qs.delete('platform'); qs.delete('url')
    // q.url n'est jamais ouverte telle quelle : n'importe qui peut fabriquer ce lien et envoyer le code ailleurs.
    const page = callbackPage(p, q.url, RN.OS === 'web')
    if (page) await WebBrowser.openBrowserAsync(`${page}?${qs.toString()}`).catch(() => {})
    back()
  }

  useEffect(() => {
    if (once.current || !me) return
    once.current = true
    try { Promise.resolve(WebBrowser.dismissBrowser() as unknown).catch(() => {}) } catch { /* pas de navigateur ouvert */ }
    const failed = () => { if (p !== 'drive') loadQueue().then(qq => (qq && !finished(qq) ? saveQueue(recordFailure(qq, Date.now())) : undefined)) }
    if (urlErr) {
      failed()
      if (p !== 'drive') connexionEchec(p, error === 'access_denied' ? 'refus' : error ? 'interrompue' : 'reponse_incomplete')
      const report = callbackReport(p, failure)
      if (report && isTesterPlatform(p)) reportTesterFailure(p, { error: report }).catch(() => {})
      return
    }
    const c = stateClaims(state)
    // Connexion commencée sur le site chapote.fr ou par un autre compte : elle se termine sur le site.
    if ((c.app && c.app !== 'cm') || (c.sub && c.sub !== String(me.id))) { openOnWeb(); return }
    const run = p === 'drive' ? exchangeDriveOAuth(code, state) : exchangeOAuth(p, code, state)
    // Le compte (ou le Drive) est dans le tiroir de son propriétaire : la sélection « Afficher » ne change pas.
    run.then(async r => {
      if (p !== 'drive') compteConnecte(p)
      const qq = p !== 'drive' ? await loadQueue() : null
      if (qq && !finished(qq) && p !== 'drive') {
        const expected = current(qq)
        const next = recordReturn(qq, p, (r as { account?: { id?: number } | null }).account?.id, Date.now())
        await saveQueue(next)
        setQueued(next.note === 'other' && expected
          ? t('Compte {platform} connecté, mais ce n’est pas {name}.', { platform: LABEL(p), name: expected.name || PLATFORM_LABEL[expected.platform] })
          : t('Compte {platform} reconnecté.', { platform: LABEL(p) }))
      }
      await refresh(); setDone(true)
    })
      .catch(e => {
        failed()
        if (p !== 'drive') connexionEchec(p, e)
        const ae = e as ApiError
        setErr(ae.message || t('Connexion impossible'))
        if (ae.data?.code === 'account_taken' && ae.data.claim_token) setClaim(ae.data.claim_token)
        if (ae.data?.code) setFailure({ apiCode: ae.data.code, usernameKnown: ae.data.username_known === true })
      })
  }, [me]) // eslint-disable-line react-hooks/exhaustive-deps -- q, p et les fonctions lus dès que la personne est connue : once limite le traitement du retour d'autorisation à une fois

  // Compte déjà géré par quelqu'un d'autre : une demande, pas une reprise immédiate.
  const [asked, setAsked] = useState<string | null>(null)
  const askOwner = async () => {
    if (!claim) return
    try { const r = await requestAccount(claim, null); setClaim(null); setErr(null); setAsked(r.message) }
    catch (e) { setErr((e as Error).message); setClaim(null) }
  }

  const tester = testerHelpFor(p, failure)
  const retry = async () => {
    if (!tester) return
    try { await openAuthorize((await startOAuth(tester, null)).authorize_url) } catch (e) { setErr((e as Error).message) }
  }

  return (
    <Screen>
      <View style={{ gap: space.sm, paddingTop: space.lg }}>
        <H1>{t('Connexion {plateforme}', { plateforme: LABEL(p) })}</H1>
        {!shownErr && !done ? <Row><ActivityIndicator /><Txt muted>{t('Connexion du compte…')}</Txt></Row> : null}
      </View>
      {done ? <Msg kind="ok">{queued || (p === 'drive' ? t('Google Drive connecté.') : t('Compte {plateforme} connecté.', { plateforme: LABEL(p) }))}</Msg> : null}
      {shownErr && !tester ? <Msg kind="err">{shownErr}</Msg> : null}
      {shownErr && tester ? <TesterHelp platform={tester} askUsername={askTesterUsername(tester, failure)} onRetry={retry} /> : null}
      {asked ? <Msg kind="ok">{asked}</Msg> : null}
      {claim ? (
        <View style={{ gap: space.sm }}>
          <Txt muted>{t('Ce compte est déjà géré par quelqu’un d’autre dans Chapote. Vous venez de vous y connecter : nous pouvons lui demander de vous le céder. Il accepte ou refuse ; en cas de litige, le support de Chapote tranche.')}</Txt>
          <Button kind="primary" title={t('Demander ce compte')} onPress={askOwner} />
        </View>
      ) : null}
      {done || shownErr || asked ? <Button kind={done ? 'primary' : 'ghost'} title={t('Continuer')} onPress={back} /> : null}
    </Screen>
  )
}

function Row({ children }: { children: React.ReactNode }) {
  return <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>{children}</View>
}
