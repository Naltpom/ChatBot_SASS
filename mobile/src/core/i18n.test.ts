// FICHIER COPIÉ depuis shared/cm-core/i18n.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { LANG_PREFS, fill, langOfTag, langOptions, localeOf, makeLookup, makeT, resolveLang, type Lang } from './i18n.ts'

// La fonction de traduction s'appelle `tr` ici : `npm run i18n:check` lit src/core/ et prendrait chaque appel
// littéral de t pour un texte de l'interface à traduire.
const DICT = {
  'Nouvelle publication': 'New post',
  'Échec': 'Failed',
  '{n} compte': '{n} account',
  'Vidéo trop longue ({max} au plus).': 'Video too long ({max} max).',
  'Statut de la publication : {s}': 'Post status: {s}',
}

test('fill : {nom} remplacés, valeur absente ou null gardée telle quelle', () => {
  assert.equal(fill('{n} vues, {x} et {y}', { n: 3, x: null }), '3 vues, {x} et {y}')
  assert.equal(fill('{n} vues', { n: 0 }), '0 vues')
  assert.equal(fill('{n} vues'), '{n} vues')
})

test('makeLookup : clé exacte, puis modèles d’au moins 12 caractères fixes, valeurs retraduites', () => {
  const lookup = makeLookup(DICT)
  assert.equal(lookup('Nouvelle publication'), 'New post')
  assert.equal(lookup('Vidéo trop longue (3 min au plus).'), 'Video too long (3 min max).')
  // La valeur reconnue est elle-même cherchée dans le dictionnaire.
  assert.equal(lookup('Statut de la publication : Échec'), 'Post status: Failed')
  // Modèle trop court (« {n} compte » : 6 caractères fixes) : jamais utilisé comme modèle.
  assert.equal(lookup('3 compte'), undefined)
  assert.equal(lookup('Texte inconnu'), undefined)
})

test('makeLookup : le modèle le plus précis gagne, quel que soit l’ordre du dictionnaire', () => {
  // Cas réel : `{ ...EN_SHARED, ...propres }` mettait « {platform} à reconnecter » (commun) avant « {n} comptes à
  // reconnecter » (propre) et le texte rempli prenait le premier.
  const a = { '{platform} à reconnecter': 'Reconnect {platform}', '{n} comptes à reconnecter': '{n} accounts to reconnect' }
  const b = { '{n} comptes à reconnecter': '{n} accounts to reconnect', '{platform} à reconnecter': 'Reconnect {platform}' }
  for (const d of [a, b]) {
    const lookup = makeLookup(d)
    assert.equal(lookup('3 comptes à reconnecter'), '3 accounts to reconnect')
    assert.equal(lookup('TikTok à reconnecter'), 'Reconnect TikTok')
  }
  // Autant de texte fixe : la clé dans l'ordre des caractères départage, pas l'ordre d'insertion.
  const c = { '{x} a été transféré.': 'X {x}', '{y} a été transféré.': 'Y {y}' }
  assert.equal(makeLookup(c)('Kiwi a été transféré.'), 'X Kiwi')
  assert.equal(makeLookup({ '{y} a été transféré.': 'Y {y}', '{x} a été transféré.': 'X {x}' })('Kiwi a été transféré.'), 'X Kiwi')
})

test('makeLookup : résultat gardé (même texte, même réponse, absent compris)', () => {
  const dict: Record<string, string> = { ...DICT }
  const lookup = makeLookup(dict)
  assert.equal(lookup('Vidéo trop longue (5 s au plus).'), 'Video too long (5 s max).')
  assert.equal(lookup('Inconnu pour l’instant'), undefined)
  // Les modèles sont construits une fois et les réponses gardées : un ajout ultérieur ne change rien (le
  // dictionnaire d'un projet est fixe une fois chargé).
  dict['Inconnu pour l’instant'] = 'Known'
  dict['Vidéo trop longue ({max} au plus).'] = 'Changed {max}'
  assert.equal(lookup('Vidéo trop longue (5 s au plus).'), 'Video too long (5 s max).')
  // La clé exacte reste lue à chaque fois.
  assert.equal(lookup('Inconnu pour l’instant'), 'Known')
})

test('makeT : langue relue à chaque appel, texte français par défaut, {nom} remplacés dans les deux langues', () => {
  let lang: Lang = 'fr'
  const tr = makeT(DICT, () => lang)
  assert.equal(tr('Nouvelle publication'), 'Nouvelle publication')
  assert.equal(tr('{n} compte', { n: 1 }), '1 compte')
  lang = 'en'
  assert.equal(tr('Nouvelle publication'), 'New post')
  assert.equal(tr('{n} compte', { n: 1 }), '1 account')
  assert.equal(tr('Pas traduit {x}', { x: 2 }), 'Pas traduit 2')
  assert.equal(tr('{n} compte', { n: null }), '{n} account')
})

test('langue et locale : tag du système, réglage, formats', () => {
  assert.equal(langOfTag('fr-CA'), 'fr')
  assert.equal(langOfTag('FR'), 'fr')
  assert.equal(langOfTag('en-GB'), 'en')
  assert.equal(langOfTag('de-DE'), 'en')
  assert.equal(resolveLang('fr', 'en'), 'fr')
  assert.equal(resolveLang('system', 'en'), 'en')
  assert.equal(resolveLang(null, 'fr'), 'fr')
  assert.equal(localeOf('fr-CA', 'fr'), 'fr-CA')
  assert.equal(localeOf('fr-CA', 'en'), 'en-US')
  assert.equal(localeOf('en-GB', 'en'), 'en-GB')
  assert.equal(localeOf('de-DE', 'fr'), 'fr-FR')
  assert.deepEqual(LANG_PREFS.map(l => l.id), ['system', 'fr', 'en'])
})

test('langOptions : « Automatique » traduit, les noms de langue jamais', () => {
  const en = makeT({ 'Automatique': 'Automatic', 'Français': 'French' }, () => 'en')
  assert.deepEqual(langOptions(en), [['system', 'Automatic'], ['fr', 'Français'], ['en', 'English']])
})
