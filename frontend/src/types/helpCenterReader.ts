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


/** The help center as the team reads it in the dashboard (/help-center/reader). */

export interface ReaderArticleLink {
  slug: string
  question: string
}

export interface ReaderArticleSummary extends ReaderArticleLink {
  excerpt: string
}

export interface ReaderTopic {
  name: string
  color: string
  articles: ReaderArticleSummary[]
}

export interface ReaderHome {
  topics: ReaderTopic[]
  /** Ask AI is on for the help center */
  can_ask: boolean
}

export interface ReaderArticle {
  slug: string
  question: string
  category: string | null
  /** Sanitized on the server; sanitized again before it is shown */
  answer_html: string
  read_time: string
  related: ReaderArticleLink[]
  /** Its address on the public site while that is live for visitors */
  public_url?: string | null
}
