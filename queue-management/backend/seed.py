"""Example queues for a brand-new database."""
from backend.database.connection import SessionLocal, init_db
from backend.database.models import Queue
from backend.services.queue_service import create_counter, create_queue


def ensure_database():
    init_db()
    with SessionLocal() as db:
        if db.query(Queue).count():
            return
        for name, place, counters in [("Canteen Counter 1", "Main Building", 2),
                                      ("Canteen Counter 2", "Main Building", 1),
                                      ("Photocopy Shop", "Library Block", 1)]:
            queue = create_queue(db, name, place)
            for i in range(counters):
                create_counter(db, queue.id, f"Counter {i + 1}")
        print("  Created 3 example queues.")
