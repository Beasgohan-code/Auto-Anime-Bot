"""Curated Telegram custom (premium) emoji catalogue.

Every entry maps a *standard* emoji that the bot renders to the
numeric id of a Telegram custom-emoji sticker with the same meaning.
The UI can then be upgraded to custom emoji without touching a single
glyph in the source: ``autoanime.services.emoji`` wraps the glyph in
``<tg-emoji emoji-id="...">`` and richgram keeps the standard emoji as
the fallback for clients that cannot render the custom one.

The ids come from two MIT-licensed community catalogues:

* abbosahmad/telegram-premium-emojis - ``all_emojis.json`` (MIT)
* ismoillooff/Emoj-To-Web - ``all.json`` (MIT)

Both are credited in ``LICENSES/NOTICE``.  Telegram only lets a bot
use a custom emoji when the bot owner has Telegram Premium (Bot API
9.4), so the catalogue is *opt-in*: the owner seeds it from the owner
panel (``/seedemoji``) or sets single glyphs with ``/setemoji``.

A handful of glyphs have no counterpart in the community catalogues.
Those are mapped to the closest semantic sibling and recorded in
:data:`SUBSTITUTES`; the fallback text is always the original glyph,
so the plain rendering never changes.

Format: GLYPH -> (custom_emoji_id, catalogue_glyph, source_pack)
"""

from __future__ import annotations

