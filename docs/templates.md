# Templates

> 日本語版は [templates.ja.md](templates.ja.md) を参照してください.

What `scripts/build.py` puts into `templates/index.html` and `templates/species.html`, and the main constants, functions and DOM markers that the scripts of the two pages use. How the pages behave is in [AGENTS.md](../AGENTS.md), "Site architecture".

## Placeholders

### Placeholders in index.html

| Placeholder | Content |
|---|---|
| `{{SITE_URL}}` | Site URL (the `SITE_URL` constant in build.py) |
| `{{ICON_SPRITE}}` | The SVG sprite `templates/icons.svg` (the symbols that the icons draw) |
| `{{SPECIES_COUNT}}` | Number of species |
| `{{LANGUAGE_COUNT}}` | Number of languages |
| `{{ONOMATOPOEIA_COUNT}}` | Total number of onomatopoeia entries |

### Placeholders in species.html

| Placeholder | Content |
|---|---|
| `{{SITE_URL}}` | Site URL |
| `{{ICON_SPRITE}}` | The SVG sprite `templates/icons.svg` (the symbols that the icons draw) |
| `{{ID}}` | Species ID |
| `{{NAME_JA}}`, `{{NAME_EN}}` | Japanese name, English name |
| `{{SCIENTIFIC_NAME}}` | Scientific name |
| `{{ALT_EN}}` | English alternative name (in parentheses, or empty) |
| `{{CLASS}}`, `{{ORDER}}`, `{{FAMILY}}` | Class, order, family |
| `{{CLASS_CSS}}`, `{{CLASS_ICON}}` | Per-class tag CSS class and icon (an inline SVG that draws a sprite symbol; colors / icons unified with the top page) |
| `{{VOICE_METHOD}}` | Vocalization method ("—" if none) |
| `{{CONSERVATION}}` | Conservation status (IUCN code + Japanese label) |
| `{{REGIONS}}` | Habitat regions (separated by the Japanese comma 、) |
| `{{NOTE}}` | Notes HTML (empty if none) |
| `{{DESCRIPTION}}` | meta description |
| `{{ONO_SECTION}}` | Onomatopoeia section HTML (a `lang` attribute on each `ono-cell-text`) |
| `{{LINKS_SECTION}}` | External links section HTML (each link with `aria-label`, `rel="noopener"` and a visual `↗` mark), empty for a species without links |
| `{{SHARE_BUTTONS}}` | Share buttons HTML (X/Facebook/LINE/copy URL) |
| `{{RELATED_SPECIES}}` | Related species section HTML |
| `{{JSON_HEADLINE}}`, `{{JSON_DESCRIPTION}}` | Strings for JSON-LD, escaped with `_json_for_script()` |
| `{{SPECIES_DATA_JSON}}` | i18n payload for the species page (ja+en of name/class/order/family/voiceMethod/regions, conservation code, onomatopoeia in 4 languages, etc.). A JSON literal escaped with `_json_for_inline_script()` for an inline `<script>` |
| `{{RELATED_DATA_JSON}}` | i18n payload for related species (ja/en names + ja/en/ko/zh onomatopoeia of each species). Likewise a `<script>`-safe JSON literal |

The escaping of the JSON values is described in [AGENTS.md](../AGENTS.md), "Security".

### Unreplaced placeholders

Unreplaced placeholders produce a warning at build time (`_apply_placeholders`). `SHARE_BUTTONS` is excluded from the warning and injected separately in a later step (`RELATED_SPECIES` is replaced normally, because its value is passed through `_build_related_html`).

## UI constants

### UI constants in index.html

- `NO_VOICE_LABEL` — "Silent" in 4 languages
- `NO_ONO_LABEL` — "No data" in 4 languages
- `LANG_TITLES` — the `<title>` in 4 languages
- `RESULT_COUNT_LABEL` — the number of search results in 4 languages
- `MODAL_LABELS` — labels inside the modal (ono / info / voiceMethod / conservation / regions) in 4 languages
- `MODAL_HINT` / `CLOSE_LABEL` — modal operation hints in 4 languages
- `DETAIL_LINK_LABEL` — the text "View detail page →" in the modal, in 4 languages
- `VOICE_METHOD_EN` — Japanese→English map of vocalization methods
- `ALL_LABEL` — the filter "All" in 4 languages
- `SEARCH_LABELS` — every search box element (label / placeholder / hint / clear / filters / langTabs / noResults / loading / loadError) in 4 languages
- `getDisplayName(a)` — returns the name for `displayLang`
- `getClassLabel(ci, a)` — class label for `displayLang`
- `getVoiceMethod(vm)` — vocalization method for `displayLang`
- `getRegionName(r)` — region name for `displayLang`
- `updateFilterLabels()` / `updateSearchLabels()` — UI updates called from `applyDisplayLang`

