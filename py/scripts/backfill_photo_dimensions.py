"""Explicit, bounded metadata maintenance for legacy photos; originals stay unchanged."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.database import open_db
from app.services.community.photo_dimensions import save_dimensions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    conn = open_db()
    updated = skipped = 0
    try:
        rows = conn.execute("SELECT id,image_blob,image_path FROM community_posts "
                            "WHERE image_width IS NULL OR image_height IS NULL ORDER BY id LIMIT ?",
                            (max(1, min(args.limit, 1000)),)).fetchall()
        for row in rows:
            try:
                content = bytes(row["image_blob"]) if row["image_blob"] else Path(row["image_path"]).read_bytes()
                save_dimensions(conn, row["id"], content)
                updated += 1
            except (OSError, ValueError):
                skipped += 1
        conn.commit()
    finally:
        conn.close()
    print({"updated": updated, "skipped": skipped})


if __name__ == "__main__":
    main()
