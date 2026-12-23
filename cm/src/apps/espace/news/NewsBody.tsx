import ReactMarkdown from 'react-markdown'
import { Link } from 'react-router-dom'

/** Markdown simple (paragraphes, listes, gras, liens) : user stories et leurs commentaires. */
export function NewsBody({ text }: { text: string }) {
  return (
    <div className="news-body">
      <ReactMarkdown components={{
        a: ({ href, children }) => href?.startsWith('/') ? <Link to={href}>{children}</Link>
          : <a href={href} target="_blank" rel="noreferrer">{children}</a>,
        h1: ({ children }) => <p className="strong">{children}</p>,
        h2: ({ children }) => <p className="strong">{children}</p>,
        h3: ({ children }) => <p className="strong">{children}</p>,
        img: () => null,
      }}>{text}</ReactMarkdown>
    </div>
  )
}
