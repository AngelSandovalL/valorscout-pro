# ValorScout Pro — Technical Documentation

Welcome to the technical documentation for **ValorScout Pro**, a full-stack League of Legends companion application combining a **Live Matchup Guide**, **Champion Lab Diagnostics**, **Post-Match Review Queue**, and **Multi-Account Climb Analytics** on top of a **Medallion Architecture (`Bronze -> Silver -> Gold`)**.

All documents in this directory are written in standard GitHub-Flavored Markdown with embedded [Mermaid](https://mermaid.js.org/) diagrams for frictionless viewing on GitHub, IDE previews, and export to HTML/PDF.

---

## Documentation Index

| Document | Audience | Contents |
| :--- | :--- | :--- |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Engineers, Architects | End-to-end system architecture, Medallion layers, data & control flows, sequence diagrams, tech stack, and PostgreSQL portability decisions. |
| [DATA_MODEL.md](./DATA_MODEL.md) | Data Engineers, DBAs | Complete ER diagram (13 tables), Gold SQL views lineage (6 views), column-level data dictionary, constraints, indexes, triggers, and cascade rules. |
| [ETL_AND_METRICS.md](./ETL_AND_METRICS.md) | Data Scientists, Analysts | Riot API ingestion & rate-limiting, Silver timeline parsing (roam zones, `@14m` diffs, Season 16 slots), and exact mathematical formulas for `Impact Score`, `Mastery Score`, `Deserved WR`, `4-Quadrant Matrix`, and `Champion Lab` diagnostics. |
| [API_REFERENCE.md](./API_REFERENCE.md) | Backend & Frontend Devs | Full FastAPI REST API specification across all 16 endpoints, Pydantic request schemas, query parameters, response contracts, error handling, and static serving. |
| [FRONTEND_AND_CLI.md](./FRONTEND_AND_CLI.md) | Frontend Devs, Power Users | React/TypeScript/Tailwind component hierarchy, state management, UI tab workflows, Data Dragon asset resolution, and reference for all 8 CLI utilities. |
| [DEPLOYMENT_AND_OPERATIONS.md](./DEPLOYMENT_AND_OPERATIONS.md) | DevOps, Maintainers | Local setup (`mamba` + Node.js), dev vs. single-process production modes, Riot token management, reprocessing runbooks, `pytest` suite, and cloud migration checklist. |

---

## High-Level System Map

```mermaid
flowchart LR
    Riot["Riot APIs & Data Dragon"] --> ETL["Python Medallion ETL"]
    ETL --> DB[("SQLite Database\n13 Tables · 6 Views")]
    DB <--> API["FastAPI REST Backend\n16 Endpoints"]
    API <--> UI["React + TypeScript SPA\n4 Interactive Tabs"]
    DB <--> CLI["CLI Tools\nETL · Scout · Inspect · Export"]
```

---

## Export & Distribution Notes

- **GitHub Native Rendering:** Every Mermaid diagram in `docs/` uses standard GitHub-compatible syntax (`flowchart`, `sequenceDiagram`, `erDiagram`, `stateDiagram-v2`) with no custom plugins required.
- **Offline Reading / PDF Export:** Compatible with Markdown previewers (VS Code, Obsidian, Typora), Pandoc, or Mermaid CLI (`mmdc`) for generating standalone PDF handbooks.
