# 🏀 NBA Aaronlytics 2.0

NBA Aaronlytics is a high-performance analytics platform for exploring NBA player stats, career trajectories, and similarity analysis using PCA (Principal Component Analysis) and K-Means clustering.

## 🚀 Getting Started

### Prerequisites
- **Python 3.10+**
- **Node.js 18+**
- **npm** or **yarn**

### Local Setup

#### 1. Clone the repository
```bash
git clone <repository-url>
cd nba_aaronlyitcs
```

#### 2. Backend Setup
The backend is powered by FastAPI.
```bash
# Create and activate virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt
```

#### 3. Frontend Setup
The frontend uses React with Vite.
```bash
cd frontend
npm install
cd ..
```

### Running the Application

You can start both the backend and frontend simultaneously using the provided startup script:

```bash
chmod +x start.sh
./start.sh
```

- **Frontend**: [http://localhost:5173](http://localhost:5173)
- **Backend API**: [http://localhost:8000](http://localhost:8000)
- **API Docs (Swagger)**: [http://localhost:8000/docs](http://localhost:8000/docs)

---

## 🏗️ Architecture

- **Backend**: FastAPI, Pandas, Scikit-learn, Uvicorn.
- **Frontend**: React (Vite), Tailwind CSS, Framer Motion, Recharts, D3.
- **Data**: NBA box scores and game data fetched dynamically from remote Parquet storage.

## 📊 Key Features
- **PCA Analysis**: Visualize player performance in reduced dimensions to find natural groupings.
- **Similarity Comparison**: Compare early career trajectories of current players against historical legends.
- **Dynamic Filtering**: Filter by minutes, games played, and specific decades.
- **Clustering**: Automatic K-Means clustering to identify player archetypes.

---

## 🛠️ Developmental Notes (CTO Overview)

### Future Roadmap
1. **Component Refactoring**: Decompose `App.jsx` into smaller, reusable components.
2. **Database Integration**: Transition from Parquet file caching to DuckDB or SQLite for faster sub-second queries.
3. **Advanced ML**: Implement time-series forecasting for player development.
4. **Testing Suite**: Implement Vitest for frontend and Pytest for backend.
