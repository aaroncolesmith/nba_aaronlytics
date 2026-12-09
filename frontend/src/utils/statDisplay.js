// Shared stat display helpers used across every chart/table in the app (App, PCAPlot,
// BarChart, HeatmapStats, RadarStats, AskAI). These used to be copy-pasted independently
// in each file, which is exactly how a stat could end up under a different name, missing
// its "%" suffix, or with an inverted-good/bad badge in one view but not another (see:
// PTS_CV shipping as "PTS CV" in some charts and "Scoring Volatility %" in others, with a
// raw unlabeled number, and a "Very Low" badge treated as bad when low is actually good).
// Add a new stat's display name/formatting/direction here once, not per-file.

export const STAT_NAME_MAP = {
    'PTS': 'POINTS',
    'AST': 'ASSISTS',
    'TRB': 'REBOUNDS',
    'STL': 'STEALS',
    'BLK': 'BLOCKS',
    'TOV': 'TURNOVERS',
    'PF': 'FOULS',
    'MP': 'MINUTES',
    'GMSC': 'GAME SCORE',
    'PLUS_MINUS': '+/-',
    'TS_PCT': 'TRUE SHOOTING %',
    'USG_PCT': 'USAGE %',
    'FG_PCT': 'FG %',
    'FG3_PCT': '3P %',
    'FT_PCT': 'FT %',
    'AST_PCT': 'ASSIST %',
    'TRB_PCT': 'REBOUND %',
    'STL_PCT': 'STEAL %',
    'BLK_PCT': 'BLOCK %',
    'TOV_PCT': 'TURNOVER %',
    'EFG_PCT': 'EFG %',
    'DARKO_LITE': 'DARKO',
    'AST_TO_TOV': 'ASSIST TO TOV RATIO',
    'STOCKS': 'STOCKS',
    'PRPG': 'PRPG!',
    'NET_RTG': 'NET RATING',
    'PTS_PER_SHOT': 'PTS/SHOT',
    'FT_RATE': 'FT RATE',
    'FG3A_RATE': '3PT RATE',
    'FLOOR_PCT': 'FLOOR %',
    'WIN_PCT': 'WIN %',
    'IMPACT_SHARE': 'IMPACT SHARE',
    'ON_NET_RTG': 'ON-COURT NET RTG',
    'OFF_NET_RTG': 'OFF-COURT NET RTG',
    'ON_OFF_DIFF': 'ON/OFF NET RTG',
    'PM_GAMES_TRACKED': '+/- GAMES TRACKED',
    'PTS_CV': 'SCORING VOLATILITY %',
    'PTS_HOME': 'HOME PPG',
    'PTS_AWAY': 'AWAY PPG',
    'HOME_AWAY_DIFF': 'HOME/AWAY SPLIT',
    'PTS_B2B': 'BACK-TO-BACK PPG',
    'PTS_REST': 'RESTED PPG',
    'B2B_DROPOFF': 'B2B DROPOFF',
    'PTS_VS_STRONG_DEF': 'PPG VS STRONG D',
    'PTS_VS_WEAK_DEF': 'PPG VS WEAK D',
    'OPP_STRENGTH_DIFF': 'OPPONENT-STRENGTH SPLIT',
    'FG3M': '3PM',
    'FG3A': '3PA',
    'ALL_STAT': 'ALL STAT',
    'MISSED_SHOTS': 'MISSED SHOTS',
    'WINS': 'WINS',
    'WIN_SHARES': 'WIN SHARES',
    'OFF_WIN_SHARES': 'OFFENSIVE WIN SHARES',
    'DEF_WIN_SHARES': 'DEFENSIVE WIN SHARES'
};

// Chart-facing display name for a stat key (e.g. "pts_cv_pg" -> "SCORING VOLATILITY %").
// Falls back to an auto-formatted version of the raw key for anything not in the map.
export const cleanLabel = (label) => {
    if (!label) return '';
    const upper = label.toUpperCase().replace('_PG', '').replace('_PER_36', '');
    return STAT_NAME_MAP[upper] || upper.replace('_PCT', ' %').replace('_', ' ');
};

// Stats whose raw value is a decimal fraction (0.593) that needs *100 to read as a percent.
const DECIMAL_PERCENT_STATS = ['ts_pct', 'fg_pct', 'fg3_pct', 'ft_pct', 'efg_pct', 'win_pct', 'impact_share'];

// Stats whose raw value is already on a 0-100+ scale (e.g. pts_cv = 21.5 means "21.5%"),
// so they need a "%" suffix but must NOT be multiplied by 100 again.
const PRESCALED_PERCENT_STATS = ['pts_cv'];

// Format a stat's raw value for display (tooltips, legends, etc.)
export const formatStatValue = (key, val) => {
    if (val === undefined || val === null) return '0';
    const k = key.toLowerCase();

    if (DECIMAL_PERCENT_STATS.some(s => k.includes(s))) {
        return `${(val * 100).toFixed(1)}%`;
    }
    if (k.endsWith('pct') || PRESCALED_PERCENT_STATS.includes(k)) {
        return `${val.toFixed(1)}%`;
    }
    return val.toFixed(1).replace('.0', '');
};

// Same percent-handling rules as formatStatValue, but zero-decimal and terser - for dense
// contexts like chart axis ticks where formatStatValue's extra precision reads as clutter.
export const formatAxisTick = (key, val) => {
    const k = key.toLowerCase();

    if (DECIMAL_PERCENT_STATS.some(s => k.includes(s))) {
        return `${(val * 100).toFixed(0)}%`;
    }
    if (k.endsWith('pct') || PRESCALED_PERCENT_STATS.includes(k)) {
        return `${val.toFixed(0)}%`;
    }
    return val.toFixed(1);
};

// Stats where a LOWER raw value is better. The app's z-score badges and heatmap percentile
// coloring default to "higher = better", so anything here needs its direction flipped by
// the caller (see isBadStat usage sites: BarChart/PCAPlot tooltips, HeatmapStats cells).
const INVERTED_STATS = ['tov', 'pf', 'missed', 'drtg', 'pts_cv'];

export const isBadStat = (stat) => {
    const s = stat.toLowerCase();
    if (s.includes('ast_to_tov')) return false; // ratio stat - higher is better despite containing "tov"
    return INVERTED_STATS.some(inv => s.includes(inv));
};

// Stable display/identity key for a player row - falls back to the raw player name when
// there's no season-suffixed player_label (plain player-mode analyses, career-long views).
export const playerKey = (d) => d.player_label || d.player;
