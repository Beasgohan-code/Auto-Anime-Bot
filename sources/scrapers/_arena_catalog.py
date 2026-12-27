"""Upstream-reference site catalog (89 sites, 21 scraper families).

Each class binds one real site to the arena scraper family it uses
(Bakkin, EroMuse, EZManhwa, GalleryAdults, Guya, HentaiHand, Manga18,
MangaCatalog, MangaAdventure, MangaHub, MangaK, MangaVerse, Manhuarm,
Monochrome, MoonlightTL, RenaScans, SoloManga, VerComics, VineTheme,
YiiMadara, ZinMangaArt).

Extracted from an upstream reference implementation (GPL-3.0 — see LICENSES/NOTICE).
(GPL-3.0).  The site URLs and constructor options are taken verbatim from
the upstream reference implementation so the catalogue sites keep working.

``source_id`` / ``display_name`` / ``adult`` are read by
``autoanime.services.manga`` when it builds the source registry.

"""

from __future__ import annotations

from sources.scrapers.bakkin import BakkinWebs as _bakkin_base
from sources.scrapers.eromuse import EroMuseWebs as _eromuse_base
from sources.scrapers.ezmanhwa import EZManhwaWebs as _ezmanhwa_base
from sources.scrapers.galleryadults import GalleryAdultsWebs as _galleryadults_base
from sources.scrapers.guya import GuyaWebs as _guya_base
from sources.scrapers.hentaihand import HentaiHandWebs as _hentaihand_base
from sources.scrapers.manga18 import Manga18Webs as _manga18_base
from sources.scrapers.mangacatalog import MangaCatalogWebs as _mangacatalog_base
from sources.scrapers.mangadventure import MangaAdventureWebs as _mangadventure_base
from sources.scrapers.mangahub import MangaHubWebs as _mangahub_base
from sources.scrapers.mangak import MangaKWebs as _mangak_base
from sources.scrapers.mangaverse import MangaVerseWebs as _mangaverse_base
from sources.scrapers.manhuarm import ManhuarmWebs as _manhuarm_base
from sources.scrapers.monochrome import MonochromeWebs as _monochrome_base
from sources.scrapers.moonlighttl import MoonlightTLWebs as _moonlighttl_base
from sources.scrapers.renascans import RenaScansWebs as _renascans_base
from sources.scrapers.solomanga import SoloMangaWebs as _solomanga_base
from sources.scrapers.vercomics import VerComicsWebs as _vercomics_base
from sources.scrapers.vinetheme import VineThemeWebs as _vinetheme_base
from sources.scrapers.yiimadara import YiiMadaraWebs as _yiimadara_base
from sources.scrapers.zinmangaart import ZinMangaArtWebs as _zinmangaart_base

CATALOG: dict[str, dict] = {}


class BakkinWebs(_bakkin_base):
    """Bakkin — S:bakkin/bakkin."""

    source_id = "bakkin"
    display_name = "Bakkin"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://bakkin.moe/reader/", sf="bakkin")

CATALOG['BakkinWebs'] = {'key': 'bakkin', 'name': 'Bakkin', 'family': 'bakkin', 'base_url': 'https://bakkin.moe/reader/', 'adult': False}

class M8musesWebs(_eromuse_base):
    """8Muses — S:eromuse/8muses."""

    source_id = "8muses"
    display_name = "8Muses"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://comics.8muses.com", sf="8muses")

CATALOG['M8musesWebs'] = {'key': '8muses', 'name': '8Muses', 'family': 'eromuse', 'base_url': 'https://comics.8muses.com', 'adult': True}

class ErofusWebs(_eromuse_base):
    """Erofus — S:eromuse/erofus."""

    source_id = "erofus"
    display_name = "Erofus"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://www.erofus.com", sf="erofus", variant="erofus")

CATALOG['ErofusWebs'] = {'key': 'erofus', 'name': 'Erofus', 'family': 'eromuse', 'base_url': 'https://www.erofus.com', 'adult': True}

class EzmangaWebs(_ezmanhwa_base):
    """EZmanga — S:ezmanhwa/ezmanga."""

    source_id = "ezmanga"
    display_name = "EZmanga"
    adult = False

    def __init__(self):
        super().__init__(api_url="https://vapi.ezmanga.org/api/v1", base_url="https://ezmanga.org", sf="ezmanga")

CATALOG['EzmangaWebs'] = {'key': 'ezmanga', 'name': 'EZmanga', 'family': 'ezmanhwa', 'base_url': 'https://ezmanga.org', 'adult': False}

class QimangaWebs(_ezmanhwa_base):
    """QiScans — S:ezmanhwa/qimanga."""

    source_id = "qimanga"
    display_name = "QiScans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://qimanga.com", sf="qimanga")

CATALOG['QimangaWebs'] = {'key': 'qimanga', 'name': 'QiScans', 'family': 'ezmanhwa', 'base_url': 'https://qimanga.com', 'adult': False}

class HentaiclapWebs(_galleryadults_base):
    """HentaiClap — S:galleryadults/hentaiclap."""

    source_id = "hentaiclap"
    display_name = "HentaiClap"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://hentaiclap.com", sf="hentaiclap", variant="hentaiclap")

CATALOG['HentaiclapWebs'] = {'key': 'hentaiclap', 'name': 'HentaiClap', 'family': 'galleryadults', 'base_url': 'https://hentaiclap.com', 'adult': True}

