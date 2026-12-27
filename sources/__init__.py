# ============================================================================
#  Manhua-Bot / Auto-Anime-Bot — live source registry (pass 2, health-checked)
# ============================================================================
#  Only sources that passed the live health check (search -> series ->
#  pages -> image download) are imported here. Dead / Cloudflare-blocked
#  scrapers stay on disk in sources/scrapers/ but are NOT registered.
#  Pass 3: manhwatop + pornhwaz re-enabled after the curl_cffi retest.
#  Pass 5: flamecomics + vortexscans revived and re-enabled after live checks.
#  Pass 5: 28 sites from the Manhua-Bot arena catalog (Madara / MangaThemesia / Yiimanga ...).
#  Run `python scripts/healthcheck.py` to re-test the list below.
#
#  Original Manhua-Bot scrapers: GPL-3.0 (Beasgohan-code/Manhua-Bot).
# ============================================================================

# --- healthy: general manga / manhua / manhwa ---
# pass 5 revived:
from sources.scrapers.flamecomics import FlameComicsWebs
from sources.scrapers.vortexscans import VortexScansWebs
from sources.scrapers.demonicscans import DemonicScansWebs
from sources.scrapers.kingofshojo import KingofShojoWebs
from sources.scrapers.mangadass import MangaDassWebs
from sources.scrapers.mangadistrict import MangaDistrictWebs
from sources.scrapers.mangadna import ManhaDNAWebs
from sources.scrapers.mangakatana import MangaKatanaWebs
from sources.scrapers.mangaread import MangaReadWebs
from sources.scrapers.manhuaplus import ManhuaplusWebs
from sources.scrapers.mgeko import MgekoWebs
from sources.scrapers.manhwatop import ManhwaTopWebs
# --- healthy (pass 5): Manhua-Bot arena catalog sites (live healthcheck passed) ---
from sources.scrapers._catalog import ZazamangaWebs
from sources.scrapers._catalog import AthreascansWebs
from sources.scrapers._catalog import RichtoscanWebs
from sources.scrapers._catalog import ManhwabuddyWebs
from sources.scrapers._catalog import TmomanhwaWebs
from sources.scrapers._catalog import LeermanhwasWebs
from sources.scrapers._catalog import ArenascanWebs
from sources.scrapers._catalog import LagoonscansWebs
from sources.scrapers._catalog import LectovelaWebs
from sources.scrapers._catalog import GenztoonsWebs
from sources.scrapers._catalog import MangataroWebs
from sources.scrapers._catalog import RoliascanWebs
from sources.scrapers._catalog import ToongodWebs
from sources.scrapers._catalog import ManhwaclubWebs
from sources.scrapers._catalog import HentaixdickgirlWebs
from sources.scrapers._catalog import HotcabaretscanWebs
from sources.scrapers._catalog import MangalivretoWebs
from sources.scrapers._catalog import YurionairWebs
from sources.scrapers._catalog import NgomikWebs
from sources.scrapers._catalog import KomikdewasaartWebs
from sources.scrapers._catalog import KomikdewasakWebs
from sources.scrapers._catalog import KomikindoWebs
from sources.scrapers._catalog import KomikmuWebs
from sources.scrapers._catalog import KomikstationWebs
from sources.scrapers._catalog import MangasusuWebs
from sources.scrapers._catalog import NoromaxWebs
from sources.scrapers._catalog import RosyscansWebs
from sources.scrapers._catalog import SasangeyouWebs

# --- healthy: adult ---
from sources.scrapers.imhentai import ImHentaiWebs
from sources.scrapers.asmhentai import AsmHentaiWebs
from sources.scrapers.hentaifox import HentaiFoxWebs
from sources.scrapers.allporncomic import AllPornComicWebs
from sources.scrapers.pornhwaz import PornhwazWebs

