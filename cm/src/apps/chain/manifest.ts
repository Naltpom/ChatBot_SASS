import { defineApp } from '../define.ts'

const editor = () => import('./rules/RuleEditorPage')

export default defineApp({
  id: 'chain',
  gated: true,
  routes: [
    { path: '/chain', page: () => import('./rules/RulesPage'), title: 'Chain Maker', tabTitle: 'Chain Maker', backLabel: 'Retour aux automatisations' },
    { path: '/chain/:id', page: () => import('./rules/RulePage'), title: 'Automatisation', back: '/chain', backLabel: 'Retour à l’automatisation' },
    { path: '/chain/new', page: editor, title: 'Nouvelle automatisation', tabTitle: 'Nouvelle automatisation', back: '/chain' },
    { path: '/chain/:id/edit', page: editor, title: 'Modifier l’automatisation', back: p => `/chain/${p.id}` },
  ],
})
