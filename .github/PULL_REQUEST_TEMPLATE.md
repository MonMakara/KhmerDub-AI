## Summary
Describe what this pull request changes and why.

## Verification
- [ ] `docker compose exec -T backend pytest -v` passes
- [ ] `docker compose exec -T frontend sh -c "npm run typecheck && npm run build"` passes
- [ ] Checked `git status` / `git diff` — no secrets, `.env`, or `data/` user artifacts included
- [ ] Updated documentation if endpoints, config, or setup steps changed
