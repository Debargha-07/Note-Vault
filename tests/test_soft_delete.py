"""Tests for the soft-delete / trash feature.

Run with:  uv run pytest -v
"""
from sqlalchemy import select

from app.models import Note, Tag, User


# ----------------------------- helpers -------------------------------------
def make_note(client, headers, title="note", **extra) -> int:
    resp = client.post("/notes", json={"title": title, **extra}, headers=headers)
    assert resp.status_code == 201
    return resp.json()["id"]


def ids(resp) -> list[int]:
    assert resp.status_code == 200
    return [n["id"] for n in resp.json()]


def db_has_note(db, note_id: int) -> bool:
    db.expire_all()
    return db.get(Note, note_id) is not None


# ======================= the 8 required scenarios ===========================
def test_delete_hides_note_from_list_and_get(client, user_a):
    note_id = make_note(client, user_a)

    assert client.delete(f"/notes/{note_id}", headers=user_a).status_code == 204

    assert note_id not in ids(client.get("/notes", headers=user_a))
    assert client.get(f"/notes/{note_id}", headers=user_a).status_code == 404


def test_deleted_note_appears_in_trash_with_deleted_at(client, user_a):
    note_id = make_note(client, user_a)
    client.delete(f"/notes/{note_id}", headers=user_a)

    resp = client.get("/notes/trash", headers=user_a)  # also proves route order is right

    assert resp.status_code == 200
    assert ids(resp) == [note_id]
    assert resp.json()[0]["deleted_at"] is not None


def test_restore_brings_note_back_to_list(client, user_a):
    note_id = make_note(client, user_a, title="keep me")
    client.delete(f"/notes/{note_id}", headers=user_a)

    resp = client.post(f"/notes/{note_id}/restore", headers=user_a)

    assert resp.status_code == 200
    assert resp.json()["id"] == note_id
    assert note_id in ids(client.get("/notes", headers=user_a))
    assert client.get("/notes/trash", headers=user_a).json() == []
    assert client.get(f"/notes/{note_id}", headers=user_a).status_code == 200


def test_restore_active_note_returns_409(client, user_a):
    note_id = make_note(client, user_a)

    assert client.post(f"/notes/{note_id}/restore", headers=user_a).status_code == 409


def test_permanent_delete_active_note_returns_409(client, user_a, db):
    note_id = make_note(client, user_a)

    assert client.delete(f"/notes/{note_id}/permanent", headers=user_a).status_code == 409
    assert db_has_note(db, note_id)  # nothing was removed


def test_permanent_delete_trashed_note_removes_it_everywhere(client, user_a, db):
    note_id = make_note(client, user_a)
    client.delete(f"/notes/{note_id}", headers=user_a)

    assert client.delete(f"/notes/{note_id}/permanent", headers=user_a).status_code == 204

    assert note_id not in ids(client.get("/notes/trash", headers=user_a))
    assert not db_has_note(db, note_id)  # row is really gone from the database


def test_user_b_cannot_see_restore_or_permanently_delete_user_a_trash(
    client, user_a, user_b, db
):
    note_id = make_note(client, user_a)
    client.delete(f"/notes/{note_id}", headers=user_a)

    assert client.get("/notes/trash", headers=user_b).json() == []  # can't see
    assert client.post(f"/notes/{note_id}/restore", headers=user_b).status_code == 404
    assert client.delete(f"/notes/{note_id}/permanent", headers=user_b).status_code == 404

    # ...and A's trashed note is still intact and still in A's trash
    assert db_has_note(db, note_id)
    assert ids(client.get("/notes/trash", headers=user_a)) == [note_id]


def test_deleting_already_deleted_note_returns_404(client, user_a):
    note_id = make_note(client, user_a)
    client.delete(f"/notes/{note_id}", headers=user_a)

    assert client.delete(f"/notes/{note_id}", headers=user_a).status_code == 404


# ======================= extra edge cases ===========================
def test_trash_is_ordered_newest_deletion_first(client, user_a):
    first = make_note(client, user_a, title="first")
    second = make_note(client, user_a, title="second")
    third = make_note(client, user_a, title="third")

    # delete in an order that is NOT creation order
    for note_id in (second, third, first):
        client.delete(f"/notes/{note_id}", headers=user_a)

    assert ids(client.get("/notes/trash", headers=user_a)) == [first, third, second]


