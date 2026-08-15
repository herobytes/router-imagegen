# Security Policy

## Supported versions

Security fixes are made on the default branch and included in the next release.
Only the latest released version is supported; older releases may not receive
backported fixes.

## Reporting a vulnerability

Do not disclose suspected vulnerabilities in a public issue, discussion, or
pull request.

Use GitHub's private vulnerability reporting feature:

1. Open the repository's **Security** tab.
2. Select **Advisories**.
3. Select **Report a vulnerability**.

If that option is not available and the repository owner has not published a
private security contact, open a public issue titled `Private security contact
requested`. Include no vulnerability details, credentials, logs, or exploit
material. Ask the maintainer to provide a private channel, then continue the
report there. Repository owners should enable GitHub private vulnerability
reporting before accepting public contributions.

Include enough information to reproduce and assess the problem:

- The affected version or commit.
- The operating system and Python version.
- The expected and observed behavior.
- Minimal reproduction steps or a proof of concept.
- The potential impact and any known mitigations.

Remove real provider credentials and personal data from logs or attachments.
Use clearly invalid placeholder values when a reproduction requires
configuration.

## Disclosure process

Maintainers will review reports privately, reproduce the issue when possible,
and coordinate a fix and disclosure with the reporter. Response and release
timing depend on severity and maintainer availability; no fixed service-level
deadline is guaranteed.