class HentaienvyWebs(_galleryadults_base):
    """HentaiEnvy — S:galleryadults/hentaienvy."""

    source_id = "hentaienvy"
    display_name = "HentaiEnvy"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://hentaienvy.com", sf="hentaienvy", variant="hentaienvy")

CATALOG['HentaienvyWebs'] = {'key': 'hentaienvy', 'name': 'HentaiEnvy', 'family': 'galleryadults', 'base_url': 'https://hentaienvy.com', 'adult': True}

class HentaieraWebs(_galleryadults_base):
    """HentaiEra — S:galleryadults/hentaiera."""

    source_id = "hentaiera"
    display_name = "HentaiEra"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://hentaiera.com", sf="hentaiera", variant="hentaiera")

CATALOG['HentaieraWebs'] = {'key': 'hentaiera', 'name': 'HentaiEra', 'family': 'galleryadults', 'base_url': 'https://hentaiera.com', 'adult': True}

class HentairoxWebs(_galleryadults_base):
    """HentaiRox — S:galleryadults/hentairox."""

    source_id = "hentairox"
    display_name = "HentaiRox"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://hentairox.com", sf="hentairox", variant="hentairox")

CATALOG['HentairoxWebs'] = {'key': 'hentairox', 'name': 'HentaiRox', 'family': 'galleryadults', 'base_url': 'https://hentairox.com', 'adult': True}

class HentaizapWebs(_galleryadults_base):
    """HentaiZap — S:galleryadults/hentaizap."""

    source_id = "hentaizap"
    display_name = "HentaiZap"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://hentaizap.com", sf="hentaizap", variant="hentaizap")

CATALOG['HentaizapWebs'] = {'key': 'hentaizap', 'name': 'HentaiZap', 'family': 'galleryadults', 'base_url': 'https://hentaizap.com', 'adult': True}

class NhentaitoWebs(_galleryadults_base):
    """NHentai.to — S:galleryadults/nhentaito."""

    source_id = "nhentaito"
    display_name = "NHentai.to"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://nhentai.to", sf="nhentaito", variant="nhentaito")

CATALOG['NhentaitoWebs'] = {'key': 'nhentaito', 'name': 'NHentai.to', 'family': 'galleryadults', 'base_url': 'https://nhentai.to', 'adult': True}

class NhentaixxxWebs(_galleryadults_base):
    """NHentai.xxx — S:galleryadults/nhentaixxx."""

    source_id = "nhentaixxx"
    display_name = "NHentai.xxx"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://nhentai.xxx", sf="nhentaixxx", variant="nhentaixxx")

CATALOG['NhentaixxxWebs'] = {'key': 'nhentaixxx', 'name': 'NHentai.xxx', 'family': 'galleryadults', 'base_url': 'https://nhentai.xxx', 'adult': True}

class DankeWebs(_guya_base):
    """Danke fürs Lesen — S:guya/danke."""

    source_id = "danke"
    display_name = "Danke fürs Lesen"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://danke.moe", sf="danke")

CATALOG['DankeWebs'] = {'key': 'danke', 'name': 'Danke fürs Lesen', 'family': 'guya', 'base_url': 'https://danke.moe', 'adult': False}

class GuyaWebs(_guya_base):
    """Guya — S:guya/guya."""

    source_id = "guya"
    display_name = "Guya"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://guya.cubari.moe", sf="guya")

CATALOG['GuyaWebs'] = {'key': 'guya', 'name': 'Guya', 'family': 'guya', 'base_url': 'https://guya.cubari.moe', 'adult': False}

class HachirumiWebs(_guya_base):
    """Hachirumi — S:guya/hachirumi."""

    source_id = "hachirumi"
    display_name = "Hachirumi"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://hachirumi.com", sf="hachirumi")

CATALOG['HachirumiWebs'] = {'key': 'hachirumi', 'name': 'Hachirumi', 'family': 'guya', 'base_url': 'https://hachirumi.com', 'adult': False}

class MahoushoujobuWebs(_guya_base):
    """Magical Translators — S:guya/mahoushoujobu."""

    source_id = "mahoushoujobu"
    display_name = "Magical Translators"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mahoushoujobu.com", sf="mahoushoujobu")

CATALOG['MahoushoujobuWebs'] = {'key': 'mahoushoujobu', 'name': 'Magical Translators', 'family': 'guya', 'base_url': 'https://mahoushoujobu.com', 'adult': False}

class HentaihandWebs(_hentaihand_base):
    """HentaiHand — S:hentaihand/hentaihand."""

    source_id = "hentaihand"
    display_name = "HentaiHand"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://hentaihand.com", lang_ids="2,27", sf="hentaihand")

CATALOG['HentaihandWebs'] = {'key': 'hentaihand', 'name': 'HentaiHand', 'family': 'hentaihand', 'base_url': 'https://hentaihand.com', 'adult': True}

class NhentaicomWebs(_hentaihand_base):
    """nHentai.com (unoriginal) — S:hentaihand/nhentaicom."""

    source_id = "nhentaicom"
    display_name = "nHentai.com (unoriginal)"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://nhentai.com", lang_ids="2", sf="nhentaicom")

CATALOG['NhentaicomWebs'] = {'key': 'nhentaicom', 'name': 'nHentai.com (unoriginal)', 'family': 'hentaihand', 'base_url': 'https://nhentai.com', 'adult': True}

class M18porncomicWebs(_manga18_base):
    """18 Porn Comic — S:manga18/18porncomic."""

    source_id = "18porncomic"
    display_name = "18 Porn Comic"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://18porncomic.com", sf="18porncomic")

