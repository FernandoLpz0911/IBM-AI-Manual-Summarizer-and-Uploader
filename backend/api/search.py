import math
import re
from collections import Counter

# Words that say nothing about which page has the answer.
COMMON_WORDS = set(
    'a about am an and any are as at be been but by can could did do does for from get had has have '
    'how i if in into is it its me my no not of on or our should so some tell than that the their '
    'them then there these they this to up us was we were what when where which who why will with '
    'would you your'.split()
)


def words(text):
    """Words in lower case, without punctuation and a plural s."""
    found = re.findall(r'[^\W_]+', text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith('s') and not w.endswith('ss') else w for w in found]


def best_pages(question, pages, count=3):
    """The pages that fit the question best, using BM25.

    Rare words count more than common ones, and long pages get no advantage. `pages` is a list of
    dicts with 'page_number' and 'text'. Pages that share no word with the question are left out.
    """
    wanted = {w for w in words(question) if w not in COMMON_WORDS}
    counts = [Counter(words(page['text'])) for page in pages]
    if not wanted or not counts:
        return []
    average_length = sum(c.total() for c in counts) / len(counts) or 1
    weight = {}
    for word in wanted:
        with_word = sum(word in c for c in counts)
        weight[word] = math.log(1 + (len(counts) - with_word + 0.5) / (with_word + 0.5))

    scored = []
    for page, found in zip(pages, counts):
        length = 0.25 + 0.75 * found.total() / average_length
        score = sum(weight[w] * found[w] * 2.5 / (found[w] + 1.5 * length) for w in wanted)
        if score > 0:
            scored.append((score, page))
    scored.sort(key=lambda s: (-s[0], s[1]['page_number']))
    return [page for _, page in scored[:count]]


def find_quote(quote, pages):
    """Find a quoted sentence in the pages. Returns the page number and the text as printed there.

    Spacing, punctuation and capitals may differ, the words and numbers may not.
    """
    wanted = re.findall(r'[^\W_]+', str(quote or ''))
    if len(wanted) < 3:
        return None, None
    pattern = re.compile(r'\b' + r'[\W_]+'.join(map(re.escape, wanted)) + r'\b', re.IGNORECASE)
    for page in pages:
        found = pattern.search(page['text'])
        if found:
            return page['page_number'], found[0]
    return None, None
