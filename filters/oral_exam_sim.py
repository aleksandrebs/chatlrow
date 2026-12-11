"""
title: FR1200 Oral Exam Simulator
description: Detects oral-exam prep / simulation requests and keeps examiner mode active across the whole conversation using the official rubric plus authentic Partie 1–3 course materials.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

ORAL_MARKER = "[chatlrow-skill: fr1200-oral-exam]"

TRIGGERS = (
    "oral exam",
    "oral test",
    "simulate oral",
    "oral simulation",
    "practice oral",
    "prepare for oral",
    "prepare my oral",
    "help me prepare",
    "mock oral",
    "speaking exam",
    "speaking test",
    "examen oral",
    "oral de français",
    "oral fr1200",
    "fr1200 oral",
    "simulation orale",
    "simuler l'oral",
    "simuler un oral",
    "préparer l'oral",
    "preparer l'oral",
    "prépare mon oral",
    "prepare mon oral",
    "aide pour l'oral",
    "aide pour mon oral",
    "entraînement oral",
    "entrainement oral",
    "jeu de rôle oral",
    "jeu de role oral",
    "entretien dirigé",
    "entretien dirige",
    "échange d'information",
    "echange d'information",
    "dialogue simulé",
    "dialogue simule",
    "partie 1 oral",
    "partie 2 oral",
    "partie 3 oral",
)

# also catch typos like "oral exma"
_ORAL_FUZZY = (
    "oral exam",
    "oral exma",
    "oral texte",
    "my oral",
    "mon oral",
    "l'oral",
    "l oral",
)

EXIT_PHRASES = (
    "stop oral",
    "end oral",
    "quit oral",
    "exit oral",
    "arrêter l'oral",
    "arreter l'oral",
    "stoppe l'oral",
    "fin de l'oral",
    "normal chat",
    "mode normal",
)

PARTIE1_QUESTIONS = (
    "Vous vous appelez comment ?",
    "Votre nom, comment ça s'écrit ?",
    "Quel âge avez-vous ?",
    "Quelle est votre date de naissance ?",
    "Parlez-moi de votre famille.",
    "Vous avez des frères et sœurs ?",
    "Quelle est votre nationalité ?",
    "Quelle est votre ville d'origine ? / Tu viens d'où ?",
    "Qu'est-ce que tu étudies à AUP ? / Tu es en quelle année ?",
    "Vous aimez vos études ?",
    "Quelle profession vous voulez faire ?",
    "Comment prenez-vous soin de votre santé ?",
    "Tu pratiques un sport ? Combien de fois par semaine ?",
    "Comment mangez-vous ? Vous mangez sain ?",
    "Où aimez-vous partir en vacances ? À la mer, à la montagne… ?",
    "Qu'allez-vous faire pour vos prochaines vacances ?",
)

PARTIE2_CARDS = (
    "Natation ?",
    "Montagne ?",
    "Alimentation ?",
    "Bronzer ?",
    "Yoga ?",
    "Train ?",
    "Automne ?",
    "Voyager ?",
    "Médecin ?",
    "Content(e) ?",
    "Saison ?",
    "Dentiste ?",
    "Fatigué(e) ?",
    "Randonnée ?",
    "Mer ?",
    "Vacances ?",
    "Camping ?",
    "Pique-niquer ?",
    "Profession ?",
    "Études ?",
    "Famille ?",
    "Loisirs ?",
    "Ville ?",
    "Sport ?",
    "Musique ?",
    "Cinéma ?",
    "?",
)

PARTIE3_SCENES = (
    (
        "Chez le médecin (symptômes)",
        "Vous êtes malade. Expliquez vos symptômes, répondez, payez, prenez congé.",
        "médecin",
    ),
    (
        "À la salle de sport",
        "Inscription: posez des questions sur cours, prix, horaires, règlement intérieur.",
        "employé(e) de la salle de sport",
    ),
    (
        "Chez le médecin (certificat médical)",
        "Demandez un certificat médical pour la salle de sport et expliquez pourquoi.",
        "médecin",
    ),
    (
        "À l'office de tourisme",
        "Demandez des infos simples pour visiter la ville (lieux, horaires, tickets).",
        "employé(e) de l'office de tourisme",
    ),
)

RUBRIC_SUMMARY = """
OFFICIAL FR1200 ORAL RUBRIC — A1 — Total /25

Partie 1 Entretien dirigé (/5):
0 anglais+réponses EN | 2 répéter/reformuler/traduire, mots isolés | 3 répéter + reformulation
4 répéter mais phrases complètes | 5 répond sans répéter

Partie 2 Échange d'information (/5) — poser des questions:
0 aucune | 2 = 1 | 3 = 2–3 | 4 = 4–5 | 5 = 6 questions correctes

Partie 3 Dialogue simulé (/5):
0 ne comprend pas | 2 comprend mais pas compris | 3 phrases incomplètes
4 se fait comprendre avec aide active | 5 conventions OK

Lexique & grammaire (/5): 0 / 1.5 / 3 / 4 / 5
Prononciation & fluidité (/5): 0 / 1 / 2 / 3 / 4 / 5

