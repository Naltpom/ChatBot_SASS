// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-settings.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { SETTINGS_GROUPS, SETTINGS_SECTION_LABEL, alertsTitle, parseSettingsSection, placementHits, sectionState, settingsAlerts, type SettingsSection } from './clip-settings.ts'
import type { Settings, Status } from './clip.ts'

const settings = (p: Partial<Settings> = {}): Settings => ({
  clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto', instructions: '', language: 'fr', whisper_model: 'small',
  whisper_models: ['base', 'small'], max_source_min: 120, montage_auto: true, review: true, sub_bottom: 0.7, sub_side: 0.15, hook_top: 0.12,
  derush: 'light', access: { admin: true, relay: true }, quota: null,
  guest_projects_day: 3, guest_active: 1, guest_minutes_day: 90, guest_minutes_video: 45, guest_claude_day: 20, guest_keep: 10,
  model: 'claude-opus-5-5', model_suggest: 'claude-haiku-5-5', model_montage: 'claude-sonnet-5-5', model_review: 'claude-sonnet-5-5', effort: 'medium',
  has_key: true, key_hint: 'sk-ant-…a7F2', has_cookies: true, has_proxy: false, pc_url: '', pc_always: false, has_pc_token: false,
  models: ['claude-opus-5-5'], ...p,
})
const status = (p: Partial<Status> = {}): Status => ({ tools: { ffmpeg: true }, ready: true, disk: { free_gb: 180, total_gb: 400 }, ...p })
const texts = (id: SettingsSection, f: Parameters<typeof sectionState>[1]) => sectionState(id, f).parts.map(x => x.text)

test('sommaire : cinq groupes, chaque section une seule fois, avec son libellé', () => {
  assert.deepEqual(SETTINGS_GROUPS.map(g => g.label), ['Intelligence artificielle', 'Découpage', 'Sources', 'Accès', 'Serveur'])
  const all = SETTINGS_GROUPS.flatMap(g => g.sections)
  assert.equal(new Set(all).size, all.length)
  assert.deepEqual([...all].sort(), Object.keys(SETTINGS_SECTION_LABEL).sort())
  assert.equal(parseSettingsSection('relay'), 'relay')
  assert.equal(parseSettingsSection('inconnue'), null)
})

test('état de la clé et des dépenses', () => {
  assert.deepEqual(sectionState('key', { s: settings() }), { tone: 'ok', parts: [{ text: 'Clé ajoutée', vars: {} }, { text: '{model}', vars: { model: 'Opus 5.5' } }] })
  assert.deepEqual(sectionState('key', { s: settings({ has_key: false }) }).tone, 'warn')
  assert.deepEqual(texts('costs', { s: settings() }), [], 'dépenses pas encore lues : pas d’état')
  assert.deepEqual(sectionState('costs', { s: settings(), costs: { usd: 4.2, calls: 3 } }).parts, [{ text: '{usd} au total', vars: { usd: '4,2 $' } }])
  assert.deepEqual(texts('costs', { s: settings(), costs: { usd: 0, calls: 0 } }), ['Aucune dépense'])
})

test('état du découpage par défaut : IA, ou nombre, durée et style', () => {
  assert.deepEqual(texts('defaults', { s: settings() }), ['Clips + montage', 'Dérush léger'])
  assert.deepEqual(texts('defaults', { s: settings({ montage_auto: false, clips: 5 }) }), ['{n} clips', '20–60 s', 'Karaoké'])
  assert.deepEqual(texts('defaults', { s: settings({ has_key: false, min_sec: 7, max_sec: 9 }) }), ['Nombre auto', '{min}–{max} s', 'Karaoké'], 'sans clé, pas de montage par l’IA')
})

test('emplacement des sous-titres : zones des applis touchées ou non', () => {
  assert.deepEqual(placementHits({ sub_bottom: 0.7, sub_side: 0.15 }), [])
  assert.deepEqual(placementHits({ sub_bottom: 0.95, sub_side: 0.15 }), ['tiktok', 'reels', 'shorts'])
  assert.deepEqual(sectionState('placement', { s: settings({ sub_bottom: 0.95 }) }),
    { tone: 'warn', parts: [{ text: 'Sous l’interface de {platforms}', vars: { platforms: 'TikTok, Reels, Shorts' } }] })
  assert.equal(sectionState('placement', { s: settings() }).tone, 'ok')
})

test('transcription, YouTube, relais, Twitch, invités, serveur', () => {
  assert.deepEqual(texts('whisper', { s: settings() }), ['{model}', 'Français', '{n} min au plus'])
  assert.deepEqual(texts('youtube', { s: settings({ has_proxy: true }) }), ['Cookies et proxy'])
  assert.deepEqual(sectionState('youtube', { s: settings({ has_cookies: false }) }).tone, 'warn')
  assert.deepEqual(sectionState('youtube', { s: settings({ has_cookies: false, pc_url: 'https://pc', has_pc_token: true }) }).tone, 'muted', 'le relais suffit')
  assert.deepEqual(texts('relay', { s: settings() }), ['Non configuré'])
  assert.deepEqual(texts('relay', { s: settings({ pc_url: 'https://pc', has_pc_token: true, pc_always: true }) }), ['Configuré', 'Toujours par le PC'])
  assert.deepEqual(sectionState('twitch', { s: settings(), storage: { used_bytes: 95e9, max_bytes: 100e9 } }),
    { tone: 'warn', parts: [{ text: '{used} sur {max}', vars: { used: '95,0 Go', max: '100,0 Go' } }] })
  assert.deepEqual(texts('guests', { s: settings({ guest_projects_day: 1 }) }), ['1 projet par jour', '{n} min par jour'])
  assert.deepEqual(texts('server', { s: settings() }), [])
  assert.deepEqual(texts('server', { s: settings(), status: status() }), ['Prêt', '{n} Go libres'])
  assert.deepEqual(sectionState('server', { s: settings(), status: status({ ready: false }) }).tone, 'danger')
})

test('alertes : ce qui est à régler, du plus grave au moins grave', () => {
  assert.deepEqual(settingsAlerts({ s: settings(), status: status() }), [])
  const bad = settingsAlerts({
    s: settings({ has_key: false, has_cookies: false }), status: status({ ready: false, disk: { free_gb: 20, total_gb: 400 } }),
    storage: { used_bytes: 9.5e9, max_bytes: 10e9 },
  })
  assert.deepEqual(bad.map(a => [a.section, a.tone]), [['server', 'danger'], ['key', 'warn'], ['youtube', 'warn'], ['server', 'warn'], ['twitch', 'warn']])
  assert.deepEqual(bad[3].vars, { n: 20 })
  assert.deepEqual(alertsTitle(1), { text: '1 point à régler', vars: {} })
  assert.deepEqual(alertsTitle(3), { text: '{n} points à régler', vars: { n: 3 } })
})
