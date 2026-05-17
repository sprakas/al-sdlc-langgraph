from langchain_core.prompts import ChatPromptTemplate
from app.agents.base import run_agent


prompt = ChatPromptTemplate.from_template(
    """
You are a Principal Software Architect.

Requirements:
{requirements}

Engineering Standards:
{context}

Generate:
1. High Level Architecture
2. APIs
3. DB Design
4. Event Flow
5. Security Design
6. Scalability Strategy
7. Deployment Architecture
"""
)


def run_architect_agent(
    requirements,
    context
):
    formatted_prompt = prompt.format(requirements=requirements, context=context)
    return run_agent(formatted_prompt)