CATALOG['M18porncomicWebs'] = {'key': '18porncomic', 'name': '18 Porn Comic', 'family': 'manga18', 'base_url': 'https://18porncomic.com', 'adult': True}

class Manga18clubWebs(_manga18_base):
    """Manga18.Club — S:manga18/manga18club."""

    source_id = "manga18club"
    display_name = "Manga18.Club"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://manga18.club", sf="manga18club")

CATALOG['Manga18clubWebs'] = {'key': 'manga18club', 'name': 'Manga18.Club', 'family': 'manga18', 'base_url': 'https://manga18.club', 'adult': True}

class BluelockreadWebs(_mangacatalog_base):
    """Read Blue Lock — S:mangacatalog/bluelockread."""

    source_id = "bluelockread"
    display_name = "Read Blue Lock"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww3.bluelockread.com", series="Read Blue Lock Manga Online", sf="bluelockread")

CATALOG['BluelockreadWebs'] = {'key': 'bluelockread', 'name': 'Read Blue Lock', 'family': 'mangacatalog', 'base_url': 'https://ww3.bluelockread.com', 'adult': False}

class Read7deadlysinsWebs(_mangacatalog_base):
    """Read Nanatsu no Taizai — S:mangacatalog/read7deadlysins."""

    source_id = "read7deadlysins"
    display_name = "Read Nanatsu no Taizai"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww8.read7deadlysins.com", series="Read Nanatsu no Taizai 7 Deadly Sins Manga Online", sf="read7deadlysins")

CATALOG['Read7deadlysinsWebs'] = {'key': 'read7deadlysins', 'name': 'Read Nanatsu no Taizai', 'family': 'mangacatalog', 'base_url': 'https://ww8.read7deadlysins.com', 'adult': False}

class ReadberserkWebs(_mangacatalog_base):
    """Read Berserk — S:mangacatalog/readberserk."""

    source_id = "readberserk"
    display_name = "Read Berserk"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://readberserk.com", series="Read Berserk Manga", sf="readberserk")

CATALOG['ReadberserkWebs'] = {'key': 'readberserk', 'name': 'Read Berserk', 'family': 'mangacatalog', 'base_url': 'https://readberserk.com', 'adult': False}

class ReadbleachmangaWebs(_mangacatalog_base):
    """Read Bleach — S:mangacatalog/readbleachmanga."""

    source_id = "readbleachmanga"
    display_name = "Read Bleach"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww7.readbleachmanga.com", series="Read Bleach Manga Online", sf="readbleachmanga")

CATALOG['ReadbleachmangaWebs'] = {'key': 'readbleachmanga', 'name': 'Read Bleach', 'family': 'mangacatalog', 'base_url': 'https://ww7.readbleachmanga.com', 'adult': False}

class ReadchainsawmanWebs(_mangacatalog_base):
    """Read Chainsaw Man — S:mangacatalog/readchainsawman."""

    source_id = "readchainsawman"
    display_name = "Read Chainsaw Man"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://ww6.readchainsawman.com", series="Read Chainsaw Man Manga Online", sf="readchainsawman")

CATALOG['ReadchainsawmanWebs'] = {'key': 'readchainsawman', 'name': 'Read Chainsaw Man', 'family': 'mangacatalog', 'base_url': 'https://ww6.readchainsawman.com', 'adult': True}

class ReadfairytailWebs(_mangacatalog_base):
    """Read Fairy Tail — S:mangacatalog/readfairytail."""

    source_id = "readfairytail"
    display_name = "Read Fairy Tail"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww9.readfairytail.com", series="Read Fairy Tail & Edens Zero Manga Online", sf="readfairytail")

CATALOG['ReadfairytailWebs'] = {'key': 'readfairytail', 'name': 'Read Fairy Tail', 'family': 'mangacatalog', 'base_url': 'https://ww9.readfairytail.com', 'adult': False}

class ReadichithewitchWebs(_mangacatalog_base):
    """Read Ichi the Witch — S:mangacatalog/readichithewitch."""

    source_id = "readichithewitch"
    display_name = "Read Ichi the Witch"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww2.readichithewitch.com", series="Read Ichi the Witch Manga Online", sf="readichithewitch")

CATALOG['ReadichithewitchWebs'] = {'key': 'readichithewitch', 'name': 'Read Ichi the Witch', 'family': 'mangacatalog', 'base_url': 'https://ww2.readichithewitch.com', 'adult': False}

class ReadjujutsukaisenWebs(_mangacatalog_base):
    """Read Jujutsu Kaisen — S:mangacatalog/readjujutsukaisen."""

    source_id = "readjujutsukaisen"
    display_name = "Read Jujutsu Kaisen"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww6.readjujutsukaisen.com", series="Read Jujutsu Kaisen Manga Online", sf="readjujutsukaisen")

CATALOG['ReadjujutsukaisenWebs'] = {'key': 'readjujutsukaisen', 'name': 'Read Jujutsu Kaisen', 'family': 'mangacatalog', 'base_url': 'https://ww6.readjujutsukaisen.com', 'adult': False}

class ReadkagurabachimangaWebs(_mangacatalog_base):
    """Read Kagurabachi — S:mangacatalog/readkagurabachimanga."""

    source_id = "readkagurabachimanga"
    display_name = "Read Kagurabachi"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww2.readkagurabachimanga.com", series="Read Kagurabachi Manga Online", sf="readkagurabachimanga")

