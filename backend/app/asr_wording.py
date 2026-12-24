"""Bounded ASR wording checks, independent of claim-level evidence."""
from __future__ import annotations

from collections import defaultdict
import re

from .markdown_structure import structural_lines

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*")
ASR_SOURCES = {"faster-whisper", "whisper", "whisper.cpp", "local-asr", "openai-whisper",
               "openai-asr", "openai-compatible-asr", "groq-asr"}
_RESERVED = set((
    "no none never not neither nor without except must may might always only more less higher lower "
    "first last all every true false safe unsafe right wrong above below before after up down negative positive "
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand "
    "million billion trillion half quarter double triple percent"
).split())
_DIRECTION = re.compile(r"^(?:increas|decreas|includ|exclud|permit|prohibit|open|clos|absen|presen|fail|pass|"
                        r"accept|reject|succeed|approv|deni|allow|ban|delet|retain|high|low|increase|reduce|less|greater)")


def _phrases(text: str):
    """Never join text across notes, code samples, quotations or full stops."""
    for line, prose in structural_lines(text.splitlines()):
        if not prose or line.lstrip().startswith(("#", ">", "|")):
            continue
        line = re.sub(r"\*\*([a-zA-Z]{1,28})\*\*", r"\1", line)
        for run in re.split(r"[^A-Za-z0-9_+'’ ,\t-]+", line):
            tokens = _WORD.findall(run)
            if tokens:
                yield tokens


def _spoken_lines(transcript):
    if not transcript.segments:
        yield from _phrases(transcript.full_text)
        return
    group, last = [], None
    for row in transcript.segments:
        if last is not None and (row.start < last or row.start - last > 1 or len(group) >= 32):
            yield from _phrases(" ".join(group))
            group.clear()
        group.append(row.text)
        last = row.end
    if group:
        yield from _phrases(" ".join(group))


def _near_word(left: str, right: str) -> bool:
    if not (left.islower() and right.islower() and left.isalpha() and right.isalpha()):
        return False
    if min(len(left), len(right)) < 4 or max(len(left), len(right)) > 28 or len(left) != len(right):
        return False
    if any(w in _RESERVED or _DIRECTION.match(w) for w in (left, right)):
        return False
    if left[0] != right[0] or left[-1] != right[-1]:
        return False
    # Allow only one or two aligned vowel or liquid/nasal differences.
    # Similarity alone would accept unrelated words and changes of polarity.
    changes = [(a, b) for a, b in zip(left, right) if a != b]
    return 1 <= len(changes) <= 2 and all(
        any(a in group and b in group for group in ("aeiou", "rl", "mn")) for a, b in changes
    )


def asr_variants(note: str, transcript, unsupported: set[str]) -> set[str]:
    """Skip an unnecessary rewrite only if *every* use is anchored in speech.

    Keep the original recognition and independent review status of the changed
    wording. A spelling difference never becomes a directly supported quote.
    """
    if not unsupported or transcript.source not in ASR_SOURCES or len(unsupported) > 40:
        return set()
    candidates = {w for w in unsupported if 4 <= len(w) <= 28 and w.isascii() and w.isalpha()}
    if not candidates:
        return set()
    uses = defaultdict(list)
    for words in _phrases(note):
        for i, word in enumerate(words):
            if word in candidates:
                uses[word].append((tuple(w.lower() for w in words[max(0, i-5):i]),
                                   tuple(w.lower() for w in words[i+1:i+6])))
    # A name, code sample, or second unanchored occurrence keeps the check.
    counts = defaultdict(int)
    for word in _WORD.findall(note):
        if word.lower() in candidates:
            counts[word.lower()] += 1
    needed = {w: contexts for w, contexts in uses.items() if len(contexts) == counts[w] and len(contexts) <= 40}
    lookup = defaultdict(set)
    for word, contexts in needed.items():
        for left, right in contexts:
            if len(left) >= 2:
                lookup["left", left[-2:]].add(word)
            if len(right) >= 2:
                lookup["right", right[:2]].add(word)
    if not lookup:
        return set()
    for words in _spoken_lines(transcript):
        lower = [w.lower() for w in words]
        for i, actual in enumerate(words):
            options = lookup.get(("left", tuple(lower[max(0, i-2):i])), set()) | lookup.get(("right", tuple(lower[i+1:i+3])), set())
            for word in options:
                if not needed[word] or not _near_word(word, actual):
                    continue
                for left, right in needed[word][:]:
                    before = after = 0
                    for a, b in zip(reversed(left), reversed(lower[max(0, i-5):i])):
                        if a != b:
                            break
                        before += 1
                    for a, b in zip(right, lower[i+1:i+6]):
                        if a != b:
                            break
                        after += 1
                    aligned = before and after and before + after >= 5
                    edge = (not left and after == 5) or (not right and before == 5)
                    if aligned or edge:
                        needed[word].remove((left, right))
    return {word for word, missing in needed.items() if not missing}


# Compare explicit English numeric facts and near-verbatim negation changes
# without judging paraphrases, grammatical tense or general semantic truth.
_COUNT = re.compile(r"(?<![\w.:])([0-9]{1,9}(?:\.[0-9]{1,6})?)\s{0,5}(percent|examples?|samples?|trials?|participants?)\b"
                    r"|\b(trial|example|sample)\s{1,5}([0-9]{1,9})\b", re.I)


def _counts(text: str) -> set[tuple[str, str]]:
    pairs = set()
    for match in _COUNT.finditer(text):
        value, noun, index, number = match.groups()
        if value is not None:
            pairs.add((noun.lower().rstrip("s"), value))
        else:
            pairs.add((index.lower() + "-index", number))
    return pairs


def spoken_text(text: str) -> str:
    text = text.replace("’", "'")
    text = re.sub(r"\b(?:can't|cannot)\b", "can not", text, flags=re.I)
    text = re.sub(r"\bwon't\b", "will not", text, flags=re.I)
    return re.sub(r"n\x27t\b", " not", text, flags=re.I)


def _statements(text: str):
    # Match the whole uninterrupted phrase. Ambiguous or short fragments do
    # not supply enough context to infer whether a speaker negated a claim.
    for words in _phrases(spoken_text(text.casefold())):
        if 5 <= len(words) <= 60:
            yield tuple(w for w in words if w != "not"), "not" in words


def speech_conflicts(note: str, transcript) -> list[str]:
    if transcript.source not in ASR_SOURCES:
        return []
    original = transcript.full_text
    issues = []
    requested = _counts(note)
    if requested:
        have = _counts(original)
        known = {noun for noun, _ in have}
        if any(k in known and (k, v) not in have for k, v in requested):
            issues.append("unsupported_quantity:spoken_count")
    if not re.search(r"(?i)\b(?:not|cannot)\b|n['’]t\b", note + "\n" + original):
        return issues
    requested_statements = set(_statements(note))
    if requested_statements:
        known = {words for words, _ in requested_statements}
        supported = {(words, neg) for words, neg in _statements(original) if words in known}
        if any((words, not neg) in supported and (words, neg) not in supported for words, neg in requested_statements):
            issues.append("spoken_negation_changed")
    return issues
