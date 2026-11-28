import { t, locale, type LangPref } from '../lib/i18n'
import { FEATURES } from '../lib/features'
// Réglages, rangés par portée : moi (profil, notifications, sécurité, apparence), mon espace (comptes, personnes,
// stockage), ce téléphone et les autres appareils, puis la zone sensible tout en bas. Chaque réglage montre son
// état actuel, et chaque changement affiche « Enregistré ».
import Constants from 'expo-constants'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Pressable, Switch, View } from 'react-native'
import * as Haptics from 'expo-haptics'
import { call } from '../lib/http'
import { disablePush, enablePush, getPush, pushUnsupported, setPushPrefs, type PushPrefs, type PushState } from '../lib/push'
import { fmtAgo } from '../lib/format'
import { useSession } from '../lib/session'
import { deleteBioKey, deletePasskey, getBioKeys, getPasskeys, getProfile, patchProfile, type BioKey, type PasskeyRow } from '../lib/api'
import { Button, Card, Divider, Icon, Label, Msg, Row, Screen, Seg, Sheet, Txt, Field, type IconName } from '../ui/kit'
import { PALETTE_PREVIEW, radius, space, useTheme, type Palette, type ThemePref } from '../ui/theme'
import { Logo } from '../ui/Logo'
import { enablePasskey, forgetPasskey, passkeyAvailable, passkeyDone, passkeyError, passkeyIdHere } from '../lib/passkey'
import { currentIcon, iconAvailable, offerIcon } from '../lib/app-icon'
import { showDialog } from '../ui/dialog'

interface DeviceRow { id: number; name: string | null; platform: string | null; push: boolean; created_at: string | null; last_used_at: string | null }

const PREF_LABEL: [keyof PushPrefs, string, string][] = [
  ['published', 'Vidéo publiée', 'Quand une vidéo est en ligne.'],
  ['failed', 'Échec de publication', 'Avec la raison, pour réessayer vite.'],
  ['draft', 'Brouillon TikTok à publier', 'La vidéo attend dans l’app TikTok.'],
  ['comments', 'Nouveaux commentaires', 'Regroupés, une fois par minute au plus.'],
  ['messages', 'Messages privés Instagram', 'Dès qu’un message arrive. Par compte : page Comptes.'],
  ['storage', 'Stockage Drive', 'Presque plein (90 %) ou plein.'],
].filter(([k]) => FEATURES.comments || (k !== 'comments' && k !== 'messages')) as [keyof PushPrefs, string, string][]

