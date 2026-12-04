# Security Policy

## Scope

SPARK consists of local Markdown instructions, shell scripts (`install.sh`, `export-doc.sh`), a Python index generator (`sync-index.py`), and local Git hook templates (`.githooks/`). It runs entirely on your machine with no server component and no telemetry.

## Reporting a Vulnerability

If you discover a security or privacy issue (such as unsafe shell quoting, unintended file access, or accidental data leakage in hooks or scripts):

1. **Do not open a public issue** with exploit details.
2. Use GitHub's private vulnerability reporting (**Security → Advisories → Report a vulnerability**) on this repository.
3. Include clear reproduction steps and the affected file(s).

We will acknowledge reports promptly and coordinate a fix before public disclosure.
