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

// The build's chat UI layer, or null (scripts/widget-ext.ts resolves these ids).
declare module 'virtual:cm-widget-ext' {
    const layer: import('./types').WidgetUiLayerModule
    export default layer
}

declare module 'virtual:cm-loader-ext' {
    const createLoaderExtension: null | ((win: Window,
        /** Whether the widget was listening; when it wasn't, announce() is the time to say it again. */
        postToFrame: (message: unknown) => boolean,
        emitEvent: (name: string, payload?: unknown) => void,
        openChat: () => void) => import('./types').LoaderExtension)
    export default createLoaderExtension
}
