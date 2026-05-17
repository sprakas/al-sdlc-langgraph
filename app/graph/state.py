from typing import TypedDict


class WorkflowState(TypedDict):

    feature: str

    requirements: str

    retrieved_context: str

    architecture: str

    security_score: int
    security_feedback: str

    qa_score: int
    qa_feedback: str

    retry_count: int

    stories: str

    tasks: list

    estimates: str

    jira_ids: list

    # Set by approval_node after interrupt — True = approved, False = rejected
    approved: bool

    # Set by jira_approval_node after interrupt — True = create, False = skip
    create_jira: bool
