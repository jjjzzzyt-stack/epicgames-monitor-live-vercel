# Epic Games All-in-One Live Monitor

Open-source dashboard combining official Epic Games service status with separate livestream systems for:

- Fortnite
- LEGO Fortnite
- Fortnite Festival
- Rocket Racing
- Rocket League
- Rocket League Sideswipe
- Fall Guys

The home screen keeps one gameplay preview per game and adds a separate maintenance preview only for affected games. Opening a game reveals its complete status/countdown monitor, gameplay Top 10, incident-only maintenance Top 10, and maintenance links leaderboard.

## Timing

- Epic status: every 10 seconds while the local process runs or while a Vercel visitor is active
- Viewer counts/ranking: randomized every 20–30 seconds per game
- New-stream discovery: every 10 seconds while a category is empty; after at least one verified livestream is found, every 10 minutes per game
- Recovery grace: random 5–10 minutes

## Run locally

Requires Python 3. No third-party packages are needed.

```bash
python server.py --host 127.0.0.1 --port 8879
```

Open <http://localhost:8879/>.

Windows users can run `FORCE-REPAIR-AS-ADMIN.bat` to install automatic Startup.

## Free worldwide Vercel deployment

See [`DEPLOY-VERCEL.md`](DEPLOY-VERCEL.md).

The Vercel version is request-driven. Its stable public link works while your PC is off, but monitoring pauses when nobody is visiting. Browser-assisted continuity restores each visitor's last verified rosters and countdown state after cold starts.

## License

MIT for the original source code and documentation. See [`LICENSE`](LICENSE). Official game artwork and third-party marks are not relicensed; see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Important limitations

- YouTube results are public-search samples, not official exhaustive leaderboards.
- YouTube can throttle or change its public pages. The cloud build uses a no-key Piped public-API fallback when direct YouTube search is blocked; public fallback instances can also fail or throttle.
- A category displays Searching positions when fewer than ten genuine livestreams are found.
- Vercel Functions are ephemeral and do not provide permanent background threads.
- This project is not affiliated with, endorsed by, or sponsored by Epic Games, Psyonix, Mediatonic, LEGO, YouTube, or their affiliates.
