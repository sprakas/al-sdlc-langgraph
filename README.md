# AI SDLC LangGraph

Automates the software development lifecycle using LangGraph agents — from a feature request to Jira tickets, with architecture review and Tech Lead approval in the loop.

**Stack:** LangGraph · LangChain · Ollama (llama3.1:8b) · ChromaDB · Jira · Gradio

---

## Workflow

```
Feature Request (user input)
      │
      ▼
┌─────────────────────┐
│  Input Guardrail    │  → LLM + keyword check: is this a valid software
│  (Validation)       │    feature request? Rejects gibberish / off-topic.
└─────────┬───────────┘
          │  Valid                    Invalid → ❌ Error card, stop
          ▼
┌─────────────────────┐
│  Requirements Agent │  → Functional & Non-Functional Requirements,
│  (Product Analyst)  │    Edge Cases, Risks, Dependencies, Compliance
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Retrieve Memory    │  → Pull past architecture patterns from ChromaDB
│  (ChromaDB)         │
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Architect Agent    │  → HLD, APIs, DB Design, Event Flow,
│  (Principal Arch.)  │    Security, Scalability, Deployment
└─────────┬───────────┘
          │
      ┌───┴───┐
      ▼       ▼
┌──────────┐ ┌──────────┐
│ Security │ │    QA    │  → Score out of 10 + feedback
│  Review  │ │  Review  │
└──────────┘ └──────────┘
      │           │
      └─────┬─────┘
            │  Both scores ≥ 8?
       No ──┘  (max 3 retries, feedback fed back to Architect)
       Yes
            │
            ▼
┌─────────────────────┐
│  Tech Lead Approval │  → Manual approve / reject via UI button
└─────────┬───────────┘
          │  Approved              Rejected → ❌ Error card, stop
          ▼
┌─────────────────────┐
│   Save to Memory    │  → Store architecture in ChromaDB
│   (ChromaDB)        │
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│     BA Agent        │  → Per-story: Epic, User Stories (US-N),
│ (Business Analyst)  │    Story-specific ACs + Technical Notes
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Breakdown Agent    │  → Per-story: Backend / Frontend / QA / DevOps
│  (Eng. Manager)     │    tasks (no restatement of story content)
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Estimation Agent   │  → Story points table per story + grand total
│  (Scrum Expert)     │    (Fibonacci: 1,2,3,5,8,13)
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Jira Approval      │  → Manual approve / skip via UI button
└─────────┬───────────┘
          │  Approved              Skipped → ⏭️ Jira Skipped card
          ▼
┌─────────────────────┐
│    Jira Agent       │  → Creates Jira tickets for every task
└─────────┬───────────┘
          │
          ▼
      🎉 Completed

──────────────────────────────────────────
⏹ Stop button available at any checkpoint
──────────────────────────────────────────
```

---

## Prerequisites

- [Ollama](https://ollama.com) running locally with `llama3.1:8b` pulled
- A Jira account with an API token

```bash
ollama pull llama3.1:8b
```

---

## Setup

```bash
# 1. Clone and enter the project
git clone <repo-url>
cd ai-sdlc-langgraph

# 2. Copy and fill in environment variables
cp .env .env.example

# 3. Install dependencies
make install
```

### `.env` values

| Variable | Description |
|---|---|
| `OLLAMA_MODEL` | Model name, e.g. `llama3.1:8b` |
| `JIRA_URL` | e.g. `https://your-domain.atlassian.net` |
| `JIRA_EMAIL` | Your Atlassian account email |
| `JIRA_API_TOKEN` | API token from https://id.atlassian.com/manage-profile/security/api-tokens |

---

## Run

```bash
make run
```

Opens the Gradio UI at **http://127.0.0.1:7860**.

1. Enter a feature request in the text box
2. Press **Send** or hit Enter
3. Watch each stage stream in real time
4. When prompted, click **Approve Architecture** or **Reject**
5. When prompted, click **Create Jira Tickets** or **Skip**

---

## Project Structure

```
.
├── main.py                         # Entry point — launches Gradio UI
├── Makefile
├── pyproject.toml
├── .env
└── app/
    ├── ui/
    │   └── ui.py                   # Gradio chat UI
    ├── agents/
    │   ├── guardrail.py            # Input validation
    │   ├── requirements.py         # Feature → detailed requirements
    │   ├── architect.py            # Requirements → architecture design
    │   ├── security_review.py      # Architecture → security score + feedback
    │   ├── qa_review.py            # Architecture → QA score + feedback
    │   ├── ba.py                   # Architecture → user stories
    │   ├── breakdown.py            # Stories → engineering tasks
    │   ├── estimation.py           # Tasks → sprint estimates
    │   ├── jira_agent.py           # Tasks → Jira tickets
    │   └── base.py                 # Shared LLM runner
    ├── graph/
    │   ├── workflow.py             # LangGraph graph + run_workflow (UI entry point)
    │   └── state.py                # WorkflowState TypedDict
    ├── llm/
    │   └── ollama.py               # Ollama LLM client
    ├── memory/
    │   └── chroma_store.py         # ChromaDB retrieval & persistence
    └── tools/
        └── jira_tool.py            # Jira REST API wrapper
```

---

## Makefile targets

| Command | Description |
|---|---|
| `make install` | Install dependencies via uv |
| `make run` | Launch the Gradio UI |
| `make lint` | Run ruff linter |
| `make format` | Format code with ruff |
| `make clean` | Remove `__pycache__` and `.pyc` files |
| `make clean-db` | Delete the local ChromaDB vector store |
