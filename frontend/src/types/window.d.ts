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

interface Window {
    __INITIAL_DATA__?: {
        widgetId: string;
        agentName: string;
        customization: Record<string, any>;
        customerId: string;
        customer: Record<string, any>;
        initialToken?: string;
        workflow?: boolean;
        allowAttachments?: boolean;
        /** Files a visitor may send besides the usual ones. */
        fileKinds?: import('../utils/chatFiles').AddedFileKind[];
        /** How soon the header may claim someone replies. */
        presence?: import('../utils/widgetPresence').WidgetPresence;
        /** The org's live public help center, when it has one. */
        helpCenterUrl?: string | null;
        /** The widget's language pack, when it isn't English (widget-language.ts). */
        language?: unknown;
        /** What the chat UI layer starts with (ui-layer/types.ts, pageData). */
        layer?: Record<string, unknown> | null;
        /** The size that layer opens the corner window at (loader/layerWindow.js). */
        layerWindow?: { width: number; height: number } | null;
        /** The widget belongs to a test workspace: its header shows a TEST pill. */
        testWorkspace?: boolean;
        /** What the plan lets the widget show (plan-features.ts). */
        planFeatures?: Partial<Record<import('../webclient/plan-features').WidgetPlanFeature, boolean>> | null;
        /** GET /widgets/{id}'s answer for initialToken, from /bootstrap (see prefetched-widget-data). */
        widgetData?: import('../webclient/prefetched-widget-data').PrefetchedWidgetData;
    };
} 