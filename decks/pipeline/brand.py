"""Cloze Enough brand settings and script templates, shared by every deck.
Change things here, rebuild, and every deck follows."""

NAME = "Cloze Enough"
VERSION = "1.0"

# Leave empty until the storefront exists. When set, the About card, deck descriptions,
# card footer and credits file link to it; rebuild and buyers re-import to update.
STORE_URL = ""
STORE_LABEL = "clozeenough"

# Palette (light / dark)
INK = "#1d1d1f";      INK_DARK = "#ececec"
PAPER = "#fbfbfa";    PAPER_DARK = "#1c1c1e"
ACCENT = "#c2410c";   ACCENT_DARK = "#fb923c"     # target words and blanks
READING = "#2563a8";  READING_DARK = "#8fbbe8"    # Jyutping / pinyin / IPA / romanisation
MUTED = "#6b6b6b";    MUTED_DARK = "#a8a8a8"

FONT = '-apple-system, "Segoe UI", Roboto, "Noto Sans", sans-serif'
MONO = "Menlo, Consolas, monospace"


# ------------------------------------------------------------------ naming
def deck_title(language, product):
    """'Cloze Enough: Tagalog - Core 2000'"""
    return f"{NAME}: {language} - {product}"


def file_name(language, product):
    """'Cloze Enough - Tagalog - Core 2000.apkg' (no colon: Windows does not allow it in file names)"""
    return f"{NAME} - {language} - {product}.apkg"


def store_link_html():
    return f'<a href="{STORE_URL}">{STORE_LABEL}</a>' if STORE_URL else ""


def brand_footer_value():
    link = store_link_html()
    return f"{NAME} - v{VERSION}" + (f" - {link}" if link else "")


# ------------------------------------------------------------------ script templates
# Every deck uses the same note type; the template is chosen by a CSS class and by which
# optional card types are switched on. Tracker column "Deck template" uses these names.
TEMPLATES = {
    "Alphabet": {"cls": "s-alpha", "write_card": False,
                 "what": "Latin, Cyrillic, Greek and similar alphabets. Word, meaning, example sentence."},
    "Han characters": {"cls": "s-han", "write_card": True,
                       "what": "Chinese characters. Large glyphs, reading (Jyutping or pinyin), regional glyph forms via the lang tag, extra Write card."},
    "Japanese": {"cls": "s-jpn", "write_card": True,
                 "what": "Kanji with kana readings. Large glyphs, reading shown on the back, extra Write card."},
    "Hangul": {"cls": "s-kor", "write_card": False,
               "what": "Korean Hangul. Korean font, larger text; spelling is phonetic so no Write card."},
    "Right-to-left": {"cls": "s-rtl", "write_card": False,
                      "what": "Arabic-script languages. Right-to-left layout, Naskh or Nastaliq font, larger text, romanisation shown."},
    "Indic / Brahmic": {"cls": "s-indic", "write_card": False,
                        "what": "Devanagari, Bengali, Tamil, Ge'ez and similar. Larger text and line height, romanisation shown."},
    "Southeast Asian (no spaces)": {"cls": "s-sea", "write_card": False,
                                    "what": "Thai, Lao, Khmer, Burmese. Larger text, romanisation shown; needs word segmentation when building."},
}


def template_for_script(script_text):
    s = script_text.lower()
    if "hangul" in s:
        return "Hangul"
    if "kanji" in s:
        return "Japanese"
    if s.startswith("han") or "han (" in s:
        return "Han characters"
    if s.startswith(("arabic", "shahmukhi")):
        return "Right-to-left"
    if s.startswith(("thai", "khmer", "burmese", "lao")):
        return "Southeast Asian (no spaces)"
    if s.startswith(("devanagari", "bengali", "tamil", "telugu", "kannada", "malayalam", "gujarati",
                     "gurmukhi", "odia", "sinhala", "ge'ez")):
        return "Indic / Brahmic"
    return "Alphabet"


