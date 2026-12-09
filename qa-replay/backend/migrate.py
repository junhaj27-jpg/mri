"""Non-destructive SQLite upgrade; backup is taken BEFORE importing the application."""
import argparse
import os
import sqlite3
from datetime import datetime
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--database-url', default=os.getenv('DATABASE_URL', 'sqlite:///./qa_replay.db'))
    args = parser.parse_args()
    if not args.database_url.startswith('sqlite:///'):
        parser.error('파일 SQLite URL을 사용하세요')
    path = Path(args.database_url[len('sqlite:///'):]).resolve()
    if path.exists():
        backup = path.with_name(path.name + '.backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        with sqlite3.connect(path) as source, sqlite3.connect(backup) as target:
            source.backup(target)
        print('Backup:', backup)
    os.environ['DATABASE_URL'] = args.database_url
    from .main import app
    app.state.engine.dispose()
    with sqlite3.connect(path) as db:
        print('Applied versions:', db.execute('SELECT version FROM schema_migrations ORDER BY version').fetchall())
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    print('Upgrade and integrity checks: OK')


if __name__ == '__main__':
    main()
