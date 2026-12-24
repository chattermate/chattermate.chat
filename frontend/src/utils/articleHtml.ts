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


import DOMPurify from 'dompurify'
import { resolveUploadUrl } from '@/config/api'
import { EMBED_SANDBOX, isEmbedUrl } from '@/utils/embedFrames'

/** Where the team's help center lives in the dashboard; article links point here. */
export const READER_PATH = '/help-center'

const EXTERNAL_LINK = /^(https?:|mailto:)/i
const WEB_IMAGE = /^https?:/i

// A frame that isn't one we allow, or a video that isn't an https file, is removed
const VIDEO_FILE = /^https:\/\//i

// Its own instance: the app-wide one strips every image (utils/sanitize.ts),
// and articles are written with screenshots.
const purifier = DOMPurify(window)

purifier.addHook('afterSanitizeAttributes', (node) => {
  const element = node as Element
  if (element.tagName === 'IMG') {
    const src = element.getAttribute('src') || ''
    // Uploads are stored as API paths; the dashboard is on another origin
    if (src.startsWith('/') && !src.startsWith('//')) element.setAttribute('src', resolveUploadUrl(src))
    else if (!WEB_IMAGE.test(src)) element.remove()
    element.setAttribute('loading', 'lazy')
    return
  }
  if (element.tagName === 'IFRAME') {
    if (!isEmbedUrl(element.getAttribute('src'))) element.remove()
    element.setAttribute('sandbox', EMBED_SANDBOX)
    element.setAttribute('loading', 'lazy')
    return
  }
  if (element.tagName === 'VIDEO') {
    if (!VIDEO_FILE.test(element.getAttribute('src') || '')) element.remove()
    element.setAttribute('controls', '')
    element.setAttribute('preload', 'metadata')
    return
  }
  if (element.tagName !== 'A') return
  const href = element.getAttribute('href') || ''
  if (readerLink(href)) return
  if (EXTERNAL_LINK.test(href)) {
    element.setAttribute('target', '_blank')
    element.setAttribute('rel', 'noopener noreferrer nofollow')
  } else {
    element.removeAttribute('href')
  }
})

const CONFIG = {
  ALLOWED_TAGS: [
    'p', 'br', 'hr', 'strong', 'b', 'em', 'i', 'u', 's', 'del', 'code', 'pre', 'blockquote',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'a', 'img', 'iframe', 'video',
    'table', 'thead', 'tbody', 'tr', 'th', 'td',
  ],
  ALLOWED_ATTR: [
    'href', 'src', 'alt', 'title', 'colspan', 'rowspan',
    'allow', 'allowfullscreen', 'referrerpolicy', 'controls', 'playsinline', 'aria-label',
  ],
  ALLOW_DATA_ATTR: false,
}

/**
 * An article body made safe to render with v-html. The server already
 * sanitized it; this is the second line, and the place images get their
 * absolute address and outside links open in a new tab.
 */
export function sanitizeArticleHtml(html: string): string {
  return purifier.sanitize(html, CONFIG) as string
}

/** The dashboard route for a link to another article (or the reader's home), else null. */
export function readerLink(href: string | null | undefined): string | null {
  if (!href) return null
  if (href === READER_PATH || href === `${READER_PATH}/`) return READER_PATH
  return href.startsWith(`${READER_PATH}/a/`) ? href : null
}
