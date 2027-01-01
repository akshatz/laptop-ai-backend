import { Fragment, type ReactNode } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkBreaks from 'remark-breaks';
import remarkGfm from 'remark-gfm';

/** Just enough of the HTML tree react-markdown builds. */
type Node = { type: string; tagName?: string; value?: string; properties?: Record<string, unknown>; children?: Node[] };

// Source numbers ([2]) and the market data signal ("BUY: …") in an answer's text.
const MARKS = /(\[\d{1,2}\]|\b(?:BUY|HOLD|SELL)(?=:))/;

const safeHref = (url: string) =>
  // Escaped for CodeQL (js/xss-through-dom); escapes already in the address are kept.
  encodeURI(url).replace(/%25([0-9a-f]{2})/gi, '%$1');

/** Links source numbers and colours signals, everywhere but in code and existing links. */
const marks = (sources: { url: string }[]) => () => (tree: Node) => {
  const walk = (node: Node) => {
    if (!node.children || ['a', 'code', 'pre'].includes(node.tagName ?? '')) return;
    node.children = node.children.flatMap(child => {
      if (child.type !== 'text') { walk(child); return [child]; }
      return (child.value ?? '').split(MARKS).map((part, i): Node => {
        const text = { type: 'text', value: part };
        if (i % 2 === 0) return text;
        if (!part.startsWith('[')) {
          return { type: 'element', tagName: 'b', properties: { className: ['signal', part.toLowerCase()] }, children: [text] };
        }
        const url = sources[Number(part.slice(1, -1)) - 1]?.url;
        if (!url || !/^https?:/i.test(url)) return text;
        return { type: 'element', tagName: 'a', properties: { href: safeHref(url), title: url }, children: [text] };
      });
    });
  };
  walk(tree);
};

const link = (href: string | undefined, title: string | undefined, children: ReactNode) =>
  href ? <a href={href} title={title ?? href} target="_blank" rel="noreferrer">{children}</a> : <Fragment>{children}</Fragment>;

/** An answer's Markdown. Raw HTML is not rendered, and an image is only a link: loading it would tell
 * its server about the chat, and answers can repeat text from web pages. */
export default function Markdown({ text, sources = [] }: { text: string; sources?: { url: string }[] }) {
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkBreaks]}
        rehypePlugins={[marks(sources)]}
        components={{
          a: ({ href, title, children }) => link(href, title, children),
          img: ({ src, alt }) => link(src, undefined, alt || src),
          table: ({ children }) => <div className="table-scroll"><table>{children}</table></div>,
        }}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