def test_patch_on_trashed_note_returns_404(client, user_a):
    note_id = make_note(client, user_a, title="old")
    client.delete(f"/notes/{note_id}", headers=user_a)

    resp = client.patch(f"/notes/{note_id}", json={"title": "new"}, headers=user_a)

    assert resp.status_code == 404


def test_restored_note_can_be_updated_again(client, user_a):
    note_id = make_note(client, user_a, title="old")
    client.delete(f"/notes/{note_id}", headers=user_a)
    client.post(f"/notes/{note_id}/restore", headers=user_a)

    resp = client.patch(f"/notes/{note_id}", json={"title": "new"}, headers=user_a)

    assert resp.status_code == 200
    assert resp.json()["title"] == "new"


def test_missing_note_returns_404_for_restore_and_permanent(client, user_a):
    assert client.post("/notes/999999/restore", headers=user_a).status_code == 404
    assert client.delete("/notes/999999/permanent", headers=user_a).status_code == 404


def test_other_users_active_note_is_404_not_409(client, user_a, user_b):
    note_id = make_note(client, user_a)  # active, belongs to A

    # Ownership is checked before state, so B gets 404 and learns nothing.
    assert client.post(f"/notes/{note_id}/restore", headers=user_b).status_code == 404
    assert client.delete(f"/notes/{note_id}/permanent", headers=user_b).status_code == 404


def test_empty_trash_removes_only_my_trashed_notes(client, user_a, user_b, db):
    a_active = make_note(client, user_a, title="a-active")
    a_trashed_1 = make_note(client, user_a, title="a-trash-1")
    a_trashed_2 = make_note(client, user_a, title="a-trash-2")
    b_trashed = make_note(client, user_b, title="b-trash")
    for note_id in (a_trashed_1, a_trashed_2):
        client.delete(f"/notes/{note_id}", headers=user_a)
    client.delete(f"/notes/{b_trashed}", headers=user_b)

    assert client.delete("/notes/trash", headers=user_a).status_code == 204

    assert client.get("/notes/trash", headers=user_a).json() == []
    assert ids(client.get("/notes", headers=user_a)) == [a_active]  # active untouched
    assert not db_has_note(db, a_trashed_1) and not db_has_note(db, a_trashed_2)
    assert db_has_note(db, b_trashed)  # B's trash untouched
    assert ids(client.get("/notes/trash", headers=user_b)) == [b_trashed]


def test_empty_trash_when_trash_is_empty_is_204(client, user_a):
    assert client.delete("/notes/trash", headers=user_a).status_code == 204


def test_trash_endpoints_require_auth(client):
    assert client.get("/notes/trash").status_code == 401
    assert client.delete("/notes/trash").status_code == 401


def test_existing_endpoints_still_work(client, user_a):
    """Regression: create / list / get / patch behave as before for active notes."""
    note_id = make_note(client, user_a, title="hello", is_pinned=True)

    assert client.get(f"/notes/{note_id}", headers=user_a).json()["title"] == "hello"
    assert client.patch(
        f"/notes/{note_id}", json={"content": "body"}, headers=user_a
    ).json()["content"] == "body"
    assert ids(client.get("/notes", headers=user_a)) == [note_id]


# ===== Trap #3: relationships don't go through the service-layer filter =====
def test_active_notes_relationships_hide_trashed_notes(client, user_a, db):
    keep = make_note(client, user_a, title="keep")
    trash = make_note(client, user_a, title="trash")

    user = db.scalar(select(User))
    tag = Tag(name="work", user_id=user.id)
    db.add(tag)
    db.flush()
    notes = [db.get(Note, note_id) for note_id in (keep, trash)]  # keep references alive
    for note in notes:
        note.tags.append(tag)
    db.commit()

    client.delete(f"/notes/{trash}", headers=user_a)
    db.expire_all()

    user = db.scalar(select(User))
    tag = db.scalar(select(Tag))
    # The raw relationships are UNFILTERED ...
    assert {n.id for n in user.notes} == {keep, trash}
    assert {n.id for n in tag.notes} == {keep, trash}
    # ...the filtered views are what code must use, and they don't leak.
    assert [n.id for n in user.active_notes] == [keep]
    assert [n.id for n in tag.active_notes] == [keep]