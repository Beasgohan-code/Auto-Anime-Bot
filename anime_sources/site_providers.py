"""Dedicated providers backed by the verified arena site adapters.

The arena catalogue exposes 146 sites behind one provider.  A few sites have
their own complete search -> episodes -> resolve adapter and are also useful
as standalone providers (direct source selection, per-source badges).  Each
provider below pins ONE catalogue site key and inherits the arena provider's
contract, so no extra parsing code is duplicated.
"""

from __future__ import annotations

from anime_sources.arena import ArenaSource


class _ArenaSiteProvider(ArenaSource):
    """One arena catalogue site exposed as a standalone provider."""

    site_key: str = ""
    id: str = ""
    name: str = ""
    adult: bool = False

    def __init__(self):
        super().__init__(adult=self.adult, site_keys=[self.site_key])


class AnimeHeavenProvider(_ArenaSiteProvider):
    site_key = "aheaven"
    id = "animeheaven"
    name = "AnimeHeaven"


SITE_PROVIDERS = {
    cls.id: cls for cls in (AnimeHeavenProvider,)
}
