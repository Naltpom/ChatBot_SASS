// Page publique /connecteur-mcp : le connecteur MCP de cm expliqué à qui ne connaît pas le MCP (ce qu'il permet, comment
// le brancher, publier depuis un agent, liste des outils, sécurité ; contrat : docs/CM_MCP_UTILISATEUR.md). Mise en page
// et classes de /fonctionnalites et /vision. PRÉ-RENDUE au build (src/prerender.tsx, scripts/prerender.mjs) : la liste
// des outils vient de core/apps/accueil/landing/mcp-tools.ts, instantané du registre de l'API vérifié par
// api/tests/test_cm_user_mcp_tools_list.py.
import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import LangSwitch from '../LangSwitch'
import { BrandMark } from '../../../ui/ui'
import { aiSettingsWebPath } from '../../../core/apps/espace/settings/ai-settings.ts'
import { APPS } from '../../../core/socle/apps.ts'
import { AGENT_PUBLISH, AGENT_PUBLISH_STEPS, LEVEL_TEXT } from '../../../core/socle/mcp-access.ts'
import { mcpToolSections, mcpToolsOf, type McpTool } from '../../../core/apps/accueil/landing/mcp-tools.ts'
import { t } from '../../../lib/i18n'
import { localPath } from '../public-links'
import { CONNECTOR_URL, SECURITY_POINTS, assistantGuides, type AssistantGuide } from './mcp-connector-logic'
import './landing.css'
import './features.css'
import './vision.css'

const SETTINGS = aiSettingsWebPath('mcp')

function Guide({ g }: { g: AssistantGuide }) {
  return (
    <li className="fx-card">
      <h3 className="fx-card-name">{g.name}</h3>
      {g.link && (
        <a className="vx-link" href={g.link.href} {...(g.link.newTab ? { target: '_blank', rel: 'noopener noreferrer' } : {})}>
          {t(g.link.label, { app: g.name })} →
        </a>
      )}
      {g.command && <code className="secret">{g.command}</code>}
      {g.steps.map(s => <span key={s} className="fx-card-detail">{t(s)}</span>)}
    </li>
  )
}

function ToolList({ tools }: { tools: McpTool[] }) {
  return (
    <ul className="list">
      {tools.map(x => (
        <li key={x.name}>
          <span><strong>{t(x.label)}</strong><code className="fx-hint">{x.name}</code></span>
        </li>
      ))}
    </ul>
  )
}

/** Version courte de la carte « Publier depuis un agent » des réglages, où se trouve l'exemple complet à copier. */
function AgentPublish() {
  return (
    <section className="fx-wrap fx-block" aria-labelledby="mcp-agent">
      <h2 id="mcp-agent">{t(AGENT_PUBLISH.title)}</h2>
      <p className="fx-sub">{t(AGENT_PUBLISH.intro)}</p>
      <ol className="list">
        {AGENT_PUBLISH_STEPS.map(s => (
          <li key={s.tool}><span><strong>{t(s.text)}</strong><code className="fx-hint">{s.tool}</code></span></li>
        ))}
      </ol>
      <h3>{t(AGENT_PUBLISH.chatTitle)}</h3>
      <p className="fx-sub">{t(AGENT_PUBLISH.chat)}</p>
      <p><code className="secret">{t(AGENT_PUBLISH.prompt)}</code></p>
      <Link to={SETTINGS} className="vx-link">{t('Ouvrir Réglages → IA & MCP')} →</Link>
    </section>
  )
}

function Tools() {
  return (
    <section className="fx-wrap fx-block fx-compare" aria-labelledby="mcp-outils">
      <h2 id="mcp-outils">{t('Ce que l’assistant peut faire')}</h2>
      <p className="fx-sub">{t('La liste complète des outils du connecteur, app par app. En « Lecture seule », l’assistant n’a que les outils de lecture ; en « Lecture et actions », il a aussi les actions. Chaque outil vérifie vos droits, comme le bouton de l’app.')}</p>
      <div className="fx-cols">
        {mcpToolSections().map(s => (
          <div key={s.app} className="fx-col">
            <h3>{APPS[s.app].name}</h3>
            {s.levels.map(l => (
              <div key={l.level}>
                <h4 className="fx-col-sub">{t(LEVEL_TEXT[l.level])}</h4>
                <ToolList tools={l.tools} />
              </div>
            ))}
          </div>
        ))}
        <div className="fx-col fx-col-behind">
          <h3>{t('Pour toutes les connexions')}</h3>
          <ToolList tools={mcpToolsOf(null)} />
        </div>
      </div>
    </section>
  )
}

