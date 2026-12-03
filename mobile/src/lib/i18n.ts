// Langue de l'app (français ou anglais), commune au site et à l'app (cm/src/i18n/index.ts : mêmes règles).
//
// Le français est la langue source : chaque texte est écrit en français dans le code et passé à t().
//   t('Nouvelle publication')        → « New post » en anglais
//   t('{n} comptes', { n: 3 })       → « 3 accounts » ; {n} est remplacé dans les deux langues
// Traductions anglaises : src/i18n/en/*.ts (même clé = le texte français), propres à l'app, au-dessus du dictionnaire
// commun au site et à l'app (core/i18n-en.ts → EN_SHARED, shared/cm-core/). Texte absent : affiché en français
// (`npm run i18n:check` liste les manquants).
// Moteur (recherche, modèles {nom}, locale) commun au site et à l'app : core/i18n.ts (shared/cm-core/) ; ici, la
// langue du téléphone et le choix de l'utilisateur. Chaque fichier src/i18n/en/*.ts doit être importé et étalé
// dans EN ci-dessous (`npm run i18n:check` le vérifie : stats.ts, oublié, ne s'affichait jamais).
// Choix : Réglages → Apparence → Langue (« Comme le téléphone » par défaut), enregistré sur le compte.
import common from '../i18n/en/common'
import part1 from '../i18n/en/part1'
import part2 from '../i18n/en/part2'
import part3 from '../i18n/en/part3'
import part4 from '../i18n/en/part4'
import part5 from '../i18n/en/part5'
import securite from '../i18n/en/securite'
import notifications from '../i18n/en/notifications'
import partage from '../i18n/en/partage'
import comptes from '../i18n/en/comptes'
import navigation from '../i18n/en/navigation'
import launch from '../i18n/en/launch'
import meta from '../i18n/en/meta'
import planningMenu from '../i18n/en/planning-menu'
import stats from '../i18n/en/stats'
import { langOfTag, langOptions, localeOf, makeT, resolveLang, type Lang, type LangPref, type Translate } from '../core/i18n.ts'
import { EN_SHARED } from '../core/i18n-en.ts'

export type { Lang, LangPref, Translate }

// Le dictionnaire propre de l'app passe sur le commun ; une surcharge doit être déclarée (`npm run i18n:check`).
const EN: Record<string, string> = { ...EN_SHARED, ...common, ...part1, ...part2, ...part3, ...part4, ...part5,
  ...securite, ...notifications, ...partage, ...comptes, ...navigation, ...launch, ...meta, ...planningMenu, ...stats }

// Langue du téléphone : donnée par ui/theme.tsx (expo-localization) au démarrage. Ce fichier n'importe rien de
// natif pour rester utilisable dans les tests (node --test), où tout est en français.
let device = 'fr-FR'
export function setDeviceTag(tag: string | null | undefined) { if (tag) device = tag }
const deviceTag = () => device
export const systemLang = (): Lang => langOfTag(deviceTag())
export const resolve = (pref: LangPref | null | undefined): Lang => resolveLang(pref, systemLang())

let lang: Lang = systemLang()
export const getLang = (): Lang => lang
/** Appelé par ThemeProvider (choix relu ou changé) ; l'app se réaffiche entièrement (clé de langue). */
export function setLang(l: Lang) { lang = l }

/** Le texte dans la langue choisie ; {nom} remplacés par les valeurs données (moteur commun : core/i18n.ts). */
export const t: Translate = makeT(EN, getLang)

/** Locale des dates et nombres : celle du téléphone si elle est dans la langue choisie, sinon fr-FR / en-US. */
export const locale = (): string => localeOf(deviceTag(), lang)

/** Options du réglage « Langue », les mêmes que sur le site (règle commune, core/i18n.ts). */
export const langChoices = (): [LangPref, string][] => langOptions(t)
