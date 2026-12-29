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

Bring contacts and conversation history from Respond.io into a self-hosted
ChatterMate.

Two ways in:

1. Data Export CSVs (Respond.io: Workspace settings > Data export): the
   Contacts file, and optionally the Messages file. Messages keep their text;
   files sent in them are not in the CSV, so they come across as their link
   at most.

       python -m scripts.respondio_import import --org-id <ORG> \\
           --contacts contacts.csv --messages messages.csv --channel whatsapp --dry-run

2. The Respond.io API, which also brings the files: `fetch` downloads the
   workspace into a folder, `import` reads it.

       RESPONDIO_TOKEN=... python -m scripts.respondio_import fetch --out respondio
       python -m scripts.respondio_import import --org-id <ORG> --folder respondio --dry-run

Run with --dry-run first: it reads everything, works out every match and
prints what it would do, and saves nothing. Then run the same command without
it. Running it again later is safe: what is already imported is skipped.

On a Docker install, run it in a one-off container with the export folder
mounted, never inside the running backend:

    docker compose run --rm --no-deps -T -v "$PWD/respondio:/import" backend \\
        python -m scripts.respondio_import import --org-id <ORG> \\
        --contacts /import/contacts.csv --dry-run
"""
