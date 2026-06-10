# 🏀 NBA Viz 2.0 AI Feature — Product Questions

Please provide your answers inline below each question.

---

### 🎯 Core UX & Scope

**1. Where does this feature live in the app?**
Is this a new dedicated page (e.g. `/ask`), a floating chat bubble on existing pages, or a command bar (⌘K style) overlay? Or all three?
> Let's create this as a new dedicated page for now. Maybe a command bar at some point, but it'll be easier for a new page.

**2. Is this conversational (multi-turn) or single-shot?**
For example — if a user asks *"Who is the best shooter?"* and gets results, can they follow up with *"Now filter that to just centers"*?
> Yea, I think that would be an ideal user experience. Maybe that is something we can release in a future version.

**3. What should the output look like?**
- **"Best shooter"** → leaderboard/ranking table + radar chart.
- **"MJ vs LeBron"** → side-by-side comparison card + similarity score.
Do you want the LLM to choose the right visualization type?
> I think we should try to always return a user experience similar to what we have in the app now so a scatter plot, comparitive profile and attribute distribution. But i also like the idea of trying to do some new things and allowing the LLM to be creative and try to return other visualizations.

---

### 📊 Data & Analysis Logic

**4. What dataset does the NBA Viz app already expose?**
Do we have per-game player box scores going back multiple seasons, or just recent data? (This affects comparisons like MJ vs. LeBron).
> The dataset we are already using are box scores for every NBA game ever.

**5. For time-range queries like "last 4 weeks" — how strict should interpretation be?**
Should the LLM infer dates, or should we show what range was interpreted and allow user correction?
> Show the user what range was interpreted and allow user correction.

**6. For "similarity" queries — what methodology do you prefer?**
- Cosine similarity on normalized stat vectors.
- Euclidean distance on averages.
- A descriptive score (0–100%) narrated by the LLM.
> Lets just do cosine similarity on normalized stat vectors. 

---

### 🔒 Edge Cases & Guardrails

**7. What happens with ambiguous queries?**
E.g., *"Who is better, Curry or Durant?"* — "better" is undefined. Clarify, assume, or error?
> Let the LLM decide what "better" means. We can also break "better" down into different categories like scoring, defense, etc. and let LLM give a breakdown of each. 

**8. Multi-player queries — is there a limit?**
E.g., *"Compare the top 5 point guards from 2023"*. Cap at 2–3 players for V1?
> No limit -- the app currently is meant to allow for the comparison of any number of players. 

**9. What's the fallback if LLM parsing fails?**
Query is too vague or references missing data.
> Tell the user that the query it too vague and give an example of a query that would work. 

---

### ⚙️ Technical & Integration

**10. Deployment & Infrastructure preference?**
- Dev/Local: Ollama for free testing.
- Production: Gemini API (already keyed up).
Are you okay with this hybrid model, or should we strictly aim for one?
> Yes, this is fine. This should be something that the user can modify in the settings so in the future if we deploy this, we can have other users provide their API keys if they like.
