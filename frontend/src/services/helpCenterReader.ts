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


import api from './api'
import type { ReaderArticle, ReaderHome } from '@/types/helpCenterReader'
import { apiErrorMessage } from '@/utils/apiError'

const BASE = '/help-center/reader'

/** The help center for any member of the workspace, published site or not. */
export const helpCenterReaderService = {
  async getHome(search?: string): Promise<ReaderHome> {
    const q = search?.trim()
    const response = await api.get(BASE, { params: q ? { q } : {} })
    return response.data
  },

  async getArticle(slug: string): Promise<ReaderArticle> {
    const response = await api.get(`${BASE}/articles/${encodeURIComponent(slug)}`)
    return response.data
  },

  /** The public site's address when it is live for visitors, else null. */
  async getSiteUrl(): Promise<string | null> {
    const response = await api.get(`${BASE}/site`)
    return response.data.url ?? null
  },

  async ask(question: string): Promise<string> {
    try {
      const response = await api.post(`${BASE}/ask`, { question })
      return response.data.answer
    } catch (error) {
      throw new Error(apiErrorMessage(error, 'Could not answer right now. Please try again.'))
    }
  },
}
