import json
from langchain_core.prompts import ChatPromptTemplate
from app.agents.base import run_agent


class ReviewResult:

    def __init__(
        self,
        score,
        feedback
    ):

        self.score = score

        self.feedback = feedback


prompt = ChatPromptTemplate.from_template(
    """
You are a Senior Security Architect.

Review the architecture for security vulnerabilities and risks.

Architecture:
{architecture}

Return JSON only:
{{
    "score": 1-10,
    "feedback": "text"
}}
"""
)


def run_security_review_agent(
    architecture
):
    formatted_prompt = prompt.format(architecture=architecture)

    response = run_agent(formatted_prompt)

    try:

        data = json.loads(str(response))

        return ReviewResult(
            score=data["score"],
            feedback=data["feedback"]
        )

    except Exception:

        return ReviewResult(
            score=7,
            feedback=response
        )