import os

from dotenv import load_dotenv

from langchain_ollama import ChatOllama


load_dotenv()


llm = ChatOllama(model=os.getenv(
        "OLLAMA_MODEL",
        "llama3.1:8b"
    ),
    temperature=0
)