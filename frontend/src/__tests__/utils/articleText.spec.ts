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
import { articleHtmlToText, articleLinkText } from '@/utils/articleText'
import type { ReaderArticle } from '@/types/helpCenterReader'

const article = (fields: Partial<ReaderArticle> = {}): ReaderArticle => ({
  slug: 'reset-password',
  question: 'How do I reset my password?',
  category: 'Account',
  answer_html: '<p>Open <strong>Settings</strong>.</p>',
  read_time: '1 min read',
  related: [],
  public_url: null,
  ...fields,
})

describe('articleHtmlToText', () => {
  it('keeps paragraphs, lists and line breaks as lines', () => {
    const html = '<h2>Steps</h2><p>Open   <em>Settings</em>\nthen:</p><ol><li>Pick <b>Security</b></li><li>Reset</li></ol>'
      + '<ul><li>Fast</li><li>Safe</li></ul><p>Line one<br>Line two</p>'
    expect(articleHtmlToText(html)).toBe(
      'Steps\n\nOpen Settings then:\n\n1. Pick Security\n2. Reset\n\n- Fast\n- Safe\n\nLine one\nLine two'
    )
  })

  it('gives outside links their address and drops links only the team can open', () => {
    const html = '<p>See <a href="https://example.com/terms">our terms</a>, '
      + '<a href="https://example.com/x">https://example.com/x</a>, <a href="mailto:help@example.com">email us</a> '
      + 'and <a href="/help-center/a/invoices">invoices</a>.</p>'
    expect(articleHtmlToText(html)).toBe(
      'See our terms (https://example.com/terms), https://example.com/x, email us (help@example.com) and invoices.'
    )
  })

  it('leaves images out and turns tables into rows', () => {
    const html = '<p><img src="https://example.com/a.png" alt="shot">Done</p>'
      + '<table><tr><th>Plan</th><th>Price</th></tr><tr><td>Pro</td><td>$10</td></tr></table>'
    expect(articleHtmlToText(html)).toBe('Done\n\nPlan | Price\nPro | $10')
  })

  it('sends a video as its link', () => {
    const html = '<p><span class="hc-embed"><iframe src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"></iframe>'
      + '<a href="https://www.youtube.com/watch?v=dQw4w9WgXcQ">Pairing – Watch on YouTube</a></span></p>'
    expect(articleHtmlToText(html)).toBe('Pairing – Watch on YouTube (https://www.youtube.com/watch?v=dQw4w9WgXcQ)')
  })

  it('never lets markup or script through, only text', () => {
    const html = '<p>Hi<script>alert(1)</script><img src=x onerror="alert(2)"></p><style>p{}</style>&lt;b&gt;'
    expect(articleHtmlToText(html)).toBe('Hi\n\n<b>')
  })

  it('is empty for an empty body', () => {
    expect(articleHtmlToText('')).toBe('')
  })
})

describe('articleLinkText', () => {
  it('gives the article title and its public link', () => {
    expect(articleLinkText({ ...article(), public_url: 'https://help.acme.com/a/reset-password' }))
      .toBe('How do I reset my password?\nhttps://help.acme.com/a/reset-password')
  })
})
