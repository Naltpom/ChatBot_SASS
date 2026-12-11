// FICHIER COPIÉ depuis shared/cm-core/post-kinds.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { PLATFORM_IDS, type PostKind } from './platforms.ts'
import {
  BY_ACCOUNT, DURATION_TEXTS, KIND_GLYPHS, LIMIT_KEYS, LIMIT_UNITS, POST_KIND_ORDER, POST_KIND_RULES,
  POST_KINDS, POST_KINDS_PAGE, POST_KINDS_TEXTS, RULE_COMBINED, RULE_TEXTS, SIZE_TEXTS, formatBytes, formatDuration,
  formatRule, kindDescription, kindLabel, kindPlatforms, kindRules, kindTakesFile, limitShape, readableDuration,
  readableSize, uploadRules, hideUnavailableKinds, kindAvailability, type KindAccount, type LimitKey, type LimitValue,
  type RuleFormat,
} from './post-kinds.ts'

const ALL_KINDS: Record<PostKind, true> = {
  video: true, image: true, text: true, carousel: true, story: true, audio: true, poll: true, long_text: true,
  thread: true, document: true,
}

test('chaque type a une ligne, une seule, avec libellé et description non vides', () => {
  assert.deepEqual([...POST_KIND_ORDER].sort(), Object.keys(ALL_KINDS).sort())
  assert.equal(new Set(POST_KIND_ORDER).size, POST_KIND_ORDER.length)
  for (const e of POST_KINDS) {
    assert.ok(e.label.trim(), `${e.kind} : libellé vide`)
    assert.ok(e.description.trim(), `${e.kind} : description vide`)
    assert.equal(kindLabel(e.kind), e.label)
    assert.equal(kindDescription(e.kind), e.description)
  }
})

test('ordre des types : celui des lignes, vidéo en premier', () => {
  assert.deepEqual(POST_KIND_ORDER, POST_KINDS.map(e => e.kind))
  assert.deepEqual(POST_KIND_ORDER, ['video', 'image', 'text', 'carousel', 'story', 'audio', 'poll', 'long_text', 'thread', 'document'])
})

test('règles : types et plateformes connus, couples uniques, chaque type a au moins une plateforme', () => {
  const pairs = POST_KIND_RULES.map(r => `${r.kind}|${r.platform}`)
  assert.equal(new Set(pairs).size, pairs.length)
  for (const r of POST_KIND_RULES) {
    if (r.kind === '*') { assert.equal(r.platform, '*'); continue }
    assert.ok(r.kind in ALL_KINDS, r.kind)
    assert.ok((PLATFORM_IDS as readonly string[]).includes(r.platform), `${r.kind} : plateforme ${r.platform}`)
  }
  for (const k of POST_KIND_ORDER) assert.ok(POST_KIND_RULES.some(r => r.kind === k), `${k} sans plateforme`)
})

test('aucune clé de limite sans modèle de phrase, et forme de valeur accordée à son unité', () => {
  for (const key of LIMIT_KEYS) assert.ok(Object.keys(RULE_TEXTS[key]).length, `${key} sans modèle`)
  for (const r of POST_KIND_RULES) {
    for (const [key, value] of Object.entries(r.limits) as [LimitKey, LimitValue][]) {
      assert.ok((LIMIT_KEYS as readonly string[]).includes(key), `${r.kind}/${r.platform} : clé ${key} inconnue`)
      const shape = limitShape(value)
      assert.ok(RULE_TEXTS[key][shape], `${r.kind}/${r.platform} : ${key} (${shape}) sans modèle`)
      const unit = LIMIT_UNITS[key]
      if (unit === null) assert.ok(shape === 'yes' || shape === 'no', `${key} : oui ou non attendu`)
      else if (unit === 'list') assert.equal(shape, 'list', key)
      else assert.ok(['max', 'range', 'min'].includes(shape), `${key} : nombre attendu`)
    }
    for (const k of r.by_account ?? []) assert.ok(k in r.limits, `${r.kind}/${r.platform} : by_account ${k} sans limite`)
  }
  for (const c of RULE_COMBINED) assert.equal(c.keys.length, c.vars.length)
})

test('notes et descriptions sans chiffre : les chiffres ne viennent que des limites', () => {
  const texts = [...POST_KINDS.map(e => e.description), ...POST_KIND_RULES.flatMap(r => r.notes ?? [])]
  assert.deepEqual(texts.filter(s => /\d/.test(s)), [])
})

