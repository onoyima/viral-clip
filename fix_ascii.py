"""Strip all non-ASCII characters from main.py to prevent Windows CP1252 crashes."""

replacements = {
    '\u2500': '-', '\u2550': '=', '\u2502': '|', '\u256c': '+',
    '\u2014': '--', '\u2013': '-',
    '\u2192': '->', '\u2190': '<-',
    '\u2714': 'OK', '\u2713': 'OK', '\u2718': 'FAIL',
    '\u26a0': 'WARNING', '\u2728': '*',
    '\u2019': "'", '\u201c': '"', '\u201d': '"',
    '\u2022': '*', '\u00b7': '.', '\u2026': '...',
}

with open('main.py', 'r', encoding='utf-8') as f:
    content = f.read()

original_len = len(content)

for bad, good in replacements.items():
    content = content.replace(bad, good)

# Replace any remaining non-ASCII with safe fallback
cleaned = ''.join(ch if ord(ch) <= 127 else '?' for ch in content)

with open('main.py', 'w', encoding='utf-8') as f:
    f.write(cleaned)

changed = sum(1 for a, b in zip(original_len * ' ', cleaned) if a != b)
fixed = sum(1 for ch in cleaned if ch == '?')
print(f"Done. File cleaned. Any remaining unknowns replaced: check for '?' in output.")