CATALOG['ReadkagurabachimangaWebs'] = {'key': 'readkagurabachimanga', 'name': 'Read Kagurabachi', 'family': 'mangacatalog', 'base_url': 'https://ww2.readkagurabachimanga.com', 'adult': False}

class ReadkingdomWebs(_mangacatalog_base):
    """Read Kingdom — S:mangacatalog/readkingdom."""

    source_id = "readkingdom"
    display_name = "Read Kingdom"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww6.readkingdom.com", series="Read Kingdom Manga Online", sf="readkingdom")

CATALOG['ReadkingdomWebs'] = {'key': 'readkingdom', 'name': 'Read Kingdom', 'family': 'mangacatalog', 'base_url': 'https://ww6.readkingdom.com', 'adult': False}

class ReadonepieceWebs(_mangacatalog_base):
    """Read One Piece — S:mangacatalog/readonepiece."""

    source_id = "readonepiece"
    display_name = "Read One Piece"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww13.readonepiece.com", series="Read One Piece Manga Online", sf="readonepiece")

CATALOG['ReadonepieceWebs'] = {'key': 'readonepiece', 'name': 'Read One Piece', 'family': 'mangacatalog', 'base_url': 'https://ww13.readonepiece.com', 'adult': False}

class ReadopmWebs(_mangacatalog_base):
    """Read One-Punch Man — S:mangacatalog/readopm."""

    source_id = "readopm"
    display_name = "Read One-Punch Man"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww7.readopm.com", series="Read One-Punch Man Manga Online", sf="readopm")

CATALOG['ReadopmWebs'] = {'key': 'readopm', 'name': 'Read One-Punch Man', 'family': 'mangacatalog', 'base_url': 'https://ww7.readopm.com', 'adult': False}

class ReadsakadaysWebs(_mangacatalog_base):
    """Read Sakamoto Days — S:mangacatalog/readsakadays."""

    source_id = "readsakadays"
    display_name = "Read Sakamoto Days"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww2.readsakadays.com", series="Read Sakamoto Days Manga Online", sf="readsakadays")

CATALOG['ReadsakadaysWebs'] = {'key': 'readsakadays', 'name': 'Read Sakamoto Days', 'family': 'mangacatalog', 'base_url': 'https://ww2.readsakadays.com', 'adult': False}

class ReadsnkWebs(_mangacatalog_base):
    """Read Attack on Titan — S:mangacatalog/readsnk."""

    source_id = "readsnk"
    display_name = "Read Attack on Titan"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww12.readsnk.com", series="Read Attack on Titan Shingeki no Kyojin Manga", sf="readsnk")

CATALOG['ReadsnkWebs'] = {'key': 'readsnk', 'name': 'Read Attack on Titan', 'family': 'mangacatalog', 'base_url': 'https://ww12.readsnk.com', 'adult': False}

class ReadsololevelingWebs(_mangacatalog_base):
    """Read Solo Leveling — S:mangacatalog/readsololeveling."""

    source_id = "readsololeveling"
    display_name = "Read Solo Leveling"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww4.readsololeveling.org", series="Read Solo Leveling Manga Manhwa Online", sf="readsololeveling")

CATALOG['ReadsololevelingWebs'] = {'key': 'readsololeveling', 'name': 'Read Solo Leveling', 'family': 'mangacatalog', 'base_url': 'https://ww4.readsololeveling.org', 'adult': False}

class ThetowerofgodWebs(_mangacatalog_base):
    """Tower of God — S:mangacatalog/thetowerofgod."""

    source_id = "thetowerofgod"
    display_name = "Tower of God"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://w85.thetowerofgod.com", series="Tower Of God Manga Online", sf="thetowerofgod")

CATALOG['ThetowerofgodWebs'] = {'key': 'thetowerofgod', 'name': 'Tower of God', 'family': 'mangacatalog', 'base_url': 'https://w85.thetowerofgod.com', 'adult': False}

class TokyoghoulreWebs(_mangacatalog_base):
    """Read Tokyo Ghoul — S:mangacatalog/tokyoghoulre."""

    source_id = "tokyoghoulre"
    display_name = "Read Tokyo Ghoul"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://ww12.tokyoghoulre.com", series="Read Tokyo Ghoul Re & Tokyo Ghoul Manga Online", sf="tokyoghoulre")

CATALOG['TokyoghoulreWebs'] = {'key': 'tokyoghoulre', 'name': 'Read Tokyo Ghoul', 'family': 'mangacatalog', 'base_url': 'https://ww12.tokyoghoulre.com', 'adult': False}

class ArcrelightWebs(_mangadventure_base):
    """Arc-Relight — S:mangadventure/arcrelight."""

    source_id = "arcrelight"
    display_name = "Arc-Relight"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://arc-relight.com", sf="arcrelight")

CATALOG['ArcrelightWebs'] = {'key': 'arcrelight', 'name': 'Arc-Relight', 'family': 'mangadventure', 'base_url': 'https://arc-relight.com', 'adult': False}

class AssortedscansWebs(_mangadventure_base):
    """Assorted Scans — S:mangadventure/assortedscans."""

    source_id = "assortedscans"
    display_name = "Assorted Scans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://assortedscans.com", sf="assortedscans")

CATALOG['AssortedscansWebs'] = {'key': 'assortedscans', 'name': 'Assorted Scans', 'family': 'mangadventure', 'base_url': 'https://assortedscans.com', 'adult': False}

