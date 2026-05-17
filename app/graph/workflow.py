import threading
from typing import Any, Callable, cast
from uuid import uuid4

from langchain_core.runnables import RunnableConfig

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command, interrupt

from app.graph.state import WorkflowState
from app.agents.requirements import run_requirements_agent
from app.agents.architect import run_architect_agent
from app.agents.security_review import run_security_review_agent
from app.agents.qa_review import run_qa_review_agent
from app.agents.ba import run_ba_agent
from app.agents.breakdown import run_breakdown_agent
from app.agents.estimation import run_estimation_agent
from app.agents.jira_agent import run_jira_agent
from app.memory.chroma_store import retrieve_context, save_architecture


MAX_RETRIES = 3


# ==========================================================
# NODES
# ==========================================================

def requirements_node(state: WorkflowState):
    print("\n[Requirements Agent] Running...")
    requirements = run_requirements_agent(state["feature"])
    print("\n[Requirements Agent] Completed")
    return {"requirements": requirements}


def memory_node(state: WorkflowState):
    print("\n[Memory Agent] Retrieving engineering memory...")
    context = retrieve_context(state["feature"])
    print("\n[Memory Agent] Completed")
    return {"retrieved_context": context}


def architect_node(state: WorkflowState):
    print("\n[Architect Agent] Designing architecture...")
    architecture = run_architect_agent(
        requirements=state["requirements"],
        context=state.get("retrieved_context", ""),
    )
    save_architecture(architecture)
    print("\n[Architect Agent] Completed")
    return {
        "architecture": architecture,
        # Increment here so retry_router can compare against MAX_RETRIES
        "retry_count": state.get("retry_count", 0) + 1,
    }


def security_review_node(state: WorkflowState):
    print("\n[Security Review Agent] Reviewing architecture...")
    result = run_security_review_agent(state["architecture"])
    print(f"\n[Security Review Agent] Score: {result.score}")
    return {"security_score": result.score, "security_feedback": result.feedback}


def qa_review_node(state: WorkflowState):
    print("\n[QA Review Agent] Reviewing architecture...")
    result = run_qa_review_agent(state["architecture"])
    print(f"\n[QA Review Agent] Score: {result.score}")
    return {"qa_score": result.score, "qa_feedback": result.feedback}


def approval_node(state: WorkflowState):
    """
    Human-in-the-loop gate — pauses the graph here.
    The architecture string is passed to interrupt() so the UI can display it.
    Resumes when run_workflow calls Command(resume=<bool>).
    """
    print("\n[Approval] Waiting for Tech Lead decision...")
    approved: bool = interrupt(state["architecture"])
    return {"approved": approved}


def ba_node(state: WorkflowState):
    print("\n[BA Agent] Generating user stories...")
    stories = run_ba_agent(state["architecture"])
    return {"stories": stories}


def breakdown_node(state: WorkflowState):
    print("\n[Task Breakdown Agent] Generating engineering tasks...")
    tasks_raw = run_breakdown_agent(state["stories"])
    task_list = [
        str(task).strip()
        for task in (
            tasks_raw if isinstance(tasks_raw, list) else tasks_raw.split("\n")
        )
        if (task.strip() if isinstance(task, str) else task)
    ]
    return {"tasks": task_list}


def estimation_node(state: WorkflowState):
    print("\n[Estimation Agent] Estimating tasks...")
    estimates = run_estimation_agent("\n".join(state["tasks"]))
    return {"estimates": estimates}


def jira_approval_node(state: WorkflowState):
    """
    Human-in-the-loop gate — pauses the graph here.
    The task list is passed to interrupt() so the UI can display it.
    Resumes when run_workflow calls Command(resume=<bool>).
    """
    print("\n[Jira Approval] Waiting for Jira creation decision...")
    create_jira: bool = interrupt("\n".join(state["tasks"]))
    return {"create_jira": create_jira}


def jira_node(state: WorkflowState):
    if not state.get("create_jira", False):
        return {"jira_ids": []}
    print("\n[Jira Agent] Creating Jira stories...")
    jira_ids = run_jira_agent("\n".join(state["tasks"]))
    print(f"\n[Jira Agent] Created tickets: {jira_ids}")
    return {"jira_ids": jira_ids}


