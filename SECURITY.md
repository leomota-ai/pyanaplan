# Security Policy

## Reporting a Vulnerability

Please report security vulnerabilities privately to the repository maintainers rather than opening a public issue. Include a clear description of the issue, affected versions, and minimal reproduction steps without real credentials or customer data.

## Credential Hygiene

- Never commit certificates, private keys, OAuth client secrets, refresh tokens, or Anaplan auth tokens.
- Prefer `Client.from_environment()` or secret managers over hardcoded configuration.
- Keep `verify=True` (TLS certificate verification) enabled in production environments.
