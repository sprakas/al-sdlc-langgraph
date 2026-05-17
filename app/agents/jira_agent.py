from app.tools.jira_tool import (
    create_story
)



def run_jira_agent(tasks):

    jira_ids = []

    for task in tasks.split("\n"):

        task = task.strip()

        if not task:
            continue

        ticket = create_story(
            title=task,
            description=task
        )

        jira_ids.append(ticket)

    return jira_ids