class M1mangaWebs(_mangahub_base):
    """1Manga.co — S:mangahub/1manga."""

    source_id = "1manga"
    display_name = "1Manga.co"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://1manga.co", sf="1manga", source="mn03")

CATALOG['M1mangaWebs'] = {'key': '1manga', 'name': '1Manga.co', 'family': 'mangahub', 'base_url': 'https://1manga.co', 'adult': False}

class MangafoxWebs(_mangahub_base):
    """MangaFox.fun — S:mangahub/mangafox."""

    source_id = "mangafox"
    display_name = "MangaFox.fun"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangafox.fun", sf="mangafox", source="mf01")

CATALOG['MangafoxWebs'] = {'key': 'mangafox', 'name': 'MangaFox.fun', 'family': 'mangahub', 'base_url': 'https://mangafox.fun', 'adult': False}

class MangahereWebs(_mangahub_base):
    """MangaHere — S:mangahub/mangahere."""

    source_id = "mangahere"
    display_name = "MangaHere"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://www.mangahere.cc", sf="mangahere", source="mh01")

CATALOG['MangahereWebs'] = {'key': 'mangahere', 'name': 'MangaHere', 'family': 'mangahub', 'base_url': 'https://www.mangahere.cc', 'adult': False}

class MangahubioWebs(_mangahub_base):
    """MangaHub — S:mangahub/mangahubio."""

    source_id = "mangahubio"
    display_name = "MangaHub"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangahub.ru", sf="mangahubio", source="m01")

CATALOG['MangahubioWebs'] = {'key': 'mangahubio', 'name': 'MangaHub', 'family': 'mangahub', 'base_url': 'https://mangahub.ru', 'adult': False}

class MangakakalotfunWebs(_mangahub_base):
    """Mangakakalot.fun — S:mangahub/mangakakalotfun."""

    source_id = "mangakakalotfun"
    display_name = "Mangakakalot.fun"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangakakalot.fun", sf="mangakakalotfun", source="mn01")

CATALOG['MangakakalotfunWebs'] = {'key': 'mangakakalotfun', 'name': 'Mangakakalot.fun', 'family': 'mangahub', 'base_url': 'https://mangakakalot.fun', 'adult': False}

class ManganelWebs(_mangahub_base):
    """MangaNel — S:mangahub/manganel."""

    source_id = "manganel"
    display_name = "MangaNel"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://manganel.me", sf="manganel", source="mn05")

CATALOG['ManganelWebs'] = {'key': 'manganel', 'name': 'MangaNel', 'family': 'mangahub', 'base_url': 'https://manganel.me', 'adult': False}

class MangaonlinefunWebs(_mangahub_base):
    """MangaOnline.fun — S:mangahub/mangaonlinefun."""

    source_id = "mangaonlinefun"
    display_name = "MangaOnline.fun"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangaonline.fun", sf="mangaonlinefun", source="m02")

CATALOG['MangaonlinefunWebs'] = {'key': 'mangaonlinefun', 'name': 'MangaOnline.fun', 'family': 'mangahub', 'base_url': 'https://mangaonline.fun', 'adult': False}

class MangapandaWebs(_mangahub_base):
    """MangaPanda.onl — S:mangahub/mangapanda."""

    source_id = "mangapanda"
    display_name = "MangaPanda.onl"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangapanda.onl", sf="mangapanda", source="mr02")

CATALOG['MangapandaWebs'] = {'key': 'mangapanda', 'name': 'MangaPanda.onl', 'family': 'mangahub', 'base_url': 'https://mangapanda.onl', 'adult': False}

class MangareadersiteWebs(_mangahub_base):
    """MangaReader.site — S:mangahub/mangareadersite."""

    source_id = "mangareadersite"
    display_name = "MangaReader.site"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangareader.site", sf="mangareadersite", source="mr01")

CATALOG['MangareadersiteWebs'] = {'key': 'mangareadersite', 'name': 'MangaReader.site', 'family': 'mangahub', 'base_url': 'https://mangareader.site', 'adult': False}

class MangatodayWebs(_mangahub_base):
    """MangaToday — S:mangahub/mangatoday."""

    source_id = "mangatoday"
    display_name = "MangaToday"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangatoday.fun", sf="mangatoday", source="m03")

CATALOG['MangatodayWebs'] = {'key': 'mangatoday', 'name': 'MangaToday', 'family': 'mangahub', 'base_url': 'https://mangatoday.fun', 'adult': False}

class OnemangainfoWebs(_mangahub_base):
    """OneManga.info — S:mangahub/onemangainfo."""

    source_id = "onemangainfo"
    display_name = "OneManga.info"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://onemanga.info", sf="onemangainfo", source="mn02")

CATALOG['OnemangainfoWebs'] = {'key': 'onemangainfo', 'name': 'OneManga.info', 'family': 'mangahub', 'base_url': 'https://onemanga.info', 'adult': False}

class ComizyWebs(_mangak_base):
    """Comizy — S:mangak/comizy."""

    source_id = "comizy"
    display_name = "Comizy"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://comizy.io", sf="comizy")

CATALOG['ComizyWebs'] = {'key': 'comizy', 'name': 'Comizy', 'family': 'mangak', 'base_url': 'https://comizy.io', 'adult': False}

class MangakioWebs(_mangak_base):
    """MangaK — S:mangak/mangakio."""

    source_id = "mangakio"
    display_name = "MangaK"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mangak.io", sf="mangakio")

CATALOG['MangakioWebs'] = {'key': 'mangakio', 'name': 'MangaK', 'family': 'mangak', 'base_url': 'https://mangak.io', 'adult': False}

