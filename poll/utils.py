# -*- coding: utf-8 -*-
#
from bleach.sanitizer import Cleaner
from markdown import markdown

# Tags and attributes allowed in author-authored content (question, feedback and
# answer/question labels) after Markdown has been rendered to HTML. Other markup is
# stripped so rendered HTML is safe for |safe, Handlebars {{{ }}} and $panel.html().
MARKDOWN_ALLOWED_TAGS = [
    'a', 'abbr', 'acronym', 'b', 'blockquote', 'br', 'code', 'em',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr', 'i', 'img', 'li', 'ol',
    'p', 'pre', 'strong', 'sub', 'sup', 'u', 'ul',
]
MARKDOWN_ALLOWED_ATTRIBUTES = {
    'a': ['href', 'title'],
    'img': ['src', 'alt', 'title'],
}
MARKDOWN_ALLOWED_PROTOCOLS = ['http', 'https', 'mailto']


def _(text):
    return text


def render_markdown(data):
    """
    Render Markdown to HTML, then sanitize against an allow-list.

    Markdown leaves raw HTML untouched; output must be cleaned before unescaped render.
    """
    if data is None:
        return ''
    cleaner = Cleaner(
        tags=MARKDOWN_ALLOWED_TAGS,
        attributes=MARKDOWN_ALLOWED_ATTRIBUTES,
        protocols=MARKDOWN_ALLOWED_PROTOCOLS,
        strip=True,
    )
    return cleaner.clean(markdown(data, output_format='html5'))


def ngettext_fallback(text_singular, text_plural, number):
    """ Dummy `ngettext` replacement to make string extraction tools scrape strings marked for translation """
    return text_singular if number == 1 else text_plural


class DummyTranslationService(object):
    """
    Dummy drop-in replacement for i18n XBlock service
    """
    _catalog = {}
    gettext = _
    ngettext = ngettext_fallback