# 🦈 Pitch Panel – Agent Team

Pitch a startup idea → a market analyst checks it against reality → three investors judge it
in parallel → the show host announces the verdict.

## Team structure

```mermaid
flowchart TB
    user(["👤 User<br/>startup pitch"])

    subgraph team["pitch_panel_agent · SequentialAgent"]
        direction TB

        analyst["🔎 market_analyst<br/>LlmAgent + google_search"]

        subgraph panel["investor_panel · ParallelAgent"]
            direction LR
            vc["💼 venture_capitalist<br/>scale & money"]
            skeptic["🤨 skeptic_investor<br/>why it fails"]
            fan["🤩 fan_investor<br/>what's brilliant"]
        end

        host["🎤 show_host<br/>verdict table + score"]

        analyst -- "state: market_research" --> panel
        panel -- "state: verdict_vc · verdict_skeptic · verdict_fan" --> host
    end

    web[("🌐 Google Search")]

    user --> analyst
    analyst <-.-> web
    host --> result(["📋 Verdict<br/>table · score /10 · advice"])

    classDef workflow fill:#eef2ff,stroke:#6366f1,stroke-width:2px
    classDef llm fill:#ffffff,stroke:#64748b
    classDef io fill:#ecfdf5,stroke:#10b981
    class team,panel workflow
    class analyst,vc,skeptic,fan,host llm
    class user,result,web io
```

| Building block | ADK class | Role |
|---|---|---|
| `pitch_panel_agent` | `SequentialAgent` | Runs its steps one after another (no LLM itself) |
| `investor_panel` | `ParallelAgent` | Runs the three investors at the same time (no LLM itself) |
| `market_analyst`, investors, `show_host` | `LlmAgent` | The actual "thinking" agents, one Gemini call each |
| `google_search` | Built-in Gemini tool | Grounds the analyst in real web results |

## How the agents share information

Each agent writes its final answer into **session state** (`output_key`); later agents read it
via `{placeholders}` in their instructions.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant A as market_analyst
    participant S as Session state
    participant VC as venture_capitalist
    participant SK as skeptic_investor
    participant F as fan_investor
    participant H as show_host

    U->>A: Pitch
    A->>A: google_search
    A->>S: market_research
    par investor_panel (parallel)
        S->>VC: {market_research}
        VC->>S: verdict_vc
    and
        S->>SK: {market_research}
        SK->>S: verdict_skeptic
    and
        S->>F: {market_research}
        F->>S: verdict_fan
    end
    S->>H: {market_research} + 3 verdicts
    H->>U: Verdict table, score, advice
```

## Code

- [`agent.py`](agent.py) – team definition (`SequentialAgent`, `ParallelAgent`, `LlmAgent`s)
- [`prompt.py`](prompt.py) – one prompt per role; investors share a common task block