export default function McpConnector() {
  useEffect(() => {
    // Même titre que le pré-rendu (scripts/prerender.mjs → META).
    document.title = t('Connecteur MCP de Chapote CM : votre assistant IA branché sur vos réseaux')
    window.scrollTo(0, 0)
  }, [])

  return (
    <div className="lp fx vx">
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <header className="lp-top">
        <div className="lp-wrap lp-top-row">
          <Link to={localPath('/')} className="lp-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={32} /><span>Chapote CM</span></Link>
          <nav className="lp-nav fx-nav" aria-label={t('Sections')}>
            <Link to={localPath('/fonctionnalites')}>{t('Fonctionnalités')}</Link>
            <Link to={localPath('/vision')}>{t('Vision')}</Link>
          </nav>
          <Link to={localPath('/connexion')} className="lp-login">{t('Se connecter')}</Link>
          <LangSwitch />
        </div>
      </header>

      <main id="contenu">
        <section className="fx-hero" aria-labelledby="mcp-titre">
          <div className="fx-wrap fx-hero-in">
            <div className="fx-hero-text">
              <p className="fx-kicker">{t('Connecteur MCP')}</p>
              <h1 id="mcp-titre">{t('Votre assistant IA, branché sur Chapote CM')}</h1>
              <p className="fx-lead">{t('Le connecteur MCP relie votre assistant IA (Claude, ChatGPT, Perplexity, Mistral, VS Code, Cursor, ou un agent comme Claude Code) à votre compte Chapote CM. Il peut alors lire votre planning, vos statistiques et vos commentaires, et agir pour vous comme dans l’app.')}</p>
            </div>
            <div className="fx-hero-side">
              <span className="fx-view-note">{t('Adresse du connecteur')}</span>
              <code className="secret">{CONNECTOR_URL}</code>
              <p className="fx-view-note">{t('MCP (Model Context Protocol) : le standard ouvert qui permet à un assistant IA d’utiliser les outils d’un service, avec votre accord.')}</p>
            </div>
          </div>
        </section>

        <section className="fx-wrap fx-block" aria-labelledby="mcp-avant">
          <h2 id="mcp-avant">{t('Avant de commencer')}</h2>
          <p className="fx-sub">{t('Le connecteur MCP est inclus pour les comptes de la bêta. Ouvrez Réglages → IA & MCP, onglet MCP : si la rubrique n’apparaît pas, écrivez à l’équipe depuis « Donner mon avis », en bas de cette page. À la connexion de chaque assistant, vous choisissez les apps que vous lui confiez (Content Manager, Community Manager) et le niveau : lecture seule, ou lecture et actions.')}</p>
          <Link to={SETTINGS} className="vx-link">{t('Ouvrir Réglages → IA & MCP')} →</Link>
        </section>

        <section className="fx-wrap fx-block fx-compare" aria-labelledby="mcp-brancher">
          <h2 id="mcp-brancher">{t('Brancher votre assistant')}</h2>
          <p className="fx-sub">{t('Ajoutez l’adresse du connecteur dans votre assistant, puis autorisez l’accès sur la page de Chapote CM qui s’ouvre.')}</p>
          <ul className="fx-cards">{assistantGuides().map(g => <Guide key={g.id} g={g} />)}</ul>
          <p className="fx-sources">{t('Gemini et DeepSeek n’acceptent pas encore de connecteur personnalisé.')}</p>
        </section>

        <AgentPublish />

        <Tools />

        <section className="fx-wrap fx-block fx-compare" aria-labelledby="mcp-securite">
          <h2 id="mcp-securite">{t('Sécurité : vous gardez la main')}</h2>
          <ul className="fx-cards">
            {SECURITY_POINTS.map(([title, text]) => (
              <li key={title} className="fx-card">
                <h3 className="fx-card-name">{t(title)}</h3>
                <span className="fx-card-detail">{t(text)}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="fx-wrap fx-block fx-end" aria-labelledby="mcp-fin">
          <div className="fx-cta">
            <div>
              <h2 id="mcp-fin">{t('Prêt à brancher votre assistant ?')}</h2>
              <p>{t('Le connecteur se règle dans Réglages → IA & MCP, onglet MCP.')}</p>
            </div>
            <Link to={SETTINGS} className="lp-cta">{t('Ouvrir mes réglages IA & MCP')}</Link>
          </div>
          <nav className="fx-foot" aria-label={t('Légal')}>
            <LangSwitch />
            <Link to={localPath('/')}>{t('Accueil')}</Link>
            <Link to={localPath('/fonctionnalites')}>{t('Fonctionnalités')}</Link>
            <Link to={localPath('/vision')}>{t('Notre vision')}</Link>
            <Link to={localPath('/avis')}>{t('Donner mon avis')}</Link>
            <Link to={localPath('/privacy')}>{t('Confidentialité')}</Link>
            <Link to={localPath('/terms')}>{t('Conditions d’utilisation')}</Link>
            <Link to={localPath('/mentions-legales')}>{t('Mentions légales')}</Link>
          </nav>
        </section>
      </main>
    </div>
  )
}
