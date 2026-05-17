from app.llm.ollama import llm



def run_agent(prompt):

    response = llm.invoke(prompt)

    return response.content