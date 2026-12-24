from voice_typing.core.prompt import MAX_TERMS_CHARS, build_initial_prompt


def test_default_style_sentences() -> None:
    out = build_initial_prompt(["Anthropic", "Claude", "Codex", "GitHub", "Vue", "Vite", "pnpm"])
    assert out == "Hola. Trabajo con Anthropic, Claude, Codex y GitHub. Uso Vue, Vite y pnpm."


def test_single_term() -> None:
    assert build_initial_prompt(["Anthropic"]) == "Hola. Trabajo con Anthropic."


def test_two_terms() -> None:
    assert build_initial_prompt(["Vue", "Vite"]) == "Hola. Trabajo con Vue. Uso Vite."


def test_empty_vocabulary_gives_empty_prompt() -> None:
    assert build_initial_prompt([]) == ""
    assert build_initial_prompt(["", "  "]) == ""


def test_override_wins() -> None:
    assert build_initial_prompt(["Anthropic"], override="Texto propio.") == "Texto propio."


def test_blank_override_is_ignored() -> None:
    assert build_initial_prompt(["Vue"], override="   ").startswith("Hola.")


def test_terms_are_deduplicated_and_trimmed() -> None:
    out = build_initial_prompt([" Vue ", "Vue", "Vite"])
    assert out == "Hola. Trabajo con Vue. Uso Vite."


def test_long_vocabulary_is_capped() -> None:
    terms = [f"Termino{i}" for i in range(200)]
    out = build_initial_prompt(terms)
    assert "Termino0" in out
    assert "Termino199" not in out
    assert len(out) <= MAX_TERMS_CHARS + 60


def test_personal_surname_at_end_of_default_vocabulary_survives_cap() -> None:
    from voice_typing.core.config import DEFAULT_VOCABULARY

    vocabulary = (*DEFAULT_VOCABULARY, "Ferretti")
    out = build_initial_prompt(vocabulary)
    assert "Ferretti" in out  # not dropped by the character cap
    assert out.endswith(".") and out.startswith("Hola. Trabajo con ")


def test_spanish_is_the_default_language() -> None:
    assert build_initial_prompt(["Vue", "Vite"], language="es") == build_initial_prompt(["Vue", "Vite"])


def test_english_sentences() -> None:
    out = build_initial_prompt(["Anthropic", "Claude", "Codex", "GitHub", "Vue", "Vite", "pnpm"], language="en")
    assert out == "Hello. I work with Anthropic, Claude, Codex and GitHub. I use Vue, Vite and pnpm."


def test_english_single_and_two_terms() -> None:
    assert build_initial_prompt(["Vue"], language="en") == "Hello. I work with Vue."
    assert build_initial_prompt(["Vue", "Vite"], language="en") == "Hello. I work with Vue. I use Vite."


def test_language_code_is_normalized() -> None:
    assert build_initial_prompt(["Vue"], language=" EN-us ") == "Hello. I work with Vue."
    assert build_initial_prompt(["Vue"], language="es-AR").startswith("Hola.")


def test_auto_language_gives_neutral_comma_list() -> None:
    assert build_initial_prompt(["Vue", "Vite", "pnpm"], language="auto") == "Vue, Vite, pnpm."
    assert build_initial_prompt(["Vue", "Vite", "pnpm"], language="") == "Vue, Vite, pnpm."


def test_other_language_gives_neutral_comma_list() -> None:
    assert build_initial_prompt(["Vue", "Vite"], language="fr") == "Vue, Vite."


def test_neutral_list_is_capped_and_empty_stays_empty() -> None:
    assert build_initial_prompt([], language="auto") == ""
    out = build_initial_prompt([f"Term{i}" for i in range(200)], language="auto")
    assert "Term0" in out and "Term199" not in out


def test_override_wins_for_every_language() -> None:
    assert build_initial_prompt(["Vue"], override="Own text.", language="auto") == "Own text."
