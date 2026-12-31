"""Dry-run by default. Purge expired private data; never print document content."""

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from backend.config import get_settings  # noqa: E402


def purge(connection, apply=False):
    # Lock in UUID order so concurrent document writes cannot race with retention.
    rows = connection.execute("""SELECT id,checklist_item_id FROM credential_documents
        WHERE id IN (SELECT document_id FROM credential_files WHERE retention_until<=now())
        ORDER BY id FOR UPDATE""").fetchall()
    if not apply:
        return len(rows)
    for doc_id, item_id in rows:
        connection.execute("UPDATE credential_documents SET state='{}',revision=revision+1,updated_at=now() WHERE id=%s", (doc_id,))
        if item_id:
            connection.execute("""UPDATE plan_items SET status='waiting_approval',completed_at=NULL,
                completed_by=NULL,evidence=NULL WHERE id=%s""", (item_id,))
        # All derived snapshots become unusable when any of their source images expire.
        connection.execute("DELETE FROM credential_records WHERE document_id=%s", (doc_id,))
        connection.execute("DELETE FROM credential_files WHERE document_id=%s AND retention_until<=now()", (doc_id,))
        connection.execute("DELETE FROM credential_requests WHERE result->>'id'=%s", (str(doc_id),))
        connection.execute("""INSERT INTO audit_log(actor_kind,action,target_type,target_id,payload)
            VALUES ('system','credential.retention_purged','credential',%s,'{}')""", (str(doc_id),))
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Apply the approved retention policy; irreversible removal of expired data")
    args = parser.parse_args()
    with psycopg.connect(get_settings().database_url) as conn:
        count = purge(conn, args.apply)
        if not args.apply:
            conn.rollback()
    print(f"{'Purged' if args.apply else 'Would purge'} derived data for {count} document(s).")