#: glyph -> (custom emoji id, the catalogue glyph it was taken from, pack)
CATALOGUE: dict[str, tuple[str, str, str]] = {
    'ℹ️': ('5879785854284599288', 'ℹ️', 'TgAndroidIcons'),
    '→': ('5877468380125990242', '➡️', 'TgAndroidIcons'),
    '⌛': ('5258113901106580375', '⌛', 'vector_icons_by_fStikBot'),
    '⏩': ('6028482475385164542', '⏩', 'TgAndroidIcons'),
    '⏪': ('5877629862306385808', '◀️', 'TgAndroidIcons'),
    '⏭': ('5264919878082509254', '▶️', 'NewsEmoji'),
    '⏱️': ('5877613700344450910', '⏲', 'TgAndroidIcons'),
    '⏲': ('5877613700344450910', '⏲', 'TgAndroidIcons'),
    '⏳': ('5451732530048802485', '⏳', 'RestrictedEmoji'),
    '⏹': ('5319109106793986870', '⏹', 'AdaptiveStatus'),
    '⏹️': ('5319109106793986870', '⏹', 'AdaptiveStatus'),
    '▫️': ('5884089033558070257', '⬜️', 'tgiosicons'),
    '▶': ('5264919878082509254', '▶️', 'NewsEmoji'),
    '▶️': ('5264919878082509254', '▶️', 'NewsEmoji'),
    '◀': ('5877629862306385808', '◀️', 'TgAndroidIcons'),
    '◀️': ('5877629862306385808', '◀️', 'TgAndroidIcons'),
    '♻️': ('5839200986022812209', '🔄', 'TgAndroidIcons'),
    '⚙': ('5877260593903177342', '⚙', 'TgAndroidIcons'),
    '⚙️': ('5877260593903177342', '⚙', 'TgAndroidIcons'),
    '⚠️': ('5881702736843511327', '⚠️', 'TgAndroidIcons'),
    '⚡': ('5843553939672274145', '⚡️', 'TgAndroidIcons'),
    '⚡️': ('5843553939672274145', '⚡️', 'TgAndroidIcons'),
    '⚪': ('5994324703559290598', '⚪️', 'TgAndroidIcons'),
    '⚪️': ('5994324703559290598', '⚪️', 'TgAndroidIcons'),
    '✅': ('5776375003280838798', '✅', 'TgAndroidIcons'),
    '✏️': ('5879841310902324730', '✏️', 'TgAndroidIcons'),
    '✖': ('5226660202035554522', '✖️', 'RestrictedEmoji'),
    '✖️': ('5226660202035554522', '✖️', 'RestrictedEmoji'),
    '✗': ('5778527486270770928', '❌', 'TgAndroidIcons'),
    '✦': ('5222108309795908493', '✨', 'vector_icons_by_fStikBot'),
    '✨': ('5222108309795908493', '✨', 'vector_icons_by_fStikBot'),
    '❌': ('5778527486270770928', '❌', 'TgAndroidIcons'),
    '❔': ('5467461928647399673', '❔', 'RestrictedEmoji'),
    '❤': ('5899833370052923106', '❤', 'TgAndroidIcons'),
    '➕': ('5877219383691972108', '➕', 'TgAndroidIcons'),
    '➖': ('5229113891081956317', '➖', 'RestrictedEmoji'),
    '➡': ('5877468380125990242', '➡️', 'TgAndroidIcons'),
    '➡️': ('5877468380125990242', '➡️', 'TgAndroidIcons'),
    '➤': ('5264919878082509254', '▶️', 'NewsEmoji'),
    '➥': ('5877468380125990242', '➡️', 'TgAndroidIcons'),
    '⬅️': ('5875082500023258804', '⬅️', 'TgAndroidIcons'),
    '⬇️': ('5886451926995833684', '⬇️', 'TgAndroidIcons'),
    '⬜': ('5884089033558070257', '⬜️', 'tgiosicons'),
    '⬜️': ('5884089033558070257', '⬜️', 'tgiosicons'),
    '⭐': ('5958376256788502078', '⭐️', 'TgAndroidIcons'),
    '⭐️': ('5958376256788502078', '⭐️', 'TgAndroidIcons'),
    '🇮🇳': ('5447419223242449630', '🇮🇳', 'RestrictedEmoji'),
    '🌀': ('6050588788021793070', '🌀', 'tgiosicons'),
    '🌊': ('6005799322870878528', '💧', 'TgAndroidIcons'),
    '🌌': ('5258212268742549391', '🌠', 'tgmacicons'),
    '🌍': ('5399898266265475100', '🌍', 'RestrictedEmoji'),
    '🌐': ('5879585266426973039', '🌐', 'TgAndroidIcons'),
    '🌠': ('5258212268742549391', '🌠', 'tgmacicons'),
    '🍉': ('5305336095863485125', '🍉', 'RestrictedEmoji'),
    '🎁': ('6032937473162614352', '🎁', 'TgAndroidIcons'),
    '🎚️': ('5875431869842985304', '🎛', 'TgAndroidIcons'),
    '🎛': ('5875431869842985304', '🎛', 'TgAndroidIcons'),
    '🎞': ('5775981206319402773', '🎞', 'TgAndroidIcons'),
    '🎞️': ('5775981206319402773', '🎞', 'TgAndroidIcons'),
    '🎨': ('5814690801665446789', '🎨', 'TgAndroidIcons'),
    '🎬': ('5375464961822695044', '🎬', 'RestrictedEmoji'),
    '🎭': ('5891093751555694829', '🎭', 'TgAndroidIcons'),
    '🏓': ('5269563867305879894', '🏓', 'RestrictedEmoji'),
    '🏘': ('5257963315258204021', '🏘', 'tgmacicons'),
    '🏙️': ('5257963315258204021', '🏘', 'tgmacicons'),
    '🏠': ('5967822972931542886', '🏠', 'TgAndroidIcons'),
    '🏷': ('5854776233950188167', '🏷', 'TgAndroidIcons'),
    '🏷️': ('5854776233950188167', '🏷', 'TgAndroidIcons'),
    '🐣': ('5470113903448956707', '🐣', 'RestrictedEmoji'),
    '🐾': ('5244820603663296299', '🐾', 'vector_icons_by_fStikBot'),
    '👋': ('5994750571041525522', '👋', 'TgAndroidIcons'),
    '👑': ('5807868868886009920', '👑', 'TgAndroidIcons'),
    '👤': ('5771887475421090729', '👤', 'TgAndroidIcons'),
    '👥': ('5915556996215476302', '👥', 'TgAndroidIcons'),
    '👮': ('5926783847453692661', '🛡', 'TgAndroidIcons'),
    '💎': ('5963312935148195483', '💎', 'TgAndroidIcons'),
    '💛': ('5449366943666543715', '💛', 'RestrictedEmoji'),
    '💧': ('6005799322870878528', '💧', 'TgAndroidIcons'),
    '💬': ('5886666250158870040', '💬', 'TgAndroidIcons'),
    '💽': ('5884448719889240368', '💾', 'TgAndroidIcons'),
    '💾': ('5884448719889240368', '💾', 'TgAndroidIcons'),
    '📁': ('5875206779196935950', '📁', 'TgAndroidIcons'),
    '📄': ('5839323457015256759', '📄', 'TgAndroidIcons'),
    '📅': ('5967412305338568701', '📅', 'TgAndroidIcons'),
    '📊': ('5877485980901971030', '📊', 'TgAndroidIcons'),
    '📋': ('5877597667231534929', '🗒', 'TgAndroidIcons'),
    '📖': ('5897850551156084824', '📖', 'TgAndroidIcons'),
    '📚': ('5260512129240276089', '📚', 'tgmacicons'),
    '📜': ('5839323457015256759', '📄', 'TgAndroidIcons'),
    '📝': ('5886330010054168711', '📝', 'TgAndroidIcons'),
    '📡': ('5874986954180791957', '📶', 'TgAndroidIcons'),
    '📢': ('5771695636411847302', '📢', 'TgAndroidIcons'),
    '📣': ('5260268501515377807', '📣', 'tgmacicons'),
    '📤': ('5877540355187937244', '📤', 'TgAndroidIcons'),
    '📥': ('5877307202888273539', '📥', 'TgAndroidIcons'),
    '📦': ('5924720918826848520', '📦', 'TgAndroidIcons'),
    '📨': ('5406631276042002796', '📨', 'RestrictedEmoji'),
    '📬': ('5350421256627838238', '📬', 'RestrictedEmoji'),
    '📶': ('5874986954180791957', '📶', 'TgAndroidIcons'),
    '📺': ('5836749569014109509', '📺', 'TgAndroidIcons'),
    '📼': ('5258391252914676042', '📼', 'tgmacicons'),
    '🔁': ('6005843436479975944', '🔁', 'TgAndroidIcons'),
    '🔄': ('5839200986022812209', '🔄', 'TgAndroidIcons'),
    '🔊': ('5890997763331591703', '🔊', 'TgAndroidIcons'),
    '🔍': ('5258274739041883702', '🔍', 'vector_icons_by_fStikBot'),
    '🔎': ('5874960879434338403', '🔎', 'TgAndroidIcons'),
    '🔑': ('6005570495603282482', '🔑', 'TgAndroidIcons'),
    '🔒': ('5832546462478635761', '🔒', 'TgAndroidIcons'),
    '🔗': ('5877465816030515018', '🔗', 'TgAndroidIcons'),
    '🔞': ('5325604415900504150', '🔞', 'tgmacicons'),
    '🔢': ('5226513232549664618', '🔢', 'tgmacicons'),
    '🔥': ('6008118472066732010', '🔥', 'TgAndroidIcons'),
    '🔴': ('5967333011652350314', '🔴', 'TgAndroidIcons'),
    '🔵': ('5294096239464295059', '🔵', 'vector_icons_by_fStikBot'),
    '🖼': ('5888799736508454231', '🖼', 'TgAndroidIcons'),
    '🖼️': ('5888799736508454231', '🖼', 'TgAndroidIcons'),
    '🗂': ('5875462364110787088', '🗂', 'TgAndroidIcons'),
    '🗂️': ('5875462364110787088', '🗂', 'TgAndroidIcons'),
    '🗃': ('5877316724830768997', '🗃', 'TgAndroidIcons'),
    '🗑': ('5879896690210639947', '🗑', 'TgAndroidIcons'),
    '🗑️': ('5879896690210639947', '🗑', 'TgAndroidIcons'),
    '🗒': ('5877597667231534929', '🗒', 'TgAndroidIcons'),
    '🗓': ('5258105663359294787', '🗓', 'tgmacicons'),
    '🗓️': ('5258105663359294787', '🗓', 'tgmacicons'),
    '🗜️': ('5877316724830768997', '🗃', 'TgAndroidIcons'),
    '🗺': ('5883955653348692941', '🗺', 'TgAndroidIcons'),
    '🗺️': ('5883955653348692941', '🗺', 'TgAndroidIcons'),
    '🚀': ('5445284980978621387', '🚀', 'RestrictedEmoji'),
    '🚚': ('5350421256627838238', '📬', 'RestrictedEmoji'),
    '🚨': ('5395695537687123235', '🚨', 'NewsEmoji'),
    '🚫': ('5872829476143894491', '🚫', 'TgAndroidIcons'),
    '🛡': ('5926783847453692661', '🛡', 'TgAndroidIcons'),
    '🛰': ('5321304062715517873', '🛰', 'RestrictedEmoji'),
    '🛰️': ('5321304062715517873', '🛰', 'RestrictedEmoji'),
    '🟡': ('5449366943666543715', '💛', 'RestrictedEmoji'),
    '🟢': ('5339135753316222622', '🟢', 'vector_icons_by_fStikBot'),
    '🟣': ('5294096239464295059', '🔵', 'vector_icons_by_fStikBot'),
    '🤍': ('5451714942157724312', '🤍', 'RestrictedEmoji'),
    '🤖': ('5931415565955503486', '🤖', 'TgAndroidIcons'),
    '🥇': ('5961051261204696786', '🥇', 'TgAndroidIcons'),
    '🥈': ('5447203607294265305', '🥈', 'NewsEmoji'),
    '🥉': ('5453902265922376865', '🥉', 'NewsEmoji'),
    '🥚': ('5470113903448956707', '🐣', 'RestrictedEmoji'),
    '🧩': ('5837069325034331827', '🧩', 'tgiosicons'),
    '🧪': ('5897607722295103204', '🧪', 'TgAndroidIcons'),
    '🧲': ('5877465816030515018', '🔗', 'TgAndroidIcons'),
    '🧹': ('5845947563601041174', '🧹', 'TgAndroidIcons'),
    '🧾': ('5839323457015256759', '📄', 'TgAndroidIcons'),
}


