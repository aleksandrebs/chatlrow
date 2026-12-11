"""
title: Grammalecte Precheck
description: Runs Grammalecte before Gemma for French correction. Skips simple greetings/chat, uses Grammalecte spelling suggestions as the source of truth for accents/orthography, adds high-confidence learner rules, uses chat history for continuity, skips typography noise, and forces hint-first tutoring from the issue list.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from grammalecte import GrammarChecker
from pydantic import BaseModel

checker = GrammarChecker("fr")
spell_checker = checker.getSpellChecker()
WORD_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ''’]+", re.UNICODE)

# words that usually mean the student wants a correction
TRIGGERS = (
    "correct", "corrige", "corrigé", "corriger", "corrigez",
    "grammar", "grammaire", "faute", "fautes",
    "vérifie", "verifier", "vérifier", "vérifiez",
    "check my", "check this", "fix this",
    "spelling", "orthographe", "ponctuation",
)

# if they're just asking "why", don't force a full grammar pass
SKIP_META = (
    "explain in english", "in english please", "in english",
    "why is", "pourquoi",
    "what did you correct", "qu'as-tu corrigé",
    "explain your", "explique",
)

# oral exam simulation — correct gently, but keep examiner mode
ORAL_EXAM_MARKERS = (
    "[chatlrow-skill: fr1200-oral-exam]",
    "[oral continue",
    "je suis votre examinateur",
    "examinateur pour l'oral",
    "partie 1 : entretien",
    "partie 1: entretien",
    "entretien dirigé",
)
ORAL_STUDENT_ANSWER_RE = re.compile(
    r"Student's latest spoken answer / turn:\s*\"\"\"(.*?)\"\"\"",
    re.DOTALL | re.IGNORECASE,
)

# short English chat that is not a French rewrite attempt
ASCII_CHAT = {
    "yes", "no", "ok", "okay", "thanks", "thank", "thank you",
    "hi", "hello", "bye", "please", "help", "what", "why", "how",
    "sure", "cool", "nice", "good", "bad", "idk",
}

# greetings / formulaic chat — do NOT force the correction packet
SIMPLE_CHAT = {
    "bonjour", "bonsoir", "salut", "coucou", "hey", "hello",
    "merci", "merci beaucoup", "de rien", "je t'en prie", "je vous en prie",
    "oui", "non", "ouais", "ok", "okay", "d'accord", "dac", "bien",
    "ça va", "ca va", "comment ça va", "comment ca va", "ça va bien", "ca va bien",
    "au revoir", "à bientôt", "a bientot", "à plus", "a plus",
    "bonne journée", "bonne journee", "bonne soirée", "bonne soiree",
    "bonne nuit", "à demain", "a demain",
    "s'il vous plaît", "s'il te plaît", "sil vous plait", "sil te plait",
    "pardon", "excusez-moi", "excuse moi", "désolé", "desole", "désolée", "desolee",
    "je ne sais pas", "je sais pas",
}
SIMPLE_CHAT_STRIP = re.compile(r"[^\wàâäéèêëïîôùûüçœ'’\s-]+", re.IGNORECASE)

# grammalecte gets noisy with publishing-style stuff
SKIP_TYPES = {"nbsp", "apos"}
SKIP_MESSAGE_SNIPPETS = (
    "espace insécable", "espaces insécables", "non-breaking space",
    "apostrophe", "apostrophes", "typograph",
)

# phone keyboards love weird apostrophes — just treat them as '
APOSTROPHE_TRANS = str.maketrans({
    "‘": "'", "’": "'", "ʼ": "'", "´": "'", "`": "'", "′": "'",
    "\u2018": "'", "\u2019": "'", "\u02BC": "'",
    "\u00B4": "'", "\u0060": "'", "\u2032": "'",
})

# "Corrige: ..." / "Please correct - ..."
PREFIX_RE = re.compile(
    r"""^(?:
        (?:please\s+)?(?:can\s+you\s+)?(?:could\s+you\s+)?
        (?:correct|check|fix|verify|proofread|
           corrige(?:r|z)?|vérifie(?:r|z)?|relis(?:ez)?)
        (?:\s+(?:this|the\s+following|my\s+text|mon\s+texte|ce\s+texte|ça|cela))?
        \s*[:\-–—]\s*
    )""",
    re.IGNORECASE | re.VERBOSE,
)
QUOTE_RE = re.compile(r"^[\"'«]\s*(.*?)\s*[\"'»]$", re.DOTALL)
INSTRUCTION_RE = re.compile(
    r"^(?:correct|check|fix|verify|corrige(?:r|z)?|vérifie(?:r|z)?)\b",
    re.IGNORECASE,
)
FRENCH_WRAPPER_RE = re.compile(
    r"(?:this french|ce texte|mon texte)\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

# shared subject + être forms (age / j'ai faim type mistakes)
ETRE_FORMS = (
    r"(?:je\s+suis|tu\s+es|il\s+est|elle\s+est|on\s+est|"
    r"nous\s+sommes|vous\s+êtes|ils\s+sont|elles\s+sont)"
)

AGE_ETRE_RE = re.compile(
    rf"\b(?P<span>{ETRE_FORMS}\s+\d{{1,3}}\s+ans)\b",
    re.IGNORECASE,
)
AGE_HINT = {
    "je suis": "j'ai … ans",
    "tu es": "tu as … ans",
    "il est": "il a … ans",
    "elle est": "elle a … ans",
    "on est": "on a … ans",
    "nous sommes": "nous avons … ans",
    "vous êtes": "vous avez … ans",
    "ils sont": "ils ont … ans",
    "elles sont": "elles ont … ans",
}

# classic beginner mixups: je suis faim, etc.
AVOIR_NOUNS = (
    "faim", "soif", "froid", "chaud", "peur", "sommeil",
    "honte", "raison", "tort", "besoin", "envie", "mal",
)
ETRE_AVOIR_NOUN_RE = re.compile(
    rf"\b(?P<span>{ETRE_FORMS}\s+(?:{'|'.join(AVOIR_NOUNS)}))\b",
    re.IGNORECASE,
)
AVOIR_HINT = {
    "je suis": "j'ai …",
    "tu es": "tu as …",
    "il est": "il a …",
    "elle est": "elle a …",
    "on est": "on a …",
    "nous sommes": "nous avons …",
    "vous êtes": "vous avez …",
    "ils sont": "ils ont …",
    "elles sont": "elles ont …",
}

BEAUCOUP_DES_RE = re.compile(r"\b(?P<span>beaucoup\s+des)\b(?=\s+\w)", re.IGNORECASE)
MISSING_SPACE_ANS_RE = re.compile(r"\b(?P<span>\d{1,3}ans)\b", re.IGNORECASE)

SUBJECTS = r"je|tu|il|elle|on|nous|vous|ils|elles"

# "Tu as m'a donné" instead of "Tu m'as donné"
SPLIT_CLITIC_AVOIR_RE = re.compile(
    rf"\b(?P<span>"
    rf"(?P<subj>{SUBJECTS})\s+"
    rf"(?:ai|as|a|avons|avez|ont)\s+"
    rf"(?:m|t|l)['']a(?:s)?"
    rf")\b",
    re.IGNORECASE,
)

# "tu m'a donné" — with tu it should be m'as
TU_MA_RE = re.compile(r"\b(?P<span>tu\s+m['']a)\b(?=\s+\S)", re.IGNORECASE)

# subject + word + clitic+avoir in the wrong place
# e.g. "tu donnes m'as", "il donne m'a", "elle offre l'a"
# allow negation: "tu ne m'as …"
MISPLACED_CLITIC_AVOIR_RE = re.compile(
    rf"\b(?P<span>"
    rf"(?P<subj>{SUBJECTS})\s+"
    rf"(?!ne\b)(?P<mid>\S+)\s+"
    rf"(?P<clitic>(?:m|t|l)[''](?:ai|as|a))"
    rf")\b",
    re.IGNORECASE,
)

CLITIC_HINT = {
    "je": "je t'ai / je l'ai + past participle",
    "tu": "tu m'as + past participle",
    "il": "il m'a / il l'a + past participle",
    "elle": "elle m'a / elle l'a + past participle",
    "on": "on m'a / on l'a + past participle",
    "nous": "nous t'avons / nous l'avons + past participle",
    "vous": "vous m'avez / vous l'avez + past participle",
    "ils": "ils m'ont / ils l'ont + past participle",
    "elles": "elles m'ont / elles l'ont + past participle",
}

FRENCH_MARKERS = ("é", "è", "ê", "à", "ù", "ç", "ô", "î", "ï", "œ", "'", "’")
FRENCH_WORDS = {
    "je", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles",
    "suis", "es", "est", "sommes", "etes", "êtes", "sont",
    "ai", "as", "a", "avons", "avez", "ont", "ans",
    "bonjour", "salut", "merci", "oui", "non", "pas",
    "une", "des", "les", "mon", "ma", "mes",
    "avec", "dans", "pour", "mais", "très", "tres",
    "j'ai", "c'est",
}

# keep Gemma from inventing lessons / false praise
GLOBAL_HARD_RULES = """
GLOBAL HARD RULES:
- Goal: help the student UNDERSTAND the mistake. Never invent rules, spellings, or drills.
- Never say "ans" loses its -s. Ignore apostrophe style and non-breaking spaces.
- Do not turn clitic+avoir mistakes into an a vs à lesson.
- Do not rewrite the student's whole text for them as a full corrected paragraph.
- Never invent a new conjugation quiz or change the topic.
"""

RULE_HARD = """
HARD RULES FOR [chatlrow-rule] ITEMS (structural):
- These are definite structure errors. Teach the PRIMARY FOCUS first.
- Explain the rule briefly, give ONE clear correct pattern, then ask them to try that pattern again.
- Never invent the opposite grammar rule.
- For age: French uses avoir (j'ai 20 ans), never être (je suis 20 ans).
- For faim/soif/froid/...: use avoir, not être.
- For split/misplaced clitic + avoir: teach subject + clitic-on-avoir + past participle
  (example: Tu m'as donné …). Do NOT ask for present-tense conjugation of the main verb.
- Do NOT ask the student to replace a with à here.
"""

SPELLING_HARD = """
HARD RULES FOR MINOR ITEMS ([spelling] / small typos / accents):
- These are MINOR. Do NOT make the student retype the word or sentence as a drill.
- Tell them clearly what is wrong and show the TARGET form.
- Briefly explain the mistake (e.g. accent on which letter, missing letter, wrong letter).
- Use Grammalecte TARGET forms only. Do not invent another spelling.
- If several minor issues are listed, you may mention up to 3 briefly in one reply.
- Then invite them to continue the conversation (not "rewrite this word").
"""

GRAMMAR_HARD = """
HARD RULES FOR OTHER GRAMMAR ITEMS:
- Follow the TARGET / suggestions from the list. Do not invent a different fix.
- If it is only a small form like a past-participle accent (donne → donné), treat it as MINOR:
  explain + show the correct form; do NOT force a full rewrite drill.
- For bigger agreement/conjugation structure problems, explain briefly and ask for one retry.
"""


def _is_minor_issue_line(line: str) -> bool:
    """Accents, typos, small spelling — explain, don't drill rewrite."""
    if "[spelling]" in line:
        return True
    low = line.lower()
    if "[ppas]" in line and "target:" in low:
        return True
    return False


def _issue(tag: str, span: str, message: str, suggestion: str) -> str:
    return f'- [{tag}] "{span}" — {message} (suggestions: {suggestion})'


def _top_suggestions(values, limit: int = 5) -> list[str]:
    out: list[str] = []
    for item in values or []:
        if isinstance(item, (list, tuple)):
            for sub in item:
                s = str(sub).strip()
                if s and s not in out:
                    out.append(s)
        else:
            s = str(item).strip()
            if s and s not in out:
                out.append(s)
        if len(out) >= limit:
            break
    return out[:limit]


def _fmt_suggestions(values, limit: int = 5) -> str:
    tops = _top_suggestions(values, limit=limit)
    return ", ".join(tops) or "none"


def _hint_from_table(span: str, table: dict[str, str]) -> str:
    low = " ".join(span.lower().split())
    for key, hint in table.items():
        if low.startswith(key):
            return hint
    return "use avoir, not être"


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _accent_only_diff(wrong: str, right: str) -> bool:
    if not wrong or not right:
        return False
    return (
        _strip_accents(wrong).lower() == _strip_accents(right).lower()
        and wrong.lower() != right.lower()
    )


def _accent_change_note(wrong: str, right: str) -> str:
    """Explain accent placement by comparing letters — works for any word."""
    w = list(wrong)
    r = list(right)
    notes: list[str] = []
    for i, (a, b) in enumerate(zip(w, r)):
        if a != b:
            notes.append(f'letter {i + 1}: "{a}" → "{b}"')
    if len(w) != len(r):
        notes.append(f"length also differs ({len(w)} vs {len(r)})")
    if not notes:
        return f'use "{right}"'
    return f'accent/spelling differs from "{right}" ({"; ".join(notes[:3])})'


def _spans_overlap(a: str, b: str) -> bool:
    """True if one span string contains the other (case-insensitive)."""
    aa, bb = a.lower(), b.lower()
    return aa in bb or bb in aa


class Filter:
    class Valves(BaseModel):
        pass

    def __init__(self):
        self.valves = self.Valves()

    def _norm(self, text: str) -> str:
        return text.translate(APOSTROPHE_TRANS)

    def _looks_french(self, text: str) -> bool:
        low = text.lower()
        if any(ch in low for ch in FRENCH_MARKERS):
            return True
        words = re.findall(r"[a-zàâäéèêëïîôùûüç'’]+", low)
        return sum(1 for w in words if w in FRENCH_WORDS) >= 2

    def _simple_key(self, text: str) -> str:
        """Normalize greetings for lookup: lower, fix apostrophes, drop punctuation."""
        t = self._norm(text).lower().strip()
        t = SIMPLE_CHAT_STRIP.sub(" ", t)
        return " ".join(t.split())

    def _is_simple_chat(self, text: str) -> bool:
        """True for bonjour / merci / ça va / etc. — leave Gemma to chat normally."""
        key = self._simple_key(text)
        if not key:
            return False
        if key in SIMPLE_CHAT or key in ASCII_CHAT:
            return True
        # single token that is itself a simple greeting word
        parts = key.split()
        return len(parts) == 1 and parts[0] in SIMPLE_CHAT

    def _is_short_retry(self, text: str) -> bool:
        """Students often resend one corrected word (reponse, m'as, …)."""
        if self._is_simple_chat(text):
            return False
        words = text.split()
        if not (1 <= len(words) <= 4):
            return False
        low = text.lower().strip()
        if any(x in low for x in SKIP_META):
            return False
        if low in ASCII_CHAT:
            return False
        if all(w.lower().strip(".,!?") in ASCII_CHAT for w in words):
            return False
        return True

    def _has_clitic_rule(self, text: str) -> bool:
        return bool(
            SPLIT_CLITIC_AVOIR_RE.search(text)
            or TU_MA_RE.search(text)
            or MISPLACED_CLITIC_AVOIR_RE.search(text)
        )

    def _has_known_mistake(self, text: str) -> bool:
        return bool(
            AGE_ETRE_RE.search(text)
            or ETRE_AVOIR_NOUN_RE.search(text)
            or BEAUCOUP_DES_RE.search(text)
            or MISSING_SPACE_ANS_RE.search(text)
            or self._has_clitic_rule(text)
        )

    def _tokens_spell_ok(self, french: str) -> bool:
        """Fast path: True if every alphabetic token is in the dictionary."""
        for tok in WORD_TOKEN_RE.findall(french):
            if tok in {"'", "’", "`", "´"}:
                continue
            if not (spell_checker.isValid(tok) or spell_checker.isValid(tok.lower())):
                return False
        return True

    def _spell_suggestions(self, word: str) -> list[str]:
        """Fetch suggestions only for words that need them (avoids slow bSpellSugg)."""
        try:
            raw = list(spell_checker.suggest(word))
        except Exception:
            return []
        return _top_suggestions(raw, limit=5)

    def _collect_issues(self, french: str) -> list[str]:
        french = self._norm(french)
        rule_pairs = self._rule_issues(french)
        rule_spans = [span for span, _ in rule_pairs]
        rule_lines = [line for _, line in rule_pairs]

        # short clean text with no learner-rule hit → skip Grammalecte entirely
        if len(french.split()) <= 4 and not rule_lines and self._tokens_spell_ok(french):
            return []

        spelling_issues, grammar_issues = self._grammalecte_issues(french, rule_spans)
        return rule_lines + spelling_issues + grammar_issues

    def _needs_check(self, text: str) -> bool:
        text = self._norm(text)
        low = text.lower().strip()
        if not low:
            return False

        # always catch high-confidence learner mistakes
        if self._has_known_mistake(text):
            return True

        # greetings / tiny chat — do not start a correction lesson
        if self._is_simple_chat(text):
            return False

        if self._is_short_retry(text):
            return True

        if any(x in low for x in SKIP_META) and not any(t in low for t in TRIGGERS):
            return False

        if any(t in low for t in TRIGGERS):
            return True

        words = text.split()
        # need a bit more than "bonjour ça va" before auto-checking
        if self._looks_french(text) and len(words) >= 5:
            return True
        return len(words) >= 12 and self._looks_french(text)

    def _extract_french(self, text: str) -> str:
        original = self._norm(text).strip()
        french = PREFIX_RE.sub("", original).strip()

        if INSTRUCTION_RE.match(french):
            for sep in (":", " - ", " – ", " — "):
                if sep in french:
                    right = french.split(sep, 1)[1].strip()
                    if right:
                        french = right
                        break

        wrapped = FRENCH_WRAPPER_RE.search(french)
        if wrapped:
            french = wrapped.group(1).strip()

        quoted = QUOTE_RE.match(french)
        if quoted:
            french = quoted.group(1).strip()

        return french or original

    def _rule_issues(self, french: str) -> list[tuple[str, str]]:
        """Return list of (span, formatted issue line)."""
        issues: list[tuple[str, str]] = []
        seen: set[str] = set()

        def add(span: str, message: str, suggestion: str) -> None:
            key = f"{span.lower()}:{message}"
            if key in seen:
                return
            seen.add(key)
            issues.append((span, _issue("chatlrow-rule", span, message, suggestion)))

        for m in AGE_ETRE_RE.finditer(french):
            span = m.group("span")
            add(span, "Age uses avoir, not être", _hint_from_table(span, AGE_HINT))

        for m in ETRE_AVOIR_NOUN_RE.finditer(french):
            span = m.group("span")
            add(
                span,
                "This expression uses avoir, not être",
                _hint_from_table(span, AVOIR_HINT),
            )

        for m in BEAUCOUP_DES_RE.finditer(french):
            add(
                m.group("span"),
                "Use beaucoup de + noun, not beaucoup des",
                "beaucoup de",
            )

        for m in MISSING_SPACE_ANS_RE.finditer(french):
            span = m.group("span")
            num = re.match(r"(\d{1,3})", span, flags=re.IGNORECASE).group(1)
            add(
                span,
                "Put a normal space between the number and ans",
                f"{num} ans",
            )

        for m in SPLIT_CLITIC_AVOIR_RE.finditer(french):
            span = m.group("span")
            subj = (m.group("subj") or "").lower()
            hint = CLITIC_HINT.get(subj, "put the object pronoun on avoir + past participle")
            add(
                span,
                "Object pronoun goes on the auxiliary + past participle",
                hint,
            )

        already_clitic = any("Object pronoun goes on the auxiliary" in line for _, line in issues)
        if not already_clitic:
            for m in TU_MA_RE.finditer(french):
                add(
                    m.group("span"),
                    "With tu, use m'as (not m'a) before a past participle",
                    "tu m'as + past participle",
                )

        if not already_clitic and not any("m'as (not m'a)" in line for _, line in issues):
            for m in MISPLACED_CLITIC_AVOIR_RE.finditer(french):
                mid = (m.group("mid") or "").lower()
                if mid in {"m'as", "m'a", "t'as", "t'a", "l'a", "l'ai"}:
                    continue
                subj = (m.group("subj") or "").lower()
                hint = CLITIC_HINT.get(
                    subj,
                    "subject + clitic-on-avoir + past participle",
                )
                add(
                    m.group("span"),
                    "Misplaced clitic + avoir: put the clitic on avoir, "
                    "then a past participle (not after another verb)",
                    hint,
                )

        return issues

    def _skip_grammar_msg(
        self,
        err_type: str,
        message: str,
        french: str,
        span: str,
        start: int,
        rule_spans: list[str],
    ) -> bool:
        msg = message.lower()
        err_type = (err_type or "").lower()
        if err_type in SKIP_TYPES:
            return True
        if any(s in msg for s in SKIP_MESSAGE_SNIPPETS):
            return True
        if "apostroph" in err_type or "apostroph" in msg:
            return True

        # drop grammar that overlaps a high-confidence rule span
        for rs in rule_spans:
            if span and _spans_overlap(span, rs):
                return True

        # a/à after a clitic apostrophe (m'a, t'a, l'a…) is almost always noise
        span_l = (span or "").lower()
        if span_l in {"a", "à"} and start > 0 and french[start - 1] in {"'", "’"}:
            return True

        # clitic + avoir lessons: ignore a/à and present-tense side quests
        if self._has_clitic_rule(french):
            if "préposition" in msg or re.search(r"\bà\b", msg) or "accent grave" in msg:
                return True
            if err_type in {"conj"} or "conjugaison" in msg:
                return True
        return False

    def _format_spelling(self, value: str, suggestions) -> str:
        tops = _top_suggestions(suggestions, limit=5)
        first = tops[0] if tops else ""
        rest = ", ".join(tops[1:]) if len(tops) > 1 else ""

        if first and _accent_only_diff(value, first):
            note = _accent_change_note(value, first)
            msg = (
                f"Accent/spelling error. TARGET (use this exact form): {first}. "
                f"{note}."
            )
        elif first:
            msg = f"Spelling error. TARGET (use this exact form): {first}."
        else:
            msg = "Possible spelling mistake."

        if rest:
            msg += f" Other suggestions: {rest}."
        else:
            msg += f" (suggestions: {_fmt_suggestions(suggestions)})."

        return f'- [spelling] "{value}" — {msg}'

    def _format_grammar(self, err_type: str, span: str, message: str, suggestions) -> str:
        tops = _top_suggestions(suggestions, limit=5)
        first = tops[0] if tops else ""
        if first:
            msg = f"{message} TARGET: {first}."
            if len(tops) > 1:
                msg += f" Other suggestions: {', '.join(tops[1:])}."
        else:
            msg = f"{message} (suggestions: none)."
        return f'- [{err_type}] "{span}" — {msg}'

    def _grammalecte_issues(
        self, french: str, rule_spans: list[str]
    ) -> tuple[list[str], list[str]]:
        spelling: list[str] = []
        grammar: list[str] = []
        seen_spell: set[str] = set()

        for paragraph in french.splitlines() or [french]:
            if not paragraph.strip():
                continue

            # bSpellSugg=True is ~20x slower; suggest only for flagged words
            grammar_errors, spelling_errors = checker.getParagraphErrors(
                paragraph, bSpellSugg=False
            )

            for err in spelling_errors:
                value = err.get("sValue", "") or ""
                if value in {"'", "’", "`", "´"}:
                    continue
                key = value.lower()
                if key in seen_spell:
                    continue
                seen_spell.add(key)
                sugg = err.get("aSuggestions") or self._spell_suggestions(value)
                spelling.append(self._format_spelling(value, sugg))

            for err in grammar_errors:
                err_type = (err.get("sType", "grammar") or "grammar").lower()
                message = err.get("sMessage", "") or ""
                start, end = err["nStart"], err["nEnd"]
                span = paragraph[start:end]
                if self._skip_grammar_msg(
                    err_type, message, french, span, start, rule_spans
                ):
                    continue
                grammar.append(
                    self._format_grammar(
                        err.get("sType", "grammar"),
                        span,
                        message,
                        err.get("aSuggestions"),
                    )
                )

        # keep grammar list short so Gemma is not distracted
        return spelling, grammar[:6]

    def _oral_exam_active(self, messages: list, current_index: int) -> bool:
        """True when FR1200 oral simulation is running in this chat."""
        for msg in messages[: current_index + 1]:
            text = self._message_text(msg.get("content", "")).lower()
            if any(m in text for m in ORAL_EXAM_MARKERS):
                return True
        return False

    def _extract_oral_student_answer(self, content: str) -> str:
        """Pull the real student utterance out of an oral continue/start packet."""
        m = ORAL_STUDENT_ANSWER_RE.search(content)
        if m:
            return self._norm(m.group(1).strip())
        # start packet uses Student request: """..."""
        m2 = re.search(
            r'Student request:\s*"""(.*?)"""', content, re.DOTALL | re.IGNORECASE
        )
        if m2:
            return self._norm(m2.group(1).strip())
        return self._extract_french(content)

    def _oral_notes_block(self, french: str, issues: list[str]) -> str:
        """Attach corrections without replacing the oral examiner packet."""
        if not issues:
            return ""

        has_rules = any("[chatlrow-rule]" in x for x in issues)
        minor_issues = [x for x in issues if _is_minor_issue_line(x)]
        structural = [
            x
            for x in issues
            if "[chatlrow-rule]" in x or not _is_minor_issue_line(x)
        ]
        listed = "\n".join(issues[:6])

        if has_rules or structural:
            mode = "STRUCTURAL"
            how = (
                "Briefly correct the PRIMARY structural mistake (show the correct "
                "pattern). Ask them to say that answer again once, THEN continue "
                "the oral with a NEW question (do not restart the exam)."
            )
        else:
            mode = "MINOR"
            how = (
                "Briefly note the TARGET spelling/accent form(s) so they understand, "
                "then continue the oral with a NEW question. Do NOT ask them to "
                "retype, and do NOT restart the exam."
            )

        return f"""

<<<ORAL_GRAMMAR_NOTES>>>
Student oral answer checked:
\"\"\"{french}\"\"\"

Detected issues (Grammalecte + Chat LROW rules):
{listed}

CORRECTION MODE DURING ORAL: {mode}
While STAYING the oral examiner:
1. Acknowledge their answer (use the meaning they intended).
2. {how}
3. NEVER repeat a question they already answered correctly in meaning.
4. Do NOT switch into full grammar-tutor / rewrite-drill mode.
5. Keep the response short (max ~4 sentences), French first.
<<<END_ORAL_GRAMMAR_NOTES>>>
"""

    def _recent_context(self, messages: list, current_index: int) -> str:
        """Previous student attempt + last tutor reply, for continuity."""
        prev_user = ""
        prev_assistant = ""

        for i in range(current_index - 1, -1, -1):
            role = messages[i].get("role")
            raw = self._message_text(messages[i].get("content", "")).strip()
            if not raw:
                continue
            # skip already-wrapped filter packets
            if raw.startswith("Student text:"):
                # pull the quoted student text back out if possible
                m = re.search(r'Student text:\s*"""(.*?)"""', raw, re.DOTALL)
                raw = m.group(1).strip() if m else raw
            if role == "assistant" and not prev_assistant:
                # keep short — only the tutoring hint, not a novel
                prev_assistant = " ".join(raw.split())[:120]
            elif role == "user" and not prev_user:
                # cheap checks only (avoid re-running full needs_check logic heavily)
                if self._looks_french(raw) or len(raw.split()) <= 8:
                    prev_user = self._extract_french(raw)
                if prev_user and prev_assistant:
                    break
                if prev_user and not prev_assistant:
                    continue
            if prev_user and prev_assistant:
                break

        if not prev_user and not prev_assistant:
            return ""

        parts = ["Recent context (stay on the same correction goal):"]
        if prev_user:
            parts.append(f'- Previous student text: "{prev_user}"')
        if prev_assistant:
            parts.append(f'- Your previous hint: "{prev_assistant}"')
        parts.append(
            "- Do NOT invent a new exercise. Continue the same correction path."
        )
        return "\n".join(parts)

    def _build_job(self, issues: list[str]) -> tuple[str, str]:
        if not issues:
            issue_block = (
                "No mechanical issues detected by Grammalecte or Chat LROW rules."
            )
            job = f"""Your job:
1. Reply in French in at most 3 short sentences.
2. If the student sentence is natural French, say no major mechanical issues were found.
3. If the word order is clearly nonsense / unfinished as French, say so briefly (ONE point).
   Otherwise do not invent problems.
4. Do NOT invent corrections, conjugation drills, quizzes, or a new topic.
5. Invite the student to continue.
{GLOBAL_HARD_RULES}
"""
            return issue_block, job

        has_rules = any("[chatlrow-rule]" in x for x in issues)
        minor_issues = [x for x in issues if _is_minor_issue_line(x)]
        other_grammar = [
            x
            for x in issues
            if "[chatlrow-rule]" not in x and not _is_minor_issue_line(x)
        ]
        all_minor = (not has_rules) and (not other_grammar) and bool(minor_issues)

        hard_bits = []
        if has_rules:
            hard_bits.append(RULE_HARD)
        if minor_issues:
            hard_bits.append(SPELLING_HARD)
        if other_grammar:
            hard_bits.append(GRAMMAR_HARD)
        hard = "\n".join(hard_bits)

        primary = issues[0]

        if all_minor:
            # accents / typos: explain understanding, no rewrite drill
            listed = "\n".join(minor_issues[:3])
            job = f"""MODE: MINOR orthography (accents / typos / small spelling).
Issues to explain (do not turn this into a rewrite drill):
{listed}

Your job:
1. Reply in French, max 4 short sentences.
2. Tell the student what is wrong and show each TARGET form.
3. Give a brief reason (accent place, missing/wrong letter) so they understand.
4. Do NOT ask them to retype the word or sentence.
5. Do NOT invent other spellings beyond the TARGET forms.
6. Invite them to continue the conversation.
{hard}
{GLOBAL_HARD_RULES}
"""
        elif _is_minor_issue_line(primary) and not has_rules:
            job = f"""MODE: MINOR primary issue.
PRIMARY:
{primary}

Your job:
1. Reply in French, max 3 short sentences.
2. Explain the mistake and show the TARGET form.
3. Do NOT ask them to retype it.
4. Invite them to continue. You may briefly note one more minor item if listed.
{hard}
{GLOBAL_HARD_RULES}
"""
        else:
            job = f"""MODE: STRUCTURAL / important grammar.
PRIMARY FOCUS (teach this first):
{primary}

Your job:
1. Use the issue list as the correction source.
2. Priority: [chatlrow-rule] first, then other important grammar, then minor spelling.
3. For the PRIMARY structural issue: explain briefly + give the correct pattern,
   then ask them to try that pattern again.
4. Do NOT make them grind minor accents/typos as separate rewrite drills.
   If useful, you may briefly mention one minor TARGET as a quick note only.
5. Do not invent meaning, spellings, accents, grammar rules, or new drills.
6. Reply in French, max 4 short sentences.
{hard}
{GLOBAL_HARD_RULES}
"""
        return "\n".join(issues), job

    def _check(
        self, french: str, context: str = "", issues: list[str] | None = None
    ) -> str:
        french = self._norm(french)
        if issues is None:
            issues = self._collect_issues(french)
        issue_block, job = self._build_job(issues)

        context_block = f"{context}\n\n" if context else ""

        return f"""{context_block}Student text:
\"\"\"{french}\"\"\"

Detected issues (Grammalecte + Chat LROW rules, non-AI):
{issue_block}

{job}
"""

    def _message_text(self, content) -> str:
        if isinstance(content, list):
            return " ".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict)
            )
        return str(content)

    async def inlet(self, body: dict, __user__: Optional[dict] = None) -> dict:
        print("GRAMMALECTE FILTER INVOKED")
        messages = body.get("messages", [])
        if not messages:
            return body

        # only touch the latest user message
        for idx in range(len(messages) - 1, -1, -1):
            message = messages[idx]
            if message.get("role") != "user":
                continue
            content = self._message_text(message.get("content", ""))
            oral_active = self._oral_exam_active(messages, idx)

            # During oral: check the student answer, but keep the examiner packet.
            if oral_active:
                french = self._extract_oral_student_answer(content)
                # don't grammar-check the English "help me with my oral" start prompt
                if "[ORAL CONTINUE" not in content and "Student's latest spoken" not in content:
                    print("GRAMMALECTE: oral start packet — leave examiner setup alone")
                    break
                if not french.strip() or self._is_simple_chat(french):
                    break
                issues = self._collect_issues(french)
                if not issues:
                    print("GRAMMALECTE: oral answer OK — no notes")
                    break
                notes = self._oral_notes_block(french, issues)
                # if already annotated, replace old notes; else append
                if "<<<ORAL_GRAMMAR_NOTES>>>" in content:
                    content = content.split("<<<ORAL_GRAMMAR_NOTES>>>")[0].rstrip()
                message["content"] = content + notes
                print("GRAMMALECTE: oral notes attached")
                break

            if not self._needs_check(content):
                break

            french = self._extract_french(content)
            issues = self._collect_issues(french)

            # short/simple text with nothing wrong → leave chat natural
            if not issues and (
                self._is_simple_chat(french) or len(french.split()) <= 4
            ):
                break

            context = self._recent_context(messages, idx)
            message["content"] = self._check(
                french, context=context, issues=issues
            )
            break

        body["messages"] = messages
        return body
