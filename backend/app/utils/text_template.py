"""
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

{{user.x}} and {{ctx.x}} in text the business writes: a journey's messages
and an action's confirm text. The values come from the page or the user's
token, never from the model.
"""

import re

TEMPLATE_VARIABLE = re.compile(r"\{\{\s*(user|ctx)\.([a-z][a-z0-9_]{0,39})\s*\}\}")
# What is left of "{{" or "}}" once the variables are taken out: a typo
LEFTOVER_BRACES = re.compile(r"\{\{|\}\}")
