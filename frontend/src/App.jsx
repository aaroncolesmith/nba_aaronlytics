import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import {
    Trophy,
    Calendar,
    Users,
    Search,
    TrendingUp,
    ChevronRight,
    Activity,
    BarChart3,
    Filter,
    RefreshCw,
    LayoutDashboard,
    X,
    Trash2,
    Settings,
    Check,
    Plus,
    LayoutGrid,
    Share2,
    Sparkles,
    FlaskConical
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import PCAPlot from './components/PCAPlot';
import RadarStats from './components/RadarStats';
import BarChart from './components/BarChart';
import PlayerAdder from './components/PlayerAdder';
import HeatmapStats from './components/HeatmapStats';
import AskAI from './components/AskAI';
import AIPerformanceLog from './components/AIPerformanceLog';

const COUNTING_STATS = ['pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'pf', 'plus_minus', 'all_stat', 'missed_shots', 'stocks', 'wins'];
const RATE_STATS = ['fg_pct', 'fg3_pct', 'ft_pct', 'ts_pct', 'usg_pct', 'bpm', 'gmsc', 'darko_lite', 'ortg', 'drtg', 'ast_pct', 'trb_pct', 'stl_pct', 'blk_pct', 'tov_pct', 'ast_to_tov', 'net_rtg', 'pts_per_shot', 'ft_rate', 'fg3a_rate', 'efg_pct', 'floor_pct', 'win_pct', 'impact_share'];

const STAT_PRESETS = {
    'Shooting': ['pts', 'fg_pct', 'fg3_pct', 'ft_pct', 'ts_pct', 'efg_pct', 'pts_per_shot', 'ft_rate', 'fg3a_rate', 'floor_pct'],
    'Playmaking': ['ast', 'tov', 'ast_pct', 'tov_pct', 'ast_to_tov', 'usg_pct'],
    'Defense': ['stl', 'blk', 'stocks', 'drtg', 'stl_pct', 'blk_pct', 'net_rtg'],
    'Rebounding': ['trb', 'trb_pct'],
    'Advanced': ['bpm', 'gmsc', 'darko_lite', 'net_rtg', 'usg_pct', 'impact_share'],
    'Team Impact': ['wins', 'win_pct', 'plus_minus', 'impact_share', 'net_rtg'],
    'Vintage': ['pts', 'ast', 'trb', 'fg_pct', 'ft_pct'],
    '70s Era': ['pts', 'ast', 'trb', 'fg_pct', 'ft_pct', 'stl', 'blk']
};

const App = () => {
    const [view, setView] = useState('dashboard'); // dashboard, game, custom
    const [loading, setLoading] = useState(false);
    const [games, setGames] = useState([]);
    const [analysisData, setAnalysisData] = useState(null);
    const [selectedGame, setSelectedGame] = useState(null);
    const [selectedPlayers, setSelectedPlayers] = useState([]);
    const [date, setDate] = useState('');
    const [copySuccess, setCopySuccess] = useState(false);

    const handleShare = async () => {
        try {
            await navigator.clipboard.writeText(window.location.href);
            setCopySuccess(true);
            setTimeout(() => setCopySuccess(false), 2000);
        } catch (err) {
            console.error('Failed to copy!', err);
        }
    };

    // URL Sync Refs
    const isUrlInitialized = useRef(false);
    const pendingGameId = useRef(null);
    const pendingAnalysis = useRef(false);
    const pendingPlayers = useRef([]);
    const pendingComparePlayer = useRef(null);
    const ignoreStatsReset = useRef(false);
    const shouldAutoAnalyzeCompare = useRef(false);

    // Aggregation Settings
    const [aggregationMode, setAggregationMode] = useState('per_game'); // totals, per_game, per_36 

    // Reset Aggregation Mode when switching views
    useEffect(() => {
        if (view === 'game' && aggregationMode === 'per_game') {
            setAggregationMode('totals');
        }
    }, [view]);

    // Radar settings
    const [selectedRadarStats, setSelectedRadarStats] = useState(['pts_pg', 'ast_pg', 'trb_pg', 'stl_pg', 'blk_pg']);
    const [showStatEditor, setShowStatEditor] = useState(false);

    // Dynamic Stats Generator
    const getCurrentStatsList = (mode) => {
        const suffix = mode === 'per_game' ? '_pg' : mode === 'per_36' ? '_per_36' : '';
        const counting = COUNTING_STATS.map(s => `${s}${suffix}`);
        return [...counting, ...RATE_STATS];
    };

    // PCA Settings - Initialize with all comprehensive stats
    const [selectedPcaStats, setSelectedPcaStats] = useState(getCurrentStatsList('per_game'));
    const [showPcaConfig, setShowPcaConfig] = useState(false);
    const [minMinutesPcaPct, setMinMinutesPcaPct] = useState(100);

    // Update PCA stats when mode changes
    useEffect(() => {
        if (ignoreStatsReset.current) {
            ignoreStatsReset.current = false;
            return;
        }
        setSelectedPcaStats(getCurrentStatsList(aggregationMode));
        // Also update Radar default selection to match mode
        const suffix = aggregationMode === 'per_game' ? '_pg' : aggregationMode === 'per_36' ? '_per_36' : '';
        setSelectedRadarStats(['pts', 'ast', 'trb', 'stl', 'blk'].map(s => `${s}${suffix}`));
    }, [aggregationMode]);

    // Custom Analysis params
    const [startDate, setStartDate] = useState(() => {
        const d = new Date();
        d.setMonth(d.getMonth() - 1);
        return d.toISOString().split('T')[0];
    });
    const [endDate, setEndDate] = useState(new Date().toISOString().split('T')[0]);
    const [minMinutesPct, setMinMinutesPct] = useState(100);

    // Player Compare params
    const [playerSearch, setPlayerSearch] = useState('');

    // Viz persist
    const [pcaZoomState, setPcaZoomState] = useState(null);
    const [playerSuggestions, setPlayerSuggestions] = useState([]);
    const [selectedComparePlayer, setSelectedComparePlayer] = useState(null);
    const [maxGames, setMaxGames] = useState(75);
    const [compareMinMinutes, setCompareMinMinutes] = useState(0);
    const [excludedDecades, setExcludedDecades] = useState([]);
    const [compareData, setCompareData] = useState(null);
    const [compareLoading, setCompareLoading] = useState(false);
    const [activeBarChartTab, setActiveBarChartTab] = useState(null);
    const [resultTab, setResultTab] = useState('scatter'); // scatter, profile, distribution
    const [profileVizMode, setProfileVizMode] = useState('radial'); // radial, heatmap
    const [requireAllStats, setRequireAllStats] = useState(false);
    const [statDefinitions, setStatDefinitions] = useState({});
    const [pinnedTooltipStats, setPinnedTooltipStats] = useState(['pts', 'trb']); // Stats always shown in tooltips
    const [showSeasonDropdown, setShowSeasonDropdown] = useState(false); // Controls season dropdown visibility
    const [showErasDropdown, setShowErasDropdown] = useState(false); // Controls eras dropdown visibility

    // Fetch stat definitions on mount
    useEffect(() => {
        const fetchStatDefinitions = async () => {
            try {
                const res = await axios.get('/api/stat-definitions');
                setStatDefinitions(res.data);
            } catch (err) {
                console.error("Error fetching stat definitions:", err);
            }
        };
        fetchStatDefinitions();
    }, []);

    useEffect(() => {
        fetchLatestGames();
    }, [date]);

    useEffect(() => {
        // Initialize bar chart tab to first stat when analysis data loads
        if (analysisData?.loadings && analysisData.loadings.length > 0 && !activeBarChartTab) {
            setActiveBarChartTab(analysisData.loadings[0].feature);
        }
    }, [analysisData]);

    const fetchLatestGames = async () => {
        try {
            const url = date ? `/api/games?date=${date}` : '/api/games';
            const res = await axios.get(url);
            setGames(res.data);
            if (res.data.length > 0 && !date) {
                setDate(res.data[0].date_str);
            }
        } catch (err) {
            console.error("Error fetching games:", err);
            setGames([]);
        }
    };

    const handleGameSelect = async (gameId) => {
        const game = games.find(g => g.game_id === gameId);
        if (!game) return;

        setLoading(true);
        setPcaZoomState(null);
        setSelectedGame(game);
        try {
            const statsParam = selectedPcaStats.join(',');
            const res = await axios.get(`/api/analyze?game_id=${gameId}&stats=${statsParam}&min_minutes_pct=${minMinutesPct}`);
            if (res.data.error) {
                console.error("Analysis error:", res.data.error);
                setAnalysisData(null);
            } else {
                setAnalysisData(res.data);
                setSelectedPlayers([]);
                if (res.data.available_stats) {
                    setSelectedRadarStats(res.data.available_stats.slice(0, 5));
                }
            }
        } catch (err) {
            console.error("Error fetching analysis:", err);
            setAnalysisData(null);
        } finally {
            setLoading(false);
        }
    };

    const handleCustomAnalyze = async () => {
        setLoading(true);
        setPcaZoomState(null);
        try {
            const statsParam = selectedPcaStats.join(',');
            const res = await axios.get(`/api/analyze`, {
                params: {
                    start_date: startDate,
                    end_date: endDate,
                    min_minutes_pct: minMinutesPcaPct,
                    stats: statsParam
                }
            });
            if (res.data.error) {
                console.error("Custom analysis error:", res.data.error);
                setAnalysisData(null);
            } else {
                setAnalysisData(res.data);
                setSelectedPlayers([]);
                if (res.data.available_stats) {
                    setSelectedRadarStats(res.data.available_stats.slice(0, 5));
                }
                if (res.data.loadings && res.data.loadings.length > 0) {
                    setActiveBarChartTab(res.data.loadings[0].feature);
                }
            }
        } catch (err) {
            console.error("Error during custom analysis:", err);
            setAnalysisData(null);
        } finally {
            setLoading(false);
        }
    };

    const handlePlayerSelect = (player) => {
        if (!player) {
            setSelectedPlayers([]);
            return;
        }
        setSelectedPlayers(prev => {
            const exists = prev.find(p => p.player === player.player);
            if (exists) {
                return prev.filter(p => p.player !== player.player);
            } else {
                return [...prev, player];
            }
        });
    };

    const removePlayer = (playerName) => {
        setSelectedPlayers(prev => prev.filter(p => p.player !== playerName));
    };

    const clearSelection = () => {
        setSelectedPlayers([]);
    };

    const toggleRadarStat = (stat) => {
        setSelectedRadarStats(prev => {
            if (prev.includes(stat)) {
                if (prev.length <= 3) return prev;
                return prev.filter(s => s !== stat);
            } else {
                return [...prev, stat];
            }
        });
    };

    const togglePcaStat = (stat) => {
        setSelectedPcaStats(prev => {
            if (prev.includes(stat)) {
                if (prev.length <= 2) return prev;
                return prev.filter(s => s !== stat);
            } else {
                return [...prev, stat];
            }
        });
    };

    // Player Compare handlers
    useEffect(() => {
        if (!playerSearch || playerSearch.length < 2) {
            setPlayerSuggestions([]);
            return;
        }

        // Selected player matches the search text exactly, don't re-search
        if (selectedComparePlayer && selectedComparePlayer.player === playerSearch) {
            return;
        }

        const controller = new AbortController();
        const timeoutId = setTimeout(async () => {
            try {
                const res = await axios.get(`/api/players?search=${encodeURIComponent(playerSearch)}`, {
                    signal: controller.signal
                });
                setPlayerSuggestions(res.data);
            } catch (err) {
                if (!axios.isCancel(err)) {
                    console.error("Error searching players:", err);
                    setPlayerSuggestions([]);
                }
            }
        }, 400); // 400ms debounce

        return () => {
            clearTimeout(timeoutId);
            controller.abort();
        };
    }, [playerSearch, selectedComparePlayer]);

    const handlePlayerSearchChange = (value) => {
        setPlayerSearch(value);
    };

    const selectComparePlayer = (player) => {
        setSelectedComparePlayer(player);
        setPlayerSearch(player.player);
        setPlayerSuggestions([]);
        // Set max games to player's total career games
        setMaxGames(player.total_games);
        // Set min minutes to 50% of player's total career minutes
        setCompareMinMinutes(Math.floor(player.total_minutes * 0.5));
    };

    const toggleDecade = (decade) => {
        setExcludedDecades(prev => {
            if (prev.includes(decade)) {
                return prev.filter(d => d !== decade);
            } else {
                return [...prev, decade];
            }
        });
    };

    const applyStatPreset = (presetStats) => {
        const suffix = aggregationMode === 'per_game' ? '_pg' : aggregationMode === 'per_36' ? '_per_36' : '';
        const newStats = presetStats.map(stat => {
            if (COUNTING_STATS.includes(stat)) {
                return `${stat}${suffix}`;
            }
            return stat;
        });
        setSelectedPcaStats(newStats);
    };

    const handleCompareAnalyze = async () => {
        if (!selectedComparePlayer) {
            alert("Please select a player to compare");
            return;
        }

        setCompareLoading(true);
        setPcaZoomState(null);
        try {
            const statsParam = selectedPcaStats.join(',');
            const excludedParam = excludedDecades.join(',');
            const res = await axios.get(`/api/compare`, {
                params: {
                    player: selectedComparePlayer.player,
                    max_games: maxGames,
                    min_minutes: compareMinMinutes,
                    stats: statsParam,
                    excluded_decades: excludedParam || undefined,
                    require_all_stats: requireAllStats
                }
            });
            if (res.data.error) {
                console.error("Compare error:", res.data.error);
                setCompareData(null);
            } else {
                setCompareData(res.data);

                // Initialize selected players with target and comparisons for immediate visualization
                const allPlayers = res.data.players;
                const target = allPlayers.find(p => p.player === res.data.target_player);
                const comparisons = (res.data.comparison_players || []).map(name =>
                    allPlayers.find(p => p.player === name)
                ).filter(Boolean);

                setSelectedPlayers([target, ...comparisons].filter(Boolean));

                if (res.data.available_stats) {
                    setSelectedRadarStats(res.data.available_stats.slice(0, 5));
                }
                if (res.data.loadings && res.data.loadings.length > 0) {
                    setActiveBarChartTab(res.data.loadings[0].feature);
                }
            }
        } catch (err) {
            console.error("Error during player comparison:", err);
            setCompareData(null);
            alert("Error comparing player. Please try again.");
        } finally {
            setCompareLoading(false);
        }
    };

    const cleanLabel = (label) => {
        if (!label) return '';
        const upper = label.toUpperCase().replace('_PG', '').replace('_PER_36', '');

        const mapping = {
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
            'NET_RTG': 'NET RATING',
            'PTS_PER_SHOT': 'PTS/SHOT',
            'FT_RATE': 'FT RATE',
            'FG3A_RATE': '3PT RATE',
            'FLOOR_PCT': 'FLOOR %',
            'WIN_PCT': 'WIN %',
            'IMPACT_SHARE': 'IMPACT SHARE'
        };

        return mapping[upper] || upper.replace('_PCT', ' %').replace('_', ' ');
    };

    // Get the base stat key (without suffixes) for looking up definitions
    const getBaseStatKey = (stat) => {
        if (!stat) return '';
        return stat.toLowerCase().replace('_pg', '').replace('_per_36', '');
    };

    // StatButton component with tooltip for definitions
    const StatButton = ({ stat, isSelected, onClick }) => {
        const [showTooltip, setShowTooltip] = useState(false);
        const baseKey = getBaseStatKey(stat);
        const definition = statDefinitions[baseKey];

        return (
            <div className="relative">
                <button
                    onClick={onClick}
                    onMouseEnter={() => setShowTooltip(true)}
                    onMouseLeave={() => setShowTooltip(false)}
                    className={`px-3 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-tight transition-all ${isSelected
                        ? 'bg-red-500 text-white shadow-lg shadow-red-500/20'
                        : 'bg-white/5 text-slate-500 hover:bg-white/10 hover:text-slate-300'
                        }`}
                >
                    {cleanLabel(stat)}
                </button>

                {/* Tooltip */}
                {showTooltip && definition && (
                    <div className="absolute z-50 bottom-full left-1/2 -translate-x-1/2 mb-2 w-72 pointer-events-none">
                        <div className="bg-[#1a1a1e] border border-white/10 rounded-xl p-3 shadow-2xl">
                            <div className="text-xs font-bold text-primary-400 mb-1">{definition.name}</div>
                            <div className="text-[10px] text-slate-400 mb-2">{definition.description}</div>
                            <div className="text-[10px] text-slate-500 font-mono bg-white/5 rounded px-2 py-1">
                                {definition.formula}
                            </div>
                        </div>
                        {/* Arrow */}
                        <div className="absolute left-1/2 -translate-x-1/2 -bottom-1 w-2 h-2 bg-[#1a1a1e] border-r border-b border-white/10 rotate-45"></div>
                    </div>
                )}
            </div>
        );
    };

    // --- URL Synchronization Logic ---
    // 1. Initialize from URL
    useEffect(() => {
        if (isUrlInitialized.current) return;
        const params = new URLSearchParams(window.location.search);

        const urlView = params.get('view');
        const urlDate = params.get('date'); // Trigger
        const urlGameId = params.get('game_id');
        const urlAggMode = params.get('agg_mode');
        const urlPStats = params.get('p_stats');
        const urlRStats = params.get('r_stats');
        const urlVizTab = params.get('viz_tab');
        const urlVizMode = params.get('viz_mode');
        const urlStartDate = params.get('start_date');
        const urlEndDate = params.get('end_date');
        const urlMinMins = params.get('min_mins');
        const urlComparePlayer = params.get('compare_player');
        const urlExcDecades = params.get('exc_decades');
        const urlPlayers = params.get('players');

        // Batch updates
        if (urlView) setView(urlView);

        // Handle Agg Mode & Stats preventing overwrite
        if (urlAggMode) {
            setAggregationMode(urlAggMode);
            if (urlPStats) ignoreStatsReset.current = true;
        }

        if (urlPStats) setSelectedPcaStats(urlPStats.split(','));
        if (urlRStats) setSelectedRadarStats(urlRStats.split(','));
        if (urlVizTab) setResultTab(urlVizTab);
        if (urlVizMode) setProfileVizMode(urlVizMode);

        if (urlStartDate) setStartDate(urlStartDate);
        if (urlEndDate) setEndDate(urlEndDate);
        if (urlMinMins) setMinMinutesPcaPct(Number(urlMinMins));
        if (urlExcDecades) setExcludedDecades(urlExcDecades.split(',').map(Number));

        // Triggers and Pending States
        if (urlDate) setDate(urlDate);
        if (urlGameId) pendingGameId.current = urlGameId;
        if (urlPlayers) pendingPlayers.current = urlPlayers.split(',');

        if (urlView === 'custom' && urlStartDate && urlEndDate) {
            pendingAnalysis.current = true;
        }

        if (urlView === 'compare' && urlComparePlayer) {
            pendingComparePlayer.current = urlComparePlayer;
            shouldAutoAnalyzeCompare.current = true;
        }

        isUrlInitialized.current = true;
    }, []);

    // 2. Pending Game Select
    useEffect(() => {
        if (pendingGameId.current && games.length > 0) {
            const game = games.find(g => g.game_id === pendingGameId.current);
            if (game) {
                if (selectedGame?.game_id !== game.game_id) {
                    setSelectedGame(game);
                    handleGameSelect(game.game_id).then(() => {
                        pendingGameId.current = null;
                    });
                } else if (!analysisData) {
                    handleGameSelect(game.game_id).then(() => {
                        pendingGameId.current = null;
                    });
                } else {
                    pendingGameId.current = null;
                }
            }
        }
    }, [games]);

    // 3. Pending Custom Analysis
    useEffect(() => {
        if (pendingAnalysis.current && view === 'custom' && !loading && !analysisData) {
            handleCustomAnalyze().then(() => {
                pendingAnalysis.current = false;
            });
        }
    }, [view, startDate, endDate, loading, analysisData]);

    // 4. Pending Compare Player Hydration
    useEffect(() => {
        if (pendingComparePlayer.current && view === 'compare') {
            const name = pendingComparePlayer.current;
            if (selectedComparePlayer?.player === name) {
                pendingComparePlayer.current = null;
                return;
            }

            const hydrate = async () => {
                try {
                    const res = await axios.get(`/api/players?search=${encodeURIComponent(name)}`);
                    const match = res.data.find(p => p.player === name);
                    if (match) {
                        selectComparePlayer(match);
                    }
                } catch (e) { console.error(e); }
                pendingComparePlayer.current = null;
            };
            hydrate();
        }
    }, [view]);

    // 5. Compare Auto-Analyze
    useEffect(() => {
        if (shouldAutoAnalyzeCompare.current && selectedComparePlayer && !compareData && !compareLoading) {
            handleCompareAnalyze().then(() => {
                shouldAutoAnalyzeCompare.current = false;
            });
        }
    }, [selectedComparePlayer, compareData, compareLoading]);

    // 6. Pending Player Selection
    useEffect(() => {
        if (pendingPlayers.current.length > 0 && analysisData?.players) {
            const playersToSelect = analysisData.players.filter(p => pendingPlayers.current.includes(p.player));
            if (playersToSelect.length > 0) {
                // Determine if we need to update
                const currentNames = selectedPlayers.map(p => p.player).sort().join(',');
                const newNames = playersToSelect.map(p => p.player).sort().join(',');
                if (currentNames !== newNames) {
                    setSelectedPlayers(playersToSelect);
                }
            }
            pendingPlayers.current = [];
        }
    }, [analysisData]);

    // 7. Sync to URL
    useEffect(() => {
        if (!isUrlInitialized.current) return;

        const params = new URLSearchParams();
        if (view) params.set('view', view);

        if (view === 'game') {
            if (date) params.set('date', date);
            if (selectedGame) params.set('game_id', selectedGame.game_id);
        } else if (view === 'custom') {
            if (startDate) params.set('start_date', startDate);
            if (endDate) params.set('end_date', endDate);
            if (minMinutesPcaPct !== 100) params.set('min_mins', minMinutesPcaPct);
        } else if (view === 'compare') {
            if (selectedComparePlayer) params.set('compare_player', selectedComparePlayer.player);
            if (excludedDecades.length > 0) params.set('exc_decades', excludedDecades.join(','));
        }

        if (aggregationMode !== 'per_game') params.set('agg_mode', aggregationMode);
        if (selectedPcaStats.length > 0) params.set('p_stats', selectedPcaStats.join(','));
        if (selectedRadarStats.length > 0) params.set('r_stats', selectedRadarStats.join(','));

        if (resultTab !== 'scatter') params.set('viz_tab', resultTab);
        if (profileVizMode !== 'radial') params.set('viz_mode', profileVizMode);

        if (selectedPlayers.length > 0) {
            params.set('players', selectedPlayers.map(p => p.player).join(','));
        }

        const newUrl = `${window.location.pathname}?${params.toString()}`;
        window.history.replaceState({}, '', newUrl);

    }, [view, date, selectedGame, aggregationMode, selectedPcaStats, selectedRadarStats, resultTab, profileVizMode, selectedPlayers, startDate, endDate, minMinutesPcaPct, selectedComparePlayer, excludedDecades]);
    // --- End URL Sync ---

    return (
        <div className="min-h-screen bg-[#0a0a0c] text-slate-200 font-sans text-xs">
            {/* Top Navigation */}
            <nav className="border-b border-white/5 glass sticky top-0 z-30">
                <div className="max-w-7xl mx-auto px-8 py-4">
                    <div className="flex items-center justify-between">
                        {/* Logo */}
                        <div className="flex items-center gap-3">
                            <div className="w-10 h-10 rounded-xl overflow-hidden flex items-center justify-center shadow-lg shadow-primary-500/20 border border-white/10">
                                <img src="/larry_icon.png" alt="Logo" className="w-full h-full object-cover" />
                            </div>
                            <h1 className="text-lg font-bold font-display tracking-tight text-white">NBA VIZ <span className="text-primary-400">2.0</span></h1>
                        </div>

                        {/* Navigation Tabs */}
                        <div className="flex gap-2">
                            <button
                                onClick={() => { setView('game'); setSelectedPlayers([]); }}
                                className={`px-6 py-2.5 rounded-xl font-bold transition-all ${view === 'game' || view === 'dashboard'
                                    ? 'bg-primary-500 text-white shadow-lg shadow-primary-500/20'
                                    : 'text-slate-400 hover:text-white hover:bg-white/5'
                                    }`}
                            >
                                Single Game
                            </button>
                            <button
                                onClick={() => { setView('custom'); setSelectedPlayers([]); }}
                                className={`px-6 py-2.5 rounded-xl font-bold transition-all ${view === 'custom'
                                    ? 'bg-primary-500 text-white shadow-lg shadow-primary-500/20'
                                    : 'text-slate-400 hover:text-white hover:bg-white/5'
                                    }`}
                            >
                                Date Range
                            </button>
                            <button
                                onClick={() => { setView('compare'); setSelectedPlayers([]); }}
                                className={`px-6 py-2.5 rounded-xl font-bold transition-all ${view === 'compare'
                                    ? 'bg-primary-500 text-white shadow-lg shadow-primary-500/20'
                                    : 'text-slate-400 hover:text-white hover:bg-white/5'
                                    }`}
                            >
                                Player Compare
                            </button>
                            <div className="h-6 w-px bg-white/10 mx-1"></div>
                            {/* Ask AI Tab */}
                            <button
                                onClick={() => { setView('ask'); setSelectedPlayers([]); }}
                                className={`px-5 py-2.5 rounded-xl font-bold transition-all flex items-center gap-2 ${view === 'ask'
                                    ? 'bg-indigo-600 text-white shadow-lg shadow-indigo-500/25'
                                    : 'text-indigo-400 hover:text-indigo-300 hover:bg-indigo-500/10 border border-indigo-500/20'
                                    }`}
                            >
                                <Sparkles size={14} />
                                Ask AI
                            </button>
                            <button
                                onClick={() => { setView('perf'); setSelectedPlayers([]); }}
                                className={`px-5 py-2.5 rounded-xl font-bold transition-all flex items-center gap-2 ${view === 'perf'
                                    ? 'bg-violet-600 text-white shadow-lg shadow-violet-500/25'
                                    : 'text-violet-400 hover:text-violet-300 hover:bg-violet-500/10 border border-violet-500/20'
                                    }`}
                            >
                                <FlaskConical size={14} />
                                AI Stats
                            </button>
                            <div className="h-6 w-px bg-white/10 mx-1"></div>
                            <button
                                onClick={handleShare}
                                className={`px-4 py-2.5 rounded-xl font-bold transition-all border border-transparent flex items-center gap-2 ${copySuccess
                                    ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
                                    : 'text-slate-400 hover:text-white hover:bg-white/5'
                                    }`}
                            >
                                {copySuccess ? <Check size={16} /> : <Share2 size={16} />}
                                <span className="uppercase tracking-widest text-[10px]">{copySuccess ? 'Copied' : 'Share'}</span>
                            </button>
                        </div>
                    </div>
                </div>
            </nav>

            {/* Main Content */}
            <main className="p-8 bg-gradient-premium min-h-screen">
                <div className="max-w-7xl mx-auto">
                    <AnimatePresence mode="wait">
                        {view === 'ask' ? (
                            <motion.div key="ask-view" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -20 }}>
                                <AskAI />
                            </motion.div>
                        ) : view === 'perf' ? (
                            <motion.div key="perf-view" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -20 }}>
                                <AIPerformanceLog />
                            </motion.div>
                        ) : view === 'dashboard' || view === 'game' ? (
                            <motion.div key="game-view" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -20 }} className="space-y-8">
                                {/* Configuration Form */}
                                <div className="glass-card p-8 rounded-2xl border border-white/5">
                                    <h2 className="text-2xl font-bold text-white mb-6">Single Game Visualization</h2>

                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-8">
                                        <div className="space-y-2">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Select Date / Month</label>
                                            <input
                                                type="date"
                                                value={date}
                                                onChange={(e) => setDate(e.target.value)}
                                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                            />
                                        </div>

                                        <div className="space-y-2">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Select Game</label>
                                            <select
                                                value={selectedGame?.game_id || ''}
                                                onChange={(e) => {
                                                    const game = games.find(g => g.game_id === e.target.value);
                                                    setSelectedGame(game);
                                                }}
                                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                            >
                                                <option value="">Choose a game...</option>
                                                {games.map(g => (
                                                    <option key={g.game_id} value={g.game_id}>
                                                        {new Date(g.date).toLocaleDateString()} - {g.visitor_team} {g.visitor_score}-{g.home_score} {g.home_team}
                                                    </option>
                                                ))}
                                            </select>
                                        </div>
                                    </div>

                                    <div className="flex gap-8 mb-8">
                                        <div className="flex-[0.2] space-y-3">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Aggregation Mode</label>
                                            <select
                                                value={aggregationMode}
                                                onChange={(e) => setAggregationMode(e.target.value)}
                                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                            >
                                                <option value="totals">Totals</option>
                                                <option value="per_36">Per 36 Minutes</option>
                                            </select>
                                        </div>

                                        <div className="flex-[0.6] space-y-3">
                                            <div className="flex flex-col gap-2 mb-4 px-1">
                                                <div className="flex justify-between items-center">
                                                    <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Analysis Statistics</label>
                                                    <div className="flex gap-4">
                                                        <button onClick={() => setSelectedPcaStats(getCurrentStatsList(aggregationMode))} className="text-[10px] font-bold text-primary-400 hover:text-primary-300 transition-colors uppercase tracking-widest">Select All</button>
                                                        <button onClick={() => setSelectedPcaStats([])} className="text-[10px] font-bold text-white/20 hover:text-white/40 transition-colors uppercase tracking-widest">Select None</button>
                                                    </div>
                                                </div>

                                                {/* Presets */}
                                                <div className="flex flex-wrap gap-2 pt-2 border-t border-white/5">
                                                    {Object.entries(STAT_PRESETS).map(([name, stats]) => (
                                                        <button
                                                            key={name}
                                                            onClick={() => applyStatPreset(stats)}
                                                            className="px-2 py-1 bg-white/5 hover:bg-primary-500/20 hover:text-primary-400 border border-white/10 rounded-lg text-[9px] font-bold uppercase tracking-wider transition-all"
                                                        >
                                                            {name}
                                                        </button>
                                                    ))}
                                                </div>
                                            </div>
                                            <div className="flex flex-wrap gap-2">
                                                {getCurrentStatsList(aggregationMode).map(stat => (
                                                    <StatButton
                                                        key={stat}
                                                        stat={stat}
                                                        isSelected={selectedPcaStats.includes(stat)}
                                                        onClick={() => togglePcaStat(stat)}
                                                    />
                                                ))}
                                            </div>
                                        </div>

                                        <div className="flex-[0.2] space-y-3">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Minutes Played</label>
                                            <div className="px-1">
                                                <input
                                                    type="range"
                                                    min="0"
                                                    max="100"
                                                    step="5"
                                                    value={minMinutesPct}
                                                    onChange={(e) => setMinMinutesPct(Number(e.target.value))}
                                                    className="w-full"
                                                />
                                                <div className="text-[10px] font-bold text-primary-400 text-center uppercase tracking-widest mt-2">Top {minMinutesPct}%</div>
                                            </div>
                                        </div>
                                    </div>

                                    <button
                                        onClick={() => selectedGame && handleGameSelect(selectedGame.game_id)}
                                        disabled={!selectedGame || loading}
                                        className="w-full bg-primary-500 hover:bg-primary-600 px-8 py-3 rounded-xl text-white font-bold transition-all disabled:opacity-50 shadow-lg shadow-primary-500/20 active:scale-95"
                                    >
                                        {loading ? 'Processing...' : 'Submit'}
                                    </button>
                                </div>

                                {analysisData && !loading && (
                                    <AnalysisResults
                                        analysisData={analysisData}
                                        selectedPlayers={selectedPlayers}
                                        handlePlayerSelect={handlePlayerSelect}
                                        selectedRadarStats={selectedRadarStats}
                                        toggleRadarStat={toggleRadarStat}
                                        setSelectedRadarStats={setSelectedRadarStats}
                                        showStatEditor={showStatEditor}
                                        setShowStatEditor={setShowStatEditor}
                                        setSelectedPlayers={setSelectedPlayers}
                                        cleanLabel={cleanLabel}
                                        activeBarChartTab={activeBarChartTab}
                                        setActiveBarChartTab={setActiveBarChartTab}
                                        resultTab={resultTab}
                                        setResultTab={setResultTab}
                                        profileVizMode={profileVizMode}
                                        setProfileVizMode={setProfileVizMode}
                                        pcaZoomState={pcaZoomState}
                                        setPcaZoomState={setPcaZoomState}
                                        pinnedTooltipStats={pinnedTooltipStats}
                                        setPinnedTooltipStats={setPinnedTooltipStats}
                                        statDefinitions={statDefinitions}
                                        availableStats={analysisData?.available_stats || getCurrentStatsList(aggregationMode)}
                                    />
                                )}
                            </motion.div>
                        ) : view === 'custom' ? (
                            <motion.div key="custom-view" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -20 }} className="space-y-8">
                                <div className="glass-card p-8 rounded-2xl border border-white/5">
                                    <h2 className="text-2xl font-bold text-white mb-6">Date Range Visualization</h2>

                                    {/* Preset Date Ranges */}
                                    <div className="mb-8 space-y-4">
                                        {/* Quick Date Ranges Row */}
                                        <div className="flex items-center gap-4 flex-wrap">
                                            <span className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Recent:</span>
                                            <div className="flex gap-2">
                                                {[
                                                    { label: "Last 7 Days", days: 7 },
                                                    { label: "Last 30 Days", days: 30 },
                                                    { label: "Last 90 Days", days: 90 },
                                                    { label: "Last 365 Days", days: 365 },
                                                ].map(range => {
                                                    const endDate = new Date();
                                                    const startDate = new Date();
                                                    startDate.setDate(startDate.getDate() - range.days);
                                                    return (
                                                        <button
                                                            key={range.label}
                                                            onClick={() => {
                                                                setStartDate(startDate.toISOString().split('T')[0]);
                                                                setEndDate(endDate.toISOString().split('T')[0]);
                                                            }}
                                                            className="px-3 py-2 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-[10px] text-cyan-400 font-bold uppercase tracking-widest hover:bg-cyan-500/20 transition-all whitespace-nowrap"
                                                        >
                                                            {range.label}
                                                        </button>
                                                    );
                                                })}
                                            </div>
                                        </div>

                                        {/* Season & Decade Row */}
                                        <div className="flex items-center gap-4 flex-wrap">
                                            <span className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Historical:</span>

                                            {/* Season Dropdown */}
                                            <div className="relative">
                                                <button
                                                    onClick={() => setShowSeasonDropdown(!showSeasonDropdown)}
                                                    onBlur={() => setTimeout(() => setShowSeasonDropdown(false), 200)}
                                                    className="px-4 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-[10px] text-emerald-400 font-bold uppercase tracking-widest hover:bg-emerald-500/20 transition-all flex items-center gap-2"
                                                >
                                                    🏀 Season
                                                    <svg className={`w-3 h-3 transition-transform ${showSeasonDropdown ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                                                    </svg>
                                                </button>
                                                {showSeasonDropdown && (
                                                    <div className="absolute left-0 top-full mt-2 w-48 bg-[#1a1a1e] border border-white/10 rounded-xl shadow-2xl z-50 max-h-64 overflow-y-auto custom-scrollbar">
                                                        <div className="p-2 space-y-0.5">
                                                            {/* Generate seasons from 2024-25 back to 1980-81 */}
                                                            {Array.from({ length: 45 }, (_, i) => {
                                                                const endYear = 2025 - i;
                                                                const startYear = endYear - 1;
                                                                const seasonLabel = `${startYear.toString().slice(-2)}-${endYear.toString().slice(-2)}`;
                                                                // NBA season: October to June
                                                                const seasonStart = `${startYear}-10-01`;
                                                                const seasonEnd = `${endYear}-06-30`;
                                                                return (
                                                                    <button
                                                                        key={seasonLabel}
                                                                        onClick={() => {
                                                                            setStartDate(seasonStart);
                                                                            setEndDate(seasonEnd);
                                                                            setShowSeasonDropdown(false);
                                                                        }}
                                                                        className="w-full px-3 py-2 text-left text-xs font-bold text-white hover:bg-emerald-500/20 rounded-lg transition-all"
                                                                    >
                                                                        {seasonLabel} Season
                                                                    </button>
                                                                );
                                                            })}
                                                        </div>
                                                    </div>
                                                )}
                                            </div>

                                            {/* Decade Buttons */}
                                            <div className="flex gap-2">
                                                {[
                                                    { label: "2020s", start: "2020-10-01", end: "2025-06-30" },
                                                    { label: "2010s", start: "2010-10-01", end: "2020-06-30" },
                                                    { label: "2000s", start: "2000-10-01", end: "2010-06-30" },
                                                    { label: "1990s", start: "1990-10-01", end: "2000-06-30" },
                                                    { label: "1980s", start: "1980-10-01", end: "1990-06-30" },
                                                ].map(decade => (
                                                    <button
                                                        key={decade.label}
                                                        onClick={() => {
                                                            setStartDate(decade.start);
                                                            setEndDate(decade.end);
                                                        }}
                                                        className="px-3 py-2 rounded-xl bg-purple-500/10 border border-purple-500/30 text-[10px] text-purple-400 font-bold uppercase tracking-widest hover:bg-purple-500/20 transition-all"
                                                    >
                                                        {decade.label}
                                                    </button>
                                                ))}
                                            </div>

                                            {/* Era Presets */}
                                            <div className="relative">
                                                <button
                                                    onClick={() => setShowErasDropdown(!showErasDropdown)}
                                                    onBlur={() => setTimeout(() => setShowErasDropdown(false), 200)}
                                                    className="px-4 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-[10px] text-amber-400 font-bold uppercase tracking-widest hover:bg-amber-500/20 transition-all flex items-center gap-2"
                                                >
                                                    ⭐ Eras
                                                    <svg className={`w-3 h-3 transition-transform ${showErasDropdown ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                                                    </svg>
                                                </button>
                                                {showErasDropdown && (
                                                    <div className="absolute left-0 top-full mt-2 w-56 bg-[#1a1a1e] border border-white/10 rounded-xl shadow-2xl z-50 max-h-64 overflow-y-auto custom-scrollbar">
                                                        <div className="p-2 space-y-0.5">
                                                            {[
                                                                { label: "Modern Era (3PT Revolution)", start: "2015-10-01", end: "2025-06-30" },
                                                                { label: "LeBron Era", start: "2003-10-01", end: "2025-06-30" },
                                                                { label: "Post-Jordan Era", start: "1998-10-01", end: "2010-06-30" },
                                                                { label: "Jordan Bulls Era", start: "1991-10-01", end: "1998-06-30" },
                                                                { label: "Showtime & Bird Era", start: "1979-10-01", end: "1991-06-30" },
                                                                { label: "All Time", start: "1946-10-01", end: "2025-06-30" },
                                                            ].map(era => (
                                                                <button
                                                                    key={era.label}
                                                                    onClick={() => {
                                                                        setStartDate(era.start);
                                                                        setEndDate(era.end);
                                                                    }}
                                                                    className="w-full px-3 py-2 text-left text-xs font-bold text-white hover:bg-amber-500/20 rounded-lg transition-all"
                                                                >
                                                                    {era.label}
                                                                </button>
                                                            ))}
                                                        </div>
                                                    </div>
                                                )}
                                            </div>
                                        </div>

                                        {/* Current Selection Indicator */}
                                        {startDate && endDate && (
                                            <div className="flex items-center gap-2">
                                                <span className="text-[10px] text-slate-500 uppercase tracking-widest">Selected:</span>
                                                <span className="px-3 py-1 rounded-full bg-primary-500/10 border border-primary-500/30 text-[10px] text-primary-400 font-bold">
                                                    {new Date(startDate).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })} → {new Date(endDate).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })}
                                                </span>
                                            </div>
                                        )}
                                    </div>

                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-8">
                                        <div className="space-y-2">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Start Date (or use presets above)</label>
                                            <input
                                                type="date"
                                                value={startDate}
                                                onChange={(e) => setStartDate(e.target.value)}
                                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                            />
                                        </div>
                                        <div className="space-y-2">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">End Date</label>
                                            <input
                                                type="date"
                                                value={endDate}
                                                onChange={(e) => setEndDate(e.target.value)}
                                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                            />
                                        </div>
                                    </div>

                                    <div className="flex gap-8 mb-8">
                                        <div className="flex-[0.2] space-y-3">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Aggregation Mode</label>
                                            <select
                                                value={aggregationMode}
                                                onChange={(e) => setAggregationMode(e.target.value)}
                                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                            >
                                                <option value="totals">Totals</option>
                                                <option value="per_game">Per Game</option>
                                                <option value="per_36">Per 36 Minutes</option>
                                            </select>
                                        </div>

                                        <div className="flex-[0.6] space-y-3">
                                            <div className="flex flex-col gap-2 mb-4 px-1">
                                                <div className="flex justify-between items-center">
                                                    <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Analysis Statistics</label>
                                                    <div className="flex gap-4">
                                                        <button onClick={() => setSelectedPcaStats(getCurrentStatsList(aggregationMode))} className="text-[10px] font-bold text-primary-400 hover:text-primary-300 transition-colors uppercase tracking-widest">Select All</button>
                                                        <button onClick={() => setSelectedPcaStats([])} className="text-[10px] font-bold text-white/20 hover:text-white/40 transition-colors uppercase tracking-widest">Select None</button>
                                                    </div>
                                                </div>

                                                {/* Presets */}
                                                <div className="flex flex-wrap gap-2 pt-2 border-t border-white/5">
                                                    {Object.entries(STAT_PRESETS).map(([name, stats]) => (
                                                        <button
                                                            key={name}
                                                            onClick={() => applyStatPreset(stats)}
                                                            className="px-2 py-1 bg-white/5 hover:bg-primary-500/20 hover:text-primary-400 border border-white/10 rounded-lg text-[9px] font-bold uppercase tracking-wider transition-all"
                                                        >
                                                            {name}
                                                        </button>
                                                    ))}
                                                </div>
                                            </div>
                                            <div className="flex flex-wrap gap-2">
                                                {getCurrentStatsList(aggregationMode).map(stat => (
                                                    <StatButton
                                                        key={stat}
                                                        stat={stat}
                                                        isSelected={selectedPcaStats.includes(stat)}
                                                        onClick={() => togglePcaStat(stat)}
                                                    />
                                                ))}
                                            </div>
                                        </div>

                                        <div className="flex-[0.2] space-y-3">
                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Minutes Played</label>
                                            <div className="px-1">
                                                <input
                                                    type="range"
                                                    min="0"
                                                    max="100"
                                                    step="5"
                                                    value={minMinutesPcaPct}
                                                    onChange={(e) => setMinMinutesPcaPct(Number(e.target.value))}
                                                    className="w-full"
                                                />
                                                <div className="text-[10px] font-bold text-primary-400 text-center uppercase tracking-widest mt-2">Top {minMinutesPcaPct}%</div>
                                            </div>
                                        </div>
                                    </div>

                                    <button
                                        onClick={handleCustomAnalyze}
                                        disabled={loading}
                                        className="w-full bg-primary-500 hover:bg-primary-600 px-8 py-3 rounded-xl text-white font-bold transition-all disabled:opacity-50 shadow-lg shadow-primary-500/20 active:scale-95"
                                    >
                                        {loading ? 'Processing...' : 'Submit'}
                                    </button>
                                </div>

                                {analysisData && !loading && (
                                    <AnalysisResults
                                        analysisData={analysisData}
                                        selectedPlayers={selectedPlayers}
                                        handlePlayerSelect={handlePlayerSelect}
                                        selectedRadarStats={selectedRadarStats}
                                        toggleRadarStat={toggleRadarStat}
                                        setSelectedRadarStats={setSelectedRadarStats}
                                        showStatEditor={showStatEditor}
                                        setShowStatEditor={setShowStatEditor}
                                        setSelectedPlayers={setSelectedPlayers}
                                        cleanLabel={cleanLabel}
                                        activeBarChartTab={activeBarChartTab}
                                        setActiveBarChartTab={setActiveBarChartTab}
                                        resultTab={resultTab}
                                        setResultTab={setResultTab}
                                        profileVizMode={profileVizMode}
                                        setProfileVizMode={setProfileVizMode}
                                        pcaZoomState={pcaZoomState}
                                        setPcaZoomState={setPcaZoomState}
                                        pinnedTooltipStats={pinnedTooltipStats}
                                        setPinnedTooltipStats={setPinnedTooltipStats}
                                        statDefinitions={statDefinitions}
                                        availableStats={analysisData?.available_stats || getCurrentStatsList(aggregationMode)}
                                    />
                                )}
                            </motion.div>
                        ) : view === 'compare' ? (
                            <motion.div key="compare-view" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -20 }} className="space-y-8">
                                <div className="glass-card p-8 rounded-2xl border border-white/5 shadow-xl">
                                    <h3 className="text-2xl font-bold text-white mb-6">Player Career Comparison</h3>

                                    <div className="space-y-4">
                                        {!selectedComparePlayer ? (
                                            <div className="relative">
                                                <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none mb-3 block">Search Player</label>
                                                <input
                                                    type="text"
                                                    value={playerSearch}
                                                    onChange={(e) => handlePlayerSearchChange(e.target.value)}
                                                    placeholder="Start typing player name..."
                                                    className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                                />
                                                {playerSuggestions.length > 0 && (
                                                    <div className="absolute top-full left-0 right-0 mt-2 bg-[#16161a] border border-white/10 rounded-2xl shadow-2xl max-h-64 overflow-y-auto z-50 overflow-hidden">
                                                        {playerSuggestions.map((player, idx) => (
                                                            <button
                                                                key={idx}
                                                                onClick={() => selectComparePlayer(player)}
                                                                className="w-full px-4 py-3 text-left hover:bg-primary-500/10 transition-all border-b border-white/5 last:border-0"
                                                            >
                                                                <div className="font-bold text-white">{player.player}</div>
                                                                <div className="text-[10px] text-slate-500 font-medium">{player.total_games} games • {new Date(player.first_game).getFullYear()} - {new Date(player.last_game).getFullYear()}</div>
                                                            </button>
                                                        ))}
                                                    </div>
                                                )}
                                            </div>
                                        ) : (
                                            <div className="bg-primary-500/10 border border-primary-500/30 rounded-xl p-6 flex justify-between items-center">
                                                <div>
                                                    <div className="font-bold text-white text-lg">{selectedComparePlayer.player}</div>
                                                    <div className="text-[10px] text-primary-400 font-bold uppercase tracking-wider mt-1">
                                                        {selectedComparePlayer.total_games} Career Games Analyzed
                                                    </div>
                                                </div>
                                                <button
                                                    onClick={() => {
                                                        setSelectedComparePlayer(null);
                                                        setPlayerSearch('');
                                                        setCompareData(null);
                                                    }}
                                                    className="p-3 bg-white/5 hover:bg-rose-500/10 hover:text-rose-400 rounded-xl transition-all"
                                                >
                                                    <X size={18} />
                                                </button>
                                            </div>
                                        )}
                                    </div>

                                    {selectedComparePlayer && (
                                        <>
                                            <div className="grid grid-cols-1 md:grid-cols-2 gap-8 mt-10">
                                                <div className="space-y-4">
                                                    <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none block">
                                                        Developmental Phase: <span className="text-primary-400">First {maxGames} Games</span>
                                                    </label>
                                                    <div className="px-1">
                                                        <input
                                                            type="range"
                                                            min="1"
                                                            max={selectedComparePlayer.total_games}
                                                            value={maxGames}
                                                            onChange={(e) => setMaxGames(Number(e.target.value))}
                                                            className="w-full"
                                                        />
                                                        <p className="text-[10px] text-slate-600 font-medium mt-2 uppercase tracking-tight">Comparing {selectedComparePlayer.player}'s start to other players' same arc</p>
                                                    </div>
                                                </div>

                                                <div className="space-y-4">
                                                    <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none block">Min Career Minutes</label>
                                                    <input
                                                        type="number"
                                                        value={compareMinMinutes}
                                                        onChange={(e) => setCompareMinMinutes(Number(e.target.value))}
                                                        className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                                    />
                                                </div>
                                            </div>

                                            <div className="mt-10 flex gap-8">
                                                <div className="flex-[0.2] space-y-3">
                                                    <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Aggregation Mode</label>
                                                    <select
                                                        value={aggregationMode}
                                                        onChange={(e) => setAggregationMode(e.target.value)}
                                                        className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-primary-500/50 transition-all text-white text-xs font-medium"
                                                    >
                                                        <option value="totals">Totals</option>
                                                        <option value="per_game">Per Game</option>
                                                        <option value="per_36">Per 36 Minutes</option>
                                                    </select>
                                                </div>

                                                <div className="flex-[0.8] space-y-4">
                                                    <div className="flex flex-col gap-2 mb-4 px-1">
                                                        <div className="flex justify-between items-center">
                                                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none">Matchmaking Statistics</label>
                                                            <div className="flex gap-4">
                                                                <button onClick={() => setSelectedPcaStats(getCurrentStatsList(aggregationMode))} className="text-[10px] font-bold text-primary-400 hover:text-primary-300 transition-colors uppercase tracking-widest">Select All</button>
                                                                <button onClick={() => setSelectedPcaStats([])} className="text-[10px] font-bold text-white/20 hover:text-white/40 transition-colors uppercase tracking-widest">Select None</button>
                                                            </div>
                                                        </div>

                                                        {/* Presets */}
                                                        <div className="flex flex-wrap gap-2 pt-2 border-t border-white/5">
                                                            {Object.entries(STAT_PRESETS).map(([name, stats]) => (
                                                                <button
                                                                    key={name}
                                                                    onClick={() => applyStatPreset(stats)}
                                                                    className="px-2 py-1 bg-white/5 hover:bg-primary-500/20 hover:text-primary-400 border border-white/10 rounded-lg text-[9px] font-bold uppercase tracking-wider transition-all"
                                                                >
                                                                    {name}
                                                                </button>
                                                            ))}
                                                        </div>
                                                    </div>
                                                    <div className="flex flex-wrap gap-2">
                                                        {getCurrentStatsList(aggregationMode).map(stat => (
                                                            <StatButton
                                                                key={stat}
                                                                stat={stat}
                                                                isSelected={selectedPcaStats.includes(stat)}
                                                                onClick={() => togglePcaStat(stat)}
                                                            />
                                                        ))}
                                                    </div>
                                                </div>
                                            </div>

                                            <div className="mt-8 flex flex-wrap gap-8 items-end">
                                                <div className="flex-1 space-y-4">
                                                    <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest leading-none block">Exclude Eras</label>
                                                    <div className="flex flex-wrap gap-2">
                                                        {[1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020].map(decade => (
                                                            <button
                                                                key={decade}
                                                                onClick={() => toggleDecade(decade)}
                                                                className={`px-4 py-2 rounded-xl text-[10px] font-bold uppercase tracking-widest transition-all border ${excludedDecades.includes(decade)
                                                                    ? 'bg-white/5 border-white/10 text-slate-600'
                                                                    : 'bg-primary-500/10 border-primary-500/40 text-primary-400'
                                                                    }`}
                                                            >
                                                                {decade}s
                                                            </button>
                                                        ))}
                                                    </div>
                                                </div>

                                                <button
                                                    onClick={() => setRequireAllStats(!requireAllStats)}
                                                    className={`flex items-center gap-3 px-6 py-3 rounded-xl border transition-all ${requireAllStats
                                                        ? 'bg-emerald-500/10 border-emerald-500/50 text-emerald-400'
                                                        : 'bg-white/5 border-white/10 text-slate-500 hover:border-white/20'
                                                        }`}
                                                >
                                                    <div className={`w-5 h-5 rounded flex items-center justify-center border ${requireAllStats ? 'bg-emerald-500 border-emerald-400' : 'border-white/20'}`}>
                                                        {requireAllStats && <Check size={14} className="text-white" />}
                                                    </div>
                                                    <div className="text-left">
                                                        <div className="text-[10px] font-bold uppercase tracking-widest">Strict Stat Filter</div>
                                                        <div className="text-[9px] opacity-60">Excludes players with missing historical data</div>
                                                    </div>
                                                </button>
                                            </div>

                                            <button
                                                onClick={handleCompareAnalyze}
                                                disabled={compareLoading}
                                                className="w-full mt-10 bg-primary-500 hover:bg-primary-600 px-8 py-3 rounded-xl text-white font-bold transition-all disabled:opacity-50 shadow-lg shadow-primary-500/20 active:scale-95"
                                            >
                                                {compareLoading ? 'Analyzing...' : 'Submit'}
                                            </button>
                                        </>
                                    )}
                                </div>

                                {compareData && !compareLoading && (
                                    <AnalysisResults
                                        analysisData={compareData}
                                        selectedPlayers={selectedPlayers}
                                        handlePlayerSelect={handlePlayerSelect}
                                        selectedRadarStats={selectedRadarStats}
                                        toggleRadarStat={toggleRadarStat}
                                        setSelectedRadarStats={setSelectedRadarStats}
                                        showStatEditor={showStatEditor}
                                        setShowStatEditor={setShowStatEditor}
                                        setSelectedPlayers={setSelectedPlayers}
                                        cleanLabel={cleanLabel}
                                        activeBarChartTab={activeBarChartTab}
                                        setActiveBarChartTab={setActiveBarChartTab}
                                        resultTab={resultTab}
                                        setResultTab={setResultTab}
                                        profileVizMode={profileVizMode}
                                        setProfileVizMode={setProfileVizMode}
                                        pcaZoomState={pcaZoomState}
                                        setPcaZoomState={setPcaZoomState}
                                        pinnedTooltipStats={pinnedTooltipStats}
                                        setPinnedTooltipStats={setPinnedTooltipStats}
                                        statDefinitions={statDefinitions}
                                        availableStats={compareData?.available_stats || getCurrentStatsList(aggregationMode)}
                                    />
                                )}
                            </motion.div>
                        ) : null}
                    </AnimatePresence>
                </div>
            </main>
        </div>
    );
};

