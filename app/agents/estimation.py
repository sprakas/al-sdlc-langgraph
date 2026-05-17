from langchain_core.prompts import ChatPromptTemplate
from app.agents.base import run_agent


prompt = ChatPromptTemplate.from_template(
    """
You are a Senior Engineering Manager.

Estimate the following engineering tasks.

Tasks:
{tasks}

Generate:
1. Time Estimates (hours/days)
2. Complexity (Low/Medium/High)
3. Dependencies
4. Team Size Required
5. Total Sprint Plan
"""
)


def run_estimation_agent(tasks):
    formatted_prompt = prompt.format(tasks=tasks)
    return run_agent(formatted_prompt)