export default function Settings() {
  const { c, dark, pref, setPref, palette, setPalette, langPref, setLangPref } = useTheme()
  // Icône de l'app : proposée assortie à la couleur choisie (version 4 et plus).
  const [icon, setIconState] = useState(() => currentIcon())
  const askIcon = (p: Palette) => offerIcon(p, '/settings', () => { setIconState(p); ok() })
  const { me, signOut } = useSession()
  // Connexion par empreinte (clé d'accès), version 6 et plus.
  const [passkey, setPasskey] = useState(false)
  const [pkBusy, setPkBusy] = useState(false)
  const [pkMsg, setPkMsg] = useState<string | null>(null)
  const [codes, setCodes] = useState<string[] | null>(null)
  useEffect(() => { if (me) passkeyDone(me.id).then(setPasskey) }, [me?.id])
  // Téléphones qui se connectent avec l'empreinte (clé dans la puce sécurisée), et anciennes clés d'accès.
  const [keys, setKeys] = useState<BioKey[] | null>(null)
  const [oldKeys, setOldKeys] = useState<PasskeyRow[]>([])
  const [hereId, setHereId] = useState<number | null>(null)
  // Liste du compte et clé de ce téléphone relues ENSEMBLE : comparer une liste ancienne à une clé toute neuve
  // faisait croire que la clé avait été retirée, et l'effaçait juste après l'activation.
  const loadKeys = async () => {
    getPasskeys().then(setOldKeys).catch(() => setOldKeys([]))
    if (!me) return
    const id = me.id
    try {
      const [list, here] = await Promise.all([getBioKeys(), passkeyIdHere(id)])
      setKeys(list); setHereId(here)
      // La clé de ce téléphone n'est plus sur le compte (retirée ailleurs) : on peut la refaire.
      if (here && !list.some(k => k.id === here)) { await forgetPasskey(id); setPasskey(false); setHereId(null) }
    } catch { setKeys(null) }
  }
  useEffect(() => { if (me) loadKeys() }, [me?.id, passkey]) // eslint-disable-line react-hooks/exhaustive-deps
  const removeKey = (k: BioKey) => showDialog(t('Retirer « {nom} » ?', { nom: k.name || t('Téléphone') }),
    k.id === hereId ? t('Ce téléphone ne pourra plus se connecter avec l’empreinte. Vous pourrez la réactiver ensuite.')
      : t('Ce téléphone ne pourra plus se connecter avec l’empreinte.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Retirer'), style: 'destructive', onPress: async () => {
        try {
          await deleteBioKey(k.id)
          if (me && k.id === hereId) { await forgetPasskey(me.id); setPasskey(false) }
          loadKeys(); ok()
        } catch (e) { setPkMsg((e as Error).message) }
      } },
    ])
  const removeOld = (k: PasskeyRow) => showDialog(t('Retirer « {nom} » ?', { nom: k.name || t('Clé d’accès') }),
    t('Ancienne clé d’accès (Dashlane, Samsung Pass, Google…) : elle ne servira plus. Vous pouvez aussi l’effacer de ce gestionnaire.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Retirer'), style: 'destructive', onPress: async () => {
        try { await deletePasskey(k.id); loadKeys(); ok() } catch (e) { setPkMsg((e as Error).message) }
      } },
    ])
  // Arrivée depuis la proposition après connexion (« Activer ») : on lance l'activation une fois.
  const { passkey: autoPk } = useLocalSearchParams<{ passkey?: string }>()
  const started = useRef(false)
  useEffect(() => {
    if (autoPk !== '1' || started.current || !me || !passkeyAvailable) return
    started.current = true
    passkeyDone(me.id).then(d => { if (!d) activatePasskey() })
  }, [autoPk, me?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const activatePasskey = async () => {
    if (!me) return
    setPkBusy(true); setPkMsg(null)
    try { const r = await enablePasskey(me.id); setPasskey(true); if (r?.length) setCodes(r); else ok() }
    catch (e) { setPkMsg(passkeyError(e)) } finally { setPkBusy(false) }
  }
  const router = useRouter()
  const [push, setPush] = useState<PushState | null>(null)
  const [pushMsg, setPushMsg] = useState<string | null>(null)
  const [devices, setDevices] = useState<DeviceRow[] | null>(null)

  const load = useCallback(() => {
    getPush().then(setPush).catch(() => setPush(null))
    call<DeviceRow[]>('/api/cm/mobile/devices').then(setDevices).catch(() => setDevices(null))
  }, [])
  useEffect(() => { load() }, [load])

  const [saved, setSaved] = useState(0)
  useEffect(() => { if (!saved) return; const tm = setTimeout(() => setSaved(0), 1800); return () => clearTimeout(tm) }, [saved])
  const ok = () => setSaved(Date.now())
  const toggleAll = async (on: boolean) => {
    setPushMsg(null)
    if (on) {
      const r = await enablePush()
      if (typeof r === 'string') setPushMsg(r)
      else { setPush(r); ok() }
    } else { setPush(await disablePush()); ok() }
  }
  const togglePref = async (k: keyof PushPrefs, v: boolean) => {
    if (!push) return
    setPush({ ...push, prefs: { ...push.prefs, [k]: v } })
    setPush(await setPushPrefs({ [k]: v })); ok()
  }
  const revoke = (d: DeviceRow) => showDialog(t('Déconnecter cet appareil ?'), d.name || t('Appareil'), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Déconnecter'), style: 'destructive', onPress: async () => { await call(`/api/cm/mobile/devices/${d.id}`, { method: 'DELETE' }); load() } },
  ])
  const unsupported = pushUnsupported()
  const { refresh, spaces, accounts } = useSession()
  const [persoName, setPersoName] = useState('')
  useEffect(() => { getProfile().then(p => setPersoName(p.perso_name || '')).catch(() => {}) }, [])

  const themeLabel = { system: t('Comme le téléphone'), light: t('Clair'), dark: t('Sombre') }[pref]
  const space0 = spaces.find(x => x.org_id == null)
  const storageLabel = !space0?.storage || space0.storage.state === 'missing' ? t('À relier')
    : space0.storage.used_bytes != null ? t('{taille} Go utilisés', { taille: (space0.storage.used_bytes / 1e9).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }) }) : t('Relié')

  return (
    <View style={{ flex: 1 }}>
    <Screen>
      <Pressable onPress={() => router.push('/account')} accessibilityRole="button" accessibilityLabel={t('Mon compte')}
        style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.lg, borderRadius: radius.lg,
          backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, opacity: pressed ? 0.7 : 1 })}>
        <View style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
          <Txt bold size={20} color={c.onPrimary}>{(me?.name || me?.email || '?').slice(0, 1).toUpperCase()}</Txt>
        </View>
        <View style={{ flex: 1 }}>
          <Txt bold size={17}>{me?.name}</Txt>
          <Txt small muted>{me?.email}</Txt>
          <Txt small color={c.primary}>{t('Mot de passe, double authentification, mes données')}</Txt>
        </View>
        <Icon name="right" size={18} color={c.muted} />
      </Pressable>

      <Card>
        <Label>{t('Mon espace')}</Label>
        <NavRow icon="users" label={t('Comptes connectés')} value={`${accounts.filter(a => a.mine !== false).length}`} onPress={() => router.push('/accounts')} />
        <NavRow icon="share" label={t('Personnes et partage')} onPress={() => router.push('/people')} />
        <NavRow icon="folder" label={t('Stockage Google Drive')} value={storageLabel} onPress={() => router.push('/storage')} />
        <NavRow icon="layers" label={t('Brouillons à valider')} onPress={() => router.push('/drafts')} />
        <NavRow icon="comment" label={t('Assistant IA')} onPress={() => router.push('/assistant-settings')} />
        <Divider />
        <Field label={t('Nom de mon espace')} value={persoName} onChangeText={setPersoName} placeholder={t('Espace perso')}
          onEndEditing={() => patchProfile(persoName.trim()).then(() => { refresh(); ok() }).catch(() => {})} hint={t('Visible par les personnes avec qui vous partagez un groupe.')} />
      </Card>

      <Card>
        <Label>{t('Notifications')}</Label>
        <Row style={{ justifyContent: 'space-between' }}>
          <View style={{ flex: 1 }}><Txt bold>{push?.enabled ? t('Sur ce téléphone · activées') : t('Sur ce téléphone · désactivées')}</Txt><Txt small muted>{FEATURES.comments ? t('Publications, échecs, brouillons, commentaires.') : t('Publications, échecs, brouillons, stockage.')}</Txt></View>
          <Switch value={!!push?.enabled} onValueChange={toggleAll} disabled={!!unsupported} accessibilityLabel={t('Notifications sur ce téléphone')}
            trackColor={{ true: c.primary }} />
        </Row>
        {unsupported ? <Msg kind="info">{unsupported}</Msg> : null}
        {pushMsg ? <Msg kind="err">{pushMsg}</Msg> : null}
        {push?.enabled ? PREF_LABEL.map(([k, label, hint]) => (
          <View key={k} style={{ gap: space.sm }}>
            <Divider />
            <Row style={{ justifyContent: 'space-between' }}>
              <View style={{ flex: 1 }}><Txt>{t(label)}</Txt><Txt small muted>{t(hint)}</Txt></View>
              <Switch value={push.prefs[k] !== false} onValueChange={v => togglePref(k, v)} accessibilityLabel={t(label)} trackColor={{ true: c.primary }} />
            </Row>
          </View>
        )) : null}
      </Card>

      <Card>
        <Label>{t('Sécurité')}</Label>
        {passkeyAvailable ? (
          <>
            <Row style={{ justifyContent: 'space-between' }} gap={space.md}>
              <View style={{ flex: 1 }}>
                <Txt bold>{t('Se connecter avec l’empreinte')}</Txt>
                <Txt small muted>{passkey ? t('Activé sur ce téléphone. À la connexion, l’empreinte remplace le code à 6 chiffres.')
                  : t('À la connexion, après le mot de passe ou Google, votre empreinte ou votre visage remplace le code à 6 chiffres. Rien n’est redemandé ensuite.')}</Txt>
              </View>
              {!passkey && me?.twofa_enabled ? <Button small kind="primary" title={t('Activer')} loading={pkBusy} onPress={activatePasskey} /> : null}
            </Row>
            {!me?.twofa_enabled ? <Txt size={12} muted>{t('Activez d’abord la double authentification (ci-dessous) : l’empreinte remplace son code à 6 chiffres.')}</Txt> : null}
            {pkMsg ? <Msg kind="err">{pkMsg}</Msg> : null}
            {keys?.length ? (
              <View style={{ gap: 2 }}>
                <Txt small bold muted>{t('Téléphones qui se connectent avec l’empreinte')}</Txt>
                {keys.map(k => (
                  <Row key={k.id} gap={space.md} style={{ justifyContent: 'space-between', minHeight: 44 }}>
                    <View style={{ flex: 1 }}>
                      <Txt numberOfLines={1}>{k.name || t('Téléphone')}{k.id === hereId ? t(' (ce téléphone)') : ''}</Txt>
                      <Txt size={12} muted>{k.last_used_at ? t('Utilisée {quand}', { quand: fmtAgo(k.last_used_at) }) : t('Ajoutée {quand}', { quand: fmtAgo(k.created_at) })}</Txt>
                    </View>
                    <Button small kind="danger" title={t('Retirer')} onPress={() => removeKey(k)} />
                  </Row>
                ))}
              </View>
            ) : null}
            {oldKeys.length ? (
              <View style={{ gap: 2 }}>
                <Txt small bold muted>{t('Anciennes clés d’accès')}</Txt>
                {oldKeys.map(k => (
                  <Row key={k.id} gap={space.md} style={{ justifyContent: 'space-between', minHeight: 44 }}>
                    <View style={{ flex: 1 }}>
                      <Txt numberOfLines={1}>{k.name || t('Clé d’accès')}</Txt>
                      <Txt size={12} muted>{k.last_used_at ? t('Utilisée {quand}', { quand: fmtAgo(k.last_used_at) }) : k.created_at ? t('Ajoutée {quand}', { quand: fmtAgo(k.created_at) }) : t('Jamais utilisée')}</Txt>
                    </View>
                    <Button small kind="danger" title={t('Retirer')} onPress={() => removeOld(k)} />
                  </Row>
                ))}
              </View>
            ) : null}
            <Divider />
          </>
        ) : null}
        <NavRow icon="shield" label={t('Double authentification')} value={me?.twofa_enabled ? t('Activée') : t('Désactivée')} onPress={() => router.push({ pathname: '/account', params: { section: '2fa' } })} />
      </Card>

      <Card>
        <Label>{t('Apparence · {theme}', { theme: themeLabel })}</Label>
        <Seg<ThemePref> label={t('Thème')} value={pref} onChange={v => { setPref(v); ok() }}
          options={[['system', t('Comme le téléphone')], ['light', t('Clair')], ['dark', t('Sombre')]]} />
        <Txt small bold muted>{t('Langue')}</Txt>
        <Seg<LangPref> label={t('Langue')} value={langPref} onChange={v => { setLangPref(v); ok() }}
          options={[['system', t('Comme le téléphone')], ['fr', 'Français'], ['en', 'English']]} />
        <Txt small bold muted>{t('Couleur de l’app')}</Txt>
        <Row gap={space.sm}>
          {(Object.keys(PALETTE_PREVIEW) as Palette[]).map(k => {
            const p = PALETTE_PREVIEW[k], col = dark ? p.dark : p.light, on = palette === k
            return (
              <Pressable key={k} onPress={() => { Haptics.selectionAsync().catch(() => {}); setPalette(k); ok() }}
                accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={k === 'warm' ? t('{couleur}, par défaut', { couleur: t(p.label) }) : t(p.label)}
                style={({ pressed }) => ({ flex: 1, gap: space.sm, padding: space.sm, borderRadius: radius.md, backgroundColor: col.bg,
                  borderWidth: on ? 2 : 1, borderColor: on ? c.primary : c.border, opacity: pressed ? 0.8 : 1 })}>
                <View style={{ alignItems: 'center', gap: 4 }}>
                  <Logo size={36} bg={col.logo} />
                  <Txt bold center numberOfLines={1} color={col.text}>{t(p.label)}</Txt>
                  <Txt size={12} center numberOfLines={1} color={col.muted}>{k === 'warm' ? t('Par défaut') : k === 'ocean' ? t('Comme avant') : t('Nature')}</Txt>
                </View>
                <View style={{ height: 28, borderRadius: 8, backgroundColor: col.primary, alignItems: 'center', justifyContent: 'center' }}>
                  <Txt size={12} bold color={col.onPrimary}>{on ? t('Choisie') : t('Planifier')}</Txt>
                </View>
              </Pressable>
            )
          })}
        </Row>
        {iconAvailable() && icon && icon !== palette ? (
          <Pressable onPress={() => askIcon(palette)} accessibilityRole="button"
            style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, borderRadius: radius.md,
              backgroundColor: c.infoBg, opacity: pressed ? 0.7 : 1 })}>
            <Logo size={36} bg={c.logo} />
            <View style={{ flex: 1 }}>
              <Txt bold color={c.primary}>{t('Changer aussi l’icône de l’app')}</Txt>
              <Txt size={12} muted>{t('Pour l’assortir à la couleur {couleur}.', { couleur: t(PALETTE_PREVIEW[palette].label).toLowerCase() })}</Txt>
            </View>
            <Icon name="right" size={18} color={c.primary} />
          </Pressable>
        ) : iconAvailable() && icon ? (
          <Txt size={12} muted>{t('L’icône de l’app est assortie à la couleur choisie.')}</Txt>
        ) : (
          <Txt size={12} muted>{t('Icône assortie à la couleur : disponible avec la prochaine version de l’app sur le Play Store.')}</Txt>
        )}
      </Card>

      <Card>
        <Label>{t('Appareils connectés · {n}', { n: devices?.length ?? '—' })}</Label>
        {devices == null ? <Txt small muted>—</Txt> : devices.length === 0 ? <Txt small muted>{t('Aucun.')}</Txt> : devices.map(d => (
          <Row key={d.id} style={{ justifyContent: 'space-between' }}>
            <View style={{ flex: 1 }}>
              <Txt>{d.name || t('Appareil')}{d.push ? t(' · notifications') : ''}</Txt>
              <Txt small muted>{d.last_used_at ? t('Utilisé {quand}', { quand: fmtAgo(d.last_used_at) }) : ''}</Txt>
            </View>
            <Button small kind="danger" title={t('Déconnecter')} onPress={() => revoke(d)} />
          </Row>
        ))}
      </Card>

      <Card style={{ borderColor: c.dangerBorder }}>
        <Label>{t('Zone sensible')}</Label>
        <Button kind="danger" icon="logout" title={t('Se déconnecter de ce téléphone')} onPress={() => showDialog(t('Se déconnecter ?'), t('Vous pourrez vous reconnecter à tout moment.'), [
          { text: t('Annuler'), style: 'cancel' }, { text: t('Se déconnecter'), style: 'destructive', onPress: () => { signOut() } },
        ])} />
        <Button kind="danger" icon="trash" title={t('Supprimer mon compte…')} onPress={() => router.push('/account')} />
      </Card>
      <Txt small faint center>Chapote CM {Constants.expoConfig?.version} · cm.chapote.fr</Txt>
    <Sheet visible={!!codes} title={t('Vos codes de secours')} onClose={() => setCodes(null)}>
        <Txt muted>{t('Gardez-les en lieu sûr (gestionnaire de mots de passe, papier). Si vous perdez ce téléphone, un de ces codes remplace l’empreinte, une seule fois chacun. Ils ne seront plus affichés.')}</Txt>
        <Card><Txt selectable style={{ fontFamily: 'monospace', lineHeight: 24 }}>{(codes || []).join('\n')}</Txt></Card>
        <Button kind="primary" title={t('Je les ai notés')} onPress={() => { setCodes(null); ok() }} />
      </Sheet>
      </Screen>
    {saved ? (
      <View pointerEvents="none" style={{ position: 'absolute', bottom: 32, left: 0, right: 0, alignItems: 'center' }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: c.ink, borderRadius: 20, paddingHorizontal: 16, paddingVertical: 10 }}>
          <Icon name="check" size={16} color={c.onInk} /><Txt small bold color={c.onInk}>{t('Enregistré')}</Txt>
        </View>
      </View>
    ) : null}
    </View>
  )
}

function NavRow({ icon, label, value, onPress }: { icon: IconName; label: string; value?: string; onPress: () => void }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={value ? t('{libelle}, {valeur}', { libelle: label, valeur: value }) : label}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48, opacity: pressed ? 0.6 : 1 })}>
      <Icon name={icon} size={20} color={c.muted} />
      <Txt style={{ flex: 1 }}>{label}</Txt>
      {value ? <Txt small muted>{value}</Txt> : null}
      <Icon name="right" size={16} color={c.muted} />
    </Pressable>
  )
}