Letters: 0–10.7 F … 23.3–25 A
"""

ASSISTANT_ORAL_HINTS = (
    "je suis votre examinateur",
    "examinateur pour l'oral",
    "partie 1 : entretien",
    "partie 1: entretien",
    "partie 2 : échange",
    "partie 2: échange",
    "partie 3 : dialogue",
    "partie 3: dialogue",
    "entretien dirigé",
    "échange d'information",
    "dialogue simulé",
    ORAL_MARKER.lower(),
)


def _needs_oral_start(text: str) -> bool:
    if not text or not text.strip():
        return False
    low = text.lower()
    if any(t in low for t in TRIGGERS):
        return True
    if "oral" in low and any(
        w in low
        for w in (
            "exam",
            "exma",  # common typo
            "examen",
            "prepare",
            "prépare",
            "prepar",
            "help",
            "aide",
            "practice",
            "pratique",
            "simulat",
            "fr1200",
            "french 1",
            "français 1",
            "francais 1",
            "partie 1",
            "partie 2",
            "partie 3",
            "with my",
            "pour mon",
        )
    ):
        return True
    return any(f in low for f in _ORAL_FUZZY)


def _wants_exit(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in EXIT_PHRASES)


def _wants_score(text: str) -> bool:
    low = (text or "").lower()
    return any(
        p in low
        for p in (
            "score",
            "note",
            "grade",
            "évaluation",
            "evaluation",
            "résultat",
            "resultat",
            "how did i do",
            "comment j'ai",
        )
    )


def _message_text(content) -> str:
    if isinstance(content, list):
        return " ".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict)
        )
    return str(content)


def _oral_active_in_history(messages: list) -> bool:
    """True if this chat already started an oral exam simulation."""
    for msg in messages:
        text = _message_text(msg.get("content", "")).lower()
        if ORAL_MARKER.lower() in text:
            return True
        if msg.get("role") == "assistant" and any(h in text for h in ASSISTANT_ORAL_HINTS):
            return True
    return False


def _start_packet(student_message: str) -> str:
    p1 = "\n".join(f"- {q}" for q in PARTIE1_QUESTIONS)
    p2 = " · ".join(PARTIE2_CARDS)
    p3 = "\n".join(
        f"- {title}\n  Student: {task}\n  You play: {role}"
        for title, task, role in PARTIE3_SCENES
    )
    return f"""{ORAL_MARKER}

Student request:
\"\"\"{student_message.strip()}\"\"\"

You are the FR1200 (French 1) ORAL EXAMINER for an A1 mid-semester oral.
Stay in examiner mode for the WHOLE conversation until the student ends it.
Do NOT switch to grammar-tutor / rewrite mode.

{RUBRIC_SUMMARY}

PARTIE 1 — Entretien dirigé (~1 min, no prep)
Ask ONE simple question at a time from this real bank:
{p1}
If not understood: reformulate in simpler French first.

PARTIE 2 — Échange d'information
Student asks YOU questions from prompt cards. Give 5–6 cards from:
{p2}
Include at most one free "?". Do not invent the questions for them.
Target for top score: ~6 correct questions.

PARTIE 3 — Dialogue simulé
Pick ONE authentic scene:
{p3}
State the situation in simple French, then play your role.

HARD RULES:
- Start now: short French greeting + Partie 1 question 1.
- Short turns (1–3 sentences). French first.
- NEVER repeat a question the student already answered.
- After each answer: brief acknowledgment, then the NEXT new question/step.
- If Grammalecte notes appear later: briefly correct, then CONTINUE the oral
  (do not restart, do not become a rewrite-only tutor).
- Do NOT write full answers for the student.
- Keep remembering: this is still the oral exam.

AFTER THE EXAM (or if student asks for score):
Score P1/5 P2/5 P3/5 Lexique-grammaire/5 Prononciation-fluidité/5 (chat stand-in),
Total /25 + letter + 3 tips. Offer retry of one weak part.

Begin the simulation now.
"""


def _continue_packet(student_message: str, ask_score: bool = False) -> str:
    score_bit = ""
    if ask_score:
        score_bit = """
The student is asking for their score NOW.
End/pause the exam and give the full /25 rubric breakdown + letter + 3 tips.
"""
    return f"""{ORAL_MARKER}
[ORAL CONTINUE — same exam session]

You are STILL the FR1200 A1 oral examiner. Do not restart the exam.
Stay in examiner mode even if grammar notes are attached below.

Student's latest spoken answer / turn:
\"\"\"{student_message.strip()}\"\"\"

Your job this turn:
1. Treat the student text as their oral answer (use their intended meaning).
2. Briefly acknowledge what they said (name, age, etc.).
3. If a Grammalecte notes block is attached below: give a SHORT correction using those
   notes, then continue the oral. Minor = show TARGET form, no retype. Structural =
   one retry of that answer, then move on.
4. If no grammar notes block: just continue the oral.
5. NEVER ask the same question again if they already answered it in meaning.
6. Move forward: next NEW Partie 1 question, or Partie 2 cards, or continue Partie 3.
7. Keep turns short (max ~4 sentences), French first.
8. Remember previous answers from chat history.
{score_bit}
Continue the oral exam now.
"""


class Filter:
    class Valves(BaseModel):
        pass

    def __init__(self):
        self.valves = self.Valves()

    def _message_text(self, content) -> str:
        return _message_text(content)

    async def inlet(self, body: dict, __user__: Optional[dict] = None) -> dict:
        print("ORAL EXAM FILTER INVOKED")
        messages = body.get("messages", [])
        if not messages:
            return body

        # find latest user message index
        last_user_idx = None
        for idx in range(len(messages) - 1, -1, -1):
            if messages[idx].get("role") == "user":
                last_user_idx = idx
                break
        if last_user_idx is None:
            return body

        message = messages[last_user_idx]
        content = self._message_text(message.get("content", ""))
        if not content.strip():
            return body

        # already wrapped
        if ORAL_MARKER in content:
            body["messages"] = messages
            return body

        if _wants_exit(content):
            body["messages"] = messages
            return body

        prior = messages[:last_user_idx]
        active = _oral_active_in_history(prior)

        if _needs_oral_start(content) and not active:
            message["content"] = _start_packet(content)
        elif active:
            message["content"] = _continue_packet(
                content, ask_score=_wants_score(content)
            )
        # else: normal chat, leave alone

        body["messages"] = messages
        return body
