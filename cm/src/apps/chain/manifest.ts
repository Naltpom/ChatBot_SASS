import { defineApp } from '../define.ts'

const editor = () => import('../../pages/chain/RuleEditorPage')

export default defineApp({
  id: 'chain',
  gated: true,
  routes: [
    { path: '/chain', page: () => import('../../pages/chain/RulesPage'), title: 'Chain Maker', tabTitle: 'Chain Maker', backLabel: 'Retour aux automatisations' },
    { path: '/chain/:id', page: () => import('../../pages/chain/RulePage'), title: 'Automatisation', back: '/chain', backLabel: 'Retour à l’automatisation' },
    { path: '/chain/new', page: editor, title: 'Nouvelle automatisation', tabTitle: 'Nouvelle automatisation', back: '/chain' },
    { path: '/chain/:id/edit', page: editor, title: 'Modifier l’automatisation', back: p => `/chain/${p.id}` },
  ],
})
