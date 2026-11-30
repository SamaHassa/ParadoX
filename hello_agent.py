from crewai import Crew,Agent,Task
from shared.llm import get_llm

for provider in ["gemini", "groq"]:
    print(f"\n===== Testing {provider} =====")
    agent = Agent(
        role="Factory Inventory Analyst",
        goal="Explain stock risks in simple words",
        backstory="You watch the stock of shared components in a phone factory.",
        llm=get_llm(provider),
        verbose=False,
    )
    task = Task(
        description="We have 1,200 camera modules and need 3,000 this week. In 3 sentences, what is the risk?",
        expected_output="3 short sentences about the shortage risk.",
        agent=agent,
    )
    print(Crew(agents=[agent], tasks=[task]).kickoff())