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

import { widgetEnv } from './widget-env'
import type { FileHolder } from '../composables/useStagedFiles'
import type { AddedFileKind } from '../utils/chatFiles'

export interface VisitorConversation {
    widgetId: () => string | null | undefined
    sessionId: () => string
    token: () => string | null
}

const HTTP_CREATED = 201

/** What the visitor may send besides the usual files, from the start-up data */
export const addedFileKinds = (): readonly AddedFileKind[] => window.__INITIAL_DATA__?.fileKinds ?? []

/** What the server says is wrong, when it says it in a sentence */
function refusalIn(response: string): string {
    try {
        const { detail } = JSON.parse(response)
        return typeof detail === 'string' ? detail : ''
    } catch {
        return ''
    }
}

/** Keeps a visitor's large file on the server until the message with it is sent. */
export function visitorFiles({ widgetId, sessionId, token }: VisitorConversation): FileHolder {
    const address = (uploadId?: number) => {
        const path = `${widgetEnv.API_URL}/widgets/${widgetId()}/files`
        return `${path}${uploadId === undefined ? '' : `/${uploadId}`}?session_id=${encodeURIComponent(sessionId())}`
    }
    const authorization = () => `Bearer ${token() ?? ''}`

    return {
        // fetch doesn't report how much of an upload is done
        hold: (file, onProgress, signal) => new Promise((resolve, reject) => {
            const body = new FormData()
            body.append('file', file)
            const request = new XMLHttpRequest()
            request.open('POST', address())
            request.setRequestHeader('Authorization', authorization())
            request.upload.onprogress = (event) => {
                if (event.lengthComputable) onProgress(event.loaded / event.total)
            }
            request.onload = () => {
                if (request.status === HTTP_CREATED) resolve(JSON.parse(request.responseText).id)
                else reject(new Error(refusalIn(request.responseText)))
            }
            request.onerror = () => reject(new Error(''))
            request.onabort = () => reject(new Error(''))
            signal.addEventListener('abort', () => request.abort(), { once: true })
            request.send(body)
        }),
        drop: (uploadId) => fetch(address(uploadId), {
            method: 'DELETE', headers: { Authorization: authorization() },
        }),
    }
}
