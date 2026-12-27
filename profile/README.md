# GitHub Pages reader

The [published site](https://gopalcb.github.io/tiny-harnesses-playground/) opens RAG Agent Chat at `rag-agents/`. The `canvas-agent/` alias opens Tiny Harness. Both paths are relative to the site root. Both clients use `https://api.gopalcbala.me` from GitHub Pages. The notes and archive use the published snapshot.

Keep the sibling `canvas-agent/ui/` and `rag-agents/ui/` directories alongside `profile/`. From `profile/`, run `npm ci`, `npm test`, `npm run build`, and `node scripts/test-rag-page.mjs`. The Pages workflow deploys only `dist/profile/browser`. For local development, `npm start` proxies API requests to separately running services on ports 2030 and 8010.

Re-export from the parent workspace with node scripts/export-github-profile.mjs /path/to/a/fresh/workspace.json. Review the snapshot before publishing. The public site does not track local edits until exported and deployed again.
