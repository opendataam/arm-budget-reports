# Sources and collection scope

The authoritative source is Armenia's Ministry of Finance, [minfin.am](https://minfin.am/). Collection starts from three language versions of the same section:

- Armenian: [Պետական բյուջե](https://minfin.am/hy/page/petakan_byuj/) — annual pages for 2008–2026 and the 2027 draft, plus methodological and study attachments;
- Russian: [Государственный бюджет](https://minfin.am/ru/page/gosudarstvennyi_byudzhe/) — pages available for 2008–2018 at collection time;
- English: [State Budget](https://minfin.am/en/page/state_budge) — pages available for 2008–2017 at collection time.

Only links inside the site's main `div.content` are followed. Global navigation, unrelated Treasury links and social-network links are excluded. Annual pages linked from the three roots are archived as HTML. Direct attachments and all files safely extracted from ZIP, RAR and 7z archives are catalogued. Nested archives are processed to a bounded depth and unsafe paths or symbolic links are rejected.

The Russian and English pages frequently link to the same Armenian documents. The language of a website page is therefore stored separately from `meta_file.source_lang`, which is detected from extracted content. Parallel link titles are valuable publisher-supplied translations and are not treated as translations of the document body.

`data/catalog/pages.json`, `links.json`, `files.json`, `contexts.json`, `archives.json` and `members.json` form the versioned source catalogue. The original HTML and files are in `data/raw/`. A SHA-256 mismatch or download error is recorded rather than silently ignored.

The collection is a dated snapshot, not a live mirror. Run `make catalog fetch extract` to discover later publications. New documents can change counts, translations and quality findings. Rights to source publications remain with their publisher.
