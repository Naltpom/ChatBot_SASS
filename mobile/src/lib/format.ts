// Mise en forme (dans la langue choisie) et libellés communs (en français : t() à l'affichage) : façade de
// core/format.ts et core/dates.ts (shared/cm-core/, mêmes règles que le site), branchée sur la locale et la
// traduction de l'app.
import { makeFormat } from '../core/format.ts'
import { locale, t } from './i18n'

export const {
  num, short, signed, fmtTime, fmtDate, fmtDateTime, fmtDayTime, fmtDuration, fmtSize, relDay, pct, fmtAgo, greeting, endText,
} = makeFormat({ locale, t })
export { STATUS, TIKTOK_PRIVACY, TIKTOK_MUSIC_URL, TIKTOK_BC_URL, METRIC_LABEL } from '../core/format.ts'
export { dayKey, startOfWeek, addDays, cap, frameTime } from '../core/dates.ts'
