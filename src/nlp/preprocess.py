"""Reusable NLP preprocessing pipeline built on spaCy and NLTK.

Pipeline (in order):

1. Lowercasing
2. Technical-term protection (``c++`` → ``cplusplus``, ``node.js`` → ``nodejs``)
3. Tokenization (spaCy tokenizer; NLTK ``word_tokenize`` fallback)
4. Punctuation / number removal
5. Stopword removal (NLTK English list + resume/JD domain words)
6. Lemmatization (spaCy; NLTK WordNet fallback)
7. Whitespace normalization

The module degrades gracefully: if the spaCy model or NLTK corpora are not
installed it falls back to the next-best option and logs a warning instead of
crashing the application.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Iterable

from src.utils.logger import get_logger
from src.utils.text_utils import normalize_whitespace

logger = get_logger(__name__)

SPACY_MODEL = "en_core_web_sm"

#: Technical terms whose punctuation carries meaning. Applied before tokenizing.
TECH_TERM_MAP: dict[str, str] = {
    "c++": "cplusplus",
    "c#": "csharp",
    "f#": "fsharp",
    ".net": "dotnet",
    "asp.net": "aspdotnet",
    "ci/cd": "cicd",
    "ci / cd": "cicd",
    "a/b": "ab",
    "tcp/ip": "tcpip",
    "pl/sql": "plsql",
    "t-sql": "tsql",
    "scikit-learn": "scikitlearn",
    "sci-kit learn": "scikitlearn",
}
_TECH_TERM_RE = re.compile(
    "|".join(re.escape(k) for k in sorted(TECH_TERM_MAP, key=len, reverse=True))
)
#: ``node.js`` / ``react.js`` / ``vue.js`` → ``nodejs`` / ``reactjs`` / ``vuejs``.
_DOT_JS_RE = re.compile(r"\b([a-z]+)\.js\b")

#: Domain words common to every resume / job posting that carry no signal.
DOMAIN_STOPWORDS: frozenset[str] = frozenset({
    "etc", "eg", "ie", "e.g", "i.e", "role", "candidate", "candidates",
    "company", "including", "include", "within", "across", "also", "well",
    "must", "will", "able", "ability", "responsibility", "responsibilities",
    "requirement", "requirements", "qualification", "qualifications",
    "position", "job", "description", "looking", "seeking", "join", "team",
    "us", "we", "our", "plus", "preferred", "year", "years", "month", "months",
    "experience", "experienced", "skill", "skills", "strong", "knowledge",
    "familiarity", "proficiency", "proficient", "excellent", "good", "work",
})

#: Words that lemmatizers commonly mangle (``data`` → ``datum``, ``aws`` → ``aw``).
DEFAULT_PROTECTED_TERMS: frozenset[str] = frozenset({
    "data", "aws", "pandas", "kubernetes", "analytics", "jenkins", "ios",
    "sas", "postgres", "redis", "keras", "devops", "mlops", "nodejs", "less",
    "sass", "series", "news", "physics", "mathematics", "statistics", "graphics",
})

_FALLBACK_STOPWORDS: frozenset[str] = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "for",
    "from", "has", "have", "he", "her", "his", "i", "in", "is", "it", "its",
    "me", "my", "of", "on", "or", "our", "she", "so", "that", "the", "their",
    "them", "they", "this", "to", "was", "we", "were", "what", "when", "which",
    "who", "will", "with", "you", "your",
})


@lru_cache(maxsize=1)
def load_stopwords() -> frozenset[str]:
    """Return NLTK's English stopwords (falls back to spaCy, then a built-in list)."""
    try:
        from nltk.corpus import stopwords

        return frozenset(stopwords.words("english"))
    except LookupError:
        logger.warning("NLTK stopwords missing; run `python scripts/setup_nlp.py`")
    except ImportError:
        logger.warning("NLTK is not installed")
    try:
        from spacy.lang.en.stop_words import STOP_WORDS

        return frozenset(STOP_WORDS)
    except ImportError:
        return _FALLBACK_STOPWORDS


@lru_cache(maxsize=1)
def load_spacy_pipeline():  # -> spacy.language.Language | None
    """Load the spaCy English model with only the components needed for lemmas.

    Returns:
        The loaded pipeline, a blank English tokenizer if the model is missing,
        or ``None`` if spaCy itself is not installed.
    """
    try:
        import spacy
    except ImportError:
        logger.warning("spaCy is not installed; using NLTK tokenization")
        return None
    try:
        return spacy.load(SPACY_MODEL, disable=["parser", "ner"])
    except OSError:
        logger.warning(
            "spaCy model '%s' not found; lemmatization will use NLTK. "
            "Install with `python -m spacy download %s`", SPACY_MODEL, SPACY_MODEL,
        )
        return spacy.blank("en")


@lru_cache(maxsize=1)
def _load_wordnet_lemmatizer() -> Callable[..., str] | None:
    """Return NLTK's WordNet lemmatize function, or ``None`` if unavailable."""
    try:
        from nltk.stem import WordNetLemmatizer

        lemmatizer = WordNetLemmatizer()
        lemmatizer.lemmatize("tests")  # forces corpus loading
        return lemmatizer.lemmatize
    except (LookupError, ImportError):
        return None


