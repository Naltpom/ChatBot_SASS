import { locale, t } from '../../lib/i18n'
// Réglages → Aide et avis (comme sur le site) : « Donner mon avis » (les trois mêmes questions, envoyées
// à l'équipe : POST /api/cm/mobile/feedback, contexte « general », avec la version de l'app), les textes
// légaux et « À propos » : version et build de l'app, mise à jour EAS en cours, serveur (GET /api/version).
import * as WebBrowser from 'expo-web-browser'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { getApiVersion, sendGeneralFeedback } from '../../lib/api'
import { appInfo } from '../../lib/app-info'
import { shortUpdate } from '../../lib/app-info-logic'
import { API_URL } from '../../lib/http'
import { Button, Card, Divider, Field, Msg, Screen, Sheet, Txt } from '../../ui/kit'
import { space } from '../../ui/theme'
import { NavRow } from '../../features/settings/parts'

const QUESTIONS: [string, string, string][] = [
  ['how', 'Comment publiez-vous vos vidéos aujourd’hui ?', 'Ex. 4 comptes, je publie le soir depuis mon téléphone…'],
  ['block', 'Qu’est-ce qui vous a bloqué ou agacé dans Chapote CM ?', 'Un écran, une étape, un mot pas clair…'],
  ['miss', 'Que manque-t-il pour que vous l’utilisiez tous les jours ?', ''],
]

function Feedback({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [state, setState] = useState<'idle' | 'busy' | 'done'>('idle')
  const [err, setErr] = useState('')
  const close = () => { onClose(); if (state === 'done') { setAnswers({}); setState('idle') } }
  const submit = async () => {
    setErr('')
    const text = QUESTIONS.filter(([k]) => (answers[k] || '').trim()).map(([k, q]) => `${q}\n${answers[k].trim()}`).join('\n\n').slice(0, 2000)
    if (!text) { setErr(t('Répondez à au moins une question.')); return }
    setState('busy')
    try { await sendGeneralFeedback(text); setState('done') }
    catch { setErr(t('L’envoi n’a pas marché. Réessayez dans un instant.')); setState('idle') }
  }
  return (
    <Sheet visible={visible} title={t('Donner mon avis')} onClose={close}>
      {state === 'done' ? (
        <>
          <Msg kind="ok">{t('Merci ! Votre avis est bien arrivé. C’est ce qui décide de la suite de Chapote CM.')}</Msg>
          <Button kind="primary" title={t('Fermer')} onPress={close} />
        </>
      ) : (
        <>
          <Txt small muted>{t('Trois questions, toutes facultatives. Vos réponses partent avec la version de l’app et du téléphone, pour retrouver un souci.')}</Txt>
          {QUESTIONS.map(([k, q, ph]) => (
            <Field key={k} label={t(q)} placeholder={ph ? t(ph) : undefined} multiline maxLength={800}
              value={answers[k] || ''} onChangeText={v => setAnswers(a => ({ ...a, [k]: v }))} />
          ))}
          {err ? <Msg kind="err">{err}</Msg> : null}
          <Button kind="primary" title={t('Envoyer')} loading={state === 'busy'} onPress={submit} />
        </>
      )}
    </Sheet>
  )
}

/** Une ligne d'« À propos » : libellé à gauche, valeur à droite (sélectionnable, pour la recopier). */
function AboutRow({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 }}>
      <Txt style={{ flex: 1 }}>{label}</Txt>
      <Txt muted selectable style={{ flexShrink: 1, textAlign: 'right' }}>{value}</Txt>
    </View>
  )
}

function About() {
  const [info] = useState(appInfo)
  const [server, setServer] = useState<string | null | undefined>(undefined)
  useEffect(() => { getApiVersion().then(setServer) }, [])
  const update = shortUpdate(info.updateId)
  const updateLabel = !update ? t('Celle de l’installation')
    : info.updateAt ? `${update} · ${info.updateAt.toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' })}` : update
  return (
    <>
      <Txt bold accessibilityRole="header" style={{ marginTop: space.sm }}>{t('À propos')}</Txt>
      <Card>
        <AboutRow label={t('Version de l’app')} value={info.version ?? '—'} />
        <Divider />
        <AboutRow label={t('Build')} value={info.build ?? '—'} />
        <Divider />
        <AboutRow label={t('Mise à jour')} value={updateLabel} />
        <Divider />
        <AboutRow label={t('Serveur')} value={server === undefined ? '…' : server ?? t('Injoignable')} />
        {info.os ? <><Divider /><AboutRow label={t('Téléphone')} value={info.os} /></> : null}
      </Card>
    </>
  )
}

export default function Help() {
  const [feedback, setFeedback] = useState(false)
  const open = (path: string) => { WebBrowser.openBrowserAsync(`${API_URL}${path}`).catch(() => {}) }
  const version = appInfo().version ?? ''
  return (
    <View style={{ flex: 1 }}>
    <Screen>
      <Card>
        <NavRow icon="comment" label={t('Donner mon avis')} value={t('Un souci, une idée : l’équipe lit chaque message.')} onPress={() => setFeedback(true)} />
        <Divider />
        <NavRow icon="shield" label={t('Politique de confidentialité')} onPress={() => open('/privacy')} />
        <Divider />
        <NavRow icon="external" label={t('Conditions d’utilisation')} onPress={() => open('/terms')} />
        <Divider />
        <NavRow icon="bolt" label={t('Politique IA')} onPress={() => open('/politique-ia')} />
      </Card>
      <About />
      <Txt small faint center>{t('Chapote CM {version} · cm.chapote.fr · même compte que chapote.fr', { version })}</Txt>
    </Screen>
    <Feedback visible={feedback} onClose={() => setFeedback(false)} />
    </View>
  )
}