#: glyph -> the catalogue glyph whose custom twin it borrows.
SUBSTITUTES: dict[str, str] = {
    '→': '➡',
    '⏪': '◀',
    '⏭': '▶',
    '⏱️': '⏲',
    '▫️': '⬜',
    '♻️': '🔄',
    '✗': '❌',
    '✦': '✨',
    '➤': '▶',
    '➥': '➡',
    '🌊': '💧',
    '🌌': '🌠',
    '🎚️': '🎛',
    '🏙️': '🏘',
    '👮': '🛡',
    '💽': '💾',
    '📋': '🗒',
    '📜': '📄',
    '📡': '📶',
    '🗜️': '🗃',
    '🚚': '📬',
    '🟡': '💛',
    '🟣': '🔵',
    '🥚': '🐣',
    '🧲': '🔗',
    '🧾': '📄',
}


#: glyphs that are intentionally not mapped (and why).
EXCLUDED: dict[str, str] = {
    '▰': 'progress-bar fill segment (block drawing, not an emoji)',
    '▱': 'progress-bar empty segment (block drawing, not an emoji)',
    '█': 'engine-bar full segment (block drawing, not an emoji)',
    '▒': 'engine-bar partial segment (block drawing, not an emoji)',
    '░': 'engine-bar empty segment (block drawing, not an emoji)',
    '▸': 'task-line marker (geometric shape, not an emoji)',
    '◈': 'system-strip marker (geometric shape, not an emoji)',
    '◐': 'quality-in-progress marker (geometric shape, not an emoji)',
    '◌': 'quality-waiting marker (dotted circle, not an emoji)',
    '●': 'load-level dot (geometric shape, not an emoji)',
    '○': 'load-level dot (geometric shape, not an emoji)',
    '✕': 'failed-quality marker (multiplication x, not an emoji)',
    '⠋': 'braille spinner frame (not an emoji)',
    '⠙': 'braille spinner frame (not an emoji)',
    '⠹': 'braille spinner frame (not an emoji)',
    '⠸': 'braille spinner frame (not an emoji)',
    '⠼': 'braille spinner frame (not an emoji)',
    '⠴': 'braille spinner frame (not an emoji)',
    '⠦': 'braille spinner frame (not an emoji)',
    '⠧': 'braille spinner frame (not an emoji)',
    '⠇': 'braille spinner frame (not an emoji)',
    '⠏': 'braille spinner frame (not an emoji)',
}


def ids() -> dict[str, str]:
    """{glyph: custom_emoji_id} for every catalogue entry."""
    return {glyph: eid for glyph, (eid, _src, _pack) in CATALOGUE.items()}


def packs() -> dict[str, int]:
    """How many entries each source pack contributes."""
    out: dict[str, int] = {}
    for _glyph, (_eid, _src, pack) in CATALOGUE.items():
        out[pack] = out.get(pack, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


__all__ = ["CATALOGUE", "EXCLUDED", "SUBSTITUTES", "ids", "packs"]
