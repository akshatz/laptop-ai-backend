# Deleted branches

Branches that no longer exist on GitHub (`akshatz/laptop-ai-backend`), with the commit each one ended at, so any of them can be recreated. Started 2026-10-03; since then the **Record deleted branches** workflow (`.github/workflows/deleted-branches.yml`) adds a row whenever a branch is deleted on GitHub, and once a day for any it missed. Rows are never removed.

A branch whose pull request was merged (a date in the Merged column) has its changes in `main` already; restoring it only brings back the branch name and its own commit history. A pull request's last commit stays on GitHub after its branch is deleted (as `refs/pull/<PR>/head`), so those branches can always be restored; the 40 branches listed on 2026-10-03 were all merged and checked against those refs. For a branch deleted without a pull request, the last commit is known only if GitHub's event log still had its last push; otherwise the table says unknown.

## Restoring a branch

Use the full commit from the table below.

On GitHub, without a local copy:

```bash
gh api repos/akshatz/laptop-ai-backend/git/refs -f ref=refs/heads/<branch> -f sha=<last commit>
```

Or open the pull request on GitHub and press **Restore branch** (shown on merged or closed PRs whose branch was deleted).

Locally only:

```bash
git fetch origin pull/<PR>/head      # only if the commit isn't in your clone
git branch <branch> <last commit>
```

For a branch with two PRs, the last commit belongs to the later one.

## Branches

"Deleted" is the UTC date GitHub's event log recorded for the deletion (or the date the workflow ran for it), or else the date on the pull request's timeline; "—" means neither has it.

