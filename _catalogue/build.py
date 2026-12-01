"""Generate KITE's static catalogue from the edition records in books.json."""

import argparse
import html
import json
import os
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree

from PIL import Image

SOURCE = Path(__file__).resolve().parent
SITE = SOURCE.parent
LANGUAGES = ('ru', 'et', 'en')
ORIGINS = ('https://kitebooks.ee/', 'https://balabok.github.io/kitebooks/')
SLOT = re.compile(r'__KITE_([A-Za-z0-9_-]+?)__')
EDITION_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
BIB_FIELDS = ('year', 'publisher', 'place', 'pages_enb', 'pages', 'pages_ester', 'pages_author',
              'edition_format', 'binding', 'orthography', 'printer', 'printing_place',
              'height', 'print_run', 'language', 'original_language', 'isbn', 'issn',
              'series', 'ester_id')


def read_json(name):
    return json.loads((SOURCE / name).read_text(encoding='utf-8'))


CANONICAL = read_json('settings.json')['public_url'].rstrip('/') + '/'


def esc(value):
    return html.escape(str(value), quote=True)


def loc(value, language):
    if isinstance(value, dict) and any(lang in value for lang in LANGUAGES):
        return value.get(language)
    return value


def sequence(value):
    if value is None or value == '':
        return []
    return value if isinstance(value, list) else [value]


