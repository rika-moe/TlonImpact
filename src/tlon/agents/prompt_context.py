from dataclasses import dataclass


@dataclass
class AgentPromptContext:

    agent_name: str
    agent_home: str
