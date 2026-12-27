🔬 ResearchPilot AI – Autonomous AI Research Agent

ResearchPilot AI is an autonomous research agent that plans research tasks, searches the web, reads relevant sources, evaluates findings, and generates a structured research report with source references.

🚀 Features

Autonomous Planning: Creates research questions based on the user's goal.

Web Search: Uses Tavily to discover relevant information.

Source Reading: Extracts webpage content using Requests and BeautifulSoup.

Intelligent Decisions: Uses an LLM to decide whether more research is required.

Stopping Condition: Stops when research is sufficient, with a maximum of 8 searches as a safety limit.

Report Generation: Produces a structured research report with source URLs.

Execution Trace: Displays research steps and tool outputs.

Download Options: Download the final report and execution trace.

🛠️ Technology Stack

Python

LangGraph

LangChain Groq

Groq LLM

Tavily Search API

Streamlit

Requests

BeautifulSoup

📁 Project Structure

Autonomous-AI-Agent/
│
├── app.py
├── agent.py
├── planner.py
├── tools.py
├── requirements.txt
├── .gitignore
├── README.md
├── logs/
└── reports/

⚙️ Installation

Clone the repository:

git clone https://github.com/YOUR_USERNAME/Autonomous-AI-Agent.git
cd Autonomous-AI-Agent

Create a virtual environment:

python -m venv venv

Activate it on Windows:

.\venv\Scripts\Activate

Install dependencies:

pip install -r requirements.txt

Create a .env file in the project directory:

GROQ_API_KEY=your_groq_api_key
TAVILY_API_KEY=your_tavily_api_key

Never upload your .env file or expose API keys.

▶️ Run the Application

python -m streamlit run app.py

Open http://localhost:8501 in your browser.

🧪 Example Research Goal

Research the current state of Generative AI in healthcare, including applications, benefits, risks, and future trends.

🔄 Autonomous Workflow

User enters a research goal.

Agent generates a research plan.

Agent searches the web using Tavily.

Agent reads selected webpages.

Agent evaluates collected findings.

LLM decides whether another search is needed.

Agent stops when research is sufficient or the safety limit is reached.

Agent generates a final report with references.

📊 Sample Execution Trace

The following is an example of a successful research run:

Step

Action

Result

1

Research planning

Generated research questions

2

Web search

Applications research

3

Read webpages

Extracted source content

4

Autonomous decision

Selected risks and ethics query

5

Web search

Risks and ethics research

6

Read webpages

Extracted source content

7

Autonomous decision

Selected future trends query

8

Web search

Future trends research

9

Autonomous decision

Selected regulatory query

10

Web search

Regulatory research

11

Autonomous decision

Selected benefits query

12

Web search

Benefits research

13

Autonomous decision

Selected further research

14

Web search

Additional evidence

15

Autonomous decision

Selected another research query

16

Web search

Additional evidence

17

Autonomous decision

Research sufficient

18

Final report

Generated cited research report

The application also displays the actual tool-call trace for each run. The table above is an illustrative summary; actual queries and results may vary.

🎯 Project Objective

To demonstrate an autonomous AI agent capable of planning, searching, reading, making decisions, stopping intelligently, and generating research reports with source references.

👨‍💻 Author

Pavan Bhusare

GitHub: https://github.com/pavanbhusare19