# 🦈 Pitch Panel – Agent Team

Pitch a startup idea → a market analyst checks it against reality → three investors judge it
in parallel → they debate until their positions are settled → the show host announces the verdict
→ the report clerk saves the full report as PDF and Markdown files (artifacts).

## Team structure

```mermaid
flowchart TB
    user(["👤 User<br/>startup pitch"])

    subgraph team["pitch_panel_agent · SequentialAgent"]
        direction TB

        analyst["🔎 market_analyst<br/>LlmAgent + google_search + load_artifacts"]

        subgraph panel["investor_panel · ParallelAgent"]
            direction LR
            vc["💼 Victoria Vance<br/>scale & money"]
            skeptic["🤨 Sam Sterling<br/>why it fails"]
            fan["🤩 Felix Fox<br/>what's brilliant"]
        end

        subgraph debate["debate · LoopAgent (max 2 rounds)"]
            direction LR
            vc2["💼 Victoria"] --> skeptic2["🤨 Sam"] --> fan2["🤩 Felix"] --> mod["🔔 moderator<br/>exit_loop if settled"]
        end

        host["🎤 show_host<br/>verdict table + score"]
        clerk["🗂️ report_clerk<br/>LlmAgent + save_document"]

        analyst -- "state: market_research" --> panel
        panel -- "state: verdict_vc · verdict_skeptic · verdict_fan" --> debate
        mod -. "someone changed their mind → next round" .-> vc2
        debate -- "final verdicts" --> host
        host -- "state: show_wrap_up" --> clerk
    end

    web[("🌐 Google Search")]
    gcs[("🪣 GCS artifacts<br/>pitch deck · report .md/.pdf")]

    user --> analyst
    analyst <-.-> web
    gcs -. "load_artifacts" .-> analyst
    host --> result(["📋 Verdict<br/>table · score /10 · advice"])
    clerk -- "save_document" --> gcs

    classDef workflow fill:#eef2ff,stroke:#6366f1,stroke-width:2px
    classDef llm fill:#ffffff,stroke:#64748b
    classDef io fill:#ecfdf5,stroke:#10b981
    class team,panel,debate workflow
    class analyst,vc,skeptic,fan,vc2,skeptic2,fan2,mod,host,clerk llm
    class user,result,web,gcs io
```

| Building block | ADK class | Role |
|---|---|---|
| `pitch_panel_agent` | `SequentialAgent` | Runs its steps one after another (no LLM itself) |
| `investor_panel` | `ParallelAgent` | First verdicts: the three investors run at the same time |
| `debate` | `LoopAgent` | Investors react to each other, round after round (max 2) |
| `moderator` + `exit_loop` | `LlmAgent` + built-in tool | Ends the loop early once nobody changes their mind |
| analyst, investors, host | `LlmAgent` | The actual "thinking" agents, one Gemini call each |
| `google_search` | Built-in Gemini tool | Grounds the analyst in real web results (wrapped via `bypass_multi_tools_limit`, since it is combined with another tool) |
| `load_artifacts` | Built-in ADK tool | Loads an uploaded pitch deck (stored as artifact by `SaveFilesAsArtifactsPlugin`) |
| `okf_toolset` | Custom `BaseToolset` ([`okf_toolset.py`](../../context/okf/okf_toolset.py)) | Open Knowledge Format (OKF) knowledge base with progressive context loading (`list_okf_nodes`, `search_okf_nodes`, `read_okf_node`, `get_linked_okf_nodes`) over [`app/context/okf/corpus/`](../../context/okf/corpus/) |
| `save_document` | Custom function tool | Saves Markdown as `.md` and/or `.pdf` artifacts ([`document_tools.py`](../../context/artifacts/document_tools.py)) |

## How the agents share information

Each agent writes its final answer into **session state** (`output_key`); later agents read it
via `{placeholders}` in their instructions. In the debate, each investor **overwrites** its own
verdict, so the host always sees the final positions.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant A as market_analyst
    participant S as Session state
    participant I as Investors (×3)
    participant M as moderator
    participant H as show_host
    participant C as report_clerk
    participant G as GCS artifacts

    U->>G: Pitch deck (optional upload)
    U->>A: Pitch
    G->>A: load_artifacts
    A->>A: google_search
    A->>S: market_research
    par investor_panel (parallel)
        S->>I: {market_research}
        I->>S: verdict_vc · verdict_skeptic · verdict_fan
    end
    loop debate (max 2 rounds)
        S->>I: all current verdicts
        I->>S: updated verdicts (one after another)
        S->>M: all verdicts
        alt nobody changed their mind
            M-->>M: exit_loop → leave loop
        else someone changed their mind
            M->>U: announces the change
        end
    end
    S->>H: research + final verdicts
    H->>U: Verdict table, score, advice
    H->>S: show_wrap_up
    S->>C: research + verdicts + wrap-up
    C->>G: save_document → pitch-report-….md / .pdf
    C->>U: "Report saved"
```

## Artifacts

Artifacts are files managed by the Runner's **artifact service** – `GcsArtifactService`, bucket
`GOOGLE_CLOUD_STORAGE_BUCKET` (in-memory fallback if GCS is unavailable). They are stored per app,
user and session; saving the same filename again creates a new version.

- **Load** – uploads from the chat are saved as artifacts by `SaveFilesAsArtifactsPlugin` and replaced
  in the message by `[Uploaded Artifact: "<name>"]`. The analyst reads them with `load_artifacts` and
  passes the key facts on via `market_research`.
- **Save** – the clerk calls `save_document(title, markdown, formats=["md", "pdf"])`. The PDF is
  rendered with fpdf2's built-in Helvetica font (no font files needed; Western European characters
  only – emojis are dropped). Download the files from the **Artifacts** panel.

## Code

- [`agent.py`](agent.py) – team definition (`SequentialAgent`, `ParallelAgent`, `LoopAgent`, `LlmAgent`s)
- [`prompt.py`](prompt.py) – personas (`INVESTORS`: name, icon, personality) and one prompt per role
