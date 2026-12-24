"""Guided-enrollment reading texts in English and Spanish, and the rule that picks one.

Each round has one ~20 s text per language (phonetically varied, a few numbers and common
tech words). Round labels are language-independent: they are stored in the voiceprint.
"""

from __future__ import annotations

from dataclasses import dataclass

from voice_typing.core.prompt import normalize_language

LANGUAGES: tuple[str, ...] = ("en", "es")
SETTINGS: tuple[str, ...] = ("auto", *LANGUAGES)  # valid `enrollment_language` values
DEFAULT_LANGUAGE = "en"


@dataclass(frozen=True)
class Round:
    label: str
    instruction: str  # shown above the text
    text: str  # read aloud, ~20 s


_ROUNDS: dict[str, tuple[Round, ...]] = {
    "en": (
        Round(
            "normal",
            "Normal: your usual distance and tone.",
            "Hi, this is my voice, and I am reading this text at my usual distance and tone. "
            "Every day I work in the terminal with Claude Code, Codex and Gemini. I write "
            "TypeScript and Python, make a commit, and open a pull request on GitHub so a "
            "teammate can review it quietly. Today I have three meetings and twenty-five "
            "emails to answer.",
        ),
        Round(
            "close-loud",
            "Closer to the mic and louder / more energetic.",
            "Come on, this is finally working! I open a new worktree, run the tests with pnpm "
            "and uv, and if everything is green I push it right away. How great it feels when "
            "the build passes on the first try, with zero warnings and nothing else to fix! "
            "Version two point four ships on Friday.",
        ),
        Round(
            "far-soft",
            "Further from the mic and softer.",
            "Now I am speaking a little further away and more softly, like when it is late and "
            "I do not want to wake anyone up. I review the code in Vue with Vite, jot down "
            "what is missing, and close the laptop to go for a walk for about twenty minutes.",
        ),
    ),
    "es": (
        Round(
            "normal",
            "Normal: tu distancia y tono habituales.",
            "Hola, soy yo y esta es mi voz. Todos los días trabajo con Claude Code, Codex y "
            "Gemini desde la terminal. Escribo en TypeScript y Python, hago un commit y abro un "
            "pull request en GitHub para que alguien lo revise con calma. Hoy tengo tres "
            "reuniones y veinticinco correos por contestar.",
        ),
        Round(
            "close-loud",
            "Más cerca del micrófono y más fuerte / con más energía.",
            "¡Vamos, que esto ya funciona! Abro un worktree nuevo, lanzo los tests con pnpm y "
            "uv, y si todo sale en verde lo subo enseguida. ¡Qué bien cuando el build pasa a la "
            "primera y no hay que tocar nada más! La versión dos punto cuatro sale el viernes.",
        ),
        Round(
            "far-soft",
            "Más lejos del micrófono y más suave.",
            "Ahora hablo un poco más lejos y más bajito, como cuando es tarde y no quiero "
            "despertar a nadie. Reviso el código en Vue con Vite, apunto lo que falta y cierro "
            "el portátil para salir a caminar unos veinte minutos.",
        ),
    ),
}

_EXTRA: dict[str, Round] = {
    "en": Round(
        "extra",
        "Speak in the condition that failed (e.g. with a cold, tired, whispering, another room).",
        "This is my voice again, even if it sounds different today. I keep working with Claude "
        "Code and Codex in the terminal, review a pull request on GitHub, and prepare the next "
        "commit before taking a coffee break. The server runs on port eight thousand and eighty.",
    ),
    "es": Round(
        "extra",
        "Habla en la condición que falló (p. ej. con resfriado, cansado, susurrando, desde otra habitación).",
        "Esta es otra vez mi voz, aunque hoy suene distinta. Sigo trabajando con Claude Code y "
        "Codex en la terminal, reviso un pull request en GitHub y preparo el siguiente commit "
        "antes de tomarme un café. El servidor corre en el puerto ocho mil ochenta.",
    ),
}

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "round": "Round {n}/{total}",
        "ready": "get ready… {left}",
        "read": "read aloud · {left:.0f} s (tray item again = cancel)",
    },
    "es": {
        "round": "Ronda {n}/{total}",
        "ready": "prepárate… {left}",
        "read": "lee en voz alta · {left:.0f} s (el ítem de la bandeja otra vez = cancelar)",
    },
}


def _lang(language: str) -> str:
    return language if language in LANGUAGES else DEFAULT_LANGUAGE


def rounds_for(language: str) -> tuple[Round, ...]:
    return _ROUNDS[_lang(language)]


def extra_round_for(language: str) -> Round:
    return _EXTRA[_lang(language)]


def round_tag(language: str, n: int, total: int) -> str:
    return _STRINGS[_lang(language)]["round"].format(n=n, total=total)


def get_ready_line(language: str, left: int) -> str:
    return _STRINGS[_lang(language)]["ready"].format(left=left)


def read_aloud_line(language: str, left: float) -> str:
    return _STRINGS[_lang(language)]["read"].format(left=left)


def normalize_setting(value: str) -> str | None:
    """``"auto"``/``"en"``/``"es"`` (case, spaces ignored; ``""`` = auto), else ``None``."""
    v = value.strip().lower() or "auto"
    return v if v in SETTINGS else None


def resolve_enrollment_language(setting: str, language: str, os_ui: str | None) -> str:
    """The text language: an explicit setting, else the spoken ``language`` (region codes
    reduce to the base), else the OS UI language, else English."""
    chosen = normalize_setting(setting)
    if chosen in LANGUAGES:
        return chosen
    spoken = normalize_language(language)
    if spoken in LANGUAGES:
        return spoken
    if os_ui in LANGUAGES:
        return os_ui
    return DEFAULT_LANGUAGE