test('vidéo YouTube : une phrase Short / vidéo longue / chaîne non vérifiée, selon le compte', () => {
  const rules = kindRules('video', 'youtube')
  const line = rules.find(r => r.values.short)
  assert.ok(line)
  assert.equal(line.text, 'Short jusqu’à {short} ; au-delà, vidéo jusqu’à {long} ({unverified} si la chaîne n’est pas vérifiée)')
  assert.deepEqual(line.values, {
    short: { value: 180, unit: 'sec' }, long: { value: 43200, unit: 'sec' }, unverified: { value: 900, unit: 'sec' },
  })
  assert.equal(line.byAccount, true)
  assert.equal(rules.filter(r => r.key === 'duration_sec' || r.key === 'unverified_max_sec').length, 1)
  assert.deepEqual(rules.map(r => r.key), ['formats', 'duration_sec', 'max_bytes', 'note', 'note'])
})

test('règles d’un couple : phrases dans l’ordre des clés, valeurs avec unité, notes à la fin', () => {
  assert.deepEqual(kindRules('video', 'instagram').slice(0, 3), [
    { key: 'formats', text: 'Formats : {list}', values: { list: { value: ['MP4', 'MOV'], unit: 'list' } }, byAccount: false },
    { key: 'duration_sec', text: 'Durée : de {min} à {max}', values: { min: { value: 3, unit: 'sec' }, max: { value: 900, unit: 'sec' } }, byAccount: false },
    { key: 'max_bytes', text: 'Fichier de {max} au plus', values: { max: { value: 314572800, unit: 'bytes' } }, byAccount: false },
  ])
  const tiktok = kindRules('video', 'tiktok')
  assert.deepEqual(tiktok.find(r => r.key === 'duration_sec'),
    { key: 'duration_sec', text: 'Durée : {max} au plus', values: { max: { value: 600, unit: 'sec' } }, byAccount: true })
  assert.equal(kindRules('video', 'facebook')[1].text, 'Reel jusqu’à {reel} ; au-delà, vidéo classique jusqu’à {long}')
  assert.deepEqual(kindRules('audio', 'podcast')[1].values, { min: { value: 1, unit: 'sec' } })
  assert.deepEqual(kindRules('carousel', 'facebook').find(r => r.key === 'items_videos'),
    { key: 'items_videos', text: 'Photos seulement, pas de vidéo', values: {}, byAccount: false })
  const poll = kindRules('poll', 'threads')
  assert.deepEqual(poll.map(r => r.key), ['chars', 'choices', 'choice_bytes', 'note'])
})

test('plateforme ou type inconnus, ligne globale : sans règle', () => {
  assert.deepEqual(kindRules('video', 'mastodon'), [])
  assert.deepEqual(kindRules('hologram', 'youtube'), [])
  assert.deepEqual(kindRules('*', '*'), [])
  assert.equal(kindLabel('hologram'), 'hologram')
  assert.equal(kindDescription('hologram'), '')
})

test('ligne globale : taille d’un fichier envoyé à cm, plafond du serveur à la place de celui du référentiel', () => {
  const rule = (value: number) => [{ key: 'max_bytes', text: 'Fichier de {max} au plus', values: { max: { value, unit: 'bytes' } }, byAccount: false }]
  assert.deepEqual(uploadRules(), rule(1024 ** 3))
  assert.deepEqual(uploadRules(null), rule(1024 ** 3))
  assert.deepEqual(uploadRules(0), rule(1024 ** 3))
  assert.deepEqual(uploadRules(500 * 1024 ** 2), rule(500 * 1024 ** 2))
})

test('types qui prennent un fichier : ceux dont une plateforme fixe les formats', () => {
  assert.deepEqual(POST_KIND_ORDER.filter(kindTakesFile), ['video', 'image', 'carousel', 'story', 'audio', 'document'])
  assert.equal(kindTakesFile('hologram'), false)
})

