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
 * The widget's English words as one plain-data catalogue, in the shape of a
 * language pack's `copy` (widget-language.ts): what a pack for another language
 * translates, key for key, keeping each `{slot}`.
 * `npx vite-node scripts/widget-copy.ts` prints it as JSON.
 */

import { ENGLISH_PANEL_COPY, ENGLISH_PRESENCE_TEXT, ENGLISH_PREVIEW_SAMPLE_COPY } from './copy'
import { ENGLISH_SERVER_TEXT } from './server-text'
import { ENGLISH_LOADER_COPY } from './loader/loaderCopy.js'

export function englishWidgetCopy() {
    const sample = ENGLISH_PREVIEW_SAMPLE_COPY
    return {
        panel: ENGLISH_PANEL_COPY,
        presence: ENGLISH_PRESENCE_TEXT,
        server: ENGLISH_SERVER_TEXT,
        loader: ENGLISH_LOADER_COPY,
        preview: {
            question: sample.question,
            answer: sample.answer,
            receipt: sample.receipt,
            sourceNames: sample.sources.map(source => source.name),
            followUps: [...sample.followUps],
        },
    }
}
