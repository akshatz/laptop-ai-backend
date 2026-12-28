# Year-end plan, 25 December 2026 – 1 January 2027

The remaining Open WebUI replacement work from [ROADMAP.md](ROADMAP.md), at about 3 hours a day. Estimates are the roadmap's and include testing in the browser.

| Date | Work | Estimate | Done |
|---|---|---|---|
| Fri 25 Dec | Button to restore deleted chats; follow-up suggestions; check that Stop (■) works | 2–2.5 h | Merged 27 Dec (#126); browser checks (restore, Stop) pending |
| Sat 26 Dec | Search across chats; edit a question and ask again | 3.5–4 h | Built 27 Dec: search (#130) and edit a question (#132) merged; browser checks pending |
| Sun 27 Dec | "My usage" for everyone, KPI page for admins | 2–3 h | Moved to Mon 28; merged there (#145), browser check pending |
| Mon 28 Dec | Set up model-graded evals (LLM step 3) and run them overnight; "My usage" and KPI page; knowledge shared across chats if there is time (likeliest to slip) | 5–7 h | Evals (#137) and "My usage"/KPI (#145) merged 28 Dec, browser check pending; shared knowledge not started |
| Tue 29 Dec | Banners, per-user permissions, groups; read the eval results | 3–4 h | |
| Wed 30 Dec | Move Open WebUI chats and feedback across (back up first) | 2–4 h | Done early, 28 Dec; run again at the switch |
| Thu 31 Dec | Browser checks, bugs, family feedback | – | |
| Fri 1 Jan | LLM tracing (step 4), if working that day | – | Built early, 28 Dec (#149); traces seen in OpenObserve |

## Each day

1. After a reboot, run `openbao/auto-unseal.sh`, or the backend won't start.
2. Start from an up-to-date `main`: `git switch main && git pull`.
3. After merging, rebuild: `docker compose -f devops/docker-compose.yml up -d --build --no-deps laptop-backend laptop-frontend`

## Notes

- If the leave is shorter, move permissions and the data move to January.
- LLM steps 5–10 are not part of this plan; take them one at a time on later weekends.
- Let the family use laptop-frontend for a week or two before removing Open WebUI.
