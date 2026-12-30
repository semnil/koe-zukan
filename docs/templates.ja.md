# テンプレート

> For the English version, see [templates.md](templates.md).

`scripts/build.py` が `templates/index.html` と `templates/species.html` に入れる内容と、2 つのページのスクリプトが使う主な定数・関数・DOM の目印をまとめます。ページの動きは [AGENTS.md](../AGENTS.md) の「Site architecture」にあります。

## プレースホルダー

### index.html のプレースホルダー

| プレースホルダー | 内容 |
|---|---|
| `{{SITE_URL}}` | サイトの URL (build.py の定数 `SITE_URL`) |
| `{{ICON_SPRITE}}` | SVG スプライト `templates/icons.svg` (アイコンが描くシンボルの集まり) |
| `{{SPECIES_COUNT}}` | 種の数 |
| `{{LANGUAGE_COUNT}}` | 言語の数 |
| `{{ONOMATOPOEIA_COUNT}}` | オノマトペの登録数の合計 |

### species.html のプレースホルダー

| プレースホルダー | 内容 |
|---|---|
| `{{SITE_URL}}` | サイトの URL |
| `{{ICON_SPRITE}}` | SVG スプライト `templates/icons.svg` (アイコンが描くシンボルの集まり) |
| `{{ID}}` | 種の ID |
| `{{NAME_JA}}`, `{{NAME_EN}}` | 和名、英名 |
| `{{SCIENTIFIC_NAME}}` | 学名 |
| `{{ALT_EN}}` | 英語の別名 (括弧つき。無ければ空) |
| `{{CLASS}}`, `{{ORDER}}`, `{{FAMILY}}` | 綱、目、科 |
| `{{CLASS_CSS}}`, `{{CLASS_ICON}}` | 綱ごとのタグの CSS クラスとアイコン (スプライトのシンボルを描くインライン SVG。色とアイコンはトップページと同じ) |
| `{{VOICE_METHOD}}` | 発声方法 (無ければ「—」) |
| `{{CONSERVATION}}` | 保全状況 (IUCN のコード + 日本語の名前) |
| `{{REGIONS}}` | 生息地域 (読点「、」で区切る) |
| `{{NOTE}}` | 備考の HTML (無ければ空) |
| `{{DESCRIPTION}}` | meta description |
| `{{ONO_SECTION}}` | オノマトペの節の HTML (`ono-cell-text` ごとに `lang` 属性が付く) |
| `{{LINKS_SECTION}}` | 外部リンクの節の HTML (リンクごとに `aria-label`、`rel="noopener"`、目に見える `↗` の印が付く)。リンクの無い種では空 |
| `{{SHARE_BUTTONS}}` | 共有ボタンの HTML (X / Facebook / LINE / URL のコピー) |
| `{{RELATED_SPECIES}}` | 関連種の節の HTML |
| `{{JSON_HEADLINE}}`, `{{JSON_DESCRIPTION}}` | JSON-LD に入れる文字列。`_json_for_script()` でエスケープする |
| `{{SPECIES_DATA_JSON}}` | 種ページの i18n 用のデータ (name / class / order / family / voiceMethod / regions の日本語と英語、保全状況のコード、4 言語のオノマトペなど)。インラインの `<script>` に入れるため、`_json_for_inline_script()` でエスケープした JSON リテラル |
| `{{RELATED_DATA_JSON}}` | 関連種の i18n 用のデータ (種ごとの日本語と英語の名前 + ja / en / ko / zh のオノマトペ)。同じく `<script>` に入れて安全な JSON リテラル |

JSON の値のエスケープは [AGENTS.md](../AGENTS.md) の「Security」にあります。

### 置き換えられずに残ったプレースホルダー

置き換えられずに残ったプレースホルダーがあると、ビルド時に警告が出ます (`_apply_placeholders`)。`SHARE_BUTTONS` は警告の対象から外してあり、後の段階で別に入れます (`RELATED_SPECIES` は、値が `_build_related_html` を通るので、通常どおり置き換えます)。

## UI の定数

### index.html の UI の定数

- `NO_VOICE_LABEL` — 「鳴き声なし」(4 言語)
- `NO_ONO_LABEL` — 「データなし」(4 言語)
- `LANG_TITLES` — `<title>` の文字列 (4 言語)
- `RESULT_COUNT_LABEL` — 検索結果の件数 (4 言語)
- `MODAL_LABELS` — モーダルの中の見出しと項目名 (ono / info / voiceMethod / conservation / regions、4 言語)
- `MODAL_HINT` / `CLOSE_LABEL` — モーダルの操作の案内 (4 言語)
- `DETAIL_LINK_LABEL` — モーダルの「詳細ページで見る →」(4 言語)
- `VOICE_METHOD_EN` — 発声方法の日本語→英語の対応表
- `ALL_LABEL` — フィルターの「すべて」(4 言語)
- `SEARCH_LABELS` — 検索ボックスの全要素 (label / placeholder / hint / clear / filters / langTabs / noResults / loading / loadError、4 言語)
- `getDisplayName(a)` — `displayLang` に合う名前を返す
- `getClassLabel(ci, a)` — `displayLang` に合う綱の名前
- `getVoiceMethod(vm)` — `displayLang` に合う発声方法
- `getRegionName(r)` — `displayLang` に合う地域名
- `updateFilterLabels()` / `updateSearchLabels()` — `applyDisplayLang` から呼ばれる UI の更新

