from langchain_core.prompts import ChatPromptTemplate
from app.agents.base import run_agent


prompt = ChatPromptTemplate.from_template(
    """
You are a Senior Business Analyst.

Analyze the following feature and generate detailed requirements.

Feature:
{feature}

Generate:
1. Functional Requirements
2. Non-Functional Requirements
3. Constraints
4. Assumptions
5. Out of Scope
"""
)


def run_requirements_agent(feature):
    formatted_prompt = prompt.format(feature=feature)
    return run_agent(formatted_prompt)