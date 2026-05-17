from langchain_core.prompts import ChatPromptTemplate
from app.agents.base import run_agent


prompt = ChatPromptTemplate.from_template(
    """
You are a Senior Engineering Lead.

Break the following user stories into granular engineering tasks.

Stories:
{stories}

Generate:
1. Frontend Tasks
2. Backend Tasks
3. Database Tasks
4. DevOps Tasks
5. Testing Tasks
"""
)


def run_breakdown_agent(stories):
    formatted_prompt = prompt.format(stories=stories)
    return run_agent(formatted_prompt)