test('plateformes d’un type : référentiel sans post_kinds, sinon post_kinds, ordre du registre, inconnue à la fin', () => {
  assert.deepEqual(kindPlatforms('video').map(p => p.platform), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  assert.deepEqual(kindPlatforms('carousel', null).map(p => p.platform), ['instagram', 'threads', 'facebook', 'linkedin'])
  const got = kindPlatforms('video', { video: ['mastodon', 'instagram', 'tiktok', 'instagram'] })
  assert.deepEqual(got.map(p => [p.platform, p.label]), [['tiktok', 'TikTok'], ['instagram', 'Instagram'], ['mastodon', 'mastodon']])
  assert.deepEqual(got[2].rules, [])
  assert.deepEqual(got[1].rules, kindRules('video', 'instagram'))
  assert.deepEqual(kindPlatforms('poll', { video: ['tiktok'] }), [])
  assert.deepEqual(kindPlatforms('poll', { poll: [] }), [])
  assert.deepEqual(kindPlatforms('hologram'), [])
})

test('durée lisible : heures, minutes ou secondes entières', () => {
  assert.deepEqual(readableDuration(43200), { text: DURATION_TEXTS.h, n: 12 })
  assert.deepEqual(readableDuration(900), { text: DURATION_TEXTS.min, n: 15 })
  assert.deepEqual(readableDuration(180), { text: '{n}\u00a0min', n: 3 })
  assert.deepEqual(readableDuration(90), { text: '{n}\u00a0s', n: 90 })
  assert.deepEqual(readableDuration(3), { text: '{n}\u00a0s', n: 3 })
})

test('durées et tailles : espace insécable entre le nombre et l’unité', () => {
  for (const text of [...Object.values(DURATION_TEXTS), ...Object.values(SIZE_TEXTS)]) assert.match(text, /^\{n\}\u00a0\S+$/)
})

test('taille lisible en unités binaires : la plus grande unité atteinte, une décimale au plus', () => {
  assert.deepEqual(
    [readableSize(1024 ** 3), readableSize(314572800), readableSize(8388608), readableSize(76800), readableSize(25), readableSize(1.5 * 1024 ** 3)],
    [{ text: SIZE_TEXTS.gb, n: 1 }, { text: '{n}\u00a0Mo', n: 300 }, { text: '{n}\u00a0Mo', n: 8 }, { text: '{n}\u00a0Ko', n: 75 }, { text: '{n}\u00a0o', n: 25 }, { text: '{n}\u00a0Go', n: 1.5 }],
  )
})

const fill: RuleFormat['t'] = (text, values) => (values ? text.replaceAll(/\{(\w+)\}/g, (m, k: string) => (k in values ? String(values[k]) : m)) : text)
const F: RuleFormat = { t: fill, num: n => String(n).replace('.', ',') }
const sentences = (kind: string, platform: string) => kindRules(kind, platform).map(r => formatRule(r, F))

test('mise en forme : durées, tailles, nombres avec la fonction du projet', () => {
  assert.equal(formatBytes(76800, F), '75\u00a0Ko')
  assert.equal(formatBytes(314572800, F), '300\u00a0Mo')
  assert.equal(formatBytes(1024 ** 3, F), '1\u00a0Go')
  assert.equal(formatBytes(1.5 * 1024 ** 3, F), '1,5\u00a0Go')
  assert.equal(formatDuration(43200, F), '12\u00a0h')
  assert.equal(formatDuration(90, F), '90\u00a0s')
  const seen: string[] = []
  formatBytes(25, { ...F, t: (text, values) => { seen.push(text); return fill(text, values) } })
  assert.deepEqual(seen, ['{n}\u00a0o'])
})

test('phrases finales : modèle, valeurs mises en forme, listes jointes par « , »', () => {
  assert.deepEqual(sentences('video', 'youtube'), [
    'Formats : MP4, MOV, WebM',
    'Short jusqu’à 3\u00a0min ; au-delà, vidéo jusqu’à 12\u00a0h (15\u00a0min si la chaîne n’est pas vérifiée)',
    'Fichier de 1\u00a0Go au plus',
    'Short : vidéo verticale ou carrée.',
    'Short ou vidéo au choix dans les options ; sans choix, le format suit la durée.',
  ])
  assert.deepEqual(sentences('video', 'linkedin'), ['Formats : MP4', 'Durée : de 3\u00a0s à 30\u00a0min', 'Fichier de 75\u00a0Ko à 500\u00a0Mo'])
  assert.deepEqual(sentences('video', 'instagram').slice(1, 3), ['Durée : de 3\u00a0s à 15\u00a0min', 'Fichier de 300\u00a0Mo au plus'])
  assert.equal(sentences('video', 'podcast')[1], 'Durée : 1\u00a0s au moins')
  assert.equal(sentences('long_text', 'threads')[0], '10000 caractères au plus')
  assert.deepEqual(sentences('carousel', 'facebook'), ['Formats : JPEG, PNG', 'Image de 10\u00a0Mo au plus', 'De 2 à 10 éléments', 'Photos seulement, pas de vidéo'])
  const tiktok = kindRules('video', 'tiktok')
  assert.deepEqual(tiktok.filter(r => r.byAccount).map(r => formatRule(r, F)), ['Durée : 10\u00a0min au plus'])
  assert.deepEqual(uploadRules(500 * 1024 ** 2).map(r => formatRule(r, F)), ['Fichier de 500\u00a0Mo au plus'])
})

const acc = (platform: string, extra: Partial<KindAccount> = {}): KindAccount => ({ platform, can_publish: true, mode: 'api', ...extra })
const OPEN = { video: ['tiktok', 'linkedin'], image: ['instagram', 'threads', 'facebook', 'linkedin'], story: ['instagram', 'facebook'], document: ['linkedin'], poll: [] }

test('type disponible dès qu’un compte où je publie le reçoit ; sinon le réseau à connecter', () => {
  assert.deepEqual(kindAvailability('document', [acc('linkedin')], OPEN), { available: true, reason: null })
  assert.deepEqual(kindAvailability('document', [acc('tiktok')], OPEN),
    { available: false, reason: { text: 'Connectez un compte {platform}', values: { platform: 'LinkedIn' } } })
  assert.deepEqual(kindAvailability('story', [], OPEN),
    { available: false, reason: { text: 'Connectez un compte {platforms} ou {last}', values: { platforms: 'Instagram', last: 'Facebook' } } })
  assert.deepEqual(kindAvailability('image', [], OPEN).reason?.values, { platforms: 'Instagram, Threads, Facebook', last: 'LinkedIn' })
})

test('comptes qui ne comptent pas : lecture seule, sans droit de publier, réseau fermé au compte', () => {
  for (const a of [acc('linkedin', { role: 'viewer' }), acc('linkedin', { can_publish: false }), acc('linkedin', { can_post: false })]) {
    assert.equal(kindAvailability('document', [a], OPEN).available, false)
  }
})

test('Instagram géré par la routine : Reel seulement, sauf si un autre compte reçoit le type', () => {
  const routine = acc('instagram', { mode: 'routine' })
  assert.deepEqual(kindAvailability('story', [routine], OPEN),
    { available: false, reason: { text: 'Reel seulement : compte géré par la routine', values: {} } })
  assert.equal(kindAvailability('story', [routine, acc('facebook')], OPEN).available, true)
})

test('vidéo toujours disponible ; type fermé partout ; sans post_kinds, natures du registre', () => {
  assert.deepEqual(kindAvailability('video', [], OPEN), { available: true, reason: null })
  assert.deepEqual(kindAvailability('poll', [acc('threads')], OPEN).reason, { text: 'Aucune plateforme ne propose ce type pour l’instant.', values: {} })
  assert.equal(kindAvailability('image', [acc('threads')], null).available, true)
  assert.equal(kindAvailability('image', [acc('instagram')], null).available, false)
})

test('préférence « types indisponibles masqués » : vraie seulement si le serveur dit true', () => {
  assert.equal(hideUnavailableKinds({ open: 'last', hide_unavailable_kinds: true }), true)
  for (const raw of [{ hide_unavailable_kinds: false }, { hide_unavailable_kinds: 'true' }, {}, null, 'x']) assert.equal(hideUnavailableKinds(raw), false)
})

test('un glyphe plein par type : tracé SVG absolu dans la case 24 × 24, tous différents', () => {
  assert.deepEqual(Object.keys(KIND_GLYPHS), [...POST_KIND_ORDER])
  assert.equal(new Set(Object.values(KIND_GLYPHS)).size, POST_KIND_ORDER.length)
  for (const [kind, d] of Object.entries(KIND_GLYPHS)) {
    assert.match(d, /^M[\d.]+ [\d.]+[MmLlHhVvCcSsQqAaZz\d.\s-]*z$/, kind)
    const absolute = [...d.matchAll(/M([\d.]+) ([\d.]+)/g)].flatMap(m => [Number(m[1]), Number(m[2])])
    assert.ok(absolute.every(n => n >= 0 && n <= 24), kind)
  }
})

test('blocs JSON : une ligne JSON valide par type et par couple, entre leurs marqueurs', () => {
  const text = readFileSync(new URL('./post-kinds.ts', import.meta.url), 'utf8')
  const block = (name: string) => {
    const start = `// ${name}:debut`, end = `// ${name}:fin`
    assert.ok(text.includes(start) && text.includes(end), name)
    return text.split(start)[1].split(end)[0].split('\n').map(l => l.trim()).filter(Boolean)
      .map(l => JSON.parse(l.replace(/,$/, '')))
  }
  assert.deepEqual(block('POST_KINDS'), POST_KINDS)
  assert.deepEqual(block('POST_KIND_RULES'), POST_KIND_RULES)
})

test('textes à traduire : libellés, descriptions, notes, modèles, mentions, durées et tailles', () => {
  const want = [
    ...POST_KINDS.flatMap(e => [e.label, e.description]), ...POST_KIND_RULES.flatMap(r => r.notes ?? []),
    ...Object.values(RULE_TEXTS).flatMap(t => Object.values(t)), ...RULE_COMBINED.map(c => c.text), BY_ACCOUNT,
    ...Object.values(DURATION_TEXTS), ...Object.values(SIZE_TEXTS),
  ]
  assert.deepEqual(want.filter(s => !POST_KINDS_TEXTS.includes(s)), [])
  assert.equal(POST_KINDS_PAGE, '/types-de-publication')
})
