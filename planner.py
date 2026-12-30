
import os
import time
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langfuse import get_client
from usage_tracker import record_llm_usage

load_dotenv()

MODEL_NAME = "openai/gpt-oss-120b"

llm = ChatGroq(
    model=MODEL_NAME,
    temperature=0.2,
    api_key=os.getenv("GROQ_API_KEY")
)

langfuse = get_client()


def tracked_llm_call(prompt, observation_name):
    start_time = time.perf_counter()

    with langfuse.start_as_current_observation(
        name=observation_name,
        as_type="generation",
        model=MODEL_NAME,
        model_parameters={"temperature": 0.2},
        input={"prompt": prompt}
    ) as generation:

        response = llm.invoke(prompt)

        usage = getattr(response, "usage_metadata", None) or {}

        if usage:
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)
        else:
            metadata = getattr(response, "response_metadata", {}) or {}
            token_usage = metadata.get("token_usage", {})
            input_tokens = token_usage.get("prompt_tokens", 0)
            output_tokens = token_usage.get("completion_tokens", 0)

        latency_ms = round(
            (time.perf_counter() - start_time) * 1000, 2
        )

        generation.update(
            output=response.content,
            usage_details={
                "input_tokens": int(input_tokens or 0),
                "output_tokens": int(output_tokens or 0)
            },
            metadata={"latency_ms": latency_ms}
        )

        record_llm_usage(response, MODEL_NAME)

        return response


def create_plan(goal):
    prompt = f"""
    Create exactly 5 short research questions for this goal:
    {goal}

    Cover applications, benefits, risks, challenges and future trends.
    Return a numbered list.
    """

    response = tracked_llm_call(prompt, "research-planning")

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

    response = tracked_llm_call(prompt, "research-decision")

    return response.content.strip()
