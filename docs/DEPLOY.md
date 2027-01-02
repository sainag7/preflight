# Putting PreFlight online

The search server runs on Modal and the website on Vercel (D-056). **Nothing goes public without Sai's approval.**

## Once, by Sai
Nobody else should do these, because they create accounts and keys.
1. Create a [Modal](https://modal.com) account. It asks for a payment method. On its usage page, set the workspace's spending limit to $0, or to
   the lowest amount it takes. That limit counts what you pay after the free credit.
2. Sign in on this computer: `uvx modal setup`
3. Create a [Vercel](https://vercel.com) account on the free Hobby plan, then sign in: `npx vercel login`

## The search server
It is built from the local indexes, so run this where they are. Until the website has the key, nobody can reach it.
```bash
PREFLIGHT_INDEX_DIR=/path/to/indexes uv run --group deploy modal deploy deploy/modal_app.py
```
Sai makes the key, because whoever holds it can use the server. It shows the secret once:
```bash
uvx modal workspace proxy-tokens create --name preflight-web
```

## The website
In Vercel, the project needs three settings, for production only:

| Name | Value |
|---|---|
| `PREFLIGHT_API` | the address that `modal deploy` printed |
| `PREFLIGHT_KEY_ID` | the key's ID |
| `PREFLIGHT_KEY_SECRET` | the key's secret, entered by Sai |

```bash
cd web && npx vercel deploy --prod
```
Don't connect the GitHub repository. Every merge would then go public by itself.

## During the pilot
- Counts and speed: `/api/stats` on the website. The speed leaves out the wait for a sleeping server.
- Questions and feedback, to read at home: `uvx modal volume get preflight-pilot / data/pilot`. `data/` is never committed.
- Turn it off: `uvx modal app stop preflight`. The saved questions stay.
