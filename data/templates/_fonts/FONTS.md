# Fonts used by the notice templates

These fonts are committed so that layout, and therefore every ground-truth bounding box,
does not depend on which fonts the machine has installed. The files are unmodified copies
from the [google/fonts](https://github.com/google/fonts) repository at commit
`3be84ecb1cb6f259e6766badc72d86fcb28f5232`. Each family is licensed under the SIL Open Font
License 1.1; the licence text sits next to the files (`OFL.txt`).

Templates refer to them by private family names (`NW Sans`, `NW Serif`, `NW Mono`), so a
system font with the same public name can never be picked up instead.

| File | Family | Source path | SHA-256 |
|---|---|---|---|
| `ptsans/PT_Sans-Web-Regular.ttf` | PT Sans (ParaType) | `ofl/ptsans/` | `9cc831490532009bae2b3ce0d39c62adfc889060beb421593bfd9d2396d0f10a` |
| `ptsans/PT_Sans-Web-Bold.ttf` | PT Sans (ParaType) | `ofl/ptsans/` | `3128bd5ecf01816e59a23d54c57a7a6b14615b07db53ff277c77376010265b05` |
| `ptserif/PT_Serif-Web-Regular.ttf` | PT Serif (ParaType) | `ofl/ptserif/` | `a4951fade06ff8f09b7673aa81ffb65a8cd409e24d3289a6dc670bc4dda2557a` |
| `ptserif/PT_Serif-Web-Bold.ttf` | PT Serif (ParaType) | `ofl/ptserif/` | `038ba7336bd7ea14f12ad155bed51a4345cac5153275d521dec3ba04021c526e` |
| `ibmplexmono/IBMPlexMono-Regular.ttf` | IBM Plex Mono | `ofl/ibmplexmono/` | `6a3412f058c7d8dfd9170c41e85ade48e5156ecb89356110ca57a0a27734af46` |
| `ibmplexmono/IBMPlexMono-Bold.ttf` | IBM Plex Mono | `ofl/ibmplexmono/` | `ac27abd6450a64dd94467580a02fe6235156d5b92f2926ebbc8e7489df64e0be` |

Lato was considered first but each file is about 650 KB, above the repository's 500 KB
large-file limit, so PT Sans was used for the sans-serif face.

The generator embeds a subset of these fonts in each PDF (permitted by the OFL) and records
the SHA-256 of every font file in the run manifest. A test checks that rendered PDFs embed
no other fonts.