# --- arena branch (Manhua-Bot arena/8c55d1a3-manhua-bot): 86 new sites ---
# 21 cloned scraper families, cloned verbatim from the arena branch.
from sources.scrapers._arena_catalog import BakkinWebs
from sources.scrapers._arena_catalog import M8musesWebs
from sources.scrapers._arena_catalog import ErofusWebs
from sources.scrapers._arena_catalog import EzmangaWebs
from sources.scrapers._arena_catalog import QimangaWebs
from sources.scrapers._arena_catalog import HentaiclapWebs
from sources.scrapers._arena_catalog import HentaienvyWebs
from sources.scrapers._arena_catalog import HentaieraWebs
from sources.scrapers._arena_catalog import HentairoxWebs
from sources.scrapers._arena_catalog import HentaizapWebs
from sources.scrapers._arena_catalog import NhentaitoWebs
from sources.scrapers._arena_catalog import NhentaixxxWebs
from sources.scrapers._arena_catalog import DankeWebs
from sources.scrapers._arena_catalog import GuyaWebs
from sources.scrapers._arena_catalog import HachirumiWebs
from sources.scrapers._arena_catalog import MahoushoujobuWebs
from sources.scrapers._arena_catalog import HentaihandWebs
from sources.scrapers._arena_catalog import NhentaicomWebs
from sources.scrapers._arena_catalog import M18porncomicWebs
from sources.scrapers._arena_catalog import Manga18clubWebs
from sources.scrapers._arena_catalog import BluelockreadWebs
from sources.scrapers._arena_catalog import Read7deadlysinsWebs
from sources.scrapers._arena_catalog import ReadberserkWebs
from sources.scrapers._arena_catalog import ReadbleachmangaWebs
from sources.scrapers._arena_catalog import ReadchainsawmanWebs
from sources.scrapers._arena_catalog import ReadfairytailWebs
from sources.scrapers._arena_catalog import ReadichithewitchWebs
from sources.scrapers._arena_catalog import ReadjujutsukaisenWebs
from sources.scrapers._arena_catalog import ReadkagurabachimangaWebs
from sources.scrapers._arena_catalog import ReadkingdomWebs
from sources.scrapers._arena_catalog import ReadonepieceWebs
from sources.scrapers._arena_catalog import ReadopmWebs
from sources.scrapers._arena_catalog import ReadsakadaysWebs
from sources.scrapers._arena_catalog import ReadsnkWebs
from sources.scrapers._arena_catalog import ReadsololevelingWebs
from sources.scrapers._arena_catalog import ThetowerofgodWebs
from sources.scrapers._arena_catalog import TokyoghoulreWebs
from sources.scrapers._arena_catalog import ArcrelightWebs
from sources.scrapers._arena_catalog import AssortedscansWebs
from sources.scrapers._arena_catalog import M1mangaWebs
from sources.scrapers._arena_catalog import MangafoxWebs
from sources.scrapers._arena_catalog import MangahereWebs
from sources.scrapers._arena_catalog import MangahubioWebs
from sources.scrapers._arena_catalog import MangakakalotfunWebs
from sources.scrapers._arena_catalog import ManganelWebs
from sources.scrapers._arena_catalog import MangaonlinefunWebs
from sources.scrapers._arena_catalog import MangapandaWebs
from sources.scrapers._arena_catalog import MangareadersiteWebs
from sources.scrapers._arena_catalog import MangatodayWebs
from sources.scrapers._arena_catalog import OnemangainfoWebs
from sources.scrapers._arena_catalog import ComizyWebs
from sources.scrapers._arena_catalog import MangakioWebs
from sources.scrapers._arena_catalog import ToontopWebs
from sources.scrapers._arena_catalog import MangaclubWebs
from sources.scrapers._arena_catalog import ManhuarmtlWebs
from sources.scrapers._arena_catalog import MtlmangaWebs
from sources.scrapers._arena_catalog import D34donescanWebs
from sources.scrapers._arena_catalog import ChifatongWebs
from sources.scrapers._arena_catalog import MoonlighttlWebs
from sources.scrapers._arena_catalog import KencomicsWebs
from sources.scrapers._arena_catalog import RenascansWebs
from sources.scrapers._arena_catalog import M1punchmanWebs
from sources.scrapers._arena_catalog import ExiledheavyknightWebs
from sources.scrapers._arena_catalog import KaijimangaWebs
from sources.scrapers._arena_catalog import MaidsamaWebs
from sources.scrapers._arena_catalog import RuridragonWebs
from sources.scrapers._arena_catalog import ChochoxWebs
from sources.scrapers._arena_catalog import VercomicspornoWebs
from sources.scrapers._arena_catalog import VermangaspornoWebs
from sources.scrapers._arena_catalog import DivascansWebs
from sources.scrapers._arena_catalog import DrakecomicWebs
from sources.scrapers._arena_catalog import ElftoonWebs
from sources.scrapers._arena_catalog import KaynscansWebs
from sources.scrapers._arena_catalog import NoveldexWebs
from sources.scrapers._arena_catalog import ValirscansWebs
from sources.scrapers._arena_catalog import Manga18meWebs
from sources.scrapers._arena_catalog import Manhwa18ccWebs
from sources.scrapers._arena_catalog import ManhwausnetWebs
from sources.scrapers._arena_catalog import Readmanga18Webs
from sources.scrapers._arena_catalog import ClanmanhwaWebs
from sources.scrapers._arena_catalog import HarimangaWebs
from sources.scrapers._arena_catalog import HarimangausWebs
from sources.scrapers._arena_catalog import KunmangacoukWebs
from sources.scrapers._arena_catalog import KunmangaonlineWebs
from sources.scrapers._arena_catalog import ZinmangaartWebs
from sources.scrapers._arena_catalog import ZinmanganetWebs