# ==========================================================
# ROUTERS
# ==========================================================

def retry_router(state: WorkflowState) -> str:
    """After QA review: pass → approval, fail → retry architect, exhausted → end."""
    if state["security_score"] >= 7 and state["qa_score"] >= 7:
        print("\n[Workflow] Reviews passed")
        return "approval"
    retry_count = state.get("retry_count", 0)
    if retry_count >= MAX_RETRIES:
        print("\n[Workflow] Maximum retries exceeded")
        return "failed"
    print("\n[Workflow] Retrying architecture generation...")
    return "architect"


def approval_router(state: WorkflowState) -> str:
    """After approval_node resolves: approved → ba, rejected → end."""
    return "continue" if state.get("approved") else "end"


# ==========================================================
# GRAPH
# ==========================================================

_builder = StateGraph(WorkflowState)

_builder.add_node("requirements",   requirements_node)
_builder.add_node("memory",         memory_node)
_builder.add_node("architect",      architect_node)
_builder.add_node("security_review", security_review_node)
_builder.add_node("qa_review",      qa_review_node)
_builder.add_node("approval",       approval_node)       # interrupt inside
_builder.add_node("ba",             ba_node)
_builder.add_node("breakdown",      breakdown_node)
_builder.add_node("estimation",     estimation_node)
_builder.add_node("jira_approval",  jira_approval_node)  # interrupt inside
_builder.add_node("jira",           jira_node)

_builder.set_entry_point("requirements")

_builder.add_edge("requirements",    "memory")
_builder.add_edge("memory",          "architect")
_builder.add_edge("architect",       "security_review")
_builder.add_edge("security_review", "qa_review")

_builder.add_conditional_edges(
    "qa_review",
    retry_router,
    {"architect": "architect", "approval": "approval", "failed": END},
)

_builder.add_conditional_edges(
    "approval",
    approval_router,
    {"continue": "ba", "end": END},
)

_builder.add_edge("ba",           "breakdown")
_builder.add_edge("breakdown",    "estimation")
_builder.add_edge("estimation",   "jira_approval")
_builder.add_edge("jira_approval","jira")
_builder.add_edge("jira",         END)

# MemorySaver keeps state in-memory so graph.stream() can be resumed
# after each interrupt via Command(resume=...).
# NOTE: state is lost on process restart — use SqliteSaver/PostgresSaver
# for persistence across restarts.
_checkpointer = MemorySaver()
graph = _builder.compile(checkpointer=_checkpointer)


# ==========================================================
# NODE → UI EVENT DISPATCHER
# ==========================================================

def _dispatch(
    node: str,
    output: dict[str, Any],
    emit: Callable[[str, str], None],
    attempt: list[int],
) -> None:
    """Translate a node's output dict into one or more UI event callbacks."""
    if node == "requirements":
        emit("requirements", str(output.get("requirements", "")))

    elif node == "memory":
        emit("memory", str(output.get("retrieved_context")) or "No prior context found.")

    elif node == "architect":
        attempt[0] += 1
        emit(f"architecture_attempt_{attempt[0]}", str(output.get("architecture", "")))

    elif node == "security_review":
        emit(
            "security_review",
            f"Score: {output.get('security_score')}/10\n\n{output.get('security_feedback')}",
        )

    elif node == "qa_review":
        emit(
            "qa_review",
            f"Score: {output.get('qa_score')}/10\n\n{output.get('qa_feedback')}",
        )

    elif node == "ba":
        emit("stories", str(output.get("stories", "")))

    elif node == "breakdown":
        tasks = [str(t) for t in output.get("tasks", [])]
        emit("tasks", "\n".join(tasks))

    elif node == "estimation":
        emit("estimates", str(output.get("estimates", "")))

    elif node == "jira":
        jira_ids = output.get("jira_ids", [])
        if jira_ids:
            emit("jira", "Tickets created:\n" + "\n".join(str(j) for j in jira_ids))
        else:
            emit("jira_skipped", "Jira ticket creation skipped.")

    # approval / jira_approval outputs are handled inline in run_workflow


