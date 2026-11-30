# Background work runs on Taskiq, but Postgres is the source of truth

Automated Checks and the nightly rating refresh run on Taskiq workers over Valkey (`src/worker.py`). Taskiq was chosen over Postgres-as-the-queue (no new dependency) and Celery (mature but synchronous at heart) for its async-native tasks and built-in scheduler, accepting that it is a young project with a small maintainer base. Because Valkey may drop a queued job, the queue is never trusted to remember work: each Review's Moderation Status and `next_check_at` record what is owed, and a sweeper task every minute re-queues any Pending Review whose check is overdue. A lost job therefore runs late, never not at all, and a failed check is retried by the same sweeper with growing gaps until 24 hours pass, when a Moderator takes over.

## Consequences

Task functions must be idempotent: checking a Review that is no longer Pending does nothing. Exactly one `scheduler` container may run, or scheduled tasks are queued twice. Tests use Taskiq's in-memory broker, which runs a task to completion the moment it is queued.
