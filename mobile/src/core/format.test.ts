// FICHIER COPIÉ depuis shared/cm-core/format.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { METRIC_LABEL, STATUS, TIKTOK_PRIVACY, makeFormat } from './format.ts'
import { fill, makeT } from './i18n.ts'

// Traduction française des deux projets : le texte, {nom} remplacés (`fill`). Pas d'appel littéral de t ici :
// `npm run i18n:check` lit src/core/.
const fr = makeFormat({ locale: () => 'fr-FR', t: fill })
const nf = (loc: string, v: number) => new Intl.NumberFormat(loc).format(v)

test('nombres : —, entiers, courts, signés', () => {
  assert.equal(fr.num(null), '—')
  assert.equal(fr.num(12345), nf('fr-FR', 12345))
  assert.equal(fr.short(9999), nf('fr-FR', 9999))
  assert.equal(fr.short(12345), new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 }).format(12345))
  assert.equal(fr.signed(3), '+3')
  assert.equal(fr.signed(-3), nf('fr-FR', -3))
  assert.equal(fr.signed(0), '0')
})

test('formats de nombres refaits quand la locale change (l’app change de langue sans recharger)', () => {
  let loc = 'fr-FR'
  const f = makeFormat({ locale: () => loc, t: fill })
  assert.equal(f.num(1234.5), nf('fr-FR', 1234.5))
  loc = 'en-US'
  assert.equal(f.num(1234.5), '1,234.5')
})

test('fmtDuration : arrondie à la seconde avant de séparer les minutes', () => {
  assert.equal(fr.fmtDuration(65), '1 min 05')
  assert.equal(fr.fmtDuration(42.4), '42 s')
  assert.equal(fr.fmtDuration(119.6), '2 min 00')
  assert.equal(fr.fmtDuration(59.6), '1 min 00')
  assert.equal(fr.fmtDuration(null), '—')
  assert.equal(fr.fmtDuration(Number.NaN), '—')
})

test('pct et fmtSize : textes traduits par le projet', () => {
  assert.equal(fr.pct(null), '—')
  assert.equal(fr.pct(0.123), `${(12.3).toLocaleString('fr-FR')} %`)
  assert.equal(fr.pct(0.05), `${(5).toLocaleString('fr-FR', { minimumFractionDigits: 1 })} %`)
  assert.equal(fr.fmtSize(5 * 1024 ** 2), '5 Mo')
  assert.equal(fr.fmtSize(10), '1 Mo')
  assert.equal(fr.fmtSize(2.5 * 1024 ** 3), '2.5 Go')
  const en = makeFormat({ locale: () => 'en-US', t: makeT({ '{n} %': '{n}%', '{m} min {s}': '{m} min {s}', '{n} Mo': '{n} MB' }, () => 'en') })
  assert.equal(en.pct(0.123), '12.3%')
  assert.equal(en.fmtDuration(65), '1 min 05')
  assert.equal(en.fmtSize(3 * 1024 ** 2), '3 MB')
})

test('relDay et fmtAgo : jours proches et temps écoulé', () => {
  const now = Date.now()
  assert.equal(fr.relDay(new Date().toISOString()), "aujourd'hui")
  const tomorrow = new Date(); tomorrow.setDate(tomorrow.getDate() + 1)
  assert.equal(fr.relDay(tomorrow.toISOString()), 'demain')
  assert.equal(fr.fmtAgo(null), '')
  assert.equal(fr.fmtAgo(new Date(now - 30_000).toISOString()), 'à l’instant')
  assert.equal(fr.fmtAgo(new Date(now - 5 * 60_000 - 1000).toISOString()), 'il y a 5 min')
  assert.equal(fr.fmtAgo(new Date(now - 3 * 3600_000 - 1000).toISOString()), 'il y a 3 h')
  assert.equal(fr.fmtAgo(new Date(now - 30 * 3600_000).toISOString()), 'hier')
})

test('endText : quand, temps restant (moins de 48 h), dépassée', () => {
  const now = new Date(2026, 11, 3, 10, 0).getTime()
  const at = (h: number, m = 0, day = 3) => new Date(2026, 11, day, h, m).toISOString()
  assert.equal(fr.endText(null, now), null)
  assert.equal(fr.endText('pas une date', now), null)
  const soon = fr.endText(at(10, 30), now)!
  assert.equal(soon.when.startsWith('aujourd’hui à '), true)
  assert.deepEqual([soon.left, soon.late], ['dans 30 min', false])
  assert.equal(fr.endText(at(13, 5), now)!.left, 'dans 3 h 05')
  assert.equal(fr.endText(at(10, 0, 6), now)!.left, null)
  assert.equal(fr.endText(at(10, 0, 6), now)!.when.includes(' à '), true)
  assert.deepEqual(fr.endText(at(9), now)!.late, true)
  // Locale imposée (le site affiche l'heure en en-GB : 24 h aussi en anglais).
  const gb = fr.endText(at(15), now, 'en-GB')!
  assert.equal(gb.when.endsWith(new Date(at(15)).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })), true)
})

test('libellés communs en clés françaises', () => {
  assert.equal(STATUS.FAILED.label, 'Échec')
  assert.equal(STATUS.PUBLISHED.tone, 'ok')
  assert.equal(TIKTOK_PRIVACY.SELF_ONLY, 'Moi uniquement')
  assert.equal(METRIC_LABEL.views, 'Vues')
})
