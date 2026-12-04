# Contributing to SPARK

Contributions that keep SPARK lightweight, model-agnostic, and free of bloat are welcome.

## Opening an Issue

- Check existing issues before opening a new one.
- Describe the problem clearly: which agent (Claude Code, Codex, Gemini CLI), OS, and step of the workflow it affects.

## Submitting a Pull Request

1. Fork the repository and create a focused branch from `main`.
2. Keep changes small and aligned with SPARK's design principles:
   - Plain Markdown, stdlib Python, and portable POSIX/Bash scripts (keep scripts `shellcheck`-clean).
   - No personal paths, usernames, private repo URLs, or telemetry.
   - Follow `.agents/skills/writing-for-agents/SKILL.md` when editing `AGENTS.md` or skill files.
3. Verify `install.sh` runs cleanly in a fresh directory (`./install.sh --defaults`) without modifying anything outside its workspace.
4. Open a concise PR explaining **why** the change improves the workflow.
