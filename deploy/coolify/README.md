# ChatterMate on Coolify

[`docker-compose.yml`](docker-compose.yml) runs ChatterMate on [Coolify](https://coolify.io) from the published images: the frontend, the backend with its three workers, Postgres with pgvector, and Redis.

Tested on Coolify 4.7.11.

## What you need

- A server running Coolify with at least **4 GB RAM**, 2 vCPU and 40 GB disk. ChatterMate uses about 1.6 GB at idle and more while it reads a website; Coolify needs the rest.
- Two domains pointed at the server: one for the dashboard (e.g. `chat.example.com`) and one for the API (e.g. `api.chat.example.com`).
- An API key for your AI provider (OpenAI, Anthropic, Gemini and others), or a local model through Ollama. You add it in the dashboard after setup. For a local model, also set the `JSON_TOOL_OUTPUT_PROVIDERS` variable to `OPENAI_COMPATIBLE` in Coolify, or the model won't search your knowledge base.

## Deploy

1. In your Coolify project, choose **+ New → Docker Compose Empty** and paste the contents of `docker-compose.yml`.
2. In **Environment Variables**, set `ENCRYPTION_KEY`. Generate it with:

   ```bash
   python3 -c "import base64,os;print(base64.b64encode(base64.urlsafe_b64encode(os.urandom(32))).decode())"
   ```

   Keep a copy somewhere safe. Without it, stored API keys and chats can't be read.
3. Coolify generates everything else: the database password, the secret keys and a URL for each of the two public services.
4. To use your own domains, edit the **frontend** and **backend** services and replace the generated domains with yours, e.g. `https://chat.example.com` for the frontend and `https://api.chat.example.com` for the backend. Coolify sends the backend's traffic to container port 8000 by itself, because the compose file names that port. On older Coolify versions without that, write the backend domain as `https://api.chat.example.com:8000`; visitors still use plain HTTPS. Coolify issues the certificates.
5. Deploy. The first start takes a few minutes while the backend runs migrations and downloads its embedding model.
6. Open the frontend domain, create the admin account, then add your AI key and an agent.

Don't point Coolify at this GitHub repository instead. The repo's own compose files build from source, read local `.env` files that aren't in git, and publish host ports that clash with Coolify.

## Environment variables

| Variable | Set by | Notes |
| --- | --- | --- |
| `ENCRYPTION_KEY` | you | Required. Encrypts stored keys and messages. Back it up. |
| `SERVICE_PASSWORD_POSTGRES` | Coolify | Database password. |
| `SERVICE_HEX_64_JWT`, `SERVICE_HEX_64_CONVERSATION` | Coolify | Session and widget signing keys. |
| `SERVICE_URL_FRONTEND`, `SERVICE_URL_BACKEND` | Coolify | Follow the domains you set on the two services. |

Optional settings such as SMTP for outgoing email can be added to the `x-backend-env` block at the top of the file. See [`backend/.env.example`](../../backend/.env.example) for the full list.

## Running it

- **Backups:** turn on Coolify's scheduled backups for the `db` service, and keep `ENCRYPTION_KEY` with them.
- **Updates:** the file uses the `latest` images. Use **Pull latest images and restart** in Coolify to update. To stay on one release, replace `latest` with a version tag such as `1.0.43` on all five images: the four `chattermate/backend` services and `chattermate/frontend`. Keep them on the same version.
- **Logs:** each service's logs are in Coolify. If the dashboard can't reach the API, check that `SERVICE_URL_BACKEND` matches the backend domain and redeploy.

More on self-hosting: [docs.chattermate.chat/deployment/docker](https://docs.chattermate.chat/deployment/docker).
