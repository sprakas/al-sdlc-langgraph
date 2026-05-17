import os

from jira import JIRA

from dotenv import load_dotenv


load_dotenv()


jira_client = JIRA(

    server=os.getenv("JIRA_URL"),

    basic_auth=(
        os.getenv("JIRA_EMAIL", ""),
        os.getenv("JIRA_API_TOKEN", "")
    )
)



def create_story(
    title,
    description
):

    issue = jira_client.create_issue(

        project="PAY",

        summary=title,

        description=description,

        issuetype={
            "name": "Story"
        }
    )

    return issue.key