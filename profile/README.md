# GitHub Pages reader

The [published site](https://gopalcb.github.io/tiny-harnesses-playground/) opens RAG Agent Chat at `rag-agents/`. The `canvas-agent/` alias opens Tiny Harness. Both paths are relative to the site root. Both clients use `https://api.gopalcbala.me` from GitHub Pages. The notes and archive use the published snapshot.

Keep the sibling `canvas-agent/ui/` and `rag-agents/ui/` directories alongside `profile/`. From `profile/`, run `npm ci`, `npm test`, `npm run build`, and `node scripts/test-rag-page.mjs`. The Pages workflow deploys only `dist/profile/browser`. For local development, `npm start` starts or reuses the RAG API on port 8010. Run `../canvas-agent/start.command` separately for Canvas on port 2030. Use `npm run start:ui` for Angular alone or `npm run build:local` for a static build served at the local root. See the [Ubuntu deployment guide](../deploy/README.md) for systemd and Cloudflare.

Re-export from the parent workspace with node scripts/export-github-profile.mjs /path/to/a/fresh/workspace.json. Review the snapshot before publishing. The public site does not track local edits until exported and deployed again.
