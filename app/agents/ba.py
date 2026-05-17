from langchain_core.prompts import ChatPromptTemplate
from app.agents.base import run_agent


prompt = ChatPromptTemplate.from_template(
    """
You are a Senior Business Analyst.

Convert the architecture into detailed user stories.

Architecture:
{architecture}

Generate:
1. User Stories (As a... I want... So that...)
2. Acceptance Criteria
3. Priority
4. Story Points
"""
)


def run_ba_agent(architecture):
    formatted_prompt = prompt.format(architecture=architecture)
    return run_agent(formatted_prompt)