### species.html の UI の定数

種ページは単独で動き、4 言語を切り替えます。`applyLang(code)` は、ページの文字列・リンク・aria-label・`<html lang>` をその言語に書き換えます。種の名前・綱 / 目 / 科・発声方法・地域は日本語と英語しか無いので、`ko` と `zh` では英語で表示します。例外は鳴かない種 (データの `鳴き声なし`) の発声方法で、各言語の `noVoice` を表示します。

- `I18N[code]` — 言語ごとに次を持つ:
  - `htmlLang`, `title(name, alt)` — `<html lang>`、`<title>` を作る関数
  - `skipLink`, `topBar`, `backLink` — ナビゲーションの文字列
  - `onoSection`, `infoSection`, `linksSection`, `shareSection`, `related` — 節の見出し
  - `voiceMethod`, `conservation`, `regions`, `note` — `.detail-label` の文字列
  - `langTabsLabel`, `siteNav`, `silentDash`, `noVoice` — そのほかの文字列
  - `copyLabel`, `copyOk`, `copyFail` — URL をコピーするボタンの 3 つの状態
  - `shareX`, `shareFB`, `shareLINE` — 共有ボタンの aria-label
  - `ariaCommons`, `ariaXC`, `ariaML`, `ariaWikiJA`, `ariaWikiEN` — 外部リンクの aria-label
  - `iucnLabel` — IUCN の保全状況の 9 つのコード (LC/NT/VU/EN/CR/DD/NE/EW/EX) の訳語の辞書
- `SPECIES_DATA` — その種のデータ (build.py が入れる。上の `{{SPECIES_DATA_JSON}}`)。`applyLang` が使う値の元
- `RELATED_DATA` — 関連種のデータ (build.py が入れる。上の `{{RELATED_DATA_JSON}}`)。`applyLang` のときに `.related-grid` を描き直す
- DOM の目印 (build.py が書く。`data-i18n` は `templates/species.html` 自体にもある):
  - `data-i18n="<key>"` — 書き換える文字列 (textContent を `L[key]` に置き換える)
  - `data-link-kind="commons|xc|ml|wiki-ja|wiki-en"` — aria-label を切り替える外部リンク
  - `data-share-kind="x|fb|line|copy"` — aria-label を切り替える共有ボタン (`copy` は中の `.copy-label` の span を書き換える)
  - `data-play-lang="ja|en|ko|zh"` / `data-play-text="<オノマトペ>"` — 発音の再生ボタン (`.ono-play`) が読み上げに渡す値。`speakOnomatopoeia(btn)` が読み、`SpeechSynthesisUtterance` に渡す
- 補助の関数: `detectLang()` (`?lang=` → `browserLang()` の順。`browserLang()` は `navigator.language` を読み、対応しない言語では en にする)、`withLang(path, code)` (`code` が `browserLang()`、つまり `?lang=` 無しで開いたページが表示する言語と違うときだけ、リンクに lang を付ける)、`renderLangTabs()` (上のバーの言語タブを作る)、`speakOnomatopoeia(btn)` (Web Speech API でオノマトペを再生する)、`updatePlayLabels(code)` (発音ボタンの aria-label を表示言語に合わせる)
- 発音の再生の定数 (再生の動きと BCP-47 のタグは [AGENTS.md](../AGENTS.md) の「Site architecture」):
  - `TTS_SUPPORTED` — `speechSynthesis` と `SpeechSynthesisUtterance` があるかの確認 (`false` のときは `html.no-tts` を付け、ボタンを隠す)
  - `PLAY_LANG_MAP` — オノマトペの言語ごとの BCP-47 のタグ
  - `LANG_NAMES_LOCALIZED[uiCode][onoCode]` — 表示言語ごとの、オノマトペの言語の名前
  - `PLAY_LABELS[uiCode](langName)` — aria-label を作る関数 (4 言語のひな形)

## 検索の項目

トップページの Fuse.js の索引は、`templates/index.html` の `init()` にある `keys` 配列から作ります。項目ごとの重みもこの配列にあります。

| 項目 | 説明 |
|---|---|
| nameJA | 和名 |
| _hira | 和名のひらがな (カタカナ→ひらがなの自動変換) |
| nameEN | 英名 |
| scientificName | 学名 |
| altJA | 別名 (漢字の名前を含む) |
| _altHira | 別名のひらがな |
| altEN | 英語の別名 |
| onomatopoeiaJA | 日本語のオノマトペ |
| _onoHira | 日本語のオノマトペのひらがな |
| onomatopoeia.onomatopoeia | 全言語のオノマトペ |
| _onoAllHira | 全言語のオノマトペのひらがな |
| voiceMethod | 発声方法 |
| family, order | 分類 (科、目) |

`_hira` / `_altHira` / `_onoHira` / `_onoAllHira` は、ページの読み込み時に `kataToHira()` で作ります。「ねこ」で「ネコ」が、「にゃー」で「ニャー」が見つかります。
