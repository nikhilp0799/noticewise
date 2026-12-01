# Fonts used by the notice templates

These fonts are committed so that layout, and therefore every ground-truth bounding box,
does not depend on which fonts the machine has installed, and so that every character the
generator prints can actually be drawn (no "tofu" boxes). Templates refer to them by
private family names (`NW Sans`, `NW Serif`, `NW Mono`, `NW Arabic`, `NW CJK`), so a system
font with the same public name can never be picked up instead.

All files come from the [google/fonts](https://github.com/google/fonts) repository at commit
`3be84ecb1cb6f259e6766badc72d86fcb28f5232`. Each family is licensed under the SIL Open Font
License 1.1. The licence text sits next to the files (`OFL.txt`).

| File | Family (role) | Source path | SHA-256 |
|---|---|---|---|
| `bevietnampro/BeVietnamPro-Regular.ttf` | Be Vietnam Pro (`NW Sans`) | `ofl/bevietnampro/` | `cd1ef6e9d7db28ad5cdb88a65ccbe693870e60d340b791f349d248342b4fe4c3` |
| `bevietnampro/BeVietnamPro-Bold.ttf` | Be Vietnam Pro (`NW Sans` bold) | `ofl/bevietnampro/` | `7f738fe5c43c8872807b20e2d30d42163618de8a4daf7f48a939adac32c16847` |
| `noticiatext/NoticiaText-Regular.ttf` | Noticia Text (`NW Serif`) | `ofl/noticiatext/` | `3eb11339e5a6acd7ad8c6d0753b175be2b12f6c5105562d5c43b2dc800d688f8` |
| `noticiatext/NoticiaText-Bold.ttf` | Noticia Text (`NW Serif` bold) | `ofl/noticiatext/` | `a9b1c97d67f93d7ad523656b5343a5a806e4b15501a305326770003cd5548b5d` |
| `ibmplexmono/IBMPlexMono-Regular.ttf` | IBM Plex Mono (`NW Mono`) | `ofl/ibmplexmono/` | `6a3412f058c7d8dfd9170c41e85ade48e5156ecb89356110ca57a0a27734af46` |
| `ibmplexmono/IBMPlexMono-Bold.ttf` | IBM Plex Mono (`NW Mono` bold) | `ofl/ibmplexmono/` | `ac27abd6450a64dd94467580a02fe6235156d5b92f2926ebbc8e7489df64e0be` |
| `tajawal/Tajawal-Regular.ttf` | Tajawal (`NW Arabic`) | `ofl/tajawal/` | `6882892da3e03527d5db2bbab3b48bde6ef2e878a43f522d1a4eebda90010a19` |
| `tajawal/Tajawal-Bold.ttf` | Tajawal (`NW Arabic` bold) | `ofl/tajawal/` | `0342ab6b74b6bd1b4b5bf7beda45a9734a2b3147a31e8a3a45b6a3417a52d9d7` |
| `notosanssc/NWCJKSubset-Regular.ttf` | subset of Noto Sans SC (`NW CJK`) | `ofl/notosanssc/` | `55e4f7407bf0f6da887f6c175e45bbd7a1b8fafd2beaeadaf0a693ecc028f996` |

## Why these families

The first version used PT Sans and PT Serif, which have no Vietnamese stacked diacritics
(49 characters missing, such as ơ, ư, ạ, ễ). Be Vietnam Pro and Noticia Text cover Latin,
Vietnamese and the Spanish, Portuguese, French and Haitian Creole accents. IBM Plex Mono
already did. Lato was ruled out earlier because each file is about 650 KB, above the
repository's 500 KB large-file limit.

## The CJK subset

Noto Sans SC is a 17 MB variable font (`NotoSansSC[wght].ttf`, SHA-256
`a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da`), with a default weight
of 100 (Thin). The committed file is that font:

- instanced at weight 400;
- subset to the CJK characters the templates use, which are listed in
  `notosanssc/SUBSET_CHARS.txt` (26 characters, 9.5 KB);
- renamed `NW CJK Subset`, because the licence reserves the name "Source" for unmodified
  versions.

To rebuild it after changing any CJK text in a template:

1. Download `ofl/notosanssc/NotoSansSC[wght].ttf` from the commit above.
2. Run `noticewise data subset-cjk-font path/to/NotoSansSC[wght].ttf`.

The output is deterministic: the same input gives the same bytes. A test fails while the
subset is out of date.

## Checks

- The generator records the SHA-256 of every font file in the run manifest.
- Tests check that:
  - rendered PDFs embed no other fonts;
  - every character of every rendered span exists in the cmap of the font that drew it;
  - every name source (en_US, es_MX, pt_BR, fr_FR, zh_CN romanized, Vietnamese, Haitian)
    renders in every Latin face.
