BIAS_QUESTIONS = [
    {
        "bias_type": "confirmation_bias",
        "question": "What evidence would prove you wrong?",
    },
    {
        "bias_type": "overconfidence",
        "question": "If this fails once, how surprised would you be?",
    },
    {
        "bias_type": "availability_bias",
        "question": "Are you overweighting recent or vivid examples?",
    },
    {
        "bias_type": "sunk_cost_fallacy",
        "question": "Would you still choose this if you started fresh today?",
    },
    {
        "bias_type": "planning_fallacy",
        "question": "What is the outside-view base rate for similar projects?",
    },
]

PREMORTEM_PROMPT = (
    "Imagine it is past the review date and this failed badly. "
    "What are the 1–3 most likely reasons it happened?"
)


def get_default_bias_questions(max_questions: int = 3) -> list[dict[str, str]]:
    return BIAS_QUESTIONS[:max_questions]
