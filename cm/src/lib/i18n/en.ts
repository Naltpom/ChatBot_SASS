// Dictionnaire anglais complet, chargé à part : un visiteur en français ne le télécharge pas.
const files = import.meta.glob('./en/*.ts', { eager: true, import: 'default' }) as Record<string, Record<string, string>>
const shared = import.meta.glob('../../**/i18n.en.ts', { eager: true, import: 'default' }) as Record<string, Record<string, string>>

const EN: Record<string, string> = Object.assign({}, ...Object.values(shared), ...Object.values(files))
export default EN