class ToontopWebs(_mangak_base):
    """ToonTop — S:mangak/toontop."""

    source_id = "toontop"
    display_name = "ToonTop"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://toontop.io", sf="toontop")

CATALOG['ToontopWebs'] = {'key': 'toontop', 'name': 'ToonTop', 'family': 'mangak', 'base_url': 'https://toontop.io', 'adult': True}

class MangaclubWebs(_mangaverse_base):
    """Manga Club — S:mangaverse/mangaclub."""

    source_id = "mangaclub"
    display_name = "Manga Club"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://www.mangaclub.net", sf="mangaclub")

CATALOG['MangaclubWebs'] = {'key': 'mangaclub', 'name': 'Manga Club', 'family': 'mangaverse', 'base_url': 'https://www.mangaclub.net', 'adult': False}

class ManhuarmtlWebs(_manhuarm_base):
    """Manhuarm — S:manhuarm/manhuarmtl."""

    source_id = "manhuarmtl"
    display_name = "Manhuarm"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://manhuarmtl.com", sf="manhuarmtl")

CATALOG['ManhuarmtlWebs'] = {'key': 'manhuarmtl', 'name': 'Manhuarm', 'family': 'manhuarm', 'base_url': 'https://manhuarmtl.com', 'adult': False}

class MtlmangaWebs(_manhuarm_base):
    """Manga MTL — S:manhuarm/mtlmanga."""

    source_id = "mtlmanga"
    display_name = "Manga MTL"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://mtlmanga.org", sf="mtlmanga")

CATALOG['MtlmangaWebs'] = {'key': 'mtlmanga', 'name': 'Manga MTL', 'family': 'manhuarm', 'base_url': 'https://mtlmanga.org', 'adult': False}

class D34donescanWebs(_monochrome_base):
    """Monochrome Scans — S:monochrome/d34donescan."""

    source_id = "d34donescan"
    display_name = "Monochrome Scans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://manga.d34d.one", sf="d34donescan")

CATALOG['D34donescanWebs'] = {'key': 'd34donescan', 'name': 'Monochrome Scans', 'family': 'monochrome', 'base_url': 'https://manga.d34d.one', 'adult': False}

class ChifatongWebs(_moonlighttl_base):
    """Lector Asteria — S:moonlighttl/chifatong."""

    source_id = "chifatong"
    display_name = "Lector Asteria"
    adult = False
    lang = "es"

    def __init__(self):
        super().__init__(base_url="https://visor.chifa-tong.online", lang="es", sf="chifatong")

CATALOG['ChifatongWebs'] = {'key': 'chifatong', 'name': 'Lector Asteria', 'family': 'moonlighttl', 'base_url': 'https://visor.chifa-tong.online', 'adult': False, 'lang': 'es'}

class MoonlighttlWebs(_moonlighttl_base):
    """Traducciones Moonlight — S:moonlighttl/moonlighttl."""

    source_id = "moonlighttl"
    display_name = "Traducciones Moonlight"
    adult = False
    lang = "es"

    def __init__(self):
        super().__init__(base_url="https://traduccionesmoonlight.com", lang="es", sf="moonlighttl")

CATALOG['MoonlighttlWebs'] = {'key': 'moonlighttl', 'name': 'Traducciones Moonlight', 'family': 'moonlighttl', 'base_url': 'https://traduccionesmoonlight.com', 'adult': False, 'lang': 'es'}

class KencomicsWebs(_renascans_base):
    """Ken Scans — S:renascans/kencomics."""

    source_id = "kencomics"
    display_name = "Ken Scans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://kencomics.com", sf="kencomics")

CATALOG['KencomicsWebs'] = {'key': 'kencomics', 'name': 'Ken Scans', 'family': 'renascans', 'base_url': 'https://kencomics.com', 'adult': False}

class RenascansWebs(_renascans_base):
    """Renascans — S:renascans/renascans."""

    source_id = "renascans"
    display_name = "Renascans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://renascans.net", sf="renascans")

CATALOG['RenascansWebs'] = {'key': 'renascans', 'name': 'Renascans', 'family': 'renascans', 'base_url': 'https://renascans.net', 'adult': False}

class M1punchmanWebs(_solomanga_base):
    """One Punch Man Online — S:solomanga/1punchman."""

    source_id = "1punchman"
    display_name = "One Punch Man Online"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://w21.1punchman.com", series="One Punch Man Online", sf="1punchman")

CATALOG['M1punchmanWebs'] = {'key': '1punchman', 'name': 'One Punch Man Online', 'family': 'solomanga', 'base_url': 'https://w21.1punchman.com', 'adult': False}

class ExiledheavyknightWebs(_solomanga_base):
    """Read The Exiled Heavy Knight Manga Online — S:solomanga/exiledheavyknight."""

    source_id = "exiledheavyknight"
    display_name = "Read The Exiled Heavy Knight Manga Online"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://w4.theexiledheavyknight.com", series="Read The Exiled Heavy Knight Manga Online", sf="exiledheavyknight")

CATALOG['ExiledheavyknightWebs'] = {'key': 'exiledheavyknight', 'name': 'Read The Exiled Heavy Knight Manga Online', 'family': 'solomanga', 'base_url': 'https://w4.theexiledheavyknight.com', 'adult': False}

class KaijimangaWebs(_solomanga_base):
    """Kaiji Manga Online — S:solomanga/kaijimanga."""

    source_id = "kaijimanga"
    display_name = "Kaiji Manga Online"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://w9.kaijimanga.com", series="Kaiji Manga Online", sf="kaijimanga")

