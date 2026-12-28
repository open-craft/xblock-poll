import unittest

from poll.utils import render_markdown


class RenderMarkdownSanitizeTests(unittest.TestCase):
    def test_strips_raw_script_html(self):
        result = render_markdown('<script>alert(1)</script>')
        self.assertNotIn('script', result.lower())
        self.assertNotIn('alert', result)

    def test_strips_onclick_from_markdown_html(self):
        result = render_markdown('<img src=x onerror="alert(1)">')
        self.assertNotIn('onerror', result.lower())
        self.assertNotIn('alert', result)

    def test_drops_javascript_href(self):
        result = render_markdown('[click me](javascript:alert(1))')
        self.assertNotIn('javascript:', result.lower())

    def test_allows_safe_markdown_formatting(self):
        result = render_markdown('**bold** and *italic*')
        self.assertIn('<strong>bold</strong>', result)
        self.assertIn('<em>italic</em>', result)