__all__ = [
    # general
    "FlameComicsWebs",
    "VortexScansWebs",
    "DemonicScansWebs",
    "KingofShojoWebs",
    "MangaDassWebs",
    "MangaDistrictWebs",
    "ManhaDNAWebs",
    "MangaKatanaWebs",
    "MangaReadWebs",
    "ManhuaplusWebs",
    "MgekoWebs",
    "ManhwaTopWebs",
    # pass 5 catalog
    "ZazamangaWebs",
    "AthreascansWebs",
    "RichtoscanWebs",
    "ManhwabuddyWebs",
    "TmomanhwaWebs",
    "LeermanhwasWebs",
    "ArenascanWebs",
    "LagoonscansWebs",
    "LectovelaWebs",
    "GenztoonsWebs",
    "MangataroWebs",
    "RoliascanWebs",
    "ToongodWebs",
    "ManhwaclubWebs",
    "HentaixdickgirlWebs",
    "HotcabaretscanWebs",
    "MangalivretoWebs",
    "YurionairWebs",
    "NgomikWebs",
    "KomikdewasaartWebs",
    "KomikdewasakWebs",
    "KomikindoWebs",
    "KomikmuWebs",
    "KomikstationWebs",
    "MangasusuWebs",
    "NoromaxWebs",
    "RosyscansWebs",
    "SasangeyouWebs",
    # adult
    "ImHentaiWebs",
    "AsmHentaiWebs",
    "HentaiFoxWebs",
    "AllPornComicWebs",
    "PornhwazWebs",
    "BakkinWebs",
    "M8musesWebs",
    "ErofusWebs",
    "EzmangaWebs",
    "QimangaWebs",
    "HentaiclapWebs",
    "HentaienvyWebs",
    "HentaieraWebs",
    "HentairoxWebs",
    "HentaizapWebs",
    "NhentaitoWebs",
    "NhentaixxxWebs",
    "DankeWebs",
    "GuyaWebs",
    "HachirumiWebs",
    "MahoushoujobuWebs",
    "HentaihandWebs",
    "NhentaicomWebs",
    "M18porncomicWebs",
    "Manga18clubWebs",
    "BluelockreadWebs",
    "Read7deadlysinsWebs",
    "ReadberserkWebs",
    "ReadbleachmangaWebs",
    "ReadchainsawmanWebs",
    "ReadfairytailWebs",
    "ReadichithewitchWebs",
    "ReadjujutsukaisenWebs",
    "ReadkagurabachimangaWebs",
    "ReadkingdomWebs",
    "ReadonepieceWebs",
    "ReadopmWebs",
    "ReadsakadaysWebs",
    "ReadsnkWebs",
    "ReadsololevelingWebs",
    "ThetowerofgodWebs",
    "TokyoghoulreWebs",
    "ArcrelightWebs",
    "AssortedscansWebs",
    "M1mangaWebs",
    "MangafoxWebs",
    "MangahereWebs",
    "MangahubioWebs",
    "MangakakalotfunWebs",
    "ManganelWebs",
    "MangaonlinefunWebs",
    "MangapandaWebs",
    "MangareadersiteWebs",
    "MangatodayWebs",
    "OnemangainfoWebs",
    "ComizyWebs",
    "MangakioWebs",
    "ToontopWebs",
    "MangaclubWebs",
    "ManhuarmtlWebs",
    "MtlmangaWebs",
    "D34donescanWebs",
    "ChifatongWebs",
    "MoonlighttlWebs",
    "KencomicsWebs",
    "RenascansWebs",
    "M1punchmanWebs",
    "ExiledheavyknightWebs",
    "KaijimangaWebs",
    "MaidsamaWebs",
    "RuridragonWebs",
    "ChochoxWebs",
    "VercomicspornoWebs",
    "VermangaspornoWebs",
    "DivascansWebs",
    "DrakecomicWebs",
    "ElftoonWebs",
    "KaynscansWebs",
    "NoveldexWebs",
    "ValirscansWebs",
    "Manga18meWebs",
    "Manhwa18ccWebs",
    "ManhwausnetWebs",
    "Readmanga18Webs",
    "ClanmanhwaWebs",
    "HarimangaWebs",
    "HarimangausWebs",
    "KunmangacoukWebs",
    "KunmangaonlineWebs",
    "ZinmangaartWebs",
    "ZinmanganetWebs",
]