CATALOG['KaijimangaWebs'] = {'key': 'kaijimanga', 'name': 'Kaiji Manga Online', 'family': 'solomanga', 'base_url': 'https://w9.kaijimanga.com', 'adult': False}

class MaidsamaWebs(_solomanga_base):
    """Read Maid Sama Manga Online — S:solomanga/maidsama."""

    source_id = "maidsama"
    display_name = "Read Maid Sama Manga Online"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://w14.maid-sama.com", series="Read Maid Sama Manga Online", sf="maidsama")

CATALOG['MaidsamaWebs'] = {'key': 'maidsama', 'name': 'Read Maid Sama Manga Online', 'family': 'solomanga', 'base_url': 'https://w14.maid-sama.com', 'adult': False}

class RuridragonWebs(_solomanga_base):
    """RuriDragon Manga Online — S:solomanga/ruridragon."""

    source_id = "ruridragon"
    display_name = "RuriDragon Manga Online"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://w2.ruridragon.com", series="RuriDragon Manga Online", sf="ruridragon")

CATALOG['RuridragonWebs'] = {'key': 'ruridragon', 'name': 'RuriDragon Manga Online', 'family': 'solomanga', 'base_url': 'https://w2.ruridragon.com', 'adult': False}

class ChochoxWebs(_vercomics_base):
    """ChoChoX — S:vercomics/chochox."""

    source_id = "chochox"
    display_name = "ChoChoX"
    adult = True
    lang = "es"

    def __init__(self):
        super().__init__(base_url="https://chochox.com", sf="chochox")

CATALOG['ChochoxWebs'] = {'key': 'chochox', 'name': 'ChoChoX', 'family': 'vercomics', 'base_url': 'https://chochox.com', 'adult': True, 'lang': 'es'}

class VercomicspornoWebs(_vercomics_base):
    """VCP — S:vercomics/vercomicsporno."""

    source_id = "vercomicsporno"
    display_name = "VCP"
    adult = True
    lang = "es"

    def __init__(self):
        super().__init__(base_url="https://vercomicsporno.com", sf="vercomicsporno")

CATALOG['VercomicspornoWebs'] = {'key': 'vercomicsporno', 'name': 'VCP', 'family': 'vercomics', 'base_url': 'https://vercomicsporno.com', 'adult': True, 'lang': 'es'}

class VermangaspornoWebs(_vercomics_base):
    """VMP — S:vercomics/vermangasporno."""

    source_id = "vermangasporno"
    display_name = "VMP"
    adult = True
    lang = "es"

    def __init__(self):
        super().__init__(base_url="https://vermangasporno.com", sf="vermangasporno")

CATALOG['VermangaspornoWebs'] = {'key': 'vermangasporno', 'name': 'VMP', 'family': 'vercomics', 'base_url': 'https://vermangasporno.com', 'adult': True, 'lang': 'es'}

class DivascansWebs(_vinetheme_base):
    """Diva Scans — S:vinetheme/divascans."""

    source_id = "divascans"
    display_name = "Diva Scans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://divascans.org", sf="divascans")

CATALOG['DivascansWebs'] = {'key': 'divascans', 'name': 'Diva Scans', 'family': 'vinetheme', 'base_url': 'https://divascans.org', 'adult': False}

class DrakecomicWebs(_vinetheme_base):
    """Drake Scans — S:vinetheme/drakecomic."""

    source_id = "drakecomic"
    display_name = "Drake Scans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://drakecomic.net", sf="drakecomic")

CATALOG['DrakecomicWebs'] = {'key': 'drakecomic', 'name': 'Drake Scans', 'family': 'vinetheme', 'base_url': 'https://drakecomic.net', 'adult': False}

class ElftoonWebs(_vinetheme_base):
    """Elf Toon — S:vinetheme/elftoon."""

    source_id = "elftoon"
    display_name = "Elf Toon"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://elftoon.net", sf="elftoon")

CATALOG['ElftoonWebs'] = {'key': 'elftoon', 'name': 'Elf Toon', 'family': 'vinetheme', 'base_url': 'https://elftoon.net', 'adult': False}

class KaynscansWebs(_vinetheme_base):
    """Kayn Scans — S:vinetheme/kaynscans."""

    source_id = "kaynscans"
    display_name = "Kayn Scans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://kaynscans.com", sf="kaynscans")

CATALOG['KaynscansWebs'] = {'key': 'kaynscans', 'name': 'Kayn Scans', 'family': 'vinetheme', 'base_url': 'https://kaynscans.com', 'adult': False}

class NoveldexWebs(_vinetheme_base):
    """NovelDex — S:vinetheme/noveldex."""

    source_id = "noveldex"
    display_name = "NovelDex"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://noveldex.io", sf="noveldex")

CATALOG['NoveldexWebs'] = {'key': 'noveldex', 'name': 'NovelDex', 'family': 'vinetheme', 'base_url': 'https://noveldex.io', 'adult': True}

class ValirscansWebs(_vinetheme_base):
    """Valir Scans — S:vinetheme/valirscans."""

    source_id = "valirscans"
    display_name = "Valir Scans"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://valirscans.org", sf="valirscans")

CATALOG['ValirscansWebs'] = {'key': 'valirscans', 'name': 'Valir Scans', 'family': 'vinetheme', 'base_url': 'https://valirscans.org', 'adult': False}

