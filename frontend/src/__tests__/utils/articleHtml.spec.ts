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


import { describe, expect, it } from 'vitest'
import { getApiUrl } from '@/config/api'
import { readerLink, sanitizeArticleHtml } from '@/utils/articleHtml'

describe('sanitizeArticleHtml', () => {
  it('keeps screenshots, served from the API', () => {
    const html = sanitizeArticleHtml('<p><img src="/api/v1/uploads/help_center/a.png" alt="Shot"></p>')
    const img = new DOMParser().parseFromString(html, 'text/html').querySelector('img')!
    expect(img.getAttribute('src')).toBe(`${getApiUrl().replace(/\/api\/v1\/?$/, '')}/api/v1/uploads/help_center/a.png`)
    expect(img.getAttribute('alt')).toBe('Shot')
    expect(img.getAttribute('loading')).toBe('lazy')
  })

  it('keeps web images and drops any other kind', () => {
    expect(sanitizeArticleHtml('<img src="https://cdn.test/a.png">')).toContain('src="https://cdn.test/a.png"')
    expect(sanitizeArticleHtml('<img src="data:image/svg+xml;base64,PHN2Zz4=">')).not.toContain('<img')
    expect(sanitizeArticleHtml('<img src="//evil.test/a.png">')).not.toContain('<img')
  })

  it('strips scripts, handlers and styles', () => {
    const html = sanitizeArticleHtml(
      '<p onclick="x()" style="color:red">Hi</p><script>alert(1)</script><img src="x" onerror="alert(1)"><iframe src="https://x"></iframe>',
    )
    expect(html).not.toMatch(/script|onclick|onerror|style=|iframe/)
    expect(html).toContain('Hi')
  })

  it('opens outside links in a new tab and keeps links to other articles in the dashboard', () => {
    const doc = new DOMParser().parseFromString(sanitizeArticleHtml(
      '<a href="https://example.com">Out</a><a href="/help-center/a/billing">In</a><a href="javascript:alert(1)">Bad</a>',
    ), 'text/html')
    const [out, inside, bad] = Array.from(doc.querySelectorAll('a'))
    expect(out.getAttribute('target')).toBe('_blank')
    expect(out.getAttribute('rel')).toContain('noopener')
    expect(inside.getAttribute('href')).toBe('/help-center/a/billing')
    expect(inside.hasAttribute('target')).toBe(false)
    expect(bad.hasAttribute('href')).toBe(false)
  })
})

describe('sanitizeArticleHtml: videos', () => {
  const parse = (html: string) => new DOMParser().parseFromString(sanitizeArticleHtml(html), 'text/html')

  it.each([
    'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0',
    'https://player.vimeo.com/video/76979871?dnt=1',
  ])('keeps a player from %s, in our sandbox', (src) => {
    const frame = parse(`<p><iframe src="${src}" title="Pairing" sandbox="allow-top-navigation" onload="x()"></iframe></p>`)
      .querySelector('iframe')!
    expect(frame.getAttribute('src')).toBe(src)
    expect(frame.getAttribute('title')).toBe('Pairing')
    expect(frame.getAttribute('loading')).toBe('lazy')
    expect(frame.getAttribute('sandbox')).not.toContain('top-navigation')
    expect(frame.hasAttribute('onload')).toBe(false)
  })

  it.each([
    'https://evil.test/embed/dQw4w9WgXcQ', 'https://www.youtube-nocookie.com.evil.test/embed/x',
    'https://www.youtube-nocookie.com/redirect?q=x', 'http://player.vimeo.com/video/1', 'javascript:alert(1)', '',
  ])('removes a frame from %s', (src) => {
    expect(parse(`<iframe src="${src}"></iframe><iframe srcdoc="<b>x</b>"></iframe>`).querySelector('iframe')).toBeNull()
  })

  it('keeps an https video file with its controls, and no other', () => {
    const video = parse('<video src="https://cdn.test/a.mp4" autoplay onplay="x()"></video>').querySelector('video')!
    expect(video.hasAttribute('controls')).toBe(true)
    expect(video.hasAttribute('autoplay')).toBe(false)
    expect(video.hasAttribute('onplay')).toBe(false)
    expect(parse('<video src="data:video/mp4;base64,AAAA"></video><video></video>').querySelector('video')).toBeNull()
  })
})

describe('readerLink', () => {
  it('routes links to articles and to the reader itself', () => {
    expect(readerLink('/help-center/a/billing')).toBe('/help-center/a/billing')
    expect(readerLink('/help-center/')).toBe('/help-center')
    expect(readerLink('/help-center')).toBe('/help-center')
  })

  it('leaves everything else to the browser', () => {
    expect(readerLink('https://example.com')).toBeNull()
    expect(readerLink('/faq')).toBeNull()
    expect(readerLink('/help-centerx/a/b')).toBeNull()
    expect(readerLink(null)).toBeNull()
  })
})
