"""UX polish round: honest no-results cards, medal table, system strip
in /stats (owner "make better everything" direction)."""
import asyncio

from autoanime.ui import cards


def _run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------- honest no-results
def test_no_results_card_blames_slow_sources_when_many_never_answered():
    html = cards.no_results_card("naruto", answered=40, total=99)
    assert "slow" in html or "unreachable" in html
    assert "Try again" in html


def test_no_results_card_blames_the_query_when_everything_answered():
    html = cards.no_results_card("naruto", answered=99, total=99)
    assert "spelling" in html, "all sites answered, zero hits -> the query is the problem"
    assert "slow" not in html


def test_no_results_card_defaults_to_query_advice_without_totals():
    html = cards.no_results_card("naruto", answered=0, total=0)
    assert "spelling" in html


def test_search_handlers_use_the_honest_no_results_card():
    import inspect
    from autoanime.handlers import anime, manga
    for mod in (anime, manga):
        assert "no_results_card(" in inspect.getsource(mod), \
            f"{mod.__name__} still uses the generic no-results card"


# ------------------------------------------------------- medal table
def test_search_header_medals_render_as_richgram_table():
    top = [{"title": "Dragon Ball", "provider": "arena", "type": "Anime Sites"},
           {"title": "Dragon Ball GT", "provider": "gogo"},
           {"title": "<script>x</script>", "provider": ""}]
    html = cards.search_header("dragon ball", 12, 9, top=top)
    assert "<table" in html, "medals join the richgram-table look"
    for medal in ("🥇", "🥈", "🥉"):
        assert medal in html
    assert "Dragon Ball" in html and "<script>" not in html
    assert "Anime Sites" in html


# ------------------------------------------------------- system strip in /stats
def test_system_strip_renders_engine_bars():
    html = cards.system_strip({"cpu_percent": 86.0, "mem_percent": 33.6,
                               "mem_used_gb": 10.5, "mem_total_gb": 31.3})
    assert "CPU" in html and "86.0%" in html
    assert "RAM" in html and "33.6%" in html and "10.5/31.3 GB" in html
    assert "🔥 PEAK" in html, ">=85% CPU is peak"


def test_system_strip_handles_missing_data():
    html = cards.system_strip(None)
    assert "n/a" in html.lower() and "SYSTEM" in html


def test_encode_engine_card_uses_the_shared_strip():
    html = cards.encode_engine_card(
        title="x", task_id="1", elapsed=1.0, done=0, total=1, overall=1.0,
        enc_active=1, up_active=0,
        rows=[{"stage": "Enc", "label": "480ᴘ", "percent": 5.0}],
        system={"cpu_percent": 90.0, "mem_percent": 10.0,
                "mem_used_gb": 1.0, "mem_total_gb": 2.0}, tick=0)
    assert "◈ SYSTEM" in html and "CPU" in html


def test_stats_card_shows_the_system_strip():
    html = cards.stats_card([("👥 Users", "7")],
                            system={"cpu_percent": 20.0, "mem_percent": 40.0,
                                    "mem_used_gb": 1.0, "mem_total_gb": 4.0})
    assert "👥 Users" in html and "CPU" in html and "40.0%" in html
    plain = cards.stats_card([("👥 Users", "7")])
    assert "CPU" not in plain, "no strip when no data"


def test_admin_stats_surfaces_live_resources():
    import inspect
    from autoanime.handlers import admin
    src = inspect.getsource(admin)
    assert "_runtime_resources" in src, "/stats must include live CPU/RAM"
