// Réglages → « Sources » : téléchargement des vidéos YouTube par le relais du PC (YouTube refuse le serveur, pas la
// connexion du PC), cookies d'un compte YouTube dédié (fichier cookies.txt choisi dans les fichiers du téléphone) et
// proxy. Les secrets ne reviennent jamais du serveur : seules leurs pastilles disent s'ils sont enregistrés.
import { File } from 'expo-file-system'
import { useState } from 'react'
import { View } from 'react-native'
import { cookieLines } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { t } from '../../../../lib/i18n'
import { useChanged } from '../../../../lib/hooks'
import { Button, Card, Field, Row, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { Pill, SwitchRow } from '../../../../ui/pill'
import { clipError, testPc } from '../../api'
import { SaveNote, type Notice } from '../parts/SaveNote'
import type { SectionProps } from './useSettingsData'

const COOKIES_MAX_BYTES = 1_000_000
const secret = { secureTextEntry: true, autoComplete: 'off', autoCapitalize: 'none', autoCorrect: false, textContentType: 'none' } as const

export function RelaySection({ s, save, note }: SectionProps) {
  const [url, setUrl] = useState(s.pc_url || '')
  const [token, setToken] = useState('')
  const [test, setTest] = useState<Notice | null>(null)
  const urlChanged = useChanged(s.pc_url)
  if (urlChanged) setUrl(s.pc_url || '')
  const ready = !!s.pc_url && s.has_pc_token

  const submit = async () => {
    if (await save({ pc_url: url.trim(), ...(token.trim() ? { pc_token: token.trim() } : {}) }, 'relay', t('Relais enregistré.'))) setToken('')
  }
  const check = async () => {
    setTest(null)
    try {
      const r = await testPc()
      const missing = (r.missing || []).join(', ')
      setTest(r.ok
        ? { kind: 'ok', text: missing ? t('Le PC répond (yt-dlp {version}). Manque : {missing}.', { version: r.yt_dlp, missing })
            : t('Le PC répond (yt-dlp {version}).', { version: r.yt_dlp }) }
        : { kind: 'err', text: r.error || t('Manque sur le PC : {missing}.', { missing }) })
    } catch (e) { setTest({ kind: 'err', text: clipError(e) }) }
  }
  const remove = () => { setTest(null); return save({ pc_url: '', pc_token: '', pc_always: false }, 'relay', t('Relais retiré.')) }

  return (
    <Card style={{ gap: space.md }}>
      <Txt small muted>{t('YouTube refuse souvent ce serveur, mais pas la connexion de votre PC : quand il bloque, le PC (serveur de voix allumé) télécharge la vidéo, puis Clip Maker la récupère. Le jeton s’affiche sur le PC avec « python3 scripts/relais_video.py jeton ».')}</Txt>
      {ready ? <Pill tone="ok" dot>{t('Relais configuré')}</Pill> : <Pill tone="muted">{t('Relais non configuré')}</Pill>}
      <Field label={t('Adresse du PC')} value={url} onChangeText={setUrl} placeholder="https://…" keyboardType="url" autoCapitalize="none"
        autoCorrect={false} textContentType="URL" />
      <Field label={t('Jeton du relais')} value={token} onChangeText={setToken} {...secret}
        placeholder={s.has_pc_token ? t('Remplacer le jeton') : t('Jeton affiché par le PC')} />
      <Row gap={8} wrap>
        <Button kind="primary" title={t('Enregistrer')} disabled={!url.trim() || (!token.trim() && !s.has_pc_token)} onPress={submit} />
        {ready ? <Button title={t('Tester le PC')} onPress={check} /> : null}
        {ready ? <Button kind="danger" title={t('Retirer')} onPress={remove} /> : null}
      </Row>
      <SaveNote note={note('relay')} />
      <SaveNote note={test} />
      {ready ? (
        <View>
          <SwitchRow label={t('Toujours télécharger par le PC')} value={s.pc_always} onChange={pc_always => save({ pc_always }, 'pc_always')}
            hint={t('Sinon : seulement quand YouTube refuse le serveur.')} />
          <SaveNote note={note('pc_always')} />
        </View>
      ) : null}
    </Card>
  )
}

export function YouTubeSection({ s, save, note }: SectionProps) {
  const [cookies, setCookies] = useState<{ text: string; name: string; n: number } | null>(null)
  const [pickErr, setPickErr] = useState<Notice | null>(null)
  const [proxy, setProxy] = useState('')

  const pick = async () => {
    setPickErr(null)
    try {
      const r = await File.pickFileAsync()
      if (!r || r.canceled) return
      const f = r.result
      if (f.size > COOKIES_MAX_BYTES) { setPickErr({ kind: 'err', text: t('Fichier trop gros pour un cookies.txt.') }); return }
      const text = await f.text()
      const n = cookieLines(text).length
      if (!n) { setCookies(null); setPickErr({ kind: 'err', text: t('Aucun cookie dans ce fichier.') }); return }
      setCookies({ text, name: f.name, n })
    } catch { setPickErr({ kind: 'err', text: t('Lecture du fichier impossible.') }) }
  }
  const saveCookies = async () => { if (cookies && await save({ cookies: cookies.text }, 'cookies', t('Cookies enregistrés.'))) setCookies(null) }
  const saveProxy = async () => { if (await save({ proxy: proxy.trim() }, 'proxy', t('Proxy enregistré.'))) setProxy('') }

  return (
    <Card style={{ gap: space.md }}>
      <Txt small muted>{t('Depuis un serveur, YouTube demande souvent de « confirmer que vous n’êtes pas un robot ». Deux options : les cookies d’un compte YouTube dédié (fichier cookies.txt exporté du navigateur), ou un proxy. Sinon, importez la vidéo depuis le téléphone.')}</Txt>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Cookies')}</Txt>
        {s.has_cookies ? <Pill tone="ok" dot>{t('Cookies enregistrés')}</Pill> : <Pill tone="muted">{t('Pas de cookies')}</Pill>}
        <Button icon="upload" title={t('Choisir le fichier cookies.txt')} onPress={pick} style={{ alignSelf: 'flex-start' }} />
        <SaveNote note={pickErr} />
        {cookies ? (
          <Txt small muted>{cookies.n > 1 ? t('{name} : {n} cookies lus.', { name: cookies.name, n: cookies.n })
            : t('{name} : {n} cookie lu.', { name: cookies.name, n: cookies.n })}</Txt>
        ) : null}
        <Row gap={8} wrap>
          <Button title={t('Enregistrer les cookies')} disabled={!cookies} onPress={saveCookies} />
          {s.has_cookies ? <Button kind="danger" title={t('Retirer')} onPress={() => save({ cookies: '' }, 'cookies', t('Cookies retirés.'))} /> : null}
        </Row>
        <SaveNote note={note('cookies')} />
      </View>
      <View style={{ gap: space.sm }}>
        {s.has_proxy ? <Pill tone="ok" dot>{t('Proxy enregistré')}</Pill> : <Pill tone="muted">{t('Pas de proxy')}</Pill>}
        <Field label={t('Proxy')} value={proxy} onChangeText={setProxy} {...secret} hint={t('http://utilisateur:motdepasse@hôte:port')}
          placeholder={s.has_proxy ? t('Remplacer le proxy') : 'http://…'} />
        <Row gap={8} wrap>
          <Button title={t('Enregistrer le proxy')} disabled={!proxy.trim()} onPress={saveProxy} />
          {s.has_proxy ? <Button kind="danger" title={t('Retirer')} onPress={() => save({ proxy: '' }, 'proxy', t('Proxy retiré.'))} /> : null}
        </Row>
        <SaveNote note={note('proxy')} />
      </View>
    </Card>
  )
}
