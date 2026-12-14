"""Run all Cammate mobile APIs and the photography Agent in one process."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8010)
    args = parser.parse_args()
    from app.core.config import SETTINGS
    SETTINGS.db_path.parent.mkdir(parents=True, exist_ok=True)
    import uvicorn
    uvicorn.run('app.main:app', host=args.host, port=args.port,
                proxy_headers=True, forwarded_allow_ips='*')


if __name__ == '__main__':
    main()
