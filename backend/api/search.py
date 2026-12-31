import math
import re
from collections import Counter

# A sentence is text up to a full stop, question mark or exclamation mark.
SENTENCE = re.compile(r'[^.!?]+[.!?]?')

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


# Shortened the same way as the text, where "does" turns into "doe".
IGNORED = set(words(' '.join(COMMON_WORDS)))


def count_words(text):
    """How often each word is on a page, without the common ones."""
    return Counter(word for word in words(text) if word not in IGNORED)


def rank_pages(question, counts, limit=3):
    """The numbers of the pages that fit the question best, using BM25.

    Rare words count more than common ones, and long pages get no advantage. `counts` has the word
    counts of each page. Pages that share no word with the question are left out.
    """
    wanted = count_words(question)
    lengths = [sum(page.values()) for page in counts]
    average = sum(lengths) / len(lengths) if any(lengths) else 1
    scores = Counter()
    for word in wanted:
        with_word = [number for number, page in enumerate(counts) if word in page]
        weight = math.log(1 + (len(counts) - len(with_word) + 0.5) / (len(with_word) + 0.5))
        for number in with_word:
            times = counts[number][word]
            length = 0.25 + 0.75 * lengths[number] / average
            scores[number] += weight * times * 2.5 / (times + 1.5 * length)
    return sorted(scores, key=lambda number: (-scores[number], number))[:limit]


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


def best_sentence(pages, question):
    """The sentence on these pages that shares the most words with the question.

    Used when the live model is not connected: the answer and the quote are the same sentence,
    taken straight from the manual, so it is never a guess. Returns None when no sentence shares
    at least one meaningful word with the question, or none is long enough to quote.
    """
    wanted = set(count_words(question))
    if not wanted:
        return None
    best, best_score = None, 0
    for page in pages:
        for raw in SENTENCE.findall(page['text']):
            sentence = raw.strip()
            # find_quote needs at least three words to match a sentence back to the page.
            if len(re.findall(r'[^\W_]+', sentence)) < 3:
                continue
            score = sum(1 for word in words(sentence) if word in wanted)
            if score > best_score:
                best, best_score = sentence, score
    return best
