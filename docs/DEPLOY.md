# Putting PreFlight online

The search server runs on Modal and the website on Vercel (D-056). **Nothing goes public without Sai's approval.**

## Once, by Sai
Nobody else should do these, because they create accounts and keys.
1. Create a [Modal](https://modal.com) account. It asks for a payment method. On its usage page, set the workspace's spending limit to $0, or to
   the lowest amount it takes. That limit counts what you pay after the free credit.
2. Sign in on this computer: `uvx modal setup`
3. Create a [Vercel](https://vercel.com) account on the free Hobby plan, then sign in: `npx vercel login`

## The search server
It is built from the local indexes, so run this where they are. First compare it with this computer. This starts the server for a few minutes and
opens nothing to the web:
```bash
export PREFLIGHT_INDEX_DIR=/path/to/indexes
uv run --extra bench --extra product --group deploy modal run deploy/modal_app.py
```
The result goes to `results/deploy/`. Look at it before going on (D-059). Then deploy. Until the website has the key, nobody can reach the search:
```bash
uv run --group deploy modal deploy deploy/modal_app.py
```
Sai makes the key, because whoever holds it can use the server. It shows the secret once:
```bash
uvx modal workspace proxy-tokens create --name preflight-web
```

## The website
Run these in `web/`. The first one creates the project, and says no to connecting GitHub: otherwise every merge would go public by itself.
```bash
npx vercel link
```
Then add three settings. Each command asks for its value, so nothing secret is written down here. Sai enters the last two:
```bash
npx vercel env add PREFLIGHT_API production
npx vercel env add PREFLIGHT_KEY_ID production
npx vercel env add PREFLIGHT_KEY_SECRET production
```
`PREFLIGHT_API` is the address that `modal deploy` printed. **The next command makes the site public,** so it waits for Sai's yes:
```bash
npx vercel deploy --prod
```

## During the pilot
- Counts and speed: `/api/stats` on the website. The speed leaves out the wait for a sleeping server.
- Questions and feedback, to read at home: `uvx modal volume get --force preflight-pilot / data/pilot`. It replaces the earlier copy. `data/` is never committed.
- Turn it off: `uvx modal app stop preflight`. The saved questions stay.
