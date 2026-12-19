"""Conservative exclusion, not a proof of de-identification."""
import re
import unicodedata
from .errors import require

SENSITIVE = re.compile(
    r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY|(?:bearer|basic)\s+[\w.+/=-]{6,}|'
    r'(?:password|passwd|pwd|secret|api[-_ ]?key|token|authorization|cookie|'
    r'(?:access|account)[-_ ]?key|shared[-_ ]?access[-_ ]?signature|'
    r'connection[-_ ]?string|private[-_ ]?key|credential|database_url)[\'"\s]*[:=]|'
    r'://[^\s/@]{1,256}@|[\w.+-]{1,128}@[\w.-]+\.[a-z]{2,}|'
    r'(?:AKIA|ASIA)[A-Z0-9]{16}|\b(?:sk-|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|AIza)'
    r'[\w-]{8,}|eyJ[\w-]{8,}\.[\w-]+\.|[A-Za-z\d_+/=-]{48,}', re.I)


def sensitive(text):
    return bool(SENSITIVE.search(unicodedata.normalize('NFKC', text))) or any(
        ch not in '\t\n\r' and unicodedata.category(ch) in {'Cc', 'Cf', 'Cs'} for ch in text)


def clean(s, size):
    require(isinstance(s, str) and s.strip() and len(s) <= size)
    require(not sensitive(s), 'sensitive_input')
    require(len(s.encode('utf8')) <= size)
    return s
