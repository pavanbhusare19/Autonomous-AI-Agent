
import os
import re
import time
from functools import wraps
from typing import TypedDict
from urllib.parse import urlparse

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END
from langfuse import get_client

from tools import web_search, read_page, normalize_url
from planner import create_plan, decide_next_action

from usage_tracker import (
    start_usage_tracking,
    record_llm_usage,
    finish_usage_tracking
)

load_dotenv()

MODEL_NAME = "openai/gpt-oss-120b"
MAX_SEARCHES = 8
MAX_SOURCES = 12
MAX_READ_PER_STEP = 2

langfuse = get_client()

STOP_WORDS = {
    "the", "and", "for", "with", "from", "that", "this",
    "are", "was", "were", "into", "about", "using", "use",
    "how", "what", "why", "when", "where", "which",
    "their", "there", "these", "those", "can", "could",
    "should", "would", "will", "its", "has", "have",
    "had", "been", "being", "between", "through",
    "applications", "application", "benefits", "risks",
    "challenges", "future", "trends", "analysis",
    "research", "study", "studies", "overview"
}


class ResearchState(TypedDict):
    goal: str
    plan: str
    findings: list
    completed_queries: list
    trace: list
    next_query: str
    final_report: str


# --------------------------------------------------
# LANGFUSE WORKFLOW OBSERVATION DECORATOR
# --------------------------------------------------

def observe_node(observation_name):

    def decorator(func):

        @wraps(func)
        def wrapper(state):

            started = time.perf_counter()

            with langfuse.start_as_current_observation(
                name=observation_name,
                as_type="span",
                input={
                    "goal": state.get("goal", ""),
                    "completed_searches": len(
                        state.get("completed_queries", [])
                    ),
                    "findings_count": len(
                        state.get("findings", [])
                    )
                }
            ) as observation:

                result = func(state)

                latency_ms = round(
                    (time.perf_counter() - started) * 1000,
                    2
                )

                observation.update(
                    output={
                        "status": "completed",
                        "latency_ms": latency_ms
                    },
                    metadata={
                        "workflow_node": observation_name
                    }
                )

                return result

        return wrapper

    return decorator


# --------------------------------------------------
# RESEARCH QUALITY FUNCTIONS
# --------------------------------------------------

def calculate_research_quality(report, verified_sources):

    citation_count = len(
        set(re.findall(r"\[(\d+)\]", report))
    )

    source_score = min(verified_sources / 3, 1.0)
    citation_score = min(citation_count / 3, 1.0)
    report_score = min(len(report) / 1000, 1.0)

    quality_score = (
        source_score * 0.4
        + citation_score * 0.3
        + report_score * 0.3
    )

    return round(quality_score, 3)


# --------------------------------------------------
# RELEVANCE AND SOURCE HELPERS
# --------------------------------------------------

def extract_keywords(text: str):

    words = re.findall(r"[a-zA-Z0-9]+", text.lower())

    return {
        word for word in words
        if len(word) > 2 and word not in STOP_WORDS
    }


def relevance_score(goal: str, title: str, content: str):

    goal_words = extract_keywords(goal)

    if not goal_words:
        return 1.0

    title_words = extract_keywords(title)
    content_words = extract_keywords(content)

    title_matches = len(goal_words & title_words)
    content_matches = len(goal_words & content_words)

    return (
        (title_matches * 2 + content_matches)
        / (len(goal_words) * 3)
    )


def source_domain(url: str):

    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


# --------------------------------------------------
# NODE 1: PLANNING
# --------------------------------------------------

@observe_node("research-planning")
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


# --------------------------------------------------
# NODE 2: WEB RESEARCH
# --------------------------------------------------

@observe_node("web-research")
def research(state: ResearchState):

    query = state["next_query"]

    print(
        f"\nResearch step "
        f"{len(state['completed_queries']) + 1}"
    )

    results = web_search(query)

    findings = list(state["findings"])

    existing_urls = {
        item.get("normalized_url")
        or normalize_url(item.get("url", ""))
        for item in findings
    }

    accepted = []
    rejected = []

    for item in results:

        url = item.get("url", "")
        normalized = (
            item.get("normalized_url")
            or normalize_url(url)
        )

        if not normalized or normalized in existing_urls:
            continue

        score = relevance_score(
            state["goal"],
            item.get("title", ""),
            item.get("content", "")
        )

        item = dict(item)

        item["normalized_url"] = normalized
        item["relevance_score"] = round(score, 3)
        item["domain"] = source_domain(url)
        item["page_content"] = ""
        item["read_status"] = "not_read"

        if score < 0.04:

            rejected.append({
                "title": item.get("title", ""),
                "url": url,
                "reason": "Low keyword relevance",
                "score": round(score, 3)
            })

            continue

        findings.append(item)
        existing_urls.add(normalized)
        accepted.append(item)

    trace_entry = {
        "step": len(state["completed_queries"]) + 1,
        "tool": "web_search",
        "query": query,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "rejected_sources": rejected,
        "results": accepted
    }

    return {
        "findings": findings,
        "completed_queries": (
            state["completed_queries"] + [query]
        ),
        "trace": state["trace"] + [trace_entry]
    }


