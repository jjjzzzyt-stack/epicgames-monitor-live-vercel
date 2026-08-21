# Free Worldwide Deployment on Vercel

This package uses Vercel static hosting for the dashboard and request-driven Python Functions for Epic/YouTube data.

## Important limitation

Vercel is serverless, not an always-running computer:

- The public HTTPS link works while your PC is off.
- Monitoring requests run while at least one visitor has the page open.
- No 10-second background checks occur when nobody is visiting.
- Vercel may replace function instances between requests.
- Each browser returns its last verified seven rosters and countdown continuity so cold functions can resume without unnecessarily replacing its featured players.
- Exact countdown state shared globally by every visitor would require an external persistent database.

Vercel Hobby cron jobs cannot reproduce the monitor loop because Hobby cron is limited to once per day. Do not configure a cron job.

## Required repository structure

```text
index.html
monitor_core.py
requirements.txt
vercel.json
.python-version
.vercelignore
api/
  state.py
  healthz.py
assets/
  themes.json
  theme-fortnite.jpg
  theme-lego-fortnite.jpg
  theme-fortnite-festival.jpg
  theme-rocket-racing.jpg
  theme-rocket-league.webp
  theme-rocket-league-sideswipe.webp
  theme-fall-guys.jpg
```

## 1. Publish the source on GitHub

GitHub Desktop is the easiest way to preserve `api` and `assets`:

1. Install https://desktop.github.com/ and sign in.
2. Create a repository named `epic-games-all-in-one-monitor`.
3. Copy all extracted package files into the repository folder.
4. Commit to `main`.
5. Publish the repository with **Keep this code private** turned off.

## 2. Import the repository into Vercel

1. Sign in at https://vercel.com/ with GitHub.
2. Select **Add New → Project**.
3. Import `epic-games-all-in-one-monitor`.
4. Keep the project on the **Hobby / Free** plan. Do not select Pro.
5. Configure:

```text
Framework Preset: Other
Root Directory: ./
Build Command: leave empty/default
Output Directory: leave empty/default
Install Command: leave empty/default
```

6. No environment variables are required.
7. Select **Deploy**.

## 3. Verify

Vercel provides a stable project URL similar to:

```text
https://epic-games-all-in-one-monitor.vercel.app
```

Open:

```text
https://YOUR-PROJECT.vercel.app/healthz
```

Expected response:

```json
{
  "ok": true,
  "service": "epic-games-all-in-one-monitor",
  "version": "2026.08.21-epic-all-v1",
  "mode": "vercel-request-driven"
}
```

Then open the root address. The first cold request can take longer because all seven game rosters may need discovery.

## Public behaviour

- Status requests repeat every 10 seconds while the page is open.
- Due count checks remain randomized between 20 and 30 seconds.
- Empty categories retry discovery every 10 seconds while a visitor is active. Once at least one verified live stream is found, that category switches to the normal 10-minute discovery window.
- Browser continuity preserves each visitor's featured stream and incident state across Vercel cold starts.
- Official artwork is served statically from the package. Runtime artwork downloads are disabled because Vercel's function filesystem is ephemeral and cannot update deployed static assets.
- YouTube can throttle Vercel data-center addresses. The API automatically falls back to the no-key Piped public search API. Piped is community-operated and can also throttle or become unavailable; missing categories remain Searching.

## Updating

Commit changes to GitHub `main`. Vercel automatically creates a new deployment. The project URL remains the same.

## If Vercel requests payment

Do not upgrade to Pro and do not add a paid add-on. The project is designed for Hobby limits, but provider signup and anti-abuse requirements can change. A no-payment deployment cannot be guaranteed if a provider changes its policies.
