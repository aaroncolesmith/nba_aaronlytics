# 🏀 NBA Viz 2.0: AI Analysis Feature Roadmap

This roadmap outlines the plan for adding a natural language analysis engine to NBA Viz. The system will interpret plain English queries, execute analytics on historical box scores, and generate dynamic visualizations.

---

## 🏗️ Epic 1: Intelligence Layer (Backend)
**Objective**: Build the "brain" that parses language into structured data requests.

### 📜 Story 1: Multi-Backend LLM Client
- [ ] **Task 1.1**: Create `backend/ai/client.py`. (Port `aaronlytics_bets` logic for Ollama, Gemini, and NVIDIA).
- [ ] **Task 1.2**: Implement `Settings` integration to switch backends dynamically.
- [ ] **Task 1.3**: Test local `qwen2.5:7b` for query parsing accuracy.

### 📜 Story 2: Natural Language Interpretation (NLI)
- [ ] **Task 2.1**: Define a "Query Schema" (e.g., `{"players": [], "date_range": {}, "analysis_type": "comparison|ranking", "metrics": []}`).
- [ ] **Task 2.2**: Prompt Engineering: Teach the model to interpret time ranges like "last 4 weeks" into absolute date ranges.
- [ ] **Task 2.3**: Handling Ambiguity: Logic to have the model define what "better" means (Scoring, Defense, Eff, etc.).

---

## 📊 Epic 2: Analysis Engine
**Objective**: The "muscle" that executes the statistical heavy lifting.

### 📜 Story 3: Data Retrieval Service
- [ ] **Task 3.1**: Bridge to existing `backend/cache/nba_box_scores.parquet`.
- [ ] **Task 3.2**: Create a service to fetch aggregate stats per player/team for specified time windows.

### 📜 Story 4: Advanced Analytics (Similarity & Comparison)
- [ ] **Task 4.1**: Implement **Cosine Similarity** on normalized stat vectors for player comparisons.
- [ ] **Task 4.2**: Implement "Better Than" percentile breakdowns across key categories (Points, Assists, Reb, TS%, Def Rating).
- [ ] **Task 4.3**: Ranking Engine: Sort and filter players for "Who is the best..." queries.

---

## 🌐 Epic 3: API & Connectivity
**Objective**: The "bridge" between the engine and the UI.

### 📜 Story 5: AI Analysis Endpoints
- [ ] **Task 5.1**: Create `POST /api/ai/analyze`.
- [ ] **Task 5.2**: Implement fallback logic: If parsing is too vague, return `{"status": "needs_clarification", "example": "..."}`.
- [ ] **Task 5.3**: Logic to return the "Interpreted Analysis Plan" so the UI can show the user what it's doing.

---

## 🎨 Epic 4: Frontend (Vite/React)
**Objective**: The "face" of the feature—a dedicated analysis page.

### 📜 Story 6: The Analysis Page (`/ai`)
- [ ] **Task 6.1**: Create a search-centric interface with a prominent input bar.
- [ ] **Task 6.2**: Implement the **"Interpreted Context"** banner (e.g., "Analyzing: Curry vs. LeBron | Range: 2024-01-01 to 2024-02-01").
- [ ] **Task 6.3**: Build the **Correction Flow**: Allow users to click and edit the date range or attributes selected by the AI.

### 📜 Story 7: Dynamic Visualizations
- [ ] **Task 7.1**: Layout Engine: Render Scatter Plots, Comparison Profiles, and Attribute Distributions based on AI results.
- [ ] **Task 7.2**: "Creative UI": Allow the AI to suggest specific chart types (e.g., a Radar Chart for playstyle similarity).

---

## ⚙️ Epic 5: Settings & Configuration
**Objective**: User control over the AI engine.

### 📜 Story 8: AI Settings Dashboard
- [ ] **Task 8.1**: Add a "Model Settings" tab.
- [ ] **Task 8.2**: Allow toggling between Ollama (Local) and Gemini (Cloud).
- [ ] **Task 8.3**: Secure input fields for `GOOGLE_API_KEY` (stored in LocalStorage or encrypted in DB).

---

## 🚀 Phase 1 MVP (The "I" in AI)
**Goal**: Get "Who is the best shooter in the last 4 weeks?" working from end-to-end.
1. Simple Input in UI -> Sends to FastAPI.
2. LLM (Ollama/Gemini) parses range + metrics.
3. Backend queries Parquet -> Sorts by FGM/3PM/eFG%.
4. UI renders the results in a Leaderboard + Distribution.