class Manga18meWebs(_yiimadara_base):
    """Manga18.me — S:yiimadara/manga18me."""

    source_id = "manga18me"
    display_name = "Manga18.me"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://manga18.me", sf="manga18me")

CATALOG['Manga18meWebs'] = {'key': 'manga18me', 'name': 'Manga18.me', 'family': 'yiimadara', 'base_url': 'https://manga18.me', 'adult': True}

class Manhwa18ccWebs(_yiimadara_base):
    """Manhwa18.cc — S:yiimadara/manhwa18cc."""

    source_id = "manhwa18cc"
    display_name = "Manhwa18.cc"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://manhwa18.cc", sf="manhwa18cc")

CATALOG['Manhwa18ccWebs'] = {'key': 'manhwa18cc', 'name': 'Manhwa18.cc', 'family': 'yiimadara', 'base_url': 'https://manhwa18.cc', 'adult': True}

class ManhwausnetWebs(_yiimadara_base):
    """ManhwaUS.net — S:yiimadara/manhwausnet."""

    source_id = "manhwausnet"
    display_name = "ManhwaUS.net"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://manhwaus.net", search_param="s", sf="manhwausnet")

CATALOG['ManhwausnetWebs'] = {'key': 'manhwausnet', 'name': 'ManhwaUS.net', 'family': 'yiimadara', 'base_url': 'https://manhwaus.net', 'adult': True}

class Readmanga18Webs(_yiimadara_base):
    """ReadManga18 — S:yiimadara/readmanga18."""

    source_id = "readmanga18"
    display_name = "ReadManga18"
    adult = True

    def __init__(self):
        super().__init__(base_url="https://readmanga18.com", search_param="s", sf="readmanga18")

CATALOG['Readmanga18Webs'] = {'key': 'readmanga18', 'name': 'ReadManga18', 'family': 'yiimadara', 'base_url': 'https://readmanga18.com', 'adult': True}

class ClanmanhwaWebs(_zinmangaart_base):
    """ClanManhwa — S:zinmangaart/clanmanhwa."""

    source_id = "clanmanhwa"
    display_name = "ClanManhwa"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://clanmanhwa.com", sf="clanmanhwa")

CATALOG['ClanmanhwaWebs'] = {'key': 'clanmanhwa', 'name': 'ClanManhwa', 'family': 'zinmangaart', 'base_url': 'https://clanmanhwa.com', 'adult': False}

class HarimangaWebs(_zinmangaart_base):
    """HariManga.co.uk — S:zinmangaart/harimanga."""

    source_id = "harimanga"
    display_name = "HariManga.co.uk"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://harimanga.co.uk", search_path="home", sf="harimanga")

CATALOG['HarimangaWebs'] = {'key': 'harimanga', 'name': 'HariManga.co.uk', 'family': 'zinmangaart', 'base_url': 'https://harimanga.co.uk', 'adult': False}

class HarimangausWebs(_zinmangaart_base):
    """HariManga.us.com — S:zinmangaart/harimangaus."""

    source_id = "harimangaus"
    display_name = "HariManga.us.com"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://harimanga.us.com", search_path="home", sf="harimangaus")

CATALOG['HarimangausWebs'] = {'key': 'harimangaus', 'name': 'HariManga.us.com', 'family': 'zinmangaart', 'base_url': 'https://harimanga.us.com', 'adult': False}

class KunmangacoukWebs(_zinmangaart_base):
    """KunManga.co.uk — S:zinmangaart/kunmangacouk."""

    source_id = "kunmangacouk"
    display_name = "KunManga.co.uk"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://kunmanga.co.uk", search_path="home", sf="kunmangacouk")

CATALOG['KunmangacoukWebs'] = {'key': 'kunmangacouk', 'name': 'KunManga.co.uk', 'family': 'zinmangaart', 'base_url': 'https://kunmanga.co.uk', 'adult': False}

class KunmangaonlineWebs(_zinmangaart_base):
    """Kun Manga Online — S:zinmangaart/kunmangaonline."""

    source_id = "kunmangaonline"
    display_name = "Kun Manga Online"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://kunmanga.online", sf="kunmangaonline")

CATALOG['KunmangaonlineWebs'] = {'key': 'kunmangaonline', 'name': 'Kun Manga Online', 'family': 'zinmangaart', 'base_url': 'https://kunmanga.online', 'adult': False}

class ZinmangaartWebs(_zinmangaart_base):
    """ZinManga.art — S:zinmangaart/zinmangaart."""

    source_id = "zinmangaart"
    display_name = "ZinManga.art"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://zinmanga.art", sf="zinmangaart")

CATALOG['ZinmangaartWebs'] = {'key': 'zinmangaart', 'name': 'ZinManga.art', 'family': 'zinmangaart', 'base_url': 'https://zinmanga.art', 'adult': False}

class ZinmanganetWebs(_zinmangaart_base):
    """Zinmanga.net — S:zinmangaart/zinmanganet."""

    source_id = "zinmanganet"
    display_name = "Zinmanga.net"
    adult = False

    def __init__(self):
        super().__init__(base_url="https://zinmanga.net", sf="zinmanganet")

CATALOG['ZinmanganetWebs'] = {'key': 'zinmanganet', 'name': 'Zinmanga.net', 'family': 'zinmangaart', 'base_url': 'https://zinmanga.net', 'adult': False}


def arena_vendors() -> list[dict]:
    """Every arena site as a plain dict (used by the vendor registry)."""
    return [dict(v) for v in CATALOG.values()]
