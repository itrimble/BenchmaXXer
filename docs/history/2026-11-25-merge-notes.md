# Merge these changes back to main

Written 2026-11-25. Nothing in this note has been pushed. The live site is still the previous `aimodels-site` `main`.

**Status 2026-11-25 evening:** the lab files below are now committed on `main` (the commit that adds this line), with `fleet.py` and `probe_host.py` included (this note originally said they were untouched). `artifacts/` and `receipts/` stay out of git (`.gitignore`). Nothing was pushed; aimodels-site is unchanged.

## The page at http://127.0.0.1:8765/#benchmarks

That address is the local lab, not aimodels.remnantsecurity.com. The lab files below are edited and not committed, because Claude is the active writer on this repository's `main`:

- `index.html`
- `assets/app.js`
- `assets/app.css`
- `bench.py`
- `recorder.py`

The Benchmarks section fills itself. While `bench.py web` is running it walks every agent-ready one-box model, smallest first, one model per machine, both machines at once. It unloads a model only after this lab loaded it and every task is saved or skipped. A task is skipped after two failures, and a model is skipped after three load failures. If someone else unloads a model before its checks finish, the lab leaves that model alone. A two-box model or an active RPC worker pauses both machines. Each success writes `receipts/<id>.json` here and copies the same public fields to `aimodels-site/data/agent-runs/`. The public receipt omits the reply. New replies, and longer captures, stay in the local `artifacts/` library. Tokens per second there are the model server's timings for that capture when it reported them. They are not a score and they are not a rate computed on this Mac. The live site still changes only when `aimodels-site` `main` is pushed, and the public HTML is rebuilt at merge time, so receipts that land in `data/agent-runs/` stay off the public page until then.

Pushing `aimodels-site` `main` is still what updates the public site. Recording from the lab does not publish it.

## The suite already has git

`~/projects/aibenchmarksuite` is a local git repository on `main`. Do not run `git init` again.

When this note was written the latest commit was `8e0e9cd` (golf scorer: lstat before open and O_NONBLOCK). There is no remote, and GitHub has no `itrimble/aibenchmarksuite` repository. Claude's session is the active writer in this directory. This note does not commit here and does not change that branch.

## The site change

The public page work is in `~/projects/aimodels-site` on branch `agent-benchmarks`, commit `ea82bc1`.

`main` in that repo is still `e08c1a4`, which is what https://aimodels.remnantsecurity.com serves. Pushing `main` deploys. Do not push until you have read the diff and decided the catalog is safe to publish.

Files in that commit:

- `tools/agent_benchmarks.py` saves a routing receipt and renders the new section
- `tools/build_site.py` puts that section on the Benchmarks page
- `data/agent-benchmarks.json` is the task list and the prompt SHA-256 for each of the 25 prompts
- `benchmarks.html` is the rebuilt page
- `README.md` says how to save a receipt

Prompt files are not in that commit. A saved receipt does not keep the model reply.

## What was left alone

Claude was editing this suite. The local lab page needed `bench.py`, `index.html`, `assets/app.js` and `assets/app.css`. Those four files are edited and uncommitted. `fleet.py`, `probe_host.py`, the host-prep script, the sandbox, the Godot golf scorer, and the scripts under `~/projects/bosgame/guide` were left alone. The site-branch commit does not include the lab files.

## How a receipt gets onto the site

Leave the lab page open, or just leave `python3 bench.py web --port 8765` running. The recorder writes each receipt itself. The same file is copied into `aimodels-site/data/agent-runs/` on the `agent-benchmarks` branch. That copy does not rebuild `benchmarks.html`.

Before the merge, from `~/projects/aimodels-site` on this branch:

```sh
python3 tools/build_site.py
```

The saver refuses a prompt hash that does not match `data/agent-benchmarks.json`. If a prompt file in this suite changes, regenerate that catalog from `suite.json` and the prompt bytes before trusting new receipts. The page rebuild has to be run on this Mac; it writes the HTML in this checkout.

Commit the receipts and the rebuilt page on `agent-benchmarks`. A receipt is a routing record: host alias, selected model, returned model id, prompt SHA-256. It is not a score.

## How to merge the site

Wait until this branch is the change you want public. From `~/projects/aimodels-site`:

```sh
git status
git checkout main
git merge --no-ff agent-benchmarks
```

Read the diff before the push. `data/agent-benchmarks.json` includes fixture hints, and those hints name local projects. They will be public once `main` is pushed.

Only when that review is done:

```sh
git push origin main
```

That push updates https://aimodels.remnantsecurity.com. This note does not do it.

## What was checked

- `python3 tools/agent_benchmarks.py self-test` passed. A bad hash, a bad host, and an unknown benchmark are refused. A second save of the same receipt does not change the file. The reply is not stored.
- The site generator was run locally and the Benchmarks page was opened at http://127.0.0.1:8097/. The task table lists all 25 tasks. The catalog JSON opens from the page. The home page Benchmarks link still lands on this page. The same section is present at a 390px width.
- A temporary Last Shift receipt was saved, shown in the table, opened as JSON, and then deleted. It is not in `ea82bc1`.
- On 2026-11-25 the lab recorder loaded `mellum` on strix1 and saved all 25 routing receipts. Each file is in this suite's `receipts/` and in `aimodels-site/data/agent-runs/`. None of them stores the model reply. `benchmarks.html` was not rebuilt, and this branch was not merged or pushed, so the live site does not show them yet.
- On 2026-11-25 the lab page at http://127.0.0.1:8765 showed the fleet walk on both machines, with green saved-progress marks and segmented CPU, memory, GPU, package-power and edge-temperature meters that update about once a second from the live probe. Those checks are routing receipts, not scores.

## Suite remote

There is still no GitHub remote for this suite. Create one only when you want these prompt files somewhere outside this machine, and decide private or public first. This note does not create that remote.
