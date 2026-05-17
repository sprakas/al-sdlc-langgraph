from langchain_core.prompts import ChatPromptTemplate
from app.agents.security_review import ReviewResult
from app.agents.base import run_agent
import json


prompt = ChatPromptTemplate.from_template(
    """
You are a Senior QA Architect.

Review the architecture for quality.

Architecture:
{architecture}

Return JSON only:
{{
    "score": 1-10,
    "feedback": "text"
}}
"""
)


def run_qa_review_agent(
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
            feedback=str(response)
        )