def values(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from values(item)
    elif isinstance(value, list):
        for item in value:
            yield from values(item)
    elif value is not None:
        yield str(value)


def destination(language, section='', identity=''):
    return Path(language, section, identity, 'index.html')


def relative(current, target):
    return os.path.relpath(target, current.parent).replace(os.sep, '/')


@lru_cache(maxsize=None)
def template(name):
    return (SOURCE / 'templates' / (name + '.html')).read_text(encoding='utf-8')


def render(name, slots):
    replacements = {'origin':CANONICAL, **slots}
    return SLOT.sub(lambda tag: str(replacements[tag.group(1)]), template(name))


def write_file(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode('utf-8')
    if not path.is_file() or path.read_bytes() != data:
        path.write_bytes(data)


def external_links(links, language):
    result = []
    for link in links:
        label = loc(link['label'], language)
        if label:
            result.append(f'<a href="{esc(link["url"])}" target="_blank" rel="noopener noreferrer">{esc(label)} ↗</a>')
    return ' '.join(result)


def json_script(data):
    # Escape characters parsed by HTML inside a script element.
    return json.dumps(data, ensure_ascii=False).replace('<', r'\u003c').replace('>', r'\u003e')


@lru_cache(maxsize=None)
def dimensions(file):
    image_path = SITE / file
    if not image_path.is_file():
        raise ValueError(f'Missing cover: {file}')
    with Image.open(image_path) as image:
        size = image.size
        image.verify()
    return size


def artwork(book, current, *, thumbnail=False):
    cover = book.get('cover')
    if not cover:
        return ''
    width, height = dimensions(cover)
    loading = 'loading="lazy"' if thumbnail else 'class="detail-cover"'
    title = book['title']
    if book.get('issue'):
        title += f' · {book["issue"]}/{book["year"]}'
    return (f'<img {loading} decoding="async" src="{esc(relative(current, cover))}" '
            f'alt="{esc(title)}" width="{width}" height="{height}">')


def edition_label(book):
    issue = book.get('issue')
    return f'{book["title"]} · {issue}' if issue else book['title']


def byline(book, language):
    return sequence(loc(book.get('author'), language))


def author_label(book, language, ui):
    return ' · '.join(byline(book, language)) or ui['collective']


def search_string(book):
    fields = ('title', 'subtitle', 'aliases', 'isbn', 'author', 'author_index', 'collection_authors', 'series', 'publisher')
    terms = [v for field in fields for v in values(book.get(field))]
    for credit in book.get('credits', []):
        terms.extend(values(credit['name']))
    terms.append(book['id'])
    if book.get('issue'):
        terms.append(f'{book["issue"]}/{book["year"]}')
    return ' '.join(dict.fromkeys(terms)).casefold()


def book_row(book, language, ui, current):
    link = relative(current, destination(language, 'books', book['id']))
    image = artwork(book, current, thumbnail=True)
    cover = f'<a class="small-cover has-cover" href="{link}" tabindex="-1" aria-hidden="true">{image}</a>' if image else ''
    pdf = '<span class="tiny-tag">PDF ↗</span>' if book.get('pdf') else ''
    cover_state = '1' if image else '0'
    return (
        f'<article class="catalog-row" data-cover="{cover_state}" data-search="{esc(search_string(book))}" data-year="{book["year"]}" '
        f'data-imprint="{esc(book["imprint"])}" data-series="{esc(book.get("series") or "")}" data-pdf="{int(bool(pdf))}">'
        f'{cover}<div class="row-main"><a class="row-title" href="{link}" lang="{esc(book.get("title_language", language))}">'
        f'{esc(edition_label(book))}</a><div class="row-sub">{esc(author_label(book, language, ui))}'
        f'<span class="dot">·</span>{esc(loc(book.get("publisher") or book["imprint"], language))}</div></div>'
        f'<div class="row-meta"><span class="row-year">{book["year"]}</span>{pdf}</div></article>'
    )


def brief(book, language, ui, current):
    link = relative(current, destination(language, 'books', book['id']))
    image = artwork(book, current, thumbnail=True)
    thumb = f'<span class="brief-thumb" aria-hidden="true">{image}</span>' if image else ''
    return (
        f'<a class="brief-record" href="{link}"><span class="brief-year">{book["year"]}</span>'
        f'<strong lang="{esc(book.get("title_language", language))}">{thumb}<span>{esc(edition_label(book))}</span></strong>'
        f'<small>{esc(author_label(book, language, ui))}</small><span class="arrow">↗</span></a>'
    )


def record_unit(count, language):
    if language == 'en':
        return 'record' if count == 1 else 'records'
    if language == 'et':
        return 'kirje' if count == 1 else 'kirjet'
    if count % 10 == 1 and count % 100 != 11:
        return 'запись'
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return 'записи'
    return 'записей'


def fields_html(book, language, ui, current):
    rows = []
    for key in BIB_FIELDS:
        value = loc(book.get(key), language)
        if value is None or value == [] or value == '':
            continue
        if key == 'pages_enb' and book.get('pages_ester'):
            continue
        if key == 'series':
            name = ui['series_' + value]
            url = relative(current, destination(language, 'series', value))
            display = f'<a href="{url}">{esc(name)}</a>'
            if book.get('series_no') is not None:
                term = ui['volume'] if value == 'skulskaja' else ui['edition']
                display += f' · {esc(term)} {esc(book["series_no"])}'
        else:
            display = esc(', '.join(map(str, value)) if isinstance(value, list) else value)
        rows.append(f'<dt>{esc(ui[key])}</dt><dd>{display}</dd>')
    return '<dl class="record-dl">' + ''.join(rows) + '</dl>'


def awards_detail(book, language):
    sections = []
    for group in book.get('award_details', []):
        paragraphs = []
        for award in group['entries']:
            wording = esc(loc(award['text'], language))
            links = external_links(award['sources'], language)
            paragraphs.append(f'<p>{wording} {links}</p>')
        sections.append(f'<div class="award-details"><h3>{esc(loc(group["heading"], language))}</h3>{"".join(paragraphs)}</div>')
    return ''.join(sections)


def optional_book_sections(book, language, ui, current):
    sections = []
    name = ui['about_book']
    description = sequence(loc(book.get('description'), language))
    if description:
        paras = ''.join(f'<p>{esc(text)}</p>' for text in description)
        refs = external_links(book.get('description_sources', []), language)
        if refs:
            paras += f'<p class="book-source-note">{refs}</p>'
        sections.append(f'<section class="editorial-description" aria-label="{esc(name)}"><h2>{esc(name)}</h2>{paras}</section>')
    names = loc(book.get('collection_authors'), language)
    if names:
        refs = external_links(book.get('collection_sources', []), language)
        note = f'<p class="book-source-note">{refs}</p>' if refs else ''
        sections.append(f'<section class="book-contributors"><h2>{esc(ui["anthology"])}</h2><p class="contributors-list">{esc(names)}</p>{note}</section>')
    if book.get('credits'):
        rows = ''.join(f'<dt>{esc(loc(r["role"], language))}</dt><dd>{esc(loc(r["name"], language))}</dd>' for r in book['credits'])
        sections.append(f'<section class="book-credits"><h2>{esc(ui["credits"])}</h2><dl class="record-dl">{rows}</dl></section>')
    if book.get('edition_note'):
        note = loc(book['edition_note'], language)
        if note:
            sections.append(f'<p class="book-history-note">{esc(note)}</p>')
    variant = book.get('variant')
    if variant:
        url = relative(current, destination(language, 'books', variant['id']))
        label, name = (esc(loc(variant[k], language)) for k in ('label', 'link'))
        sections.append(f'<aside class="variant-note"><p class="eyebrow">{label}</p><p><a href="{url}">{name}</a></p></aside>')
    sections.append(awards_detail(book, language))
    return ''.join(sections)


def detail_page(book, language, ui, by_id):
    ident, title, year = book['id'], book['title'], book['year']
    current = destination(language, 'books', ident)
    prefix = f'{CANONICAL}{language}/'
    canonical = prefix + f'books/{ident}/'
    author = author_label(book, language, ui)
    title_language = book.get('title_language') or language
    subtitle = loc(book.get('subtitle'), language)
    issue = loc(book.get('issue_caption'), language)
    image = artwork(book, current)
    cover_state = '1' if image else '0'
    art = ''
    if image or issue:
        caption = f'<span class="detail-cover-caption">{esc(issue)}</span>' if issue else ''
        art = f'<div class="detail-art">{image}{caption}</div>'
    content = [f'<nav class="breadcrumb" aria-label="Breadcrumb"><a href="../index.html">{esc(ui["books"])}</a> <span>/</span> {year}</nav>',
               f'<section class="book-detail" data-cover="{cover_state}">{art}<div class="detail-content">',
               f'<p class="eyebrow">{esc(book["imprint"])} · {year}</p><p class="detail-author">{esc(author)}</p>',
               f'<h1 lang="{esc(title_language)}">{esc(title)}</h1>']
    if subtitle:
        subtitle_lang = book.get('subtitle_language') or title_language
        content.append(f'<p class="book-subtitle" lang="{esc(subtitle_lang)}">{esc(subtitle)}</p>')
    if book.get('historical_predecessor'):
        content.append(f'<p class="book-history-note">{esc(ui["historic"])}</p>')
    pdf = ''
    if book.get('pdf'):
        pdf = f'<a href="{esc(book["pdf"])}" class="button-link" target="_blank" rel="noopener noreferrer">{esc(ui["pdf"])} ↗</a>'
    address = 'mailto:igor.kotjuh@gmail.com?subject=' + quote('Kite: ' + title)
    content.append(f'<div class="detail-actions">{pdf}<a class="outline-button" href="{address}">{esc(ui["inquire"])} ↗</a></div>')
    content.append(optional_book_sections(book, language, ui, current))
    content.append(f'<div class="details-section"><h2>{esc(ui["details"])}</h2>{fields_html(book, language, ui, current)}</div>')
    sources = external_links(book.get('sources', []), language)
    if sources:
        content.append(f'<div class="record-sources"><p class="eyebrow">{esc(ui["sources"])}</p>{sources}</div>')
    content.append('</div></section>')
    related = book.get('related', {})
    related_ids = related.get('ids') or []
    if related_ids:
        links = ''.join(brief(by_id[ref], language, ui, current) for ref in related_ids)
        heading = esc(loc(related.get('label') or ui['related'], language))
        content.append(f'<section class="detail-related"><div class="section-heading"><h2>{heading}</h2></div>{links}</section>')

    parts = [edition_label(book), author, str(year)]
    if book.get('isbn'):
        parts.append('ISBN ' + book['isbn'][0])
    title_meta = ' · '.join(parts + ['Kite'])
    description = next(iter(sequence(loc(book.get('description'), language))), ' · '.join(parts))
    schema = {'@context':'https://schema.org','@type':'CreativeWork' if book['type']=='almanac' else 'Book',
              'name':title,'datePublished':str(year),'url':canonical,'description':description,
              'publisher':{'@type':'Organization','name':loc(book.get('publisher') or book['imprint'], language)}}
    if book.get('language_code'):
        schema['inLanguage'] = book['language_code']
    for k in ('author','translator','editor'):
        people = loc(book.get('schema_people', {}).get(k), language)
        if people:
            schema[k] = people
    if 'author' not in schema and book.get('author'):
        people = [{'@type': 'Person', 'name': name} for name in byline(book, language)]
        schema['author'] = people[0] if len(people) == 1 else people
    if book.get('isbn'):
        schema['isbn'] = book['isbn'][0]
    pages = book.get('pages') or book.get('pages_enb')
    if pages:
        schema['numberOfPages'] = pages
    schema.update(book.get('schema_extra', {}))
    if book.get('ester_id') and 'sameAs' not in schema:
        for ref in book.get('sources', []):
            if 'ester.ee/record=' in ref['url']:
                schema['sameAs'] = ref['url']
                break
    cover_meta = ''
    if book.get('cover'):
        url = CANONICAL + book['cover']
        schema['image'] = url
        cover_meta = f'<meta property="og:image" content="{esc(url)}"><meta property="og:image:alt" content="{esc(edition_label(book))}">'
    crumbs = [('Kite', prefix), (ui['books'], prefix+'books/'), (edition_label(book), canonical)]
    breadcrumbs = {'@context':'https://schema.org','@type':'BreadcrumbList','itemListElement':[
        {'@type':'ListItem','position':i,'name':name,'item':url} for i,(name,url) in enumerate(crumbs, 1)]}
    return render(language+'-book', {'id':ident,'title':esc(title_meta),'description':esc(description),
                                     'cover_meta':cover_meta,'schema':json_script(schema),
                                     'breadcrumbs':json_script(breadcrumbs),'book':''.join(content)})


def options(items):
    return ''.join(f'<option value="{esc(item)}">{esc(item)}</option>' for item in items)


def year_groups(books, language, ui, current):
    groups = defaultdict(list)
    for book in books:
        groups[book['year']].append(book)
    content = []
    for year in sorted(groups, reverse=True):
        editions = groups[year]
        rows = ''.join(book_row(book, language, ui, current) for book in editions)
        content.append(f'<section class="year-group"><h2>{year}<span class="year-count">{len(editions)}</span></h2><div class="catalog-records">{rows}</div></section>')
    return ''.join(content)


def authors_index(books, language, ui, current):
    index = defaultdict(list)
    for book in books:
        authors = sequence(loc(book.get('author_index'), language))
        if not authors:
            authors = byline(book, language) or [ui['collective']]
        for author in dict.fromkeys(authors):
            index[author].append(book)
    groups = []
    for author in sorted(index, key=str.casefold):
        works = sorted(index[author], key=lambda book: -book['year'])
        links = ''.join(brief(book, language, ui, current) for book in works)
        count = len(works)
        groups.append(f'<details class="author-details"><summary><span class="author-name">{esc(author)}</span><span class="author-count">{count} {record_unit(count, language)}</span><span class="arrow">+</span></summary><div class="author-books">{links}</div></details>')
    return ''.join(groups)


def award_index(books, language, ui, current):
    entries = [(book, award) for book in books for award in book.get('awards', [])]
    entries.sort(key=lambda pair:(pair[1]['scope']!='edition', -int(pair[1]['year']), pair[1].get('sequence', 0)))
    parts, related_section = [], False
    for book, award in entries:
        if award['scope'] == 'related' and not related_section:
            parts.append(f'<h2 class="award-subheading">{esc(ui["related_awards"])}</h2>')
            related_section = True
        url = relative(current, destination(language, 'books', book['id']))
        image = artwork(book, current, thumbnail=True)
        if image:
            image = f'<span class="award-thumb" aria-hidden="true">{image}</span>'
        links = external_links(award['sources'], language)
        parts.append(f'<article class="award-row"><div class="award-year">{esc(award["year"])}</div><div><a class="award-book" href="{url}">{image}<span>{esc(edition_label(book))}</span></a><p>{esc(loc(award["text"], language))}</p>{links}</div></article>')
    return ''.join(parts)


def build_language(books, by_id, language, ui, settings):
    folders = {k:destination(language, k) for k in ('books','authors','awards','series')}
    current = folders['books']
    count = len(books)
    unit = record_unit(count, language)
    by_series = defaultdict(list)
    for book in books:
        if book.get('series'):
            by_series[book['series']].append(book)
        write_file(SITE/destination(language, 'books', book['id']), detail_page(book, language, ui, by_id))
    # Keep the ordering used by the printed series; missing issue numbers sort by year.
    for series in by_series:
        by_series[series].sort(key=lambda b:(b.get('series_no') or 0, b['year'], b['id']))
    catalog = {'total':count,'unit':unit,'groups':year_groups(books, language, ui, current),
               'year_options':options(sorted({b['year'] for b in books}, reverse=True)),
               'imprint_options':options(dict.fromkeys(b['imprint'] for b in books))}
    write_file(SITE/current, render(language+'-catalogue', catalog))
    write_file(SITE/folders['authors'], render(language+'-authors', {'authors':authors_index(books, language, ui, folders['authors'])}))
    write_file(SITE/folders['awards'], render(language+'-awards', {'awards':award_index(books, language, ui, folders['awards'])}))
    counts, covers = {}, {}
    for series in settings['series']:
        editions = by_series[series]
        current = destination(language, 'series', series)
        rows = ''.join(book_row(book, language, ui, current) for book in editions)
        write_file(SITE/current, render(language+'-series-'+series, {'rows':rows}))
        counts['count_'+series] = f'{len(editions)} {record_unit(len(editions), language)}'
        strip = ''.join(artwork(book, folders['series'], thumbnail=True) for book in editions if book.get('cover'))
        covers['covers_'+series] = f'<div class="series-thumbs" aria-hidden="true">{strip}</div>' if strip else ''
    write_file(SITE/folders['series'], render(language+'-series', {**counts, **covers}))
    current = destination(language)
    featured = ''.join(brief(by_id[ident], language, ui, current) for ident in settings['featured'])
    recognition = {}
    for ident in settings['recognition']:
        url = relative(current, destination(language, 'books', ident))
        thumb = artwork(by_id[ident], current, thumbnail=True)
        recognition['recognition_'+ident] = f'<a class="recognition-thumb" href="{url}" tabindex="-1" aria-hidden="true">{thumb}</a>' if thumb else ''
    home_unit = {'ru':unit+' в каталоге','et':unit+' kataloogis','en':'catalogue '+unit}[language]
    write_file(SITE/current, render(language+'-home', {'total':count,'home_unit':home_unit,'featured':featured,**counts,**recognition}))


def redirect_page(language, previous_id, book):
    former = destination(language, 'books', previous_id)
    target = destination(language, 'books', book['id']).parent
    href = esc(relative(former, target) + '/')
    canonical = esc(CANONICAL + target.as_posix() + '/')
    title = esc(book['title'])
    label = {'ru': 'Перейти к изданию', 'et': 'Ava väljaanne', 'en': 'View this edition'}[language]
    return (f'<!doctype html>\n<html lang="{language}"><head><meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{title} · KITE</title>\n<meta name="robots" content="noindex, follow">\n'
            f'<link rel="canonical" href="{canonical}">\n<meta http-equiv="refresh" content="0; url={href}">\n'
            f'</head><body><p><a href="{href}">{label} · <span lang="{esc(book["title_language"])}">'
            f'{title}</span></a></p></body></html>\n')


def validate(books, settings):
    ids = {book['id'] for book in books}
    aliases = set()
    if not books or len(ids) != len(books):
        raise ValueError('The catalogue must contain unique edition IDs.')
    for book in books:
        ident = book['id']
        if not EDITION_ID.fullmatch(ident) or not book.get('title') or not isinstance(book.get('year'), int):
            raise ValueError(f'Invalid edition: {ident}')
        if book.get('author'):
            for language in LANGUAGES:
                names = byline(book, language)
                if not names or any(not isinstance(n, str) or not n.strip() for n in names) or len(names) != len(set(names)):
                    raise ValueError(f'Invalid author byline on {ident} ({language})')
        for alias in book.get('legacy_ids', []):
            if not EDITION_ID.fullmatch(alias) or alias in ids or alias in aliases:
                raise ValueError(f'Invalid or conflicting redirect from {alias} to {ident}')
            aliases.add(alias)
        cover = book.get('cover')
        if cover:
            path = Path(cover)
            if path.parts[0] != 'assets' or '..' in path.parts:
                raise ValueError(f'Invalid cover path: {cover}')
            dimensions(cover)
        if book.get('series') and book['series'] not in settings['series']:
            raise ValueError(f'Unknown series on {ident}')
        related = list(book.get('related', {}).get('ids', []))
        if book.get('variant'):
            related.append(book['variant']['id'])
        if set(related) - ids:
            raise ValueError(f'Unknown related edition on {ident}: {set(related) - ids}')
    # A missing entry should never silently orphan a published edition.
    existing = {p.parent.name for lang in LANGUAGES for p in (SITE/lang/'books').glob('*/index.html')}
    if orphaned := existing - ids - aliases:
        raise ValueError(f'Published editions missing from books.json: {sorted(orphaned)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sync-covers', action='store_true', help='Register new edition-matched files in assets/covers by their stable IDs.')
    args = parser.parse_args()
    books, settings, ui = read_json('books.json'), read_json('settings.json'), read_json('interface.json')
    if args.sync_covers:
        for book in books:
            matches = [p for p in (SITE/'assets/covers').glob(book['id']+'.*') if p.suffix.lower() in ('.jpg','.jpeg','.png','.webp')]
            if len(matches) > 1:
                raise ValueError('Multiple cover files for '+book['id'])
            if matches:
                book['cover'] = matches[0].relative_to(SITE).as_posix()
        write_file(SOURCE/'books.json', json.dumps(books, ensure_ascii=False, indent=2)+'\n')
    validate(books, settings)
    by_id = {book['id']: book for book in books}
    redirect_paths = set()
    for lang in LANGUAGES:
        build_language(books, by_id, lang, ui[lang], settings)
        for book in books:
            for alias in book.get('legacy_ids', []):
                page = SITE / destination(lang, 'books', alias)
                write_file(page, redirect_page(lang, alias, book))
                redirect_paths.add(page)
    static_pages = [SITE / 'index.html']
    static_pages.extend(SITE/destination(lang, section) for lang in LANGUAGES
                        for section in ('about', 'history', 'contact', 'support'))
    for page in static_pages:
        markup = page.read_text(encoding='utf-8')
        head, end, body = markup.partition('</head>')
        for old_origin in ORIGINS:
            head = head.replace(old_origin, CANONICAL)
        write_file(page, head + end + body)
    write_file(SITE/'robots.txt', 'User-agent: *\nAllow: /\nSitemap: ' + CANONICAL + 'sitemap.xml\n')
    # The static About, History, Contact and Support pages remain editable in place.
    urls = [CANONICAL] + [CANONICAL+str(p.parent.relative_to(SITE))+'/' for l in LANGUAGES
                           for p in sorted((SITE/l).rglob('index.html')) if p not in redirect_paths]
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    xml += ''.join(f'  <url><loc>{esc(url)}</loc></url>\n' for url in urls) + '</urlset>\n'
    ElementTree.fromstring(xml)
    write_file(SITE/'sitemap.xml', xml)
    print(f'{len(books)} editions, {sum(bool(b.get("cover")) for b in books)} covers, {len(LANGUAGES)} languages.')


if __name__ == '__main__':
    main()
