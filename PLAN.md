# Year-end plan, 25–31 December 2026

The remaining Open WebUI replacement work from [ROADMAP.md](ROADMAP.md), at about 3 hours a day. Estimates are the roadmap's and include testing in the browser.

| Date | Work | Estimate | Done |
|---|---|---|---|
| Fri 25 Dec | Button to restore deleted chats; follow-up suggestions; check that Stop (■) works | 2–2.5 h | Merged 27 Dec (#126); browser checks (restore, Stop) pending |
| Sat 26 Dec | Search across chats; edit a question and ask again | 3.5–4 h | Built 27 Dec: search merged (#130), edit a question on `feat/edit-question`; browser checks pending |
| Sun 27 Dec | "My usage" for everyone, KPI page for admins | 2–3 h | |
| Mon 28 Dec | Knowledge shared across chats; start model-graded evals to run overnight (LLM step 3) | 3–4 h | |
| Tue 29 Dec | Banners, per-user permissions, groups | 3–4 h | |
| Wed 30 Dec | Move Open WebUI chats and feedback across (back up first) | 2–4 h | |
| Thu 31 Dec | Spare day: bugs, family feedback, check the eval results | – | |

## Each day

1. After a reboot, run `openbao/auto-unseal.sh`, or the backend won't start.
2. Start from an up-to-date `main`: `git switch main && git pull`.
3. After merging, rebuild: `docker compose -f devops/docker-compose.yml up -d --build --no-deps laptop-backend laptop-frontend`

## Notes

- If the leave is shorter, move permissions and the data move to January.
- LLM steps 4–10 are not part of this plan.
- Let the family use laptop-frontend for a week or two before removing Open WebUI.
