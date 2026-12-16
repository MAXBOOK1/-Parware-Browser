"""Unicode-aware English and Arabic normalization and tokenization, not stemming."""
import re
import unicodedata

STOP = frozenset(['the', 'a', 'an', 'and', 'or', 'of', 'in', 'on', 'to', 'for', 'is', 'are', 'was', 'with', 'from', 'by', 'that', 'this', 'as', 'at', 'be', 'و', 'في', 'من', 'على', 'الي', 'عن', 'ان', 'مع', 'هذا', 'هذه', 'هو', 'هي', 'التي', 'الذي', 'لا', 'لم', 'كان', 'ما'])
ARABIC_MARKS = re.compile('[\u064b-\u065f\u0670\u0640\u06d6-\u06ed]')
WORDS = re.compile(r'[^\W_]+', re.UNICODE)


def normalize(text):
    text = unicodedata.normalize('NFKC', text).casefold()
    text = ARABIC_MARKS.sub('', text).translate(str.maketrans('أإآٱى', 'ااااي'))
    # Ignore invisible joiners/direction controls embedded within words.
    text = text.translate({ord(c): None for c in '\u200b\u200c\u200d\u200e\u200f\u2060\ufeff'})
    # Treat English possessives and contractions consistently at index/query time.
    text = re.sub(r"(?<=\w)['’]s\b", '', text)
    return re.sub(r"(?<=\w)['’](?=\w)", '', text)


def tokens(text):
    return [word for word in WORDS.findall(normalize(text)) if word not in STOP and len(word) > 1]
