// FICHIER COPIÉ depuis shared/cm-core/apps/accueil/landing/vision.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { VISION_DEPART, VISION_STATUTS, VISION_STATUT_LABEL, VISION_TEXTES, deplacer, texteVision, visionDepart } from './vision.ts'

test('contenu de repli : rangs 1…n, états connus, textes publics seulement, rien d’écarté', () => {
  assert.ok(VISION_DEPART.length >= 5)
  VISION_DEPART.forEach((l, i) => {
    assert.equal(l.rank, i + 1)
    assert.ok(VISION_STATUTS.includes(l.status), l.network)
    assert.notEqual(l.status, 'dropped', `${l.network} : une ligne écartée n’est pas publique au départ`)
    assert.ok(l.network.trim(), 'réseau vide')
    const permis = new Set(['id', 'rank', 'status', 'updated_at', ...VISION_TEXTES, ...VISION_TEXTES.map(c => `${c}_en`)])
    assert.deepEqual(Object.keys(l).filter(k => !permis.has(k)), [], `${l.network} : champ interne dans le repli`)
    for (const c of VISION_TEXTES) if (l[c]) assert.ok(l[`${c}_en`], `${l.network} : ${c}_en manquant`)
  })
  assert.equal(new Set(VISION_DEPART.map(l => l.id)).size, VISION_DEPART.length)
  // Hors de portée : jamais sur la page publique de départ.
  for (const masque of ['Chine', 'WhatsApp', 'Plateformes pour adultes']) assert.ok(!VISION_DEPART.some(l => l.network === masque), masque)
  assert.equal(visionDepart().entries.length, VISION_DEPART.length)
})

test('chaque état a son libellé', () => {
  assert.deepEqual(Object.keys(VISION_STATUT_LABEL).sort(), [...VISION_STATUTS].sort())
})

test('texte dans la langue de la page, le français si l’anglais est vide', () => {
  const l = { ...VISION_DEPART[0], detail: 'Précision', detail_en: '  ', audience: 'Beaucoup', audience_en: 'Many' }
  assert.equal(texteVision(l, 'audience', 'en'), 'Many')
  assert.equal(texteVision(l, 'audience', 'fr'), 'Beaucoup')
  assert.equal(texteVision(l, 'detail', 'en'), 'Précision')
  assert.equal(texteVision({ ...l, detail: null, detail_en: null }, 'detail', 'en'), null)
})

test('déplacer une ligne : monter, descendre, glisser, bords', () => {
  const ids = [10, 20, 30, 40]
  assert.deepEqual(deplacer(ids, 30, { delta: -1 }), [10, 30, 20, 40])
  assert.deepEqual(deplacer(ids, 10, { delta: 1 }), [20, 10, 30, 40])
  assert.equal(deplacer(ids, 10, { delta: -1 }), null)
  assert.equal(deplacer(ids, 40, { delta: 1 }), null)
  assert.deepEqual(deplacer(ids, 40, { vers: 0 }), [40, 10, 20, 30])
  assert.deepEqual(deplacer(ids, 10, { vers: 3 }), [20, 30, 40, 10])
  assert.equal(deplacer(ids, 20, { vers: 1 }), null)
  assert.equal(deplacer(ids, 99, { delta: 1 }), null)
  assert.deepEqual(ids, [10, 20, 30, 40], 'la liste donnée n’est pas modifiée')
})
