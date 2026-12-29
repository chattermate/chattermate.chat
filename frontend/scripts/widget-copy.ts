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

// Prints the widget's English words (src/webclient/english-copy.ts) as JSON: the
// reference a language pack is translated from. Run: npx vite-node scripts/widget-copy.ts
import { englishWidgetCopy } from '../src/webclient/english-copy'

console.log(JSON.stringify(englishWidgetCopy(), null, 2))
