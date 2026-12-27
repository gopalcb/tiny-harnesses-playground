# GitHub Pages and Ubuntu deployment

Use the existing remotely managed tunnel on the same host as both APIs. The LAN address is irrelevant to the tunnel targets. Other connectors on this tunnel must serve the same loopback ports or requests can fail intermittently.

## Ubuntu host

The services run under a systemd user manager. Linger starts them at boot and keeps them running after logout. The user Ollama service reads existing system models, binds only to loopback and disables cloud usage and pruning. Check whether Ollama already listens on port 11434 before starting a second instance.

Run these checks from the repository root as the deployment user.

```bash
loginctl show-user "$USER" -p Linger
systemctl --user status agent-ollama canvas-agent rag-agents --no-pager
journalctl --user -u agent-ollama -u canvas-agent -u rag-agents -n 50 --no-pager
ss -ltn | grep -E ':(11434|2030|8010|49313) '
curl -sS -i http://127.0.0.1:2030/health
curl -sS -i http://127.0.0.1:8010/health
curl -sS -i http://127.0.0.1:2030/api/model/status
curl -sS -i http://127.0.0.1:8010/api/rag/model/status
curl -sS -i http://127.0.0.1:49313/ready
```

The last endpoint is optional and assumes the connector exposes its readiness endpoint on port 49313. Keep tunnel credentials outside the repository.

## Reinstall or update

The example user units assume a checkout at `%h/tiny-harnesses-playground`. Adjust `WorkingDirectory` and `ExecStart` if your checkout is elsewhere. Check the Ollama executable and model directory paths. Set the API hostname and Pages origin to match your deployment.

These commands assume an existing Ollama installation with qwen3:8b, and uv. RAG requires Python below 3.14. Use [Ollama's OpenAI-compatible API](https://docs.ollama.com/api/openai-compatibility) locally. The systemd units disable thinking for these chat requests. The RAG embedding and reranking models use the CPU to leave GPU capacity for Ollama.

```bash
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.13
(cd canvas-agent && uv sync --locked --python 3.13 && .venv/bin/playwright install chromium)
(cd rag-agents && uv sync --locked --python 3.13)
CUDA_VISIBLE_DEVICES="" rag-agents/.venv/bin/python -c 'from sentence_transformers import SentenceTransformer, CrossEncoder; SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2"); CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")'
loginctl enable-linger "$USER"
systemd-analyze --user verify deploy/*.service
install -Dm644 -t ~/.config/systemd/user deploy/*.service
systemctl --user daemon-reload
systemctl --user enable agent-ollama canvas-agent rag-agents
systemctl --user restart agent-ollama canvas-agent rag-agents
```

Health checks test the APIs independently of inference. Check the model status URLs for connectivity. Runtime data resides in ~/.local/state/canvas-agent and ~/.local/state/rag-agents, separate from the source and Pages build.

## Cloudflare

1. In [Cloudflare](https://dash.cloudflare.com/), go to **Networking → Tunnels**. Select your tunnel and confirm that the connector is healthy.
2. Under **Routes → Add route → Published application**, create or edit these two routes in order. Use subdomain `api`, domain `gopalcbala.me`, service type HTTP and the address below. Leave HTTP Host Header unset. Keep unrelated routes and the final fallback. The RAG path must come before the blank path. Use the path expression without quotes.

| Path | HTTP address |
| --- | --- |
| `^/api/rag(/|$)` | `127.0.0.1:8010` |
| Leave empty | `127.0.0.1:2030` |

3. Under **gopalcbala.me → DNS → Records**, verify the automatically created record. If absent, add a single **CNAME**, name `api`, target `<tunnel-id>.cfargotunnel.com`, **Proxied**, TTL Auto. Resolve any conflicting record before switching an existing service. Never route port 11434. Proxied DNS normally returns Cloudflare IPs.
4. These routes allow anonymous model use and uploads. CORS only controls browser access. Apply Cloudflare rate limits on this hostname for POST requests and monitor storage. Uploaded documents persist until deleted. Avoid confidential data on a public demo.

See [dashboard routing](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/) and [API permissions](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel-api/). Dashboard setup needs no API token. For API changes, use only the environment variable `CLOUDFLARE_API_TOKEN` with Account → Cloudflare Tunnel → Edit and Zone → DNS → Edit for this account and zone. The connector credential cannot edit routes or DNS.

## Public verification

```bash
dig +short api.gopalcbala.me
curl -sS -i https://api.gopalcbala.me/health
curl -sS -i https://api.gopalcbala.me/api/rag/health
curl -sS -i -X OPTIONS https://api.gopalcbala.me/health -H 'Origin: https://gopalcb.github.io' -H 'Access-Control-Request-Method: GET'
curl -sS -i -X OPTIONS https://api.gopalcbala.me/api/rag/chat -H 'Origin: https://gopalcb.github.io' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: content-type,x-rag-session'
curl -sS -i https://api.gopalcbala.me/api/model/status
curl -sS -i https://api.gopalcbala.me/api/rag/model/status
```

Both preflights should return 200 with Access-Control-Allow-Origin matching https://gopalcb.github.io. Deploy the updated Pages workflow on master with GitHub Pages set to GitHub Actions. Publish only profile/dist/profile/browser. Open [Tiny Harness](https://gopalcb.github.io/tiny-harnesses-playground/canvas-agent/) and request a wave, then open [RAG Agent Chat](https://gopalcb.github.io/tiny-harnesses-playground/rag-agents/), upload a small text file, ask about it and delete it. Verify streaming and model responses in both tabs.
