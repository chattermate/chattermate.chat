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
import { apiErrorMessage } from '@/utils/apiError'
import type {
  TaughtAnswer, TaughtAnswerChange, TaughtAnswerList, TeachRefusal,
} from '@/types/taughtAnswers'

const base = (agentId: string) => `/agent/${agentId}/taught-answers`

const HANDLED_CODES: readonly TeachRefusal['code'][] = ['already_taught', 'changed', 'deleted']

/** The refusal in a failed call, or a readable message for any other failure. */
export function teachRefusal(error: any, fallback: string): TeachRefusal {
  const detail = error?.response?.data?.detail
  const code = HANDLED_CODES.find((c) => c === detail?.code) ?? 'other'
  return { code, message: apiErrorMessage(error, fallback), current: detail?.current ?? null }
}

export const taughtAnswersService = {
  async list(agentId: string): Promise<TaughtAnswerList> {
    const response = await api.get(base(agentId))
    return response.data
  },

  async teach(agentId: string, question: string, answer: string): Promise<TaughtAnswer> {
    const response = await api.post(base(agentId), { question, answer })
    return response.data
  },

  async change(agentId: string, taught: Pick<TaughtAnswer, 'id' | 'version'>, change: TaughtAnswerChange): Promise<TaughtAnswer> {
    const response = await api.patch(`${base(agentId)}/${taught.id}`, { version: taught.version, ...change })
    return response.data
  },

  async remove(agentId: string, id: string): Promise<void> {
    await api.delete(`${base(agentId)}/${id}`)
  },
}
