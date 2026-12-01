# Kite

Kite’s three-language publishing archive is a static site hosted on GitHub Pages.

The master catalogue is in [_catalogue/books.json](_catalogue/books.json). One record represents one edition. The permanent ID determines its existing URLs in Estonian, Russian and English. Records can share an ISBN when publication evidence identifies separate editions.

An edition can list former catalogue IDs in `legacy_ids`. Their URLs redirect to its current page in the same language and are excluded from the catalogue counts and sitemap.

The `author` field holds each language’s display name, or an ordered list for a joint work. Edition pages, catalogue listings, the author index and structured metadata all use this byline. An explicit `author_index` can group editions published under different names. Search includes the language variants and any recorded aliases.

To rebuild the catalogue with Python 3 and Pillow installed, run:

```sh
python _catalogue/build.py
```

The build produces the individual edition pages, catalogue by year, series, author index, awards, home pages and sitemap. It validates permanent IDs, related editions and all registered cover files. The About, History, Contact and Support pages can be edited directly in their three language directories.

Each record references one local front cover shared by all three languages. Use `python _catalogue/build.py --sync-covers` to register newly verified files named for their edition IDs in `assets/covers/`. Cover provenance is held in the publisher’s private records under the same edition ID.

[_catalogue/settings.json](_catalogue/settings.json) sets the public base URL, featured editions and series. Layout templates and interface labels are in the same directory.
