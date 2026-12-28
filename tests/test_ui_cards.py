"""Rich UI shared-component tests (audit Phase 5).

The counts shown to users must come from the actual enabled registry —
never hard-coded. Failure, empty-state and status cards share one
component layer and escape untrusted text.
"""
import pytest

from autoanime.ui import cards


def test_home_card_counts_come_from_the_registry():
    stats = {"anime_sites": 96, "anime_sources": 4, "manga_sources": 27,
             "tube_sources": 12, "users": 3}
    html = cards.home_card("TestBot", "Rider", stats)
    assert "96 sites" in html, "site count must match the registry"
    assert f"{len(cards.QUALITIES)} qualities" in html
    styles = cards._poster_style_count()
    assert f"{styles} styles" in html
    assert "146 sites" not in html, "hard-coded catalogue claims must not survive"


def test_home_card_escapes_user_name():
    html = cards.home_card("TestBot", "<b>evil</b>", {"anime_sites": 1})
    assert "&lt;b&gt;evil&lt;/b&gt;" in html
    assert "<b>evil</b>" not in html


def test_error_card_shape_and_escaping():
    html = cards.error_card("Job failed", "boom <script>",
                            hint="try again later")
    assert "❌ Job failed" in html
    assert "boom &lt;script&gt;" in html
    assert "try again later" in html


def test_error_card_without_hint():
    html = cards.error_card("Failed", "reason")
    assert "reason" in html


def test_empty_state_card_shape():
    html = cards.empty_state_card("Favorites", "Nothing here yet.",
                                  hint="Tap 🤍 on a series.")
    assert "✦ Favorites" in html
    assert "Nothing here yet." in html
    assert "Tap 🤍 on a series." in html


def test_status_line_indicator_and_escape():
    ok = cards.status_line(True, "all good <x>")
    bad = cards.status_line(False, "down")
    assert "🟢" in ok and "&lt;x&gt;" in ok
    assert "🔴" in bad


def test_search_header_zero_results_guidance():
    html = cards.search_header("rare query", 0, 4, sites=96)
    assert "No matches" in html
    assert "Try the original Japanese title" in html
    assert "96" in html, "the site count shown must be the registry count"


def test_search_header_positive_count_unchanged():
    html = cards.search_header("bleach", 7, 4, sites=96)
    assert "Results for" in html
    assert "No matches" not in html


def test_empty_states_already_consistent():
    fav = cards.favorites_card([])
    assert "No favorites yet" in fav
    sched = cards.schedule_card("Today", [])
    assert "No releases found" in sched
    tracks = cards.tracker_card([], False)
    assert "No titles tracked yet" in tracks


def test_cards_all_escape_and_render_through_the_shell():
    """Sanity: simple_card escapes nothing itself — callers escape; the
    shell always renders an h2 heading + optional footer."""
    html = cards.simple_card("Title", "<p>body</p>", footer="foot")
    assert "Title" in html and "<p>body</p>" in html and "foot" in html
