import { t } from '../../lib/i18n'
// Réglages → Aide et à propos (comme sur le site) : « Donner mon avis » (les trois mêmes questions, envoyées
// à l'équipe : POST /api/cm/mobile/feedback, contexte « general »), les textes légaux et la version de l'app.
import Constants from 'expo-constants'
import * as WebBrowser from 'expo-web-browser'
import { useState } from 'react'
import { View } from 'react-native'
import { sendGeneralFeedback } from '../../lib/api'
import { API_URL } from '../../lib/http'
import { Button, Card, Divider, Field, Msg, Screen, Sheet, Txt } from '../../ui/kit'
import { NavRow } from '../../features/settings'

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
          <Txt small muted>{t('Trois questions, toutes facultatives. Seul ce que vous écrivez est envoyé.')}</Txt>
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

export default function Help() {
  const [feedback, setFeedback] = useState(false)
  const open = (path: string) => { WebBrowser.openBrowserAsync(`${API_URL}${path}`).catch(() => {}) }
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
      <Txt small faint center>{t('Chapote CM {version} · cm.chapote.fr · même compte que chapote.fr', { version: Constants.expoConfig?.version ?? '' })}</Txt>
    </Screen>
    <Feedback visible={feedback} onClose={() => setFeedback(false)} />
    </View>
  )
}