<!-- deleted-branches:start -->
| Branch | Last commit | PR | Merged | Deleted | What it was |
|---|---|---|---|---|---|
| `ci/add-build-check-workflow` | `d4343b33a80fc9e9a98f1e373734c53e37d2654e` | #1 | 2026-09-26 | 2026-10-03 | Add build-check CI workflow for docker-compose and backend image |
| `openbao/create-readonly-role` | `43c278d515c8e9e99248f92a34b134834f0bd243` | #3 | 2026-09-26 | 2026-10-03 | Add separate read/write OpenBao AppRoles for custom-backend |
| `bug/grafana` | `6fde34f79ba88560f7d6a5d3102b37af001e14e7` | #4 | 2026-09-26 | 2026-10-03 | fixed grafana bug |
| `rag_embedding_model` | `c9097a29db44704ebdfd58c1e68fef4f2938a418` | #5 | 2026-09-26 | 2026-10-03 | Added support for rag embedding model |
| `feature/password-enhancement` | `c175349fe0c4b34560fb56e90eaf6ebe0f098b51` | #6 | 2026-09-27 | 2026-10-03 | Feature/password enhancement |
| `bug/build-check-workflow` | `dcfd8b0c35866a32989bcf7cde1bf83cd74049cc` | #7 | 2026-09-27 | 2026-10-03 | Fix CI build to match custom-backend's new repo-root build context |
| `feature/workflow_dispatch` | `4580388ae2aa6620f208e496f394300769fde6ef` | #8 | 2026-09-27 | 2026-10-03 | Add manual workflow_dispatch trigger with branch selection to build-check |
| `openwebui-to-use-milvus-as-vector-store` | `b1d8c4e042a70e9664951c117ab80c6c957e8b0d` | #9 | 2026-09-27 | 2026-10-03 | Add Milvus as Open WebUI's RAG vector store with root auth enabled |
| `feature/open-observe-support` | `1b524f0523bc694a973c8b80490fdec7b176670d` | #10 | 2026-09-27 | 2026-10-03 | Add OpenObserve (O2) as a standalone observability service |
| `feature/langchain-chat` | `bea6d3dd4b94c05537458e94896d73e7e0699d12` | #11 | 2026-09-27 | 2026-10-03 | Add LangChain RAG chat backed by Milvus and split custom-backend into modules |
| `refactor-of-code-and-readme.md` | `a550dfe5bb81b7995bbc11968b32a42b3bd9d851` | #12, #13 | 2026-09-28 | 2026-10-03 | Make compose paths relative to devops/ so --project-directory is not needed |
| `feature/open-webui-email-verification` | `549f26d1f261e803a2f3209dd6dda56be8e60c71` | #14 | 2026-09-30 | 2026-10-03 | Open WebUI: signup email verification, password reset and expiry, HTTPS proxy |
| `fix/codeql-alerts` | `3f12cbfd78595863ff3d4aa6fe67750e8309c68f` | #15 | 2026-09-30 | 2026-10-03 | Fix CodeQL alerts: stop printing DB URL, restrict workflow token |
| `fix/logs_not_visible_o2_open_observe` | `3295d6a62984dca34844cf6ee4ac27080ace575c` | #16 | 2026-09-30 | 2026-10-03 | Send Open WebUI logs to OpenObserve stream openwebui_backend |
| `feat/password-expiry-reset-link` | `56ae74d409cf376a5b0f70ee7be5c7dd8e303995` | #17 | 2026-09-30 | 2026-10-03 | Feat/password expiry reset link |
| `feat/authentik-mfa` | `003735ecd875bc3a3d4e0e16f9b37403698e9096` | #18 | 2026-09-30 | 2026-10-03 | Add authentik SSO with required TOTP for Open WebUI |
| `feat/openwebui-audit-logs-o2` | `62b5220169806224ecc427313b4570e3e1e8163f` | #19 | 2026-09-30 | 2026-10-03 | Ship Open WebUI audit log to OpenObserve stream openwebui_audit |
| `fix/passbolt-mariadb` | `a89a4166969e4403504f54971568356bbe6593b1` | #20 | 2026-09-30 | 2026-10-03 | Run Passbolt on its own MariaDB with a persistent HTTPS cert |
| `feat/password-policy` | `b809ea3ff8b25e6e1578b4665dd30ec02f089aab` | #21 | 2026-09-30 | 2026-10-03 | Feat/password policy |
| `feat/embeddinggemma` | `0b515347f1dca3841c2d05fe88c523bcf28b69f7` | #22 | 2026-09-30 | 2026-10-03 | Switch RAG embeddings to embeddinggemma with task prefixes |
| `feat/searxng-web-search` | `7b1632c8e82fa41b4dc630cf7afa0e71bf82b852` | #23 | 2026-09-30 | 2026-10-03 | Add SearXNG web search for Open WebUI |
| `feat/authentik-events-o2` | `efb500c5c6ab695a15580e660003c2f0428b709f` | #24 | 2026-09-30 | 2026-10-03 | Ship authentik audit events to OpenObserve stream authentik_events |
| `feat/authentik-invitations` | `c58d97526237ba04f8a28003a1b588face7c52f8` | #25 | 2026-09-30 | 2026-10-03 | Add invite-only sign-up flow to authentik |
| `fix/ollama-timeout-context` | `e2265f62582e3d4ad06947d6ad831aa24aa12fc0` | #26 | 2026-09-30 | 2026-10-03 | Raise Open WebUI response timeout and Ollama context window |
| `fix/sso-signup-verification` | `51ad8a6cc1d3220358a843b51a4b0260819dcec0` | #27 | 2026-09-30 | 2026-10-03 | Send signup verification email for SSO-created Open WebUI accounts |
| `feat/sso-user-status` | `ea88b6b442bdb3fe65e491c9856fb86d6c52425f` | #28 | 2026-09-30 | 2026-10-03 | Track SSO onboarding stage per user in fn_user_sso_status |
| `feat/openbao-human-users` | `9a2fe12c62ca48029e7862c39b47f2f746cd46fe` | #29 | 2026-09-30 | 2026-10-03 | Add separate read-only and admin OpenBao logins |
| `feat/add-passbolt` | `92b9b3d37c68812d991eb55fad6ca01b96fc1371` | #2, #30 | 2026-10-02 | 2026-10-03 | Add Passbolt recovery kit encryption workflow |
| `feat/authentik-self-signup` | `a6f4db336c507bc07cb0c8f9f4cd1db10a98d2a5` | #31 | 2026-10-02 | 2026-10-03 | Feat/authentik self signup |
| `feat/hide-chat-controls` | `a0ea731fc6f77068a837e43d222e9c7197221b7d` | #32 | 2026-10-02 | 2026-10-03 | Hide the chat Controls panel from regular users |
| `feat/openbao-apps-layout` | `43c9a2ca5bdfe917f55ad2202573cb82aad1001c` | #33 | 2026-10-02 | 2026-10-03 | Store OpenBao secrets under apps/<environment>/<app> |
| `feat/archive-deleted-user-chats` | `73484f45c17aa726e11bba6b3fc3d76e96830d77` | #34 | 2026-10-02 | 2026-10-03 | Archive a deleted user's chats and purge what Open WebUI leaves behind |
| `feat/openbao-oidc` | `05749df8b079cf760b001aa695c3b774110ac95e` | #35, #36 | 2026-10-02 | 2026-10-03 | Pick OpenBao access by OIDC role: readonly by default, admin for openbao-admins |
| `feat/openwebui-audit-status` | `c07ab658f340ad0a320f09a5428aa4abbc8ec38b` | #37 | 2026-10-02 | 2026-10-03 | Ship Ollama logs to O2 and record status codes in Open WebUI's audit log |
| `feat/chat-soft-delete` | `267c824d054a4615734548333c70ce6172a427af` | #38 | 2026-10-02 | 2026-10-03 | Soft-delete chats: archive before Open WebUI deletes them, admin restore |
| `feat/fast-ai-answer-quality` | `021c8880c3a9fb2fad3c8f91374f6f966d0388d8` | #39 | 2026-10-02 | 2026-10-10 | Stop fast-ai mixing topics: trim chat history at answer time |
| `chore/lgtm-opt-in` | `d33d62dfdff46abd986d51cdd4a78250e75cde96` | #40 | 2026-10-02 | 2026-10-03 | Make Grafana LGTM opt-in to save memory |
| `feat/feedback-review` | `ac6614525da30b8aab62d7123dabd0d016f67520` | #41, #42 | 2026-10-03 | 2026-10-03 | Document answer feedback and the review page in README |
| `feat/mfa-env-switch` | `8898c1c4ff2557b4060bd30e1a6dfdc7571bb16a` | #43, #44 | 2026-10-03 | 2026-10-03 | Copy AUTHENTIK_MFA_REQUIRED into OpenBao's apps/default/authentik |
| `feat/reranker-env` | `21eddb6ab4112bdff0b55a176612da66fb4d5ac0` | #45, #46 | 2026-10-03 | 2026-10-03 | Feat/reranker env |
| `feat/settings-as-code` | `fbb4ded01c726be431ab98702bb218479362c795` | #47 | 2026-10-03 | 2026-10-03 | Add LLM roadmap and Open WebUI settings as code; fix SSO sign-in loop… |
| `feat/settings-as-code` | `e5b57c6ad60c0536354248210df351a9e562c052` | #47, #48 | 2026-10-03 | 2026-10-10 | Update README for the current stack; sign out idle users; record deleted branches |
| `feat/kpi-dashboard` | `f512a741bbdc7b563494dbf4c285b8ff5f036773` | #49, #50, #53 | 2026-10-10 | 2026-10-10 | Feat/kpi dashboard |
| `feat/kpi-jatin-feedback` | `386e30ba068f98f132b2860ecc9c05e0ce40c97a` | #51, #52, #54 | 2026-10-04 | 2026-10-10 | Feat/kpi jatin feedback |
| `feat/feedback-evals-alerts` | `26784d61dfabc469fbc5a645040186c63813da60` | #55, #56 | 2026-10-10 | 2026-10-10 | OpenObserve: quote user in openbao_permission_denied alert |
| `feat/embedding-cache` | `5817fa9dbcf436479fd332c9b7ae4da954e85291` | #57 | 2026-10-10 | 2026-10-10 | Feat/embedding cache |
| `feat/photo-model` | `ee66b14a3b7364ff0322c59e66e311a5adf4b1a8` | #58 | 2026-10-10 | 2026-10-10 | photo-ai (Gemma 3 4B) answers questions with pictures via Photo Router filter |
| `feat/opencode-integration` | `e837c0d7748265aef1fa622b659291c3f5668952` | #59, #60 | 2026-10-17 | 2026-10-18 | Example value for OPENCODE_BASIC_AUTH so the compose check passes |
| `feat/tests-ci` | `23cbdb14116fe7955dab8627e8fd8c3eec958a01` | #61 | 2026-10-17 | 2026-10-18 | Tests in CI (roadmap step 2); fix bcrypt pin and timezone bug in cust… |
| `feat/opencode-per-user` | `cf0b8d479dd4118df241eeb15cdc416380f3a5a8` | #62 | 2026-10-17 | 2026-10-18 | Personal opencode per authentik user: host-side provisioner, per-user… |
| `feat/optional-totp` | `ee91bd0fca710b49c6942716e361be5b1bdf468c` | #63 | 2026-10-17 | 2026-10-18 | Optional TOTP on sign-up (unchecked by default) |
| `chore/pin-image-versions` | `5c4392608d817384f6f9c48d1a7a6dfe983235c8` | #64 | 2026-10-17 | 2026-10-18 | Pin every image to its running version and digest (except Ollama) |
| `chore/scrub-personal-details` | `c44c0a7cacfe218edee46f07ee53326fd4530616` | #65 | 2026-10-18 | 2026-10-18 | Replace personal names and LAN IP in docs with placeholders |
| `feat/docling-ocr` | `a9d86757e605585d9725510c56f6310bf953e5a5` | #66 | 2026-10-18 | 2026-10-18 | Add docling-serve (CPU, pinned) for OCR document extraction |
| `feat/user-own-models` | `fb1ff616c9301c7518af634d3a66182f6d4b4bfd` | #67 | 2026-10-18 | 2026-10-18 | Feat/user own models |
| `chore/add-mit-license` | `ca0e67dc31096bd847056bda26db82ae05806ec1` | #68 | 2026-10-18 | 2026-10-18 | Add MIT License to the project |
| `fix/docling-sync-timeout` | `d31b1d91d25762e8ea44640096df71a2fcd233d6` | #69 | 2026-10-18 | 2026-10-18 | Raise docling's synchronous wait to 15 min so scanned PDFs finish OCR |
| `docs/split-readme` | `f005d59d033d5e5d90da61d72dc6f32c60a282d5` | #70 | 2026-10-18 | 2026-10-18 | Split README into a short overview and docs/ |
| `feat/attu` | `365775efac23f1004f9519564fe78edda72b1b1b` | #71 | 2026-10-18 | 2026-10-18 | Add Attu v2.4.12 as a localhost-only web UI for Milvus |
| `fix/fast-ai-repetition` | `eb0c8503eef8c8dbe6ce2ecca06d31a59e044c6b` | #72 | 2026-10-18 | 2026-10-18 | fast-ai: repetition penalty and answer cap to stop repetition loops |
| `feat/attu-sso` | `283781264140f1b184cd22e1c804b0f5b85a2b4a` | #73 | 2026-10-18 | 2026-10-18 | Attu on the LAN at :3443 behind authentik sign-in (admins only) |
| `feat/milvus-multitenancy` | `cd22a49270cda1fccf437a91d642e3c69656cc8c` | #74 | 2026-10-18 | 2026-10-18 | Milvus multitenancy mode: five shared collections instead of one per web search |
| `docs/readme-attu-milvus` | `671d64ff94b7948191effd5ae48da239eed14bdf` | #75 | 2026-10-18 | 2026-10-18 | README: Attu and Milvus multitenancy |
| `docs/readme-diagram` | `6fb9e6516d8e45acd807e51ac193380c1807cfc4` | #76 | 2026-10-18 | 2026-10-18 | README: architecture diagram covers every service |
| `feat/skip-web-search-for-files` | `26f1e672cc508d494b0641c8752971a4cc2f6f98` | #77 | 2026-10-18 | 2026-10-18 | Photo Router: send questions with an attached document to photo-ai without web search |
| `feat/duplicate-upload-notice` | `1352a683461ff21de8040256cddbc88681b39e99` | #78 | 2026-10-18 | 2026-10-18 | Duplicate Upload Notice: table of uploads and a notice when a chat upload repeats |
| `fix/photo-router-new-attachments-only` | `a6d6882d147c9e3296ee32f5cf7e68307ba1bf9a` | #79 | 2026-10-18 | 2026-10-18 | Photo Router: decide by the query whether a follow-up is about an earlier document |
| `settings/hide-photo-ai` | `11a504ee0fbf355cd98b5025e3e9951362dd3150` | #80 | 2026-10-20 | 2026-10-20 | Settings: hide photo-ai from the model picker |
| `settings/banner-family-guide-2` | `fd7052530dcfaa84ece37fc986679adc6ebb74f4` | #81 | 2026-10-20 | 2026-10-20 | Settings: refresh the family guide banner |
| `feat/backend-model-dropdown` | `4ebfabd118c844c2254aaf302242c3a3b2f865dd` | #82 | 2026-10-20 | 2026-10-20 | custom-backend: model dropdown on /ui |
| `feat/passbolt-optin-smtp-rename` | `9250e0482202cc2893a1611839572cd6bba040dd` | #83 | 2026-10-20 | 2026-10-20 | Passbolt opt-in; rename PASSBOLT_SMTP_* to SMTP_* |
| `feat/ui-sign-in` | `8b397603801741f289f834abb018c120a0abda38` | #84, #85 | 2026-10-20 | 2026-10-20 | custom-frontend: sign in through authentik; backend sessions |
| `feat/document-upload` | `ed8b7232485c8b1e351e411493a829a4db71392d` | #86 | 2026-10-20 | 2026-10-20 | Feat/document upload |
| `feat/home-and-regenerate` | `1e9e6f17c844d2391f12362769720baf73b21f0b` | #87 | 2026-10-20 | 2026-10-20 | Feat/home and regenerate |
| `feat/rename-laptop` | `d5d364bce8393c1711a0c103379da8a7e0c46428` | #88 | 2026-10-20 | 2026-10-20 | Rename to laptop-backend/laptop-frontend; copy, Still answering, sources and ratings fixes |
| `feat/dated-sources` | `0ac5ee8cbe71967ebe91a109aa83608bb18a0ef4` | #89 | 2026-10-20 | 2026-10-20 | Dated sources, earlier answers kept on Regenerate, gemma3:4b for answers |
| `feat/cross-links` | `270918ab0291bf266c350ea62c3da6b332fe7394` | #90 | 2026-10-20 | 2026-10-20 | Cross links between Open WebUI and laptop-frontend |
| `feat/central-sessions` | `bf556a2ea036df476dd98969f5fb0eea7d10c5a7` | #91 | 2026-10-20 | 2026-10-20 | laptop-frontend follows Open WebUI's session |
| `feat/opencode-openrouter` | `c75baf783bba58ca1135eb6c34b41d8d2e06a378` | #92 | 2026-11-07 | 2026-11-07 | opencode: OpenRouter provider for the admin container |
| `feat/opencode-openai-main` | `81db9a3806eb1bd72958ab382ca8eca778a78b41` | #94 | 2026-11-14 | 2026-11-14 | opencode: OpenAI provider for the admin container |
| `docs/cloud-models` | `7931bcd3db0ce662832cfe10bf69b0f168eb2aa2` | #95 | 2026-11-07 | 2026-11-07 | docs: optional paid cloud models (OpenRouter, OpenAI) |
| `feat/backend-cloud-models` | `761cbd6752903bb47155c47e94f7ad4f187728b9` | #96 | 2026-11-07 | 2026-11-07 | laptop-backend: paid OpenRouter models for admins |
| `feat/cloud-models-for-all` | `282b9eb23f20a8548aebceab4b9901d27c1de80f` | #97 | 2026-11-07 | 2026-11-07 | laptop-backend: cloud models for all users (CLOUD_MODELS_FOR) |
| `feat/frontend-attach-button` | `c1f346431b2d91454c42b924b913e299da55b1ce` | #98 | 2026-11-14 | 2026-11-14 | laptop-frontend: ＋ attach button in the message box |
| `feat/document-versions` | `258d19352660ecc9343d29dc0cea9fa8fc7e1816` | #100 | 2026-11-14 | 2026-11-14 | Document versions across chats (git-style history) |
| `docs/openwebui-replacement-plan` | `56a69ef64bef83c9cc4a2700c2e21ba76cc9d2af` | #101 | 2026-11-14 | 2026-11-14 | ROADMAP: Open WebUI replacement plan (target 15 Dec) |
| `feat/sidebar-document-versions` | `1f3ed1a3a57b971a00281b5af4b2afa247e21cbf` | #102 | 2026-11-15 | 2026-11-15 | laptop-frontend: document versions in the sidebar |
| `feat/soft-delete` | `eff839410a9d0f572082e6585631aa25f2597384` | #103 | 2026-11-15 | 2026-11-15 | Soft delete for chats and documents (🗑 Deleted, restore for 30 days) |
| `feat/documents-visible-to-all` | `e2eef4977cd5d66668e76886412d856e34cdb946` | #104 | 2026-11-15 | 2026-11-15 | Documents visible to every signed-in user; document cards without the chat |
| `feat/my-documents-without-chat-column` | `3d0cad987e78688bcc810c7c6ee0632af8968d26` | #105 | 2026-11-15 | 2026-11-15 | My documents table without the Chat column |
| `feat/delete-for-good` | `65f1d0e7b2f956d70f003f2488278d5f5bcbc370` | #106 | 2026-11-15 | 2026-11-15 | Delete for good in the Deleted view (also from Milvus) |
| `feat/friendly-server-error` | `627cb80c23b8026cfe1a311524b35a2e7a9285a9` | #107 | 2026-11-15 | 2026-11-15 | Friendly message and retry instead of nginx's 502 page |
| `feat/backend-logging-env` | `bf982af607bb47cfad19542c02fc1d299f461112` | #108 | 2026-11-15 | 2026-11-15 | laptop-backend: LOG_LEVEL, LOG_FILE and request timing |
| `feat/trash-documents-only` | `518665015be7254406447da51f9a3b36781be0e5` | #109 | 2026-11-15 | 2026-11-15 | Deleted view: only documents |
| `feat/topbar-clock` | `bc06d8d609075c46828e34dae60a1cf6eca9aecc` | #110 | 2026-11-15 | 2026-11-15 | laptop-frontend: clock in the top bar |
| `feat/chat-time-gap` | `dd7629034cea53a6e998f5d494d4bcc15b2f06e5` | #111 | 2026-11-15 | 2026-11-15 | laptop-frontend: time stamp between messages 30+ min apart |
| `feat/frontend-dist-mount` | `d502f2d3d80e9da659015052aae57bcb5e5bc082` | #112 | 2026-11-15 | 2026-11-15 | Optional compose override: serve laptop-frontend's local dist/ (no image rebuild per UI change) |
| `feat/remove-sidebar-documents` | `2b56d36964514d1a9e2a26d433475223ac817b80` | #113 | 2026-11-15 | 2026-11-15 | Remove the Documents section from the sidebar |
| `docs/roadmap-2026-11-15` | `7c1d8889cc8f619e8323fdcc975c7a0a425525d7` | #114 | 2026-11-15 | 2026-11-15 | ROADMAP: soft delete / Deleted view status and what is new in laptop-frontend |
| `feat/versions-menu` | `caf797aa14909ec9f1a1e70dd02291fcdf0f11d9` | #115 | 2026-11-15 | 2026-11-15 | Versions as a sidebar option (🕘 Versions page) |
| `feat/hide-live-clock` | `f60c3265dcf049f0e6dd0c1b31baf16964924231` | #116 | 2026-11-15 | 2026-11-15 | Remove the live clock from the top bar |
| `feat/search-region-india` | `fb09f1d6c4aadf9b5a8ff8dca2b51f2740ab7a57` | #118 | 2026-12-24 | 2026-12-24 | Set the web search region to India |
| `feat/streaming-answers` | `9b0dd40eeb358ee473215e327c2b1580824a51bc` | #119 | 2026-12-24 | 2026-12-24 | Stream answers in laptop-frontend, with a Stop button |
| `fix/web-search-follow-ups` | `7f7efd2ffa3aa8c0e4ea43bdd6e289b5c60c9484` | #120, #121 | 2026-12-24 | 2026-12-24 | Company questions: search, forecasts, a chart and progress |
| `feat/chart-types` | `8e56a7951ce46f6cdf4d829e2698bfe8080f5a2b` | #122 | 2026-12-24 | 2026-12-24 | Choose the answer chart's type: bars, line or pie |
| `feat/idle-sign-out` | `87615ebf461fcc1a77402764c5ec8e31fb0e1310` | #123 | 2026-12-24 | 2026-12-24 | laptop-frontend: idle sign-out |
| `docs/roadmap-after-merge` | `8c8faa6365253513dff119c4b00cb54cd089caaa` | #124 | 2026-12-24 | 2026-12-24 | ROADMAP: idle sign-out and chart types are merged |
| `docs/year-end-plan` | `8e846aadc34fe09c3af0beb03cdfddc986f5f2b9` | #125 | 2026-12-24 | 2026-12-24 | Add the year-end plan (25–31 Dec) |
| `feat/restore-chats-follow-ups` | `9c581bbc0a91588edd84b48313b3b8609c02239c` | #126 | 2026-12-27 | 2026-12-27 | Restore deleted chats, follow-up suggestions, Python charts, Vite frontend |
| `fix/deleted-branches-push` | `06c72c78c49b30c67df5db97bdb296f0963428fd` | #127 | 2026-12-27 | 2026-12-27 | Deleted branches: push to main with a deploy key |
| `feat/answering-indicator` | `d79a7ef9f455ed86a9e037182ea49dde29dd243e` | #128 | 2026-12-27 | 2026-12-27 | Chat status dot, question history, and fixes for charts and web search |
| `docs/roadmap-after-128` | `6b69888129981b5d4e6b6d2825a370a5d2a8b9a7` | #129 | 2026-12-27 | 2026-12-27 | ROADMAP, PLAN: #126 and #128 are merged |
| `feat/search-chats` | `b080a3ad4cd13a7b730df50690a4d1e776dc5ac8` | #130 | 2026-12-27 | 2026-12-27 | Search across chats, comparison searches, HTML uploads |
| `fix/deleted-branch-dates` | `57d6c11d9303d45057b35fe96cfec21f1bc463eb` | #131 | 2026-12-27 | 2026-12-27 | Deleted branches: take a missing deletion date from the pull request |
| `feat/edit-question` | `14d96d222b4012c235eebc90936f3828e1598e15` | #132 | 2026-12-27 | 2026-12-27 | Edit a question and ask again |
| `fix/edit-not-regeneration` | `6d5090a88dab54b6105c38105923cf5140eab93b` | #133 | 2026-12-27 | 2026-12-27 | Editing is separate from the Regenerate limit; add a favicon |
| `docs/plan-next-five-days` | `254fc1ff9220d70e1ee224a4cc1b8f59e479afdf` | #134 | 2026-12-27 | 2026-12-27 | PLAN: the next five days |
| `feat/market-data-service` | `503b03d770477f9d7f2cb3d5dfe37302654cd16b` | #135 | 2026-12-28 | 2026-12-28 | Add market-data service and answer price questions from it |
| `feat/market-data-service` | `27b8396c4a8994b221111ccde6a400a3b1be3978` | #135, #136 | 2026-12-28 | 2026-12-28 | Label live quotes correctly and stop the answer copying the prompt |
| `feat/eval-laptop-backend` | `dd886ea5d90a4318195d56ba81a36dbe1e6ba2c2` | #137 | 2026-12-28 | 2026-12-28 | Feat/eval laptop backend |
| `fix/forecast-company-search` | `2e4a6218a645eeeaeffe628a8b7df7d196e9230a` | #138 | 2026-12-28 | 2026-12-28 | laptop-backend: dated price questions and company search for forecasts |
| `fix/search-organisations` | `e53701281882e24d364abd9e240a28ea5b9b2d78` | #139 | 2026-12-28 | 2026-12-28 | laptop-backend: always search questions that name an organisation |
| `fix/eval-cases` | `13fca580ed879d7c7ade4791eb11a80ca87c0355` | #140 | 2026-12-28 | 2026-12-28 | evals: accept one site for Sensex cases and longer USD/INR decimals |
| `docs/frontend-vite` | `c124fe22185a8203916f715e9ed67c11a8da99b4` | #141 | 2026-12-28 | 2026-12-28 | README: laptop-frontend is served by Vite, not nginx |
| `feat/stock-recommendations` | `8371ac7da705a8f87940b5dc2dd0a1f42d4e6b6a` | #142 | 2026-12-28 | 2026-12-28 | CSV stock recommendations, and keep "Why BUY?" on the previous company |
| `fix/why-buy-answer` | `6160c9db6b3e2d517b71a903e51d9f9a11d016ff` | #143 | 2026-12-28 | 2026-12-28 | Answer "Why BUY?" with the signal's own reasons |
| `fix/clickable-references` | `815c1d3e6a7ffed0223ccfe68a3cde68e16522a8` | #144 | 2026-12-28 | 2026-12-28 | Make links and source numbers in answers clickable |
| `feat/usage-kpi` | `3a4dc7ac9aa469098d571b519fc34511e897d0c0` | #145 | 2026-12-28 | 2026-12-28 | laptop-frontend: My usage and KPI pages, icon buttons under questions |
| `feat/sidebar-management` | `c65f95829b07017fd9f4be5caa2f7579d7a2f184` | #146 | 2026-12-28 | 2026-12-28 | Group sidebar pages under a Management heading |
| `fix/broad-stock-picks` | `fe155924fe8de45164dbd65d51850598bf337f63` | #147 | 2026-12-28 | 2026-12-28 | Don't pick stocks when none are named; update roadmap and plan status |
| `fix/price-history-summary` | `790a475fbd185418b96e2ca3df27f020f4116faf` | #148 | 2026-12-28 | 2026-12-28 | Answer price history questions with a summary and graph |
| `feat/llm-tracing` | `9a037e5086b2a2d98beeb886dc5bda5de10d8b11` | #149, #150 | 2026-12-28 | 2026-12-28 | Roadmap and plan: traces seen in OpenObserve |
| `feat/trace-questions` | `540e16f29dcf83a57401f4d73eb99bb067d5e799` | #151 | 2026-12-28 | 2026-12-28 | laptop-backend: question, answer and search query text on traces |
| `feat/price-tool-eval` | `450679d14f8edded40a4ea4d09f711a103fd4250` | #152 | 2026-12-28 | 2026-12-28 | Price tool calling eval (roadmap step 5) and fixes to the price rules |
| `feat/move-openwebui-data` | `2de6b4c5c455b8544d7d23113e093148919e4b58` | #153 | 2026-12-28 | 2026-12-28 | Copy Open WebUI chats into laptop-backend; use port 8444 for Open WebUI links |
| `feat/research-agent` | `7488147abcfd465ae1da4c0dabe517558c8f2a70` | #154 | 2026-12-28 | 2026-12-28 | Research flow in LangGraph (roadmap step 7), off by default; fix the eval runner |
| `feat/shared-knowledge` | `cb884ef3f9d8ae461c9749d4100d8657740651f5` | #155 | 2027-01-01 | 2027-01-01 | Collections: documents shared across chats, picked per chat |
| `feat/answer-reuse` | `3dff3d36b43cd01c610aac2df16b4762cc633d38` | #156 | 2027-01-01 | 2027-01-01 | Reuse earlier answers to the same question |
| `feat/past-searches` | `17e0b0a3fcf284d8669d1656c170f8ef1d17b4ce` | #157 | 2027-01-01 | 2027-01-01 | Read every search result, and reuse pages from earlier searches |
| `feat/guardrails` | `e88ce54107db0c4d44df33a3c49d285ed78f57ae` | #158 | 2027-01-01 | 2027-01-01 | Guardrails: screen web text, mask personal data in logs and traces |
| `feat/app-log-shipper` | `a6f75be094279908f7e233f91259aa149a60788d` | #159 | 2027-01-01 | 2027-01-01 | Send laptop-backend's and laptop-frontend's logs to OpenObserve |
| `feat/log-questions` | `7953fd9ba50eb459ea91989a685a68d0c3ceaadf` | #160 | 2027-01-01 | 2027-01-01 | Show the question on the POST request's log line |
| `feat/markdown-answers` | `f22066aeffbe2ff60debb5fc65e4627239d3b27f` | #161 | 2027-01-01 | 2027-01-01 | laptop-frontend: show answers as Markdown |
| `feat/mcp-client` | `289e343ac4885ef1f9048cc0fbefc73b307ecdd4` | #162 | 2027-01-01 | 2027-01-01 | laptop-backend: use the MCP client for market data |
| `docs/roadmap-mcp` | `c5bf32a6005a64e86d158c99eec62a0b5cbc9c42` | #163 | 2027-01-01 | 2027-01-01 | ROADMAP: where step 6 (MCP server) stands |
| `feat/import-openwebui-files` | `c498b4087d8547f54203e4d34e624abf5d55c4fd` | #164 | 2027-01-01 | 2027-01-01 | Copy Open WebUI's files and knowledge collections |
| `docs/family-guide` | `29a18e23527c31427b44187e78eeca197d6dd4e2` | #165 | 2027-01-01 | 2027-01-01 | A guide to the family chat, for family members |
| `fix/price-answers-with-documents` | `821154d531085c9dff3b3e20afe2f38af556f4d0` | #166 | 2027-01-01 | 2027-01-01 | Answer price questions with the market figures even when the chat has documents |
| `feat/getting-started-help` | `ec9ae0c58f0da8ed7f1f452fa0b011998a4ea544` | #167 | 2027-01-01 | 2027-01-01 | laptop-frontend: ⓘ button with getting-started instructions |
| `fix/kpi-duplicate-model` | `6f9c61293d65b5526e6048575b387f34bae8f0ab` | #168 | 2027-01-01 | 2027-01-01 | KPI: count a model with and without its :latest tag as one |
| `fix/one-card-per-person` | `db1dc629e314e8e4d9c346ae950682384d7b6088` | #170 | 2027-01-01 | 2027-01-01 | Signed-in users: one card per person, and a new sign-in replaces the browser's session |
| `feat/market-data-logs` | `4ef6f5caacf17cf7c4b500369dc25c17f6be73bc` | #172 | 2027-01-01 | 2027-01-01 | Send market-data's logs to OpenObserve |
| `fix/closing-price-uses-market-data` | `537f6ec09631cc67e457b59d3389d1393dfc31f2` | #173 | 2027-01-01 | 2027-01-01 | Answer closing price and day high/low from market-data |
| `fix/closing-price-uses-market-data` | `c0463089078ea1280ccd40fad2735f2707b4b5f3` | #173, #174 | 2027-01-01 | 2027-01-01 | Analyse "will it rise or fall" price questions |
| `feat/price-chart` | `3a15c1992012b48379ae041caaaa28e3cc682c94` | #175 | 2027-01-01 | 2027-01-01 | Price charts and stock comparisons |
| `feat/market-data-provider-env` | `1ac6e4de20e80ee291123dc6203bddf67c6abcc5` | #176 | 2027-01-01 | 2027-01-01 | market-data: pass the price source from .env; update the roadmap |
| `fix/remove-collection-picker` | `db8d833c502703aa24c671c8168c214677837b65` | #177 | 2027-01-01 | 2027-01-01 | Remove the collection picker, and tag "This window" in Signed-in users |
| `fix/remove-collection-picker` | `8a069afe32d7842b0e2a6027a8977219e608d2a4` | #177, #178 | 2027-01-01 | 2027-01-01 | Roadmap: record what #177 merged |
| `fix/old-webui-address-redirect` | `1be6cd24564c2e52ff087645cbb03f92298bc6a5` | #179 | 2027-01-01 | 2027-01-01 | Send Open WebUI's address and authentik's root to laptop-frontend |
| `fix/compare-company-names` | `2cdc661957f3525dc752a8669b77e2808f343d34` | #180 | 2027-01-01 | 2027-01-01 | Comparisons by name, follow-ups, and an exchange dropdown (any exchange market-data serves) |
| `fix/exchange-own-question` | `739424e9dc33e780d5d7ed385a3765a33752d3b9` | #181 | 2027-01-01 | 2027-01-01 | Exchange dropdown re-asks your own question; a company not listed on the exchange is said so |
| `docs/roadmap-exchange` | `7997a816d8bde9097cebe74c40654a6ed04e53f0` | #182 | 2027-01-01 | 2027-01-01 | Roadmap: #179 to #181 merged, what is still open |
| `fix/compare-company-names` | `b4aa1c67686e39fa070a22bc6ee16ff1b00c8a08` | #180, #183 | 2027-01-01 | 2027-01-01 | Exchange dropdown re-asks the user's own question; a company not listed on the exchange is said so |
| `docs/readme-license` | `273f045c0916ce59c4dda83cc6bde2be14dabf46` | #184 | 2027-01-01 | 2027-01-01 | README: a personal project, independent of any employer |
| `docs/licenses` | `afded923178df07be7f579c16f8144537b149f73` | #185 | 2027-01-01 | 2027-01-01 | docs: licenses of what the stack uses, and what needs attention before it is a product |
| `feat/tailscale-opt-in` | `e3f07ec7fd8f858a46682de41aa59e6eaea5ade1` | #192 | 2027-01-02 | 2027-01-02 | Tailscale opt-in through .env, plus wifi section in the family guide |
| `fix/dated-events-vague-questions` | `392f554084724768374a731d70bc522b0f52e5e9` | #193 | 2027-01-02 | 2027-01-02 | Prompts: give the year of sourced events and name vague news questions |
| `fix/backend-port-localhost` | `c8b422b70e643d351a50812cd000bbbada73e7e1` | #194 | 2027-01-02 | 2027-01-02 | Publish laptop-backend's port 8011 on localhost only |
| `feat/source-dates-in-sources-list` | `b2e30391058f6b541fad19cb015579594c3bdae9` | #195 | 2027-01-02 | 2027-01-02 | Show each web source's publish date in the Sources list |
| `feat/rerank-web-results` | `69290af6dcd31b8402805f15f7db1dd747b9ccf5` | #196 | 2027-01-02 | 2027-01-02 | Web results: cross-encoder reranker, citation numbers moved to the source that says it, login-wall sites dropped |
<!-- deleted-branches:end -->

## Updating this list

The workflow commits new rows to `main` as `github-actions[bot]`, so pull before editing this file. The table between the `deleted-branches` markers is maintained by `.github/scripts/record_deleted_branches.py`; to run it by hand (needs an authenticated `gh`):

```bash
python3 .github/scripts/record_deleted_branches.py
```

It only adds rows and fills in missing deletion dates. A branch deleted without a pull request is found only while GitHub's event log (90 days) still has the deletion; its commit, only while the log still has its last push. Otherwise a clone that still has the branch can recover it with `git reflog`.
