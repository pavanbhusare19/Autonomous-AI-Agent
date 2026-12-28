
import os
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from usage_tracker import record_llm_usage

load_dotenv()

MODEL_NAME = "openai/gpt-oss-120b"

llm = ChatGroq(
    model=MODEL_NAME,
    temperature=0.2,
    api_key=os.getenv("GROQ_API_KEY")
)


def create_plan(goal):
    prompt = f"""
    Create exactly 5 short research questions for this goal:
    {goal}

    Cover applications, benefits, risks, challenges and future trends.
    Return a numbered list.
    """

    response = llm.invoke(prompt)

    record_llm_usage(response, MODEL_NAME)

    return response.content


def decide_next_action(goal, findings, completed_queries):

    summaries = []

    for item in findings[-10:]:
        summaries.append({
            "title": item.get("title", "")[:150],
            "url": item.get("url", ""),
            "content": item.get("content", "")[:250]
        })

    prompt = f"""
    Research goal: {goal}

    Completed queries: {completed_queries}

    Short findings:
    {summaries}

    Decide if research is sufficient.

    Requirements:
    - At least 5 completed searches.
    - At least 3 distinct source URLs.
    - Cover the main aspects of the goal.

    If sufficient, respond exactly STOP.
    Otherwise provide one new search query only.
    """

    response = llm.invoke(prompt)

    record_llm_usage(response, MODEL_NAME)

    return response.content.strip()