@dataclass
class TextPreprocessor:
    """Configurable, reusable text-cleaning pipeline.

    Attributes:
        remove_stopwords: Drop NLTK/domain stopwords.
        lemmatize: Reduce tokens to their lemma.
        protected_terms: Tokens that must never be lemmatized (e.g. skill names).
        extra_stopwords: Additional stopwords to drop.
        min_token_length: Discard tokens shorter than this.

    Example:
        >>> TextPreprocessor().preprocess("Built ML pipelines using Python & C++!")
        'build ml pipeline use python cplusplus'
    """

    remove_stopwords: bool = True
    lemmatize: bool = True
    protected_terms: frozenset[str] = DEFAULT_PROTECTED_TERMS
    extra_stopwords: frozenset[str] = DOMAIN_STOPWORDS
    min_token_length: int = 1
    _stopwords: frozenset[str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        """Resolve the final stopword set once."""
        self._stopwords = load_stopwords() | self.extra_stopwords
        self.protected_terms = frozenset(self.protected_terms)

    # ------------------------------------------------------------------ steps
    @staticmethod
    def lowercase(text: str) -> str:
        """Step 1 – lowercase the text."""
        return text.lower()

    @staticmethod
    def protect_tech_terms(text: str) -> str:
        """Step 2 – rewrite punctuation-bearing tech terms into single tokens."""
        text = _TECH_TERM_RE.sub(lambda m: f" {TECH_TERM_MAP[m.group(0)]} ", text)
        return _DOT_JS_RE.sub(r"\1js", text)

    def tokenize(self, text: str) -> list[str]:
        """Step 3 – split text into tokens (spaCy, falling back to NLTK/regex)."""
        nlp = load_spacy_pipeline()
        if nlp is not None:
            return [token.text for token in nlp.make_doc(text)]
        try:
            from nltk.tokenize import word_tokenize

            return word_tokenize(text)
        except LookupError:
            return re.findall(r"\w+|[^\w\s]", text)

    def clean_token(self, token: str) -> str | None:
        """Step 4 – return the token without punctuation, or ``None`` to drop it.

        Punctuation, symbols, pure numbers and too-short tokens are dropped.
        """
        token = token.strip("-_'.")
        if not token or token.isdigit() or not re.fullmatch(r"[a-z0-9]+", token):
            return None
        return token if len(token) >= self.min_token_length else None

    def remove_punctuation(self, tokens: Iterable[str]) -> list[str]:
        """Step 4 – drop punctuation, symbols and pure numbers from a token list."""
        return [clean for token in tokens if (clean := self.clean_token(token))]

    def filter_stopwords(self, tokens: Iterable[str]) -> list[str]:
        """Step 5 – remove stopwords."""
        return [t for t in tokens if t not in self._stopwords]

    def tokens_with_lemmas(self, text: str) -> list[tuple[str, str]]:
        """Steps 3 + 6 – tokenize and lemmatize *in sentence context*.

        Lemmatizing before stopword removal lets spaCy's tagger see full
        sentences, which gives far better part-of-speech tags (and therefore
        lemmas) than tagging an already-filtered bag of words.

        Returns:
            ``(token, lemma)`` pairs; lemma equals token when lemmatization is off.
        """
        nlp = load_spacy_pipeline()
        if self.lemmatize and nlp is not None and "lemmatizer" in nlp.pipe_names:
            return [(tok.text, tok.lemma_.lower() or tok.text) for tok in nlp(text)]
        tokens = self.tokenize(text)
        wordnet = _load_wordnet_lemmatizer() if self.lemmatize else None
        return [(tok, wordnet(tok) if wordnet else tok) for tok in tokens]

    @staticmethod
    def consistent_lemma(token: str, contextual_lemma: str) -> str:
        """Make inflected forms normalise identically regardless of context.

        spaCy's lemma depends on the part-of-speech tag, which is unreliable in
        resume fragments ("ML models; studied statistics" can be tagged as
        proper nouns, and "Python analyses" as a verb). For the two most common
        inflections the WordNet form is used instead, so the result no longer
        depends on the surrounding words:

        * plural ``-s`` words → WordNet noun lemma (``analyses`` → ``analysis``)
        * past-tense ``-ed`` words → WordNet verb lemma (``studied`` → ``study``)

        Anything else (and every protected identifier, handled by the caller)
        keeps the contextual lemma. If WordNet is unavailable, the contextual
        lemma is returned unchanged.
        """
        wordnet = _load_wordnet_lemmatizer()
        if wordnet is None or len(token) <= 3 or not token.isalpha():
            return contextual_lemma
        if token.endswith("s") and not token.endswith("ss"):
            noun = wordnet(token, "n")
            if noun != token:
                return noun
        elif token.endswith("ed"):
            verb = wordnet(token, "v")
            if verb != token:
                return verb
        return contextual_lemma

    # --------------------------------------------------------------- pipeline
    def tokens(self, text: str) -> list[str]:
        """Run the full pipeline and return the final token list."""
        if not text or not text.strip():
            return []
        text = self.protect_tech_terms(self.lowercase(text))
        result: list[str] = []
        for raw, lemma in self.tokens_with_lemmas(text):
            token = self.clean_token(raw)
            if token is None or (self.remove_stopwords and token in self._stopwords):
                continue
            if self.lemmatize and token not in self.protected_terms:
                token = self.consistent_lemma(token, self.clean_token(lemma) or token)
                # Lemmas such as "be" or "have" can re-introduce stopwords.
                if self.remove_stopwords and token in self._stopwords:
                    continue
            result.append(token)
        return result

    def preprocess(self, text: str) -> str:
        """Run the full pipeline and return a whitespace-normalised string (step 7)."""
        return normalize_whitespace(" ".join(self.tokens(text)))

    def preprocess_many(self, texts: Iterable[str]) -> list[str]:
        """Preprocess several documents."""
        return [self.preprocess(text) for text in texts]


def preprocess_text(text: str) -> str:
    """Convenience wrapper using the default :class:`TextPreprocessor`."""
    return TextPreprocessor().preprocess(text)
