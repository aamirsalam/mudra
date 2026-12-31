# Notes for Claude Code

Mudra is an attendance and fees app for a Kuchipudi dance class, built by Aamir as a free client app (it also
appears as "ClassHQ" in Durlin's marketing). Read `README.md` for requirements and how it works, and
`docs/PROD-SETUP.md` for Firebase setup. Never name the class teacher or any student in commits, docs or marketing.

## Work log and handoff (updated 21 Dec 2026)

Written so a fresh Claude session (chat or Claude Code) knows what happened in Aamir's Claude Duet sessions.

### Where things live
- Vanilla JS PWA on Firebase Hosting, Firebase Auth (Google), Firestore (asia-south1), Spark free plan. Runs on
  her Surface Pro and phones. It was on GitHub Pages in v1 to v2; that is history now.
- Branches: `dev` = TEST (https://mudra-925e7.web.app, sample data, Aamir's login), `main` = PROD
  (https://mudra-academy.web.app, her real data). Work goes in by PR to `dev`, then `dev` to `main` by PR.
  `.github/workflows/deploy.yml` tests PRs and deploys on push.
- Local copy on Aamir's computer: `~/Documents/Projects/mudra`.

### What changed recently
- 9 Dec (#10): backup restore checks, escaped ids, stricter page CSP.
- 8 Dec (#9): income chart bar heights fixed.
- 15 Dec (#11, on PROD): re-joined students aren't billed for months away; logo splash screen; shorter wording.
- 20 Dec: a pre-launch security review (the same check used on Kratos). Overall a GO. Its findings are kept
  privately in Aamir's Claude Duet app (the "Mudra security check" conversation), not in this public repo.
- 20 Dec: PR #12 (`security-fixes` into `dev`), still open and not merged. It adds App Check (`public/appcheck.js`,
  switched off until `appCheck.siteKey` is set in the env file; it says REPLACE_ME now), more escaping, safer CSV
  export and old-data import, tighter Firestore rules, pinned CI tool versions, Dependabot, tests on PRs to `dev`,
  and new browser test suites. PROD-SETUP has a new Part J.

### Decisions Aamir made
- Skip automatic backups for now (Spark plan has none built in). Backups stay manual through the app's Export.
- Not in #12 on purpose: SDK upgrade, removing inline styles, keyless (workload identity) deploys.

### Still open
- Review and merge PR #12 into `dev`. After the TEST deploy, open the TEST app and confirm data loads, then PR `dev` into `main`.
- Get a reCAPTCHA site key and set `appCheck.siteKey` per environment before turning App Check on.
- Known non-security bug: a restore drops `prevBatches` (`backup.js`), so batch history shifts after a restore.

### Rules for working here
- This repo is public. Never commit secrets, keys, her data or security findings.
- The app must stay free to run. Don't add paid services.
- Don't merge to `main` (her live data) without Aamir's go-ahead.
