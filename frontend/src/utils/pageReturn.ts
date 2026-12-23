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
 * When a page that may have been away is in front again: shown, focused,
 * restored from the back/forward cache, unfrozen (a phone froze it in the
 * background: Chrome's `resume`), or back online. Its timers stopped
 * meanwhile, so whatever waits on something outside looks again then.
 */

const WINDOW_EVENTS = ['focus', 'pageshow', 'online'] as const
const DOCUMENT_EVENTS = ['visibilitychange', 'resume'] as const

/** Call `back` each time this page is in front again; returns the way to stop. */
export function onPageReturn(back: () => void): () => void {
  const inFront = () => {
    if (document.visibilityState === 'visible') back()
  }
  WINDOW_EVENTS.forEach((name) => window.addEventListener(name, inFront))
  DOCUMENT_EVENTS.forEach((name) => document.addEventListener(name, inFront))
  return () => {
    WINDOW_EVENTS.forEach((name) => window.removeEventListener(name, inFront))
    DOCUMENT_EVENTS.forEach((name) => document.removeEventListener(name, inFront))
  }
}
