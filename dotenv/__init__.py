import os

def load_dotenv(path: str | None = None):
    """Load simple KEY=VALUE lines from file into os.environ (minimal replacement for python-dotenv).

    If path is None, do nothing.
    """
    if not path:
        return
    try:
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if '=' not in line:
                    continue
                key, val = line.split('=', 1)
                os.environ.setdefault(key.strip(), val.strip())
    except FileNotFoundError:
        # Silent fail - keep existing env
        return
