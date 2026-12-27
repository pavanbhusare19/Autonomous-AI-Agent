import streamlit as st
import json
from agent import run_agent

st.set_page_config(
    page_title="ResearchPilot AI",
    page_icon="🔬",
    layout="wide"
)

st.title("🔬 ResearchPilot AI")
st.subheader("Autonomous AI Research Agent")

st.write(
    "An AI agent that plans research, searches the web, "
    "reads sources and generates a cited research report."
)

goal = st.text_area(
    "Enter your research goal:",
    value="Research the current state of Generative AI in healthcare, including applications, benefits, risks, and future trends.",
    height=120
)

if st.button("🚀 Start Autonomous Research"):
    if not goal.strip():
        st.warning("Please enter a research goal.")
    else:
        with st.spinner("ResearchPilot AI is researching..."):
            try:
                result = run_agent(goal)

                st.success("Research completed!")

                st.header("📄 Final Research Report")
                st.markdown(result["final_report"])

                st.header("🔍 Research Execution Trace")

                for item in result["trace"]:
                    with st.expander(str(item.get("step", "Research step"))):
                        st.json(item)

                st.download_button(
                    "Download Research Trace",
                    data=json.dumps(result["trace"], indent=2),
                    file_name="research_trace.json",
                    mime="application/json"
                )

                st.download_button(
                    "Download Research Report",
                    data=result["final_report"],
                    file_name="research_report.md",
                    mime="text/markdown"
                )

            except Exception as error:
                st.error(f"Research failed: {error}")