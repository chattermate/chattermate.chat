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

/**
 * Answer options an agent turns on for the redesigned widget, in
 * customization_metadata.answers (the server reads the same keys, in
 * app/services/widget_answers.py).
 */

import type { AgentCustomization } from '../types/agent'

export const ANSWERS_KEY = 'answers'
export const FOLLOW_UPS_KEY = 'follow_ups'
export const ANSWER_MEDIA_KEY = 'media'

type Customization = Partial<AgentCustomization> | null | undefined
type Metadata = Record<string, any> | null | undefined

const optionOn = (customization: Customization, key: string): boolean =>
    customization?.customization_metadata?.[ANSWERS_KEY]?.[key] === true

/** The metadata with an answer option turned on or off, every other key kept. */
function withOption(metadata: Metadata, key: string, on: boolean): Record<string, any> {
    const current = metadata || {}
    return { ...current, [ANSWERS_KEY]: { ...(current[ANSWERS_KEY] || {}), [key]: on } }
}

/** Whether the agent suggests follow-up questions under its answers. */
export const followUpsOn = (customization: Customization): boolean => optionOn(customization, FOLLOW_UPS_KEY)
export const withFollowUpsSetting = (metadata: Metadata, on: boolean) => withOption(metadata, FOLLOW_UPS_KEY, on)

/** Whether an answer shows images and videos from the page it was written from. */
export const answerMediaOn = (customization: Customization): boolean => optionOn(customization, ANSWER_MEDIA_KEY)
export const withAnswerMediaSetting = (metadata: Metadata, on: boolean) => withOption(metadata, ANSWER_MEDIA_KEY, on)
