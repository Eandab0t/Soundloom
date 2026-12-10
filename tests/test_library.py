"""Tests for backend.api.library — artist list + autocomplete search."""
import pytest


@pytest.fixture
def lib_db(monkeypatch, tmp_path):
    """Point the database at a throwaway file."""
    import backend.config as cfg
    monkeypatch.setattr(cfg, "DB_PATH", tmp_path / "lib.db")
    return cfg


async def _seed_artists():
    """Seed tracks for several artists, including casing variants."""
    from backend.database import execute
    rows = [
        ("/a1.mp3", "Song One", "Inductive", "Inductive"),
        ("/a2.mp3", "Song Two", "Inductive", "Inductive"),
        ("/a3.mp3", "Song Three", "Repeatedword", "Repeatedword"),
        ("/a4.mp3", "Song Four", "", "Soloist"),            # falls back to artist
        ("/a5.mp3", "Song Five", "The Beatles", "The Beatles"),
        ("/missing.mp3", "Gone", "vanished", "vanished"),
    ]
    for i, (path, title, artist, primary) in enumerate(rows, 1):
        status = "missing" if path == "/missing.mp3" else "present"
        await execute(
            "INSERT INTO tracks (file_path, title, artist, primary_artist, "
            "display_artist, file_status) VALUES (?, ?, ?, ?, ?, ?)",
            (path, title, artist, primary, primary or artist, status),
        )


class TestListArtists:
    async def test_no_search_returns_all_sorted(self, lib_db):
        from backend.database import init_db, close_db
        from backend.api.library import list_artists
        await init_db()
        try:
            await _seed_artists()
            artists = await list_artists(search="")
            names = [a["name"] for a in artists]
            assert "Inductive" in names and "Repeatedword" in names
            assert "vanished" not in names, "missing files must not list"
            assert names == sorted(names, key=str.lower), "plain list stays alphabetical"
        finally:
            await close_db()

    async def test_search_is_case_insensitive_substring(self, lib_db):
        from backend.database import init_db, close_db
        from backend.api.library import list_artists
        await init_db()
        try:
            await _seed_artists()
            artists = await list_artists(search="INDUCT")
            assert [a["name"] for a in artists] == ["Inductive"]
        finally:
            await close_db()

    async def test_search_orders_by_track_count(self, lib_db):
        from backend.database import init_db, close_db
        from backend.api.library import list_artists
        await init_db()
        try:
            # "" matches every artist; ordering is by track count, so the
            # two-track artist must come first regardless of alphabet.
            await _seed_artists()
            artists = await list_artists(search="")
            names = [a["name"] for a in artists]
            assert "Inductive" in names and "Repeatedword" in names
            assert names[0] == "Inductive", "most tracks first"
        finally:
            await close_db()

    async def test_sort_count_orders_by_tracks(self, lib_db):
        from backend.database import init_db, close_db
        from backend.api.library import list_artists
        await init_db()
        try:
            await _seed_artists()
            artists = await list_artists(search="", sort="count")
            names = [a["name"] for a in artists]
            assert names[0] == "Inductive", "most tracks first"
            assert names[1:] == sorted(names[1:], key=str.lower)
        finally:
            await close_db()

    async def test_search_empty_query_returns_all(self, lib_db):
        from backend.database import init_db, close_db
        from backend.api.library import list_artists
        await init_db()
        try:
            await _seed_artists()
            assert len(await list_artists(search="   ")) == 4
        finally:
            await close_db()

    async def test_search_no_match_returns_empty(self, lib_db):
        from backend.database import init_db, close_db
        from backend.api.library import list_artists
        await init_db()
        try:
            await _seed_artists()
            assert await list_artists(search="zzzz") == []
        finally:
            await close_db()


async def test_main_artist_cards_filter_and_sort_the_same_tracks(lib_db):
    from backend.api import library
    from backend.database import close_db, execute, init_db

    await init_db()
    try:
        rows = [
            ("Collab", "Zebra feat. Guest", "Alpha", "present", "active"),
            ("Older Collab", "Alpha, Guest", "", "present", "active"),
            ("Solo", "Zebra", "Zebra", "present", "active"),
            ("Archived", "Alpha", "Alpha", "present", "archived"),
            ("Missing", "Alpha", "Alpha", "missing", "active"),
        ]
        for row in rows:
            await execute(
                "INSERT INTO tracks (file_path, title, artist, primary_artist, file_status, "
                "library_status) VALUES (?, ?, ?, ?, ?, ?)", (row[0], *row),
            )

        cards = await library.list_artists(search="", sort="")
        assert [(card["name"], card["track_count"]) for card in cards] == [
            ("Alpha", 2), ("Zebra", 1),
        ]
        assert [a["name"] for a in await library.list_artists(search="alp")] == ["Alpha"]
        assert await library.list_artists(search="Guest") == []

        async def tracks(artist="", order="ASC"):
            result = await library.list_tracks(
                sort="artist", order=order, artist=artist, library_status="active",
                limit=100, offset=0,
            )
            return [(t["title"], t["artist"]) for t in result["tracks"]]

        assert await tracks("Alpha") == [
            ("Collab", "Zebra feat. Guest"), ("Older Collab", "Alpha, Guest"),
        ]
        assert [t[0] for t in await tracks(order="DESC")] == ["Solo", "Collab", "Older Collab"]
        assert [t["title"] for t in await library.get_artist_tracks("Zebra")] == ["Solo"]
    finally:
        await close_db()
