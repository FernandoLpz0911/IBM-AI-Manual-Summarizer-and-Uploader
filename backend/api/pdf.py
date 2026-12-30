import re

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_PAGES = 500


class UnreadablePdf(Exception):
    """The message says why, in words for the visitor."""


def clean_text(text):
    """Tidy the spacing in text pulled out of a PDF."""
    if not text:
        return ''
    # Join spaced-out letters: "N o t i c e" becomes "Notice". Three or more in a row, so that
    # "option B a day" stays as it is, and before the double spaces between words are gone.
    text = re.sub(r'\b[a-zA-Z](?: [a-zA-Z]\b){2,}', lambda found: found[0].replace(' ', ''), text)
    return re.sub(r'\s+', ' ', text).strip()


def read_pages(file):
    """The text of each page."""
    try:
        reader = PdfReader(file)
        if len(reader.pages) > MAX_PAGES:
            raise UnreadablePdf(f'This PDF has more than {MAX_PAGES} pages')
        pages = [clean_text(page.extract_text()) for page in reader.pages]
    except PyPdfError:
        raise UnreadablePdf('This file is not a readable PDF, or it needs a password')
    if not any(pages):
        raise UnreadablePdf('This PDF has no text to read. It may be a scan.')
    return pages
