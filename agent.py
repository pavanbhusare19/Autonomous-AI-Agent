
import os
from typing import TypedDict

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END

from tools import web_search, read_page
from planner import create_plan, decide_next_action

from usage_tracker import (
    start_usage_tracking,
    record_llm_usage,
    finish_usage_tracking
)

load_dotenv()

MODEL_NAME = "openai/gpt-oss-120b"

# Safety limit: maximum 8 web searches
MAX_SEARCHES = 8


class ResearchState(TypedDict):
    goal: str
    plan: str
    findings: list
    completed_queries: list
    trace: list
    next_query: str
    final_report: str


def plan_research(state: ResearchState):
    print("\nCreating research plan...")

    plan = create_plan(state["goal"])

    questions = [
        line.strip("0123456789.-) ")
        for line in plan.splitlines()
        if line.strip()
    ]

    first_query = questions[0] if questions else state["goal"]

    return {
        "plan": plan,
        "next_query": first_query,
        "trace": state["trace"] + [{
            "step": "Planning",
            "result": plan
        }]
    }


def research(state: ResearchState):
    query = state["next_query"]

    print(
        f"\nResearch step "
        f"{len(state['completed_queries']) + 1}"
    )

    results = web_search(query)

    findings = state["findings"] + results

    trace_entry = {
        "step": len(state["completed_queries"]) + 1,
        "tool": "web_search",
        "query": query,
        "results": results
    }

    return {
        "findings": findings,
        "completed_queries": state["completed_queries"] + [query],
        "trace": state["trace"] + [trace_entry]
    }


def read_sources(state: ResearchState):
    findings = state["findings"]

    already_read = {
        item.get("url")
        for item in state["trace"]
        if item.get("tool") == "read_page"
    }

    new_sources = []

    for item in findings:
        url = item.get("url")

        if url and url not in already_read:
            new_sources.append(item)
            already_read.add(url)

        if len(new_sources) >= 2:
            break

    trace = list(state["trace"])

    for source in new_sources:
        content = read_page(source["url"])

        trace.append({
            "step": len(trace) + 1,
            "tool": "read_page",
            "title": source.get("title", ""),
            "url": source["url"],
            "observation": content[:1500]
        })

    return {"trace": trace}


def decide(state: ResearchState):
    search_count = len(state["completed_queries"])

    if search_count >= MAX_SEARCHES:
        print("\nMaximum search limit reached.")
        return {"next_query": "STOP"}

    print("\nAgent deciding next research action...")

    compact_findings = []

    for item in state["findings"][-6:]:
        compact_findings.append({
            "title": item.get("title", "")[:100],
            "url": item.get("url", ""),
            "content": item.get("content", "")[:150]
        })

    decision = decide_next_action(
        state["goal"],
        compact_findings,
        state["completed_queries"]
    )

    if decision.upper().startswith("STOP"):
        print("\nAgent decided that research is sufficient.")
        return {"next_query": "STOP"}

    print(f"\nNext autonomous query: {decision}")

    return {"next_query": decision}


def route(state: ResearchState):
    if state["next_query"] == "STOP":
        return "finish"

    return "research"


def finish(state: ResearchState):
    print("\nGenerating final research report...")

    llm = ChatGroq(
        model=MODEL_NAME,
        temperature=0.2,
        api_key=os.getenv("GROQ_API_KEY")
    )

    compact_findings = []

    for index, item in enumerate(state["findings"][:10], start=1):
        compact_findings.append({
            "source_id": index,
            "title": item.get("title", "")[:100],
            "url": item.get("url", ""),
            "content": item.get("content", "")[:200]
        })

    prompt = f"""
    Write a concise research report.

    Research goal:
    {state['goal']}

    Research plan:
    {state['plan'][:500]}

    Verified search findings:
    {compact_findings}

    Requirements:
    1. Introduction
    2. Main applications
    3. Benefits
    4. Risks and challenges
    5. Future trends
    6. Conclusion
    7. References with the exact URLs supplied above.

    Use only information supported by the findings.
    Cite claims using [1], [2], etc.
    Do not invent facts, statistics or URLs.
    If evidence is insufficient, say so.
    """

    response = llm.invoke(prompt)

    # Record actual LLM token usage
    record_llm_usage(response, MODEL_NAME)

    report = response.content

    return {
        "final_report": report,
        "trace": state["trace"] + [{
            "step": "Final report generated",
            "status": "Completed"
        }]
    }


# Build autonomous research workflow
builder = StateGraph(ResearchState)

builder.add_node("plan", plan_research)
builder.add_node("research", research)
builder.add_node("read_sources", read_sources)
builder.add_node("decide", decide)
builder.add_node("finish", finish)

builder.set_entry_point("plan")

builder.add_edge("plan", "research")
builder.add_edge("research", "read_sources")
builder.add_edge("read_sources", "decide")

builder.add_conditional_edges(
    "decide",
    route,
    {
        "research": "research",
        "finish": "finish"
    }
)

builder.add_edge("finish", END)

research_agent = builder.compile()


def run_agent(goal):

    initial_state = {
        "goal": goal,
        "plan": "",
        "findings": [],
        "completed_queries": [],
        "trace": [],
        "next_query": "",
        "final_report": ""
    }

    # Start isolated usage tracking for this request
    token = start_usage_tracking()

    try:
        result = research_agent.invoke(initial_state)

        # Attach all LLM usage records to the result
        result["llm_usage"] = finish_usage_tracking(token)

        return result

    except Exception:
        finish_usage_tracking(token)
        raise
