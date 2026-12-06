// Téléchargement des vidéos YouTube : relais par le PC (YouTube refuse le serveur, pas la connexion du PC), cookies
// d'un compte YouTube dédié (fichier cookies.txt choisi dans les fichiers du téléphone) et proxy. Les secrets ne
// reviennent jamais du serveur : seules leurs pastilles disent s'ils sont enregistrés.
import { File } from 'expo-file-system'
import { useState, type ReactNode } from 'react'
import { cookieLines } from '../../../core/clip-jobs.ts'
import type { Settings } from '../../../core/clip.ts'
import { t } from '../../../lib/i18n'
import { useChanged } from '../../../lib/hooks'
import { Button, Card, Field, H2, Msg, Row, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { Pill, SwitchRow } from '../../admin/ui'
import { clipError, testPc } from '../api'
import type { SaveSettings } from './SettingsTab'

const COOKIES_MAX_BYTES = 1_000_000
const secret = { secureTextEntry: true, autoComplete: 'off', autoCapitalize: 'none', autoCorrect: false, textContentType: 'none' } as const

export function AccessSection({ s, saveRelay, saveYoutube, relayNotice, youtubeNotice }: {
  s: Settings; saveRelay: SaveSettings; saveYoutube: SaveSettings; relayNotice: ReactNode; youtubeNotice: ReactNode
}) {
  return (
    <>
      <PcRelay s={s} save={saveRelay} notice={relayNotice} />
      <YoutubeAccess s={s} save={saveYoutube} notice={youtubeNotice} />
    </>
  )
}

function PcRelay({ s, save, notice }: { s: Settings; save: SaveSettings; notice: ReactNode }) {
  const [url, setUrl] = useState(s.pc_url || '')
  const [token, setToken] = useState('')
  const [test, setTest] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const urlChanged = useChanged(s.pc_url)
  if (urlChanged) setUrl(s.pc_url || '')
  const ready = !!s.pc_url && s.has_pc_token

  const submit = async () => {
    if (await save({ pc_url: url.trim(), ...(token.trim() ? { pc_token: token.trim() } : {}) }, t('Relais enregistré.'))) setToken('')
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
  const remove = () => { setTest(null); return save({ pc_url: '', pc_token: '', pc_always: false }, t('Relais retiré.')) }

  return (
    <Card style={{ gap: space.md }}>
      <H2>{t('Relais par mon PC')}</H2>
      <Txt small muted>{t('YouTube refuse ce serveur mais pas la connexion de votre PC : quand il bloque, le PC (serveur de voix allumé) télécharge la vidéo, puis Clip Maker la récupère. Jeton : « python3 scripts/relais_video.py jeton » sur le PC.')}</Txt>
      {ready ? <Pill tone="ok" dot>{t('Relais configuré')}</Pill> : <Pill tone="muted">{t('Relais non configuré')}</Pill>}
      <Field label={t('Adresse du PC')} value={url} onChangeText={setUrl} placeholder="https://…" keyboardType="url" autoCapitalize="none"
        autoCorrect={false} textContentType="URL" />
      <Field label={t('Jeton du relais')} value={token} onChangeText={setToken} {...secret}
        placeholder={s.has_pc_token ? t('Remplacer le jeton') : t('Jeton affiché par le PC')} />
      <Row gap={8} wrap>
        <Button small kind="primary" title={t('Enregistrer')} disabled={!url.trim() || (!token.trim() && !s.has_pc_token)} onPress={submit} />
        {ready ? <Button small title={t('Tester le PC')} onPress={check} /> : null}
        {ready ? <Button small kind="danger" title={t('Retirer')} onPress={remove} /> : null}
      </Row>
      {test ? <Msg kind={test.kind}>{test.text}</Msg> : null}
      {ready ? (
        <SwitchRow label={t('Toujours télécharger par le PC')} value={s.pc_always} onChange={pc_always => save({ pc_always })}
          hint={t('Sinon : seulement quand YouTube refuse le serveur.')} />
      ) : null}
      {notice}
    </Card>
  )
}

function YoutubeAccess({ s, save, notice }: { s: Settings; save: SaveSettings; notice: ReactNode }) {
  const [cookies, setCookies] = useState<{ text: string; name: string; n: number } | null>(null)
  const [pickErr, setPickErr] = useState('')
  const [proxy, setProxy] = useState('')

  const pick = async () => {
    setPickErr('')
    try {
      const r = await File.pickFileAsync()
      if (!r || r.canceled) return
      const f = r.result
      if (f.size > COOKIES_MAX_BYTES) { setPickErr(t('Fichier trop gros pour un cookies.txt.')); return }
      const text = await f.text()
      const n = cookieLines(text).length
      if (!n) { setCookies(null); setPickErr(t('Aucun cookie dans ce fichier.')); return }
      setCookies({ text, name: f.name, n })
    } catch { setPickErr(t('Lecture du fichier impossible.')) }
  }
  const saveCookies = async () => { if (cookies && await save({ cookies: cookies.text }, t('Cookies enregistrés.'))) setCookies(null) }
  const saveProxy = async () => { if (await save({ proxy: proxy.trim() }, t('Proxy enregistré.'))) setProxy('') }

  return (
    <Card style={{ gap: space.md }}>
      <H2>{t('Accès à YouTube')}</H2>
      <Txt small muted>{t('Depuis un serveur, YouTube demande souvent de « confirmer que vous n’êtes pas un robot ». Deux options : les cookies d’un compte YouTube dédié (fichier cookies.txt exporté du navigateur), ou un proxy. Sinon, importez la vidéo depuis le téléphone.')}</Txt>
      <Row gap={8} wrap>
        {s.has_cookies ? <Pill tone="ok" dot>{t('Cookies enregistrés')}</Pill> : <Pill tone="muted">{t('Pas de cookies')}</Pill>}
        {s.has_proxy ? <Pill tone="ok" dot>{t('Proxy enregistré')}</Pill> : <Pill tone="muted">{t('Pas de proxy')}</Pill>}
      </Row>

      <Button small icon="upload" title={t('Choisir le fichier cookies.txt')} onPress={pick} style={{ alignSelf: 'flex-start' }} />
      {pickErr ? <Msg kind="err">{pickErr}</Msg> : null}
      {cookies ? (
        <Txt small muted>{cookies.n > 1 ? t('{name} : {n} cookies lus.', { name: cookies.name, n: cookies.n })
          : t('{name} : {n} cookie lu.', { name: cookies.name, n: cookies.n })}</Txt>
      ) : null}
      <Row gap={8} wrap>
        <Button small title={t('Enregistrer les cookies')} disabled={!cookies} onPress={saveCookies} />
        {s.has_cookies ? <Button small kind="danger" title={t('Retirer')} onPress={() => save({ cookies: '' }, t('Cookies retirés.'))} /> : null}
      </Row>

      <Field label={t('Proxy')} value={proxy} onChangeText={setProxy} {...secret} hint={t('http://utilisateur:motdepasse@hôte:port')}
        placeholder={s.has_proxy ? t('Remplacer le proxy') : 'http://…'} />
      <Row gap={8} wrap>
        <Button small title={t('Enregistrer le proxy')} disabled={!proxy.trim()} onPress={saveProxy} />
        {s.has_proxy ? <Button small kind="danger" title={t('Retirer')} onPress={() => save({ proxy: '' }, t('Proxy retiré.'))} /> : null}
      </Row>
      {notice}
    </Card>
  )
}