CSS = f"""
.card {{ font-family: {FONT}; font-size: 20px; text-align: center; color: {INK}; background: {PAPER}; line-height: 1.45; }}
.nightMode .card, .night_mode .card {{ color: {INK_DARK}; background: {PAPER_DARK}; }}
.word {{ font-size: 56px; font-weight: 600; margin: 16px 0 6px; }}
.reading {{ font-size: 24px; color: {READING}; font-family: {MONO}; }}
.nightMode .reading, .night_mode .reading {{ color: {READING_DARK}; }}
.pos {{ font-size: 14px; color: {MUTED}; text-transform: lowercase; margin-top: 4px; }}
.meaning {{ font-size: 22px; margin: 12px auto; max-width: 560px; }}
.sent {{ font-size: 26px; margin: 18px auto 4px; max-width: 620px; }}
.sent b {{ color: {ACCENT}; }}
.nightMode .sent b, .night_mode .sent b {{ color: {ACCENT_DARK}; }}
.blank {{ display: inline-block; min-width: 2.2em; border-bottom: 3px solid {ACCENT}; color: transparent; }}
.nightMode .blank, .night_mode .blank {{ border-bottom-color: {ACCENT_DARK}; }}
.sent-en {{ font-size: 18px; color: {MUTED}; max-width: 620px; margin: 0 auto; direction: ltr; }}
.nightMode .sent-en, .night_mode .sent-en, .nightMode .pos, .night_mode .pos {{ color: {MUTED_DARK}; }}
.hint {{ font-size: 14px; color: {MUTED}; margin-top: 14px; }}
.credit {{ font-size: 11px; color: #9a9a9a; margin-top: 22px; direction: ltr; }}
.brand {{ font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: #9a9a9a; margin-top: 6px; direction: ltr; }}
.brand a {{ color: inherit; }}
hr#answer {{ margin: 18px 0; border: none; border-top: 1px solid #d8d8d8; }}
.about {{ text-align: left; font-size: 15px; max-width: 640px; margin: 0 auto; }}
.about h2 {{ text-align: center; }}
.about a {{ color: {READING}; }}

/* Han characters: big glyphs; lang attribute picks HK / TW / mainland glyph forms */
.s-han .t {{ font-family: "PingFang HK", "PingFang TC", "Noto Sans HK", "Noto Sans TC", "Microsoft JhengHei", "Noto Sans CJK TC", sans-serif; }}
.s-han .word, .s-jpn .word {{ font-size: 76px; font-weight: 500; }}
.s-han .sent, .s-jpn .sent {{ font-size: 30px; }}
.s-han[lang|="zh-CN"] .t, .s-han[lang|="zh-Hans"] .t {{ font-family: "PingFang SC", "Noto Sans SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif; }}
/* Japanese */
.s-jpn .t {{ font-family: "Hiragino Sans", "Yu Gothic", "Noto Sans JP", "Noto Sans CJK JP", sans-serif; }}
/* Korean */
.s-kor .t {{ font-family: "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", "Noto Sans CJK KR", sans-serif; }}
.s-kor .word {{ font-size: 62px; font-weight: 500; }}
/* Right-to-left (Arabic script) */
.s-rtl .t {{ direction: rtl; unicode-bidi: isolate; font-family: "Geeza Pro", "Noto Naskh Arabic", "Segoe UI", "Arial", sans-serif; }}
.s-rtl [lang|="ur"] .t, .s-rtl[lang|="ur"] .t {{ font-family: "Noto Nastaliq Urdu", "Jameel Noori Nastaleeq", "Urdu Typesetting", serif; line-height: 2.2; }}
.s-rtl .word {{ font-size: 64px; font-weight: 500; line-height: 1.6; }}
.s-rtl .sent {{ font-size: 30px; line-height: 1.9; }}
/* Indic / Brahmic and Southeast Asian scripts: taller lines for stacked vowels and marks */
.s-indic .word, .s-sea .word {{ font-size: 60px; font-weight: 500; line-height: 1.6; }}
.s-indic .sent, .s-sea .sent {{ font-size: 28px; line-height: 1.8; }}
/* Script cards (letters, signs, digits): a bigger glyph, their own question, no frequency rank */
.s-script .word {{ font-size: 96px; }}
.s-script .hint {{ font-size: 0; }}
.s-script .hint::after {{ content: "What is it called, and how does it sound?"; font-size: 14px; }}
.s-script .credit {{ display: none; }}
"""

FOOTER = '<div class="brand">{{Brand}}</div>'
