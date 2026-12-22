// Does a text hold a key or a password? A note and a known command of a repository are shown in every later session, so neither may.
// The names of values are those of hooks/lib/scrub.py. It cleans a log and may take too much; here a value also needs `=`, `:` or a flag
// in front of it, so that `eslint src/auth src/pages` is none. Files are checked by hooks/write-gate.py, not here.

const KEY = '(?:api[_-]?key|access[_-]?key|private[_-]?key|auth[_-]?key|service[_-]?role(?:[_-]?key)?|secret(?:[_-]?key)?|passw(?:or)?d|(?<!by|com)pass|passphrase'
  + '|pwd|credentials?|auth(?:[_-]?token)?|token)'
const NAME = `(?<![A-Za-z0-9_-])[A-Za-z0-9_-]*?${KEY}`
// not a reference ($DB_PASS, %DB_PASS%, <password>) and not a switch (AUTH=true)
const VALUE = '(?![$%<{(*]|(?:true|false|yes|no|on|off|none|null|\\d{1,4})(?!\\w))[^\\s"\'&|;]{3,}'

const PATTERNS: readonly RegExp[] = [
  /-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----/,
  /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/, // AWS
  /\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b/,
  /\bsk-ant-[A-Za-z0-9_-]{24,}/,
  /\bsk-(?:proj-)?[A-Za-z0-9_-]{40,}/, // OpenAI
  /\bxox[baprs]-[A-Za-z0-9-]{10,}\b/, // Slack
  /\bAIza[0-9A-Za-z_-]{35}\b/, // Google
  /\b(?:sk|rk)_live_[0-9A-Za-z]{24,}\b/, // Stripe
  /:\/\/[^/\s:@]{0,128}:(?![$%<{])[^@\s/]{1,256}@/, // an address with a password
  new RegExp(`${NAME}["']?(?:=["']?| = ?["'])${VALUE}`, 'i'), // DB_PASS=…, $env:DB_PASS = "…"; not "the token = a JWT"
  new RegExp(`(?<=\\s)-{1,2}[A-Za-z0-9_-]*?${KEY}\\s+["']?(?!-)${VALUE}`, 'i'), // --password …
  new RegExp(`${NAME}["']?: ?["']?(?=[^\\s"']*\\d)(?=[^\\s"']*[a-z])[^\\s"'/\\\\]{8,}`, 'i'), // X-Api-Key: …
  /authorization["'\s:=]{1,6}(?:bearer|basic|token|bot)\s+(?![$%<{])[^\s"']{4,}/i,
]

export function holdsSecret(text: string): boolean {
  return PATTERNS.some(re => {
    const hit = re.exec(text)?.[0]
    return hit !== undefined && !/EXAMPLE|PLACEHOLDER|REDACTED|xxxx/i.test(hit)
  })
}