const AnalysisResults = ({
    analysisData,
    selectedPlayers,
    handlePlayerSelect,
    selectedRadarStats,
    toggleRadarStat,
    setSelectedRadarStats,
    showStatEditor,
    setShowStatEditor,
    setSelectedPlayers,
    cleanLabel,
    activeBarChartTab,
    setActiveBarChartTab,
    resultTab,
    setResultTab,
    profileVizMode,
    setProfileVizMode,
    pcaZoomState,
    setPcaZoomState,
    pinnedTooltipStats,
    setPinnedTooltipStats,
    statDefinitions,
    availableStats
}) => {
    return (
        <div className="space-y-6">
            <div className="flex gap-2 p-1.5 bg-white/5 border border-white/10 rounded-2xl w-fit">
                {[
                    { id: 'scatter', label: 'Scatter Plot', icon: <Activity size={14} /> },
                    { id: 'profile', label: 'Comparative Profile', icon: <Users size={14} /> },
                    { id: 'distribution', label: 'Attribute Distribution', icon: <BarChart3 size={14} /> }
                ].map(tab => (
                    <button
                        key={tab.id}
                        onClick={() => setResultTab(tab.id)}
                        className={`px-4 py-2 rounded-xl text-[10px] font-bold uppercase tracking-widest flex items-center gap-2 transition-all ${resultTab === tab.id
                            ? 'bg-primary-500 text-white shadow-lg shadow-primary-500/25'
                            : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
                            }`}
                    >
                        {tab.icon} {tab.label}
                    </button>
                ))}
            </div>

            <div className="min-h-[750px]">
                <AnimatePresence mode="wait">
                    {resultTab === 'scatter' && (
                        <motion.div
                            key="scatter-tab"
                            initial={{ opacity: 0, scale: 0.98 }}
                            animate={{ opacity: 1, scale: 1 }}
                            exit={{ opacity: 0, scale: 0.98 }}
                            className="h-[750px] glass-card rounded-3xl border border-white/5 overflow-hidden flex flex-col"
                        >
                            <div className="px-8 py-5 border-b border-white/5 flex justify-between items-center bg-white/[0.02]">
                                <div>
                                    <h3 className="text-xs font-bold text-white uppercase tracking-wider">Archetype Clustering</h3>
                                    <p className="text-[10px] text-slate-500 font-medium uppercase tracking-widest mt-0.5">PCA Latent Space Analysis</p>
                                </div>
                                <div className="flex items-center gap-4">
                                    {/* Pinned Stats Selector */}
                                    <div className="relative group">
                                        <button className="px-3 py-1.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[9px] text-amber-400 font-bold uppercase tracking-widest hover:bg-amber-500/20 transition-all flex items-center gap-2">
                                            📌 Pin Stats ({pinnedTooltipStats.length})
                                        </button>
                                        <div className="absolute right-0 top-full mt-2 w-72 bg-[#1a1a1e] border border-white/10 rounded-xl shadow-2xl hidden group-hover:block z-50 p-3">
                                            <div className="text-[9px] font-bold text-slate-500 uppercase tracking-widest mb-2">Always Show in Tooltips</div>
                                            <div className="flex flex-wrap gap-1.5 max-h-48 overflow-y-auto">
                                                {availableStats?.map(stat => {
                                                    const baseKey = stat.replace('_pg', '').replace('_per_36', '');
                                                    const isPinned = pinnedTooltipStats.includes(baseKey);
                                                    const def = statDefinitions[baseKey];
                                                    return (
                                                        <button
                                                            key={stat}
                                                            onClick={() => {
                                                                if (isPinned) {
                                                                    setPinnedTooltipStats(pinnedTooltipStats.filter(s => s !== baseKey));
                                                                } else {
                                                                    setPinnedTooltipStats([...pinnedTooltipStats, baseKey]);
                                                                }
                                                            }}
                                                            title={def?.description || ''}
                                                            className={`px-2.5 py-1 rounded-lg text-[9px] font-bold uppercase tracking-tight transition-all ${isPinned
                                                                ? 'bg-amber-500 text-black shadow-lg shadow-amber-500/20'
                                                                : 'bg-white/5 text-slate-500 hover:bg-white/10 hover:text-slate-300'
                                                                }`}
                                                        >
                                                            {cleanLabel(stat)}
                                                        </button>
                                                    );
                                                })}
                                            </div>
                                            {pinnedTooltipStats.length > 0 && (
                                                <button
                                                    onClick={() => setPinnedTooltipStats([])}
                                                    className="mt-2 text-[9px] text-slate-500 hover:text-white uppercase font-bold transition-colors"
                                                >
                                                    Clear All Pins
                                                </button>
                                            )}
                                        </div>
                                    </div>
                                    <div className="px-3 py-1 rounded-full bg-primary-500/10 border border-primary-500/20 text-[9px] text-primary-400 font-bold uppercase tracking-widest">
                                        {analysisData.players.length} Players Analyzed
                                    </div>
                                </div>
                            </div>
                            <div className="flex-1 relative">
                                <PCAPlot
                                    data={analysisData.players}
                                    loadings={analysisData.loadings}
                                    globalTopDriver={analysisData.global_top_driver}
                                    onPlayerSelect={handlePlayerSelect}
                                    selectedPlayerNames={selectedPlayers.map(p => p.player)}
                                    comparisonMode={!!analysisData.target_player}
                                    targetPlayer={analysisData.target_player}
                                    comparisonPlayers={analysisData.comparison_players}
                                    zoomState={pcaZoomState}
                                    onZoomChange={setPcaZoomState}
                                    pinnedStats={pinnedTooltipStats}
                                />
                            </div>
                        </motion.div>
                    )}

                    {resultTab === 'profile' && (
                        <motion.div
                            key="profile-tab"
                            initial={{ opacity: 0, scale: 0.98 }}
                            animate={{ opacity: 1, scale: 1 }}
                            exit={{ opacity: 0, scale: 0.98 }}
                            className="grid grid-cols-12 gap-6 h-[750px]"
                        >
                            <div className="col-span-12 lg:col-span-8 glass-card rounded-3xl border border-white/5 overflow-hidden flex flex-col">
                                <div className="px-8 py-5 border-b border-white/5 flex justify-between items-center bg-white/[0.02]">
                                    <div className="flex items-center gap-6">
                                        <h3 className="text-xs font-bold text-white uppercase tracking-wider">Statistical Fingerprint</h3>
                                        <div className="flex gap-1 p-1 bg-black/20 rounded-xl border border-white/5">
                                            {[
                                                { id: 'radial', icon: <Activity size={12} />, label: 'Radial' },
                                                { id: 'heatmap', icon: <LayoutGrid size={12} />, label: 'Heatmap' }
                                            ].map(mode => (
                                                <button
                                                    key={mode.id}
                                                    onClick={() => setProfileVizMode(mode.id)}
                                                    className={`px-3 py-1.5 rounded-lg text-[9px] font-bold uppercase tracking-tight flex items-center gap-2 transition-all ${profileVizMode === mode.id
                                                        ? 'bg-primary-500 text-white shadow-lg shadow-primary-500/20'
                                                        : 'text-slate-500 hover:text-slate-300'
                                                        }`}
                                                >
                                                    {mode.icon} {mode.label}
                                                </button>
                                            ))}
                                        </div>
                                    </div>
                                    <div className="flex gap-2">
                                        <button
                                            onClick={() => setShowStatEditor(!showStatEditor)}
                                            className="p-2 rounded-lg hover:bg-white/10 text-slate-400 hover:text-white transition-all"
                                        >
                                            <Settings size={18} />
                                        </button>
                                        <button
                                            onClick={() => setSelectedPlayers([])}
                                            className="p-2 rounded-lg hover:bg-rose-500/10 text-slate-400 hover:text-rose-400 transition-all"
                                        >
                                            <Trash2 size={18} />
                                        </button>
                                    </div>
                                </div>
                                <div className="flex-1 p-8 relative flex items-center justify-center">
                                    {selectedPlayers.length > 0 ? (
                                        <div className="w-full h-full max-w-2xl max-h-2xl relative">
                                            {profileVizMode === 'radial' ? (
                                                <RadarStats
                                                    players={selectedPlayers}
                                                    selectedStats={selectedRadarStats}
                                                    allPlayersData={analysisData.target_player ? selectedPlayers : analysisData.players}
                                                />
                                            ) : (
                                                <HeatmapStats
                                                    players={selectedPlayers}
                                                    selectedStats={selectedRadarStats}
                                                    allPlayersData={analysisData.target_player ? selectedPlayers : analysisData.players}
                                                />
                                            )}
                                            <AnimatePresence>
                                                {showStatEditor && (
                                                    <motion.div
                                                        initial={{ opacity: 0, scale: 0.95 }}
                                                        animate={{ opacity: 1, scale: 1 }}
                                                        exit={{ opacity: 0, scale: 0.95 }}
                                                        className="absolute inset-0 bg-[#0f0f12]/95 backdrop-blur-xl border border-white/20 rounded-2xl p-8 z-30 shadow-2xl flex flex-col"
                                                    >
                                                        <div className="flex justify-between items-center mb-8">
                                                            <div>
                                                                <h4 className="text-xs font-bold text-white uppercase tracking-wider mb-1">Radar Attributes</h4>
                                                                <p className="text-xs text-slate-500 tracking-tight">Enable/disable features for profile comparison</p>
                                                            </div>
                                                            <button onClick={() => setShowStatEditor(false)} className="p-2 hover:bg-white/10 rounded-lg transition-all text-slate-400 hover:text-white">
                                                                <X size={20} />
                                                            </button>
                                                        </div>
                                                        <div className="grid grid-cols-3 gap-3 overflow-y-auto pr-2 custom-scrollbar flex-1">
                                                            {(analysisData.loadings || []).map((l, i) => (
                                                                <button
                                                                    key={l.feature}
                                                                    onClick={() => toggleRadarStat(l.feature)}
                                                                    className={`px-4 py-3 rounded-xl text-[10px] font-bold text-left flex items-center justify-between transition-all border ${selectedRadarStats.includes(l.feature)
                                                                        ? 'bg-primary-500/20 border-primary-500/50 text-white'
                                                                        : 'bg-white/5 border-white/5 text-slate-500 hover:border-white/10'
                                                                        }`}
                                                                >
                                                                    {cleanLabel(l.feature)}
                                                                    {selectedRadarStats.includes(l.feature) && <Check size={14} className="text-primary-400" />}
                                                                </button>
                                                            ))}
                                                        </div>
                                                        <div className="mt-8 pt-6 border-t border-white/10 flex justify-between items-center">
                                                            <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">{selectedRadarStats.length} Attributes Active</p>
                                                            <button
                                                                onClick={() => setSelectedRadarStats(analysisData.loadings.slice(0, 5).map(l => l.feature))}
                                                                className="text-[10px] font-bold text-primary-400 hover:text-primary-300 uppercase tracking-widest"
                                                            >
                                                                Reset Defaults
                                                            </button>
                                                        </div>
                                                    </motion.div>
                                                )}
                                            </AnimatePresence>
                                        </div>
                                    ) : (
                                        <div className="flex flex-col items-center text-center max-w-xs">
                                            <div className="w-20 h-20 rounded-full bg-white/5 border border-dashed border-white/10 flex items-center justify-center mb-6">
                                                <Users size={32} className="text-slate-700" />
                                            </div>
                                            <h4 className="text-lg font-bold text-white mb-2">Build Comparison</h4>
                                            <p className="text-slate-500 text-xs">Switch to the Scatter Plot tab and click on players to build your comparative profile.</p>
                                        </div>
                                    )}
                                </div>
                            </div>
                            <div className="col-span-12 lg:col-span-4 glass-card rounded-3xl border border-white/5 overflow-hidden flex flex-col">
                                <div className="px-8 py-5 border-b border-white/5 bg-white/[0.02]">
                                    <h3 className="text-xs font-bold text-white uppercase tracking-wider">Active Group</h3>
                                </div>
                                <div className="flex-1 p-6 overflow-y-auto custom-scrollbar space-y-3">
                                    {selectedPlayers.map((player, index) => {
                                        const radarColors = ["#38bdf8", "#818cf8", "#f472b6", "#fbbf24", "#34d399"];
                                        const color = radarColors[index % radarColors.length];
                                        return (
                                            <div key={player.player} className="group flex items-center gap-4 p-4 rounded-2xl bg-white/[0.03] border border-white/5 hover:border-white/10 transition-all">
                                                <div className="w-1.5 h-10 rounded-full" style={{ backgroundColor: color }} />
                                                <div className="flex-1">
                                                    <div className="font-bold text-white text-sm">{player.player}</div>
                                                    <div className="text-[10px] text-slate-500 font-bold uppercase tracking-widest">{player.team}</div>
                                                </div>
                                                <button
                                                    onClick={() => setSelectedPlayers(selectedPlayers.filter(p => p.player !== player.player))}
                                                    className="opacity-0 group-hover:opacity-100 p-2 text-slate-500 hover:text-white transition-all"
                                                >
                                                    <Trash2 size={16} />
                                                </button>
                                            </div>
                                        );
                                    })}

                                    {/* Add Player Interface */}
                                    <div className="relative mt-2">
                                        <PlayerAdder
                                            allPlayers={analysisData.players}
                                            selectedPlayers={selectedPlayers}
                                            onAdd={(p) => setSelectedPlayers([...selectedPlayers, p])}
                                        />
                                    </div>

                                    {selectedPlayers.length === 0 && (
                                        <p className="text-center text-slate-600 text-[10px] uppercase font-bold tracking-widest mt-10">Selection will appear here</p>
                                    )}
                                </div>
                            </div>
                        </motion.div>
                    )}

                    {resultTab === 'distribution' && (
                        <motion.div
                            key="distribution-tab"
                            initial={{ opacity: 0, scale: 0.98 }}
                            animate={{ opacity: 1, scale: 1 }}
                            exit={{ opacity: 0, scale: 0.98 }}
                            className="h-[750px] glass-card rounded-3xl border border-white/5 overflow-hidden flex flex-col"
                        >
                            <div className="px-8 py-5 border-b border-white/5 flex justify-between items-center bg-white/[0.02]">
                                <h3 className="text-xs font-bold text-white uppercase tracking-wider">Attribute Distribution</h3>
                                <div className="text-[10px] text-slate-500 font-bold uppercase tracking-widest flex items-center gap-2">
                                    <TrendingUp size={12} /> Model Importance Ranking
                                </div>
                            </div>
                            <div className="flex overflow-x-auto border-b border-white/10 bg-white/[0.01] px-4 custom-scrollbar-h">
                                {analysisData.loadings.map((loading) => (
                                    <button
                                        key={loading.feature}
                                        onClick={() => setActiveBarChartTab(loading.feature)}
                                        className={`px-5 py-4 text-[10px] font-bold uppercase tracking-widest whitespace-nowrap transition-all border-b-2 ${activeBarChartTab === loading.feature
                                            ? 'border-primary-500 text-white bg-white/5'
                                            : 'border-transparent text-slate-500 hover:text-slate-300'
                                            }`}
                                    >
                                        {cleanLabel(loading.feature)}
                                    </button>
                                ))}
                            </div>
                            <div className="flex-1 p-8">
                                <BarChart
                                    data={analysisData.players}
                                    stat={activeBarChartTab}
                                    selectedPlayers={selectedPlayers}
                                />
                            </div>
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>
        </div>
    );
};

export default App;
