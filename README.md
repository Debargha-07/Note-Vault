# Soft Delete (Trash) for Notes

`DELETE /notes/{id}` no longer removes the row. It sets `notes.deleted_at` to the current
UTC time (`NULL` = active, timestamp = in the trash). From the trash a note can be
restored or removed for good.

## Endpoints

| Method and path | What it does | Success | Errors |
|---|---|---|---|
| `DELETE /notes/{id}` | Move to trash (row stays) | 204 | 404 missing / not yours / already trashed |
| `GET /notes` | Active notes only (same ordering) | 200 | - |
| `GET /notes/{id}`, `PATCH /notes/{id}` | Active notes only | 200 | 404 if trashed, missing or not yours |
| `GET /notes/trash` | My trashed notes, newest deletion first, includes `deleted_at` | 200 | - |
| `DELETE /notes/trash` | Permanently delete all of *my* trashed notes | 204 | - |
| `POST /notes/{id}/restore` | `deleted_at = NULL`, returns the note | 200 | 404 missing / not yours, 409 not in trash |
| `DELETE /notes/{id}/permanent` | Remove the row (trash only) | 204 | 404 missing / not yours, 409 still active |

## Design decisions

* **Migration** (`add_deleted_at_to_notes`): `deleted_at` is nullable, has no default (so every
  existing note stays active) and is indexed (`ix_notes_deleted_at`). `upgrade head` and
  `downgrade -1` both work. On MySQL the column is `DATETIME(6)`, because plain `DATETIME`
  has whole-second precision and two deletions in the same second would tie in the trash ordering.
* **All logic is in `note_service.py`**; route functions only call it.
* **No duplicated filters.** `ACTIVE` / `TRASHED` are defined once in the service. There is one
  private lookup, `_get_owned_note_any_state`, which enforces ownership (404 for missing *and*
  for someone else's note, so nothing leaks). `get_owned_note` (used by get, patch and delete)
  is that lookup plus "trashed means 404". Restore and permanent delete call the any-state
  lookup directly, because they must be able to find trashed notes.
* **Ownership is checked before state**, so user B probing user A's note always gets 404,
  never a 409 that would reveal the note exists.
* **Empty trash** is one bulk `DELETE` scoped to `user_id` *and* `deleted_at IS NOT NULL`, so
  active notes and other users' notes cannot be touched. Related `note_tags` rows are removed
  by the existing `ON DELETE CASCADE` foreign key.

## Leak points I found and how I handled them

1. **Every read path, not just the list.** Notes are read in `list_notes`, `get_owned_note`
   (get / patch / delete) and the new trash/restore/permanent paths. All go through the shared
   filter/lookup above, so `PATCH` on a trashed note also returns 404.
2. **Route order.** `GET /notes/trash` would be matched by `GET /notes/{note_id}` and fail with
   422 (can't parse "trash" as int). The `/trash` routes are declared **before** the
   `/{note_id}` routes in `app/routers/notes.py`, with a comment explaining why.
3. **Relationships.** `User.notes` and `Tag.notes` load notes through the ORM and do **not**
   apply the filter, so reading them would leak trashed notes. Nothing reads them today, but to
   make it safe I added filtered, read-only `User.active_notes` and `Tag.active_notes`.
   I kept the raw `notes` relationships unfiltered on purpose: the `User.notes` delete cascade
   must also reach trashed notes, otherwise deleting a user could leave orphans.
   **Rule: read through `active_notes` (or the service), never through `notes`.**
4. **Restore needs its own lookup**: see the any-state lookup above.

## Running the tests

Tests use a separate schema and never touch development data. One-time setup:

```sql
CREATE DATABASE notes_test;
```

```bash
uv add --dev pytest      # once
uv run pytest -v
```

By default the test DB is your `DATABASE_URL` with the schema name replaced by `notes_test`
(override with `TEST_DATABASE_URL`). `conftest.py` refuses to run on any database whose name
does not end in `_test`.