# --------------------------------------------------
# NODE 3: SOURCE READING
# --------------------------------------------------

@observe_node("source-reading")
def read_sources(state: ResearchState):

    findings = [
        dict(item) for item in state["findings"]
    ]

    candidates = [
        (index, item)
        for index, item in enumerate(findings)
        if item.get("read_status") == "not_read"
        and item.get("url")
    ]

    candidates.sort(
        key=lambda pair: pair[1].get(
            "relevance_score", 0
        ),
        reverse=True
    )

    selected = candidates[:MAX_READ_PER_STEP]

    trace = list(state["trace"])

    for index, source in selected:

        print(
            f"\nReading source: "
            f"{source.get('title', '')}"
        )

        content = read_page(source["url"])

        successful = (
            isinstance(content, str)
            and len(content.strip()) >= 300
            and not content.lower().startswith(
                (
                    "page reading failed",
                    "unsupported content type",
                    "pdf source detected"
                )
            )
        )

        findings[index]["page_content"] = (
            content[:12000] if successful else ""
        )

        findings[index]["read_status"] = (
            "verified_read" if successful
            else "read_failed"
        )

        trace.append({
            "step": len(trace) + 1,
            "tool": "read_page",
            "title": source.get("title", ""),
            "url": source["url"],
            "domain": source.get("domain", ""),
            "status": findings[index]["read_status"],
            "observation": (
                content[:1200]
                if isinstance(content, str)
                else "No readable content"
            )
        })

    return {
        "findings": findings,
        "trace": trace
    }


# --------------------------------------------------
# NODE 4: AUTONOMOUS RESEARCH DECISION
# --------------------------------------------------

@observe_node("research-decision")
def decide(state: ResearchState):

    search_count = len(state["completed_queries"])

    if search_count >= MAX_SEARCHES:

        print("\nMaximum search limit reached.")

        return {"next_query": "STOP"}

    print("\nAgent deciding next research action...")

    compact_findings = []

    for item in state["findings"][-10:]:

        compact_findings.append({
            "title": item.get("title", "")[:150],
            "url": item.get("url", ""),
            "content": (
                item.get("page_content", "")
                or item.get("content", "")
            )[:250],
            "read_status": item.get("read_status", ""),
            "relevance_score": item.get(
                "relevance_score", 0
            )
        })

    decision = decide_next_action(
        state["goal"],
        compact_findings,
        state["completed_queries"]
    )

    if decision.upper().startswith("STOP"):

        print(
            "\nAgent decided that research is sufficient."
        )

        return {"next_query": "STOP"}

    print(f"\nNext autonomous query: {decision}")

    return {"next_query": decision}


# --------------------------------------------------
# ROUTING
# --------------------------------------------------

def route(state: ResearchState):

    if state["next_query"] == "STOP":
        return "finish"

    return "research"


# --------------------------------------------------
# NODE 5: FINAL REPORT GENERATION
# --------------------------------------------------

@observe_node("final-report")
def finish(state: ResearchState):

    print(
        "\nGenerating evidence-based research report..."
    )

    llm = ChatGroq(
        model=MODEL_NAME,
        temperature=0.2,
        api_key=os.getenv("GROQ_API_KEY")
    )

    verified_sources = [
        item for item in state["findings"]
        if item.get("read_status") == "verified_read"
        and item.get("page_content")
    ]

    verified_sources.sort(
        key=lambda item: item.get(
            "relevance_score", 0
        ),
        reverse=True
    )

    selected_sources = verified_sources[:4]

    evidence = []

    for index, item in enumerate(
        selected_sources, start=1
    ):

        evidence.append({
            "source_id": index,
            "title": item.get("title", ""),
            "domain": item.get("domain", ""),
            "url": item.get("url", ""),
            "relevance_score": item.get(
                "relevance_score", 0
            ),
            "extracted_content": item.get(
                "page_content", ""
)[:1400]
        })

    if not evidence:

        prompt = f"""
        Research goal: {state['goal']}

        Research plan:
        {state['plan']}

        No webpage content could be successfully extracted.

        Do not invent a research report, references, statistics,
        findings, or citations.

        Explain that source verification failed and that the
        available evidence is insufficient for reliable conclusions.
        Mention that search snippets alone are not verified evidence.
        """

    else:

        prompt = f"""
        You are an evidence-based research report writer.

        RESEARCH GOAL:
        {state['goal']}

        RESEARCH PLAN:
        {state['plan'][:1000]}

        SUCCESSFULLY EXTRACTED SOURCE CONTENT:
        {evidence}

        REPORT STRUCTURE:
        1. Introduction
        2. Main applications
        3. Benefits
        4. Risks and challenges
        5. Future trends
        6. Conclusion
        7. References

        STRICT EVIDENCE RULES:

        - Use only the extracted source content as factual evidence.
        - Cite supported claims with [1], [2], etc.
        - Each citation must correspond to the correct source ID.
        - References must use the exact title and URL provided.
        - Never invent authors, publication dates, URLs or statistics.
        - Do not treat search snippets as verified page content.
        - Do not claim a source proves something it does not discuss.
        - If sources disagree, explain the disagreement.
        - If evidence is insufficient, explicitly state the limitation.
        - Avoid repeating the same source as multiple references.
        - Do not present unsupported numerical performance claims.
        - Clearly distinguish established findings from potential trends.

        Write a clear, concise, technically accurate report.
        """

    # Track the final LLM generation in Langfuse.
    started = time.perf_counter()

    with langfuse.start_as_current_observation(
        name="final-report-generation",
        as_type="generation",
        model=MODEL_NAME,
        model_parameters={"temperature": 0.2},
        input={"prompt": prompt}
    ) as generation:

        response = llm.invoke(prompt)

        usage = (
            getattr(response, "usage_metadata", None)
            or {}
        )

        if usage:

            input_tokens = usage.get(
                "input_tokens", 0
            )

            output_tokens = usage.get(
                "output_tokens", 0
            )

        else:

            metadata = (
                getattr(response, "response_metadata", {})
                or {}
            )

            token_usage = metadata.get(
                "token_usage", {}
            )

            input_tokens = token_usage.get(
                "prompt_tokens", 0
            )

            output_tokens = token_usage.get(
                "completion_tokens", 0
            )

        latency_ms = round(
            (time.perf_counter() - started) * 1000,
            2
        )

        generation.update(
            output=response.content,
            usage_details={
                "input_tokens": int(input_tokens or 0),
                "output_tokens": int(output_tokens or 0)
            },
            metadata={
                "latency_ms": latency_ms
            }
        )

    record_llm_usage(response, MODEL_NAME)

    report = response.content

    return {
        "final_report": report,
        "trace": state["trace"] + [{
            "step": "Final report generated",
            "status": "Completed",
            "verified_source_count": len(
                selected_sources
            ),
            "total_unique_source_count": len(
                state["findings"]
            )
        }]
    }


# --------------------------------------------------
# BUILD AUTONOMOUS RESEARCH WORKFLOW
# --------------------------------------------------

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


# --------------------------------------------------
# MAIN ENTRY POINT WITH ROOT TRACE
# --------------------------------------------------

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

    token = start_usage_tracking()

    try:

        with langfuse.start_as_current_observation(
            name="researchpilot-request",
            as_type="span",
            input={"goal": goal}
        ) as root:

            result = research_agent.invoke(initial_state)

            usage_records = finish_usage_tracking(token)

            result["llm_usage"] = usage_records

            report = result.get("final_report", "")

            verified_count = sum(
                1 for item in result.get("findings", [])
                if item.get("read_status") == "verified_read"
                and item.get("page_content")
            )

            quality_score = calculate_research_quality(
                report,
                verified_count
            )

            root.update(
                output={
                    "status": "completed",
                    "verified_sources": verified_count,
                    "search_count": len(
                        result.get("completed_queries", [])
                    ),
                    "quality_score": quality_score
                },
                metadata={
                    "model": MODEL_NAME,
                    "llm_calls": len(usage_records),
                    "total_tokens": sum(
                        item.get("total_tokens", 0)
                        for item in usage_records
                    ),
                    "quality_metric": "research_quality",
                    "quality_score": quality_score
                }
            )

            # Attach a numeric quality score to the trace.
            try:

                langfuse.create_score(
                    name="research_quality",
                    value=quality_score,
                    trace_id=root.trace_id,
                    data_type="NUMERIC",
                    comment=(
                        f"Verified sources: {verified_count}; "
                        f"searches: "
                        f"{len(result.get('completed_queries', []))}"
                    )
                )

            except Exception as score_error:

                print(
                    "Quality score submission warning:",
                    str(score_error)
                )

        langfuse.flush()

        return result

    except Exception:

        finish_usage_tracking(token)
        langfuse.flush()

        raise
