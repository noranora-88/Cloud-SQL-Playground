"""One read-only contract shared by acceptance runners before fixture cleanup."""

import re
from pathlib import Path


SQL = Path(__file__).with_suffix('.sql').read_text(encoding='utf-8')


def empty_rows(uid):
    if not isinstance(uid, str) or not re.fullmatch('[0-9a-f]{12}', uid):
        raise ValueError('Invalid fixture identity')
    return [['workspace', f'stu_{uid}', False, False, False, 0, 0, 0, 0]]