### UI constants in species.html

The detail page is self-contained and switches between 4 languages. `applyLang(code)` rewrites the text, the links, the aria-labels and `<html lang>` of the page in that language. The species names, the class / order / family, the vocalization method and the regions exist only in Japanese and English, so `ko` and `zh` show them in English. The exception is a species with no voice (`鳴き声なし` in the data), whose vocalization method reads `noVoice` of each language.

- `I18N[code]` — each language holds:
  - `htmlLang`, `title(name, alt)` — `<html lang>`, the `<title>` builder
  - `skipLink`, `topBar`, `backLink` — navigation text
  - `onoSection`, `infoSection`, `linksSection`, `shareSection`, `related` — section headings
  - `voiceMethod`, `conservation`, `regions`, `note` — text of `.detail-label`
  - `langTabsLabel`, `siteNav`, `silentDash`, `noVoice` — other labels
  - `copyLabel`, `copyOk`, `copyFail` — the 3 states of the copy URL button
  - `shareX`, `shareFB`, `shareLINE` — share button aria-labels
  - `ariaCommons`, `ariaXC`, `ariaML`, `ariaWikiJA`, `ariaWikiEN` — external link aria-labels
  - `iucnLabel` — translation dictionary of the 9 IUCN conservation status codes (LC/NT/VU/EN/CR/DD/NE/EW/EX)
- `SPECIES_DATA` — species-specific data (from build.py, `{{SPECIES_DATA_JSON}}` above). The source of values on `applyLang`
- `RELATED_DATA` — related species data (from build.py, `{{RELATED_DATA_JSON}}` above). `.related-grid` is redrawn on `applyLang`
- DOM markers (written by build.py; `data-i18n` also stands in `templates/species.html` itself):
  - `data-i18n="<key>"` — text to rewrite (textContent replaced with `L[key]`)
  - `data-link-kind="commons|xc|ml|wiki-ja|wiki-en"` — external links whose aria-label is switched
  - `data-share-kind="x|fb|line|copy"` — share buttons whose aria-label is switched (`copy` rewrites the inner `.copy-label` span)
  - `data-play-lang="ja|en|ko|zh"` / `data-play-text="<onomatopoeia>"` — TTS input of the pronunciation playback button (`.ono-play`). `speakOnomatopoeia(btn)` reads them and passes them to `SpeechSynthesisUtterance`
- Helpers: `detectLang()` (`?lang=` → `browserLang()`, which reads `navigator.language` with the en fallback), `withLang(path, code)` (adds lang to a link only when `code` differs from `browserLang()`, the language a page opened without `?lang=` shows), `renderLangTabs()` (generates the language tabs in the top bar), `speakOnomatopoeia(btn)` (plays onomatopoeia with the Web Speech API), `updatePlayLabels(code)` (makes the pronunciation buttons' aria-labels follow the display language)
- Pronunciation playback constants (how the playback works, with the BCP-47 tags: [AGENTS.md](../AGENTS.md), "Site architecture"):
  - `TTS_SUPPORTED` — existence check of `speechSynthesis` + `SpeechSynthesisUtterance` (when `false`, `html.no-tts` is added and the buttons are hidden)
  - `PLAY_LANG_MAP` — BCP-47 tag of each onomatopoeia language
  - `LANG_NAMES_LOCALIZED[uiCode][onoCode]` — onomatopoeia language names per UI language
  - `PLAY_LABELS[uiCode](langName)` — aria-label builder (template functions for 4 languages)

## Search fields

The Fuse.js index of the top page is built from the `keys` array in `init()` of `templates/index.html`, which holds each field with its weight.

| Field | Description |
|---|---|
| nameJA | Japanese name |
| _hira | Japanese name in hiragana (automatic katakana→hiragana conversion) |
| nameEN | English name |
| scientificName | Scientific name |
| altJA | Alternative names (including the kanji name) |
| _altHira | Alternative names in hiragana |
| altEN | English alternative names |
| onomatopoeiaJA | Japanese onomatopoeia |
| _onoHira | Japanese onomatopoeia in hiragana |
| onomatopoeia.onomatopoeia | Onomatopoeia in all languages |
| _onoAllHira | Onomatopoeia in all languages, in hiragana |
| voiceMethod | Vocalization method |
| family, order | Taxonomy (family, order) |

`_hira` / `_altHira` / `_onoHira` / `_onoAllHira` are generated on page load with `kataToHira()`. "ねこ" finds "ネコ", and "にゃー" finds "ニャー".
