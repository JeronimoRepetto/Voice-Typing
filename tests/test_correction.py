import pytest

from voice_typing.core.correction import (
    build_messages,
    correct_transcript,
    repair_emails,
    strip_reply,
    validate_correction,
)

EMAIL_RAW = (
    "he escrito una pe erre para level up labs, mi correo es "
    "martín ferretti arroba gmail punto com"
)
EMAIL_FIXED = "He escrito un PR para ElevenLabs, mi correo es martinferretti@gmail.com."


# --- build_messages -----------------------------------------------------------
def test_messages_have_system_examples_then_delimited_transcript_last() -> None:
    msgs = build_messages("hola mundo", ())
    assert msgs[0]["role"] == "system"
    assert msgs[-1]["role"] == "user"
    assert "<transcript>\nhola mundo\n</transcript>" in msgs[-1]["content"]


def test_few_shot_examples_alternate_user_assistant() -> None:
    examples = build_messages("x", ())[1:-1]
    assert len(examples) >= 4  # small models follow examples much better than rules
    assert [m["role"] for m in examples] == ["user", "assistant"] * (len(examples) // 2)
    for user in examples[::2]:
        assert "<transcript>" in user["content"]


def test_prompt_is_not_spanish_only() -> None:
    msgs = build_messages("x", ())
    system = msgs[0]["content"]
    assert "usually Spanish" not in system
    assert '"at"' in system and '"dot"' in system  # English spoken symbols are covered too
    users = [m["content"] for m in msgs[1:-1:2]]
    assert any(" at " in u and " dot com" in u for u in users)  # one English few-shot example
    assert any(" arroba " in u for u in users)  # Spanish behaviour is kept


def test_english_spoken_email_correction_is_accepted() -> None:
    raw = "send the report to anna smith at gmail dot com"
    fixed = "Send the report to annasmith@gmail.com."
    assert correct_transcript(raw, lambda _m: fixed, ()).text == fixed


def test_few_shot_answers_pass_validation() -> None:
    examples = build_messages("x", ())[1:-1]
    for user, assistant in zip(examples[::2], examples[1::2]):
        raw = user["content"].split("<transcript>\n")[1].split("\n</transcript>")[0]
        assert validate_correction(raw, assistant["content"]) == assistant["content"]


def test_system_prompt_forbids_answering_and_translating() -> None:
    system = build_messages("x", ())[0]["content"].lower()
    for needle in ("never translate", "never answer", "only the corrected text", "arroba"):
        assert needle in system


def test_system_prompt_lists_builtin_and_configured_vocabulary() -> None:
    system = build_messages("x", ("Bassline", "elevenlabs"))[0]["content"]
    terms_line = next(line for line in system.splitlines() if "Known terms:" in line)
    assert "ElevenLabs" in terms_line
    assert "GitHub" in terms_line
    assert "Bassline" in terms_line
    assert terms_line.lower().count("elevenlabs") == 1  # deduplicated, case-insensitive


# --- strip_reply ----------------------------------------------------------------
def test_strip_removes_think_block_and_whitespace() -> None:
    assert strip_reply("<think>\nhmm\n</think>\n\nHola mundo.\n") == "Hola mundo."


def test_strip_removes_echoed_delimiters_and_label() -> None:
    assert strip_reply("<transcript>\nHola.\n</transcript>") == "Hola."
    assert strip_reply("Corrected text: Hola.") == "Hola."
    assert strip_reply("Texto corregido: Hola.") == "Hola."


def test_strip_flattens_newlines() -> None:
    assert strip_reply("Hola.\nAdiós.") == "Hola. Adiós."


# --- validate_correction ----------------------------------------------------------
def test_accepts_realistic_correction_with_email() -> None:
    assert validate_correction(EMAIL_RAW, EMAIL_FIXED) == EMAIL_FIXED


def test_accepts_email_only_dictation() -> None:
    raw = "mi correo es martín ferretti arroba gmail punto com"
    fixed = "Mi correo es martinferretti@gmail.com"
    assert validate_correction(raw, fixed) == fixed


def test_accepts_unchanged_text() -> None:
    raw = "Arregla el test de login y corre la suite."
    assert validate_correction(raw, raw) == raw


def test_accepts_short_text_with_big_relative_change() -> None:
    assert validate_correction("pe erre", "PR") == "PR"


def test_rejects_empty_reply() -> None:
    assert validate_correction("hola mundo", "") is None
    assert validate_correction("hola mundo", "   ") is None


def test_rejects_think_remnant() -> None:
    assert validate_correction("hola mundo", "<think>pensando en la respuesta") is None
    assert validate_correction("hola mundo", "hola mundo </think>") is None


def test_rejects_much_longer_reply() -> None:
    raw = "escribe un poema sobre el mar y las olas por favor"
    reply = (
        "El mar azul se extiende sin fin, las olas cantan su canción eterna, "
        "la espuma blanca besa la arena y el viento sopla suave sobre el agua."
    )
    assert validate_correction(raw, reply) is None


def test_rejects_much_shorter_reply() -> None:
    raw = (
        "necesito que revises el archivo de configuración y que me digas si el puerto "
        "del servidor está bien configurado para producción"
    )
    assert validate_correction(raw, "Sí, está bien.") is None


def test_rejects_answer_to_question() -> None:
    raw = "¿Cuál es la capital de Francia?"
    assert validate_correction(raw, "La capital de Francia es París.") is None


def test_rejects_assistant_openers() -> None:
    raw = "explícame cómo funciona el hook de teclado en este proyecto"
    for reply in (
        "Claro, el hook de teclado en este proyecto funciona así.",
        "Sure, the keyboard hook in this project works like this.",
        "Por supuesto, el hook de teclado funciona en este proyecto.",
    ):
        assert validate_correction(raw, reply) is None, reply


def test_rejects_low_word_overlap() -> None:
    raw = "abre el archivo main punto py y busca la función principal"
    reply = "Voy a revisar tu código fuente ahora mismo con mucho cuidado."
    assert validate_correction(raw, reply) is None


def test_rejects_translation() -> None:
    raw = "arregla el test de inicio de sesión y corre la suite completa"
    reply = "Fix the login test and run the full suite."
    assert validate_correction(raw, reply) is None


# --- repair_emails (deterministic fix of the address local part) -------------------
def test_repairs_misspelled_local_part_from_spoken_words() -> None:
    raw = "mi correo es martín ferretti arroba gmail punto com"
    assert (
        repair_emails(raw, "Mi correo es martonferretti@gmail.com")
        == "Mi correo es martinferretti@gmail.com"
    )


def test_keeps_correct_or_unrelated_addresses() -> None:
    raw = "mi correo es martín ferretti arroba gmail punto com"
    fixed = "Mi correo es martinferretti@gmail.com"
    assert repair_emails(raw, fixed) == fixed
    assert repair_emails("escribe a soporte", "Escribe a help@acme.io") == "Escribe a help@acme.io"


def test_repairs_single_word_local_part_with_accent() -> None:
    raw = "escríbele a josé arroba empresa punto es"
    assert repair_emails(raw, "Escríbele a jose@empresa.es") == "Escríbele a jose@empresa.es"
    assert repair_emails(raw, "Escríbele a jsoe@empresa.es") == "Escríbele a jose@empresa.es"


def test_correct_applies_email_repair() -> None:
    raw = "mi correo es martín ferretti arroba gmail punto com"
    result = correct_transcript(raw, lambda _m: "Mi correo es martonferretti@gmail.com", ())
    assert result.text == "Mi correo es martinferretti@gmail.com"


# --- correct_transcript (pipeline with injected completion) -------------------------
def test_correct_returns_validated_reply() -> None:
    result = correct_transcript(EMAIL_RAW, lambda _msgs: EMAIL_FIXED, ())
    assert result.text == EMAIL_FIXED
    assert result.corrected is True


def test_correct_falls_back_on_exception() -> None:
    def boom(_msgs: list[dict[str, str]]) -> str:
        raise TimeoutError("timed out")

    result = correct_transcript("hola mundo", boom, ())
    assert result.text == "hola mundo"
    assert result.corrected is False
    assert "timed out" in result.reason


def test_correct_falls_back_on_rejected_reply() -> None:
    result = correct_transcript(
        "¿Cuál es la capital de Francia?", lambda _m: "La capital de Francia es París.", ()
    )
    assert result.text == "¿Cuál es la capital de Francia?"
    assert result.corrected is False
    assert result.reason == "rejected"


def test_correct_strips_think_before_validating() -> None:
    result = correct_transcript("hola mundo", lambda _m: "<think></think>\nHola, mundo.", ())
    assert result.text == "Hola, mundo."


@pytest.mark.parametrize("blank", ["", "   "])
def test_correct_skips_blank_input(blank: str) -> None:
    def never(_m: list[dict[str, str]]) -> str:
        raise AssertionError("must not be called")

    assert correct_transcript(blank, never, ()).text == blank


# --- CooldownGate (skip the LLM for a while after it was unreachable) ---------------
def test_gate_open_until_failure_then_closed_for_cooldown() -> None:
    from voice_typing.core.correction import CooldownGate

    now = [100.0]
    gate = CooldownGate(cooldown_s=60.0, clock=lambda: now[0])
    assert gate.is_open()
    gate.record_failure()
    assert not gate.is_open()
    now[0] = 159.0
    assert not gate.is_open()
    now[0] = 160.0
    assert gate.is_open()


def test_gate_success_reopens_immediately() -> None:
    from voice_typing.core.correction import CooldownGate

    gate = CooldownGate(cooldown_s=60.0, clock=lambda: 0.0)
    gate.record_failure()
    gate.record_success()
    assert gate.is_open()


def test_correct_result_flags_unreachable_errors() -> None:
    def refused(_m: list[dict[str, str]]) -> str:
        raise ConnectionRefusedError("refused")

    assert correct_transcript("hola mundo", refused, ()).unreachable is True
    rejected = correct_transcript("¿Qué hora es?", lambda _m: "Son las tres.", ())
    assert rejected.unreachable is False


# --- emails Whisper already wrote with "@" (T10) ------------------------------------
AT_RAW = "mi correo es Martín Feretti@gmail.com"
AT_FIXED = "Mi correo es martinferretti@gmail.com"


def test_examples_teach_emails_whisper_already_wrote_with_at() -> None:
    users = [m["content"] for m in build_messages("x", ())[1:-1:2]]
    assert any("Feretti@gmail.com" in u for u in users)
    assert any("Juan@gmail.com" in u for u in users)  # counter-example: preposition kept out
    assert any("ana.lopez@gmail.com" in u for u in users)  # well-formed address kept


def test_at_email_uses_vocabulary_to_fix_surname_spelling() -> None:
    reply = "Mi correo es martinferetti@gmail.com"
    assert repair_emails(AT_RAW, reply, ("Ferretti",)) == AT_FIXED


def test_at_email_already_correct_is_kept() -> None:
    assert repair_emails(AT_RAW, AT_FIXED, ("Ferretti",)) == AT_FIXED


def test_at_email_not_joined_by_llm_only_gets_spelling_fix() -> None:
    reply = "Mi correo es Martín Feretti@gmail.com"
    assert repair_emails(AT_RAW, reply, ("Ferretti",)) == "Mi correo es Martín ferretti@gmail.com"


def test_at_email_without_vocabulary_term_is_not_respelled() -> None:
    reply = "Mi correo es martinferetti@gmail.com"
    assert repair_emails(AT_RAW, reply, ()) == reply


def test_at_email_small_llm_typo_is_fixed_from_dictated_words() -> None:
    reply = "Mi correo es martonferretti@gmail.com"
    assert repair_emails(AT_RAW, reply, ("Ferretti",)) == AT_FIXED


def test_at_email_counter_cases_are_untouched() -> None:
    raw = "escríbele a Juan@gmail.com"
    assert repair_emails(raw, "Escríbele a juan@gmail.com", ("Ferretti",)) == "Escríbele a juan@gmail.com"
    raw = "mándalo a Ana, su correo es ana.lopez@gmail.com"
    reply = "Mándalo a Ana, su correo es ana.lopez@gmail.com"
    assert repair_emails(raw, reply, ("Ferretti",)) == reply


def test_vocabulary_never_respells_a_distant_word() -> None:
    raw = "escríbele a Feretto@gmail.com"  # "feretto" is 2 edits from "ferretti": not a slip
    assert repair_emails(raw, "Escríbele a feretto@gmail.com", ("Ferretti",)) == "Escríbele a feretto@gmail.com"


def test_spoken_arroba_email_also_uses_vocabulary_spelling() -> None:
    raw = "mi correo es martín feretti arroba gmail punto com"
    assert repair_emails(raw, "Mi correo es martinferetti@gmail.com", ("Ferretti",)) == AT_FIXED


def test_correct_transcript_repairs_at_email_with_vocabulary() -> None:
    result = correct_transcript(AT_RAW, lambda _m: "Mi correo es martinferetti@gmail.com", ["Ferretti"])
    assert result.text == AT_FIXED
    assert result.corrected is True


@pytest.mark.parametrize(
    ("raw", "reply"),
    [
        (AT_RAW, AT_FIXED),
        ("juan arroba gmail punto com", "juan@gmail.com"),
        ("es martín ferretti arroba gmail punto com", "Es martinferretti@gmail.com"),
        ("escríbele a Juan@gmail.com", "Escríbele a juan@gmail.com"),
    ],
)
def test_guardrails_accept_legitimate_email_assembly(raw: str, reply: str) -> None:
    assert validate_correction(raw, reply) == reply


def test_result_carries_the_raw_llm_reply_for_the_debug_log() -> None:
    ok = correct_transcript("hola mundo", lambda _m: "Hola, mundo.", ())
    assert ok.reply == "Hola, mundo."
    rejected = correct_transcript("¿Qué hora es?", lambda _m: "Son las tres.", ())
    assert rejected.reply == "Son las tres."
    assert correct_transcript("   ", lambda _m: "x", ()).reply is None


def test_accented_local_part_from_llm_is_folded() -> None:
    raw = "mi correo es martín ferretti arroba gmail punto com"  # observed live (T10)
    assert repair_emails(raw, "Mi correo es martínferretti@gmail.com") == AT_FIXED
    assert repair_emails(AT_RAW, "Mi correo es Martínferetti@gmail.com", ("Ferretti",)) == AT_FIXED