# ==========================================================
# RUN WORKFLOW  (UI entry point)
#
# Uses graph.stream() for execution.  The two interrupt() calls inside
# approval_node and jira_approval_node pause the graph; run_workflow
# collects the human decision and resumes with Command(resume=<bool>).
#
# KNOWN LIMITATIONS
# -----------------
# 1. Stop granularity: stop_event is checked between node boundaries.
#    A running LLM call cannot be interrupted mid-generation.
# 2. Token streaming: graph.stream(stream_mode="updates") yields complete
#    node outputs, not token-by-token.  The UI "streaming" stage cards
#    will not fire unless agents themselves emit partial tokens.
# 3. Checkpoint persistence: MemorySaver is in-process only.  Replace
#    with SqliteSaver / PostgresSaver to survive server restarts.
# ==========================================================

def run_workflow(
    feature: str,
    event_callback: Callable[[dict], None],
    approval_fn: Callable[[str], bool],
    jira_approval_fn: Callable[[str], bool],
    stop_event: threading.Event,
) -> None:

    def emit(stage: str, message: str) -> None:
        event_callback({"stage": stage, "message": message})

    def check_stop() -> bool:
        if stop_event.is_set():
            emit("stopped", "Workflow stopped.")
            return True
        return False

    # Unique thread ID ensures each run gets its own checkpoint namespace
    config: RunnableConfig = {"configurable": {"thread_id": str(uuid4())}}
    # Mutable list so _dispatch can mutate it inside the nested scope
    attempt: list[int] = [0]

    try:
        # ── Phase 1: start → approval interrupt ───────────────────────
        create_jira: bool = False  # default; overwritten in Phase 2
        for event in graph.stream(
            cast(WorkflowState, {"feature": feature, "retry_count": 0}),
            config,
            stream_mode="updates",
        ):
            if check_stop():
                return

            if "__interrupt__" in event:
                # Graph paused inside approval_node; value is the architecture string
                architecture = str(event["__interrupt__"][0].value)
                emit("approval_required", architecture)
                approved = approval_fn(architecture)   # blocks on UI queue
                if check_stop():
                    return
                if not approved:
                    emit("stopped", "Architecture rejected. Workflow stopped.")
                    return
                emit("approved", "Architecture approved by Tech Lead. Continuing…")
                break

            for node, output in event.items():
                if not node.startswith("__"):
                    _dispatch(node, output, emit, attempt)

        # ── Phase 2: resume → jira_approval interrupt ──────────────────
        for event in graph.stream(
            Command(resume=True),   # approved=True fed into approval_node
            config,
            stream_mode="updates",
        ):
            if check_stop():
                return

            if "__interrupt__" in event:
                # Graph paused inside jira_approval_node; value is task list
                task_summary = str(event["__interrupt__"][0].value)
                emit("jira_approval_required", task_summary)
                create_jira = jira_approval_fn(task_summary)   # blocks on UI queue
                if check_stop():
                    return
                break

            for node, output in event.items():
                if not node.startswith("__"):
                    _dispatch(node, output, emit, attempt)

        # ── Phase 3: resume → graph END ────────────────────────────────
        for event in graph.stream(
            Command(resume=create_jira),   # create_jira fed into jira_approval_node
            config,
            stream_mode="updates",
        ):
            if check_stop():
                return
            for node, output in event.items():
                if not node.startswith("__"):
                    _dispatch(node, output, emit, attempt)

        # Read final state for the summary card
        snap = graph.get_state(config)
        s = snap.values
        emit("memory_saved", "Architecture saved to organisational memory.")
        emit(
            "completed",
            f"Workflow complete!\n\n"
            f"Security: {s.get('security_score')}/10 | "
            f"QA: {s.get('qa_score')}/10 | "
            f"Tasks: {len(s.get('tasks', []))} | "
            f"Jira: {'yes' if s.get('create_jira') else 'skipped'}",
        )

    except Exception as exc:
        emit("error", f"Unexpected error: {exc}")

