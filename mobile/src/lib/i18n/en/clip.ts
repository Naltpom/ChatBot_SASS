// Traductions anglaises de Clip Maker, une partie par écran (clé = texte français exact passé à t()).
import core from './clip-core'
import parts from './clip-parts'
import newTab from './clip-new'
import jobs from './clip-jobs'
import project from './clip-project'
import studio from './clip-studio'
import preview from './clip-preview'
import montage from './clip-montage'
import moment from './clip-moment'
import schedule from './clip-schedule'
import settings from './clip-settings'

const en: Record<string, string> = { ...core, ...parts, ...newTab, ...jobs, ...project, ...studio, ...preview, ...montage, ...moment,
  ...schedule, ...settings }
export default en
