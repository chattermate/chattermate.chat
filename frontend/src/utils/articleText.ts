/*
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/



import type { ReaderArticle } from '@/types/helpCenterReader'
import { readerLink } from './articleHtml'

const BLOCKS = new Set([
  'P', 'DIV', 'BLOCKQUOTE', 'PRE', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6',
  'UL', 'OL', 'TABLE', 'HR',
])
const EXTERNAL_LINK = /^(https?:|mailto:)/i

/** A link's text, plus its address when the customer could open it and the text doesn't already say it. */
function linkText(element: Element, text: string): string {
  const href = element.getAttribute('href') || ''
  if (readerLink(href) || !EXTERNAL_LINK.test(href)) return text
  const shown = href.replace(/^mailto:/i, '')
  return !text.trim() || text.includes(shown) ? shown : `${text} (${shown})`
}

function listItemPrefix(item: Element): string {
  const list = item.parentElement
  if (list?.tagName !== 'OL') return '- '
  return `${Array.prototype.indexOf.call(list.children, item) + 1}. `
}

function textOf(node: Node, inPre: boolean): string {
  if (node.nodeType === Node.TEXT_NODE) {
    const text = node.textContent || ''
    return inPre ? text : text.replace(/\s+/g, ' ')
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return ''
  const element = node as Element
  const tag = element.tagName
  // Images and anything that is not text never reach the reply
  if (tag === 'IMG' || tag === 'SCRIPT' || tag === 'STYLE') return ''
  if (tag === 'BR') return '\n'
  const pre = inPre || tag === 'PRE'
  const inner = Array.from(element.childNodes, (child) => textOf(child, pre)).join('')
  if (tag === 'A') return linkText(element, inner)
  if (tag === 'LI') return `\n${listItemPrefix(element)}${inner.trim()}`
  if (tag === 'TR') return `\n${inner.trim()}`
  if (tag === 'TD' || tag === 'TH') return `${inner.trim()}\t`
  if (BLOCKS.has(tag)) return `\n\n${inner}\n\n`
  return inner
}

/**
 * An article body as plain text for a chat reply: paragraphs, list items and
 * table rows on their own lines, a link's address after its text when the
 * customer could open it, and no images. The HTML is parsed in a detached
 * document (nothing in it runs or loads) and only its text comes out, so no
 * markup can reach the reply.
 */
export function articleHtmlToText(html: string): string {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  return textOf(doc.body, false)
    .replace(/\t/g, ' | ')
    .replace(/[ \u00a0]+\n/g, '\n')
    .replace(/\n[ \u00a0]+/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

/**
 * What picking an article adds to a reply. While the help center is public the
 * customer gets the article's title and link; while it is kept for the team
 * they get the answer itself, since a link would not open for them.
 */
export function articleReplyText(article: ReaderArticle): string {
  if (article.public_url) return `${article.question}\n${article.public_url}`
  return articleHtmlToText(article.answer_html)
}
