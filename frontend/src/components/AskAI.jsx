import React, { useState, useCallback, useEffect, useRef } from 'react';
import axios from 'axios';
import {
    Sparkles, Search, AlertCircle, RefreshCw, Zap, TrendingUp,
    Users, BarChart3, Activity, ChevronRight, Lightbulb, LayoutGrid, Cpu, Bug,
    Key, Check, Eye, EyeOff, ChevronDown, Calendar, X, Trash2, Settings
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import {
    BarChart as ReBarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
    ScatterChart, Scatter, CartesianGrid, ZAxis, ReferenceLine,
    AreaChart, Area
} from 'recharts';
import PCAPlot from './PCAPlot';
import RadarStats from './RadarStats';
import BarChart from './BarChart';
import HeatmapStats from './HeatmapStats';
import PlayerAdder from './PlayerAdder';

// ─── Constants ───────────────────────────────────────────────────────────────

const EXAMPLE_QUERIES = [
    "Who has the most 3 pointers made per minute in the past 3 seasons?",
    "Who is the best scorer this season?",
    "Show me yesterday's Heat vs. Hornets game analysis",
    "Who has the best defense over the last 2 months?",
    "Show me the last 30 days by points, rebounds, assists, and shooting stats",
    "Compare Steph Curry and Kevin Durant over their careers",
];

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


const STAT_LABELS = {
    pts: 'Points', pts_pg: 'Pts/G', pts_per_36: 'Pts/36',
    ast: 'Assists', ast_pg: 'Ast/G', ast_per_36: 'Ast/36',
    trb: 'Rebounds', trb_pg: 'Reb/G', trb_per_36: 'Reb/36',
    stl: 'Steals', stl_pg: 'Stl/G', stl_per_36: 'Stl/36',
    blk: 'Blocks', blk_pg: 'Blk/G', blk_per_36: 'Blk/36',
    tov: 'Turnovers', tov_pg: 'Tov/G',
    fg3m: '3PM', fg3m_pg: '3PM/G', fg3m_per_36: '3PM/36',
    fg3a: '3PA', fg3a_pg: '3PA/G', fg3a_per_36: '3PA/36',
    fg: 'FGM', fga: 'FGA', fga_pg: 'FGA/G',
    wins: 'Wins', wins_pg: 'Win/G',
    fg_pct: 'FG%', fg3_pct: '3P%', ft_pct: 'FT%',
    ts_pct: 'TS%', efg_pct: 'eFG%', pts_per_shot: 'Pts/Shot',
    fg3a_rate: '3PA Rate', ft_rate: 'FT Rate',
    stocks: 'Stocks', stocks_pg: 'Stocks/G', stocks_per_36: 'Stocks/36',
    ast_to_tov: 'Ast/Tov', bpm: 'BPM', darko_lite: 'DARKO',
    net_rtg: 'Net Rtg', drtg: 'Def Rtg', ortg: 'Off Rtg',
    usg_pct: 'USG%', ast_pct: 'Ast%', trb_pct: 'Reb%',
    stl_pct: 'Stl%', blk_pct: 'Blk%', tov_pct: 'Tov%',
    impact_share: 'Impact Shr', win_pct: 'Win%', floor_pct: 'Floor%',
    gmsc: 'Game Sc', gp: 'Games', mp: 'Minutes'
};

// Smart secondary metric pairing for scatter plots
const SCATTER_PAIR = {
    fg3m_per_36: 'fg3_pct', fg3m_pg: 'fg3_pct', fg3m: 'fg3_pct',
    pts_pg: 'ts_pct', pts_per_36: 'ts_pct',
    ast_pg: 'ast_to_tov', ast_per_36: 'ast_to_tov',
    stl_pg: 'blk_pg', blk_pg: 'stl_pg', stocks_pg: 'drtg',
    trb_pg: 'usg_pct', trb_per_36: 'usg_pct',
    bpm: 'usg_pct', darko_lite: 'gp',
    ts_pct: 'pts_pg', efg_pct: 'fg3a_rate',
};

const label = (key) => STAT_LABELS[key] || key;

const fmt = (val, key) => {
    if (val === null || val === undefined) return '—';
    if (['fg_pct', 'fg3_pct', 'ft_pct', 'ts_pct', 'efg_pct', 'win_pct', 'impact_share',
        'fg3a_rate', 'ft_rate', 'floor_pct', 'usg_pct', 'ast_pct', 'trb_pct',
        'stl_pct', 'blk_pct', 'tov_pct'].includes(key)) {
        return `${(val * 100).toFixed(1)}%`;
    }
    return typeof val === 'number' ? val.toFixed(2) : val;
};

// Gradient palette for bars
const BAR_GRADIENT = [
    '#818cf8', '#a78bfa', '#c084fc', '#e879f9', '#f472b6',
    '#fb7185', '#f87171', '#fbbf24', '#34d399', '#38bdf8',
    '#60a5fa', '#818cf8', '#a78bfa', '#c084fc', '#e879f9',
];

// ─── Sub-components ───────────────────────────────────────────────────────────

const InterpretedBanner = ({ ctx, onEdit }) => {
    const [editingDates, setEditingDates] = useState(false);
    const [s, setS] = useState(ctx.start_date || '');
    const [e, setE] = useState(ctx.end_date || '');

    return (
        <motion.div initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}
            className="bg-indigo-500/8 border border-indigo-500/25 rounded-2xl px-5 py-3 flex flex-wrap items-center gap-3"
        >
            <div className="flex items-center gap-2 text-indigo-400 font-bold text-[10px] uppercase tracking-widest shrink-0">
                <Sparkles size={12} /> AI Interpreted
            </div>
            <div className="flex flex-wrap gap-2 flex-1 items-center">
                {ctx.analysis_type && (
                    <span className="px-2.5 py-1 bg-indigo-500/15 border border-indigo-500/25 rounded-full text-[11px] font-semibold text-indigo-200 capitalize">{ctx.analysis_type}</span>
                )}
                {ctx.players?.map(p => (
                    <span key={p} className="px-2.5 py-1 bg-white/8 border border-white/12 rounded-full text-[11px] font-semibold text-slate-200">{p}</span>
                ))}
                {ctx.metrics?.slice(0, 4).map(m => (
                    <span key={m} className="px-2.5 py-1 bg-emerald-500/10 border border-emerald-500/20 rounded-full text-[11px] font-semibold text-emerald-300">{label(m)}</span>
                ))}
                {editingDates ? (
                    <div className="flex items-center gap-2 bg-white/5 border border-white/10 rounded-xl px-3 py-1">
                        <input type="date" value={s} onChange={ev => setS(ev.target.value)} className="bg-transparent text-xs text-white outline-none w-28" />
                        <span className="text-slate-500 text-xs">→</span>
                        <input type="date" value={e} onChange={ev => setE(ev.target.value)} className="bg-transparent text-xs text-white outline-none w-28" />
                        <button onClick={() => { onEdit({ start_date: s, end_date: e }); setEditingDates(false); }}
                            className="px-2 py-0.5 bg-indigo-500 text-white rounded text-[10px] font-bold">Apply</button>
                        <button onClick={() => setEditingDates(false)} className="text-slate-500 text-[10px] hover:text-white">✕</button>
                    </div>
                ) : ctx.start_date ? (
                    <button onClick={() => setEditingDates(true)}
                        className="px-2.5 py-1 bg-white/5 border border-white/10 hover:border-indigo-400/40 rounded-full text-[11px] text-slate-300 flex items-center gap-1.5 transition-all">
                        📅 {ctx.start_date} → {ctx.end_date} <span className="text-indigo-400 text-[10px]">edit</span>
                    </button>
                ) : null}
            </div>
            {ctx.summary && <p className="w-full text-[11px] text-slate-400 italic">"{ctx.summary}"</p>}
        </motion.div>
    );
};

const InsightCard = ({ headline, insights, loading }) => (
    <div className="bg-gradient-to-br from-indigo-500/8 to-purple-500/8 border border-indigo-500/20 rounded-2xl p-6">
        <div className="flex items-center gap-2 mb-4">
            <div className="p-1.5 rounded-lg bg-indigo-500/15">
                <Lightbulb size={14} className="text-indigo-400" />
            </div>
            <span className="text-xs font-bold text-indigo-300 uppercase tracking-widest">AI Analysis</span>
            {loading && <RefreshCw size={12} className="text-indigo-400 animate-spin ml-1" />}
        </div>
        {loading && !headline ? (
            <div className="space-y-2">
                {[80, 65, 90, 70].map((w, i) => (
                    <div key={i} className={`h-3 bg-white/5 rounded-full animate-pulse`} style={{ width: `${w}%` }} />
                ))}
            </div>
        ) : (
            <>
                {headline && (
                    <p className="text-base font-bold text-white mb-4 leading-snug">{headline}</p>
                )}
                <ul className="space-y-3">
                    {(insights || []).map((ins, i) => (
                        <motion.li key={i} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }}
                            transition={{ delay: i * 0.08 }}
                            className="flex gap-3 text-sm text-slate-300 leading-relaxed"
                        >
                            <ChevronRight size={14} className="text-indigo-400 mt-0.5 shrink-0" />
                            <span>{ins}</span>
                        </motion.li>
                    ))}
                </ul>
            </>
        )}
    </div>
);

const CustomBarTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null;
    const d = payload[0].payload;
    return (
        <div className="bg-[#1a1a2e] border border-white/10 rounded-xl p-3 shadow-2xl text-xs">
            <p className="font-bold text-white mb-1">{d.player}</p>
            <p className="text-indigo-300">{label(d._metric)}: <span className="font-bold text-white">{fmt(d.value, d._metric)}</span></p>
            <p className="text-slate-500">{d.gp} games</p>
        </div>
    );
};

const CustomScatterTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null;
    const d = payload[0]?.payload;
    if (!d) return null;
    return (
        <div className="bg-[#1a1a2e] border border-white/10 rounded-xl p-3 shadow-2xl text-xs">
            <p className="font-bold text-white mb-1">{d.player}</p>
            <p className="text-indigo-300">{label(d._xKey)}: <span className="font-bold text-white">{fmt(d.x, d._xKey)}</span></p>
            <p className="text-purple-300">{label(d._yKey)}: <span className="font-bold text-white">{fmt(d.y, d._yKey)}</span></p>
            <p className="text-slate-500">{d.gp} games</p>
        </div>
    );
};

// ─── Viz Panels ───────────────────────────────────────────────────────────────

const RankingBarChart = ({ data, primaryMetric }) => {
    // Sort descending, take top 15, then reverse so #1 renders at the TOP in a vertical BarChart
    // (Recharts draws index-0 at the bottom, so we flip to get best-at-top)
    const top = [...data].sort((a, b) => (b[primaryMetric] || 0) - (a[primaryMetric] || 0)).slice(0, 15);
    const chartData = top.map((r, i) => ({
        player: r.player,
        value: r[primaryMetric] || 0,
        gp: r.gp,
        _metric: primaryMetric,
        _rank: i + 1
    })); // best is index 0 → renders at TOP in vertical layout

    return (
        <div>
            <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-4">
                Top 15 — {label(primaryMetric)}
            </p>
            <ResponsiveContainer width="100%" height={420}>
                <BarChart data={chartData} layout="vertical" margin={{ left: 8, right: 48, top: 0, bottom: 0 }}>
                    <XAxis type="number" tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
                    <YAxis type="category" dataKey="player" width={140}
                        tick={{ fill: '#cbd5e1', fontSize: 11, fontWeight: 600 }}
                        axisLine={false} tickLine={false} />
                    <Tooltip content={<CustomBarTooltip />} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
                    <Bar dataKey="value" radius={[0, 6, 6, 0]} maxBarSize={22}>
                        {chartData.map((_, i) => (
                            <Cell key={i} fill={BAR_GRADIENT[i % BAR_GRADIENT.length]} />
                        ))}
                    </Bar>
                </BarChart>
            </ResponsiveContainer>
        </div>
    );
};

const EfficiencyScatter = ({ data, primaryMetric, metrics }) => {
    const secondaryMetric = SCATTER_PAIR[primaryMetric]
        || metrics.find(m => m !== primaryMetric)
        || 'gp';

    const chartData = data
        .filter(r => r[primaryMetric] > 0 && r[secondaryMetric] !== undefined)
        .map(r => ({
            x: r[primaryMetric] || 0,
            y: r[secondaryMetric] || 0,
            z: Math.min(r.gp || 10, 300),
            player: r.player,
            gp: r.gp,
            _xKey: primaryMetric,
            _yKey: secondaryMetric,
        }));

    const top5Names = new Set(
        [...data].sort((a, b) => (b[primaryMetric] || 0) - (a[primaryMetric] || 0))
            .slice(0, 5).map(r => r.player)
    );

    return (
        <div>
            <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-1">
                {label(primaryMetric)} vs {label(secondaryMetric)}
            </p>
            <p className="text-[10px] text-slate-600 mb-4">Bubble size = games played · Top 5 highlighted</p>
            <ResponsiveContainer width="100%" height={380}>
                <ScatterChart margin={{ top: 10, right: 20, bottom: 20, left: 10 }}>
                    <CartesianGrid stroke="rgba(255,255,255,0.04)" strokeDasharray="3 3" />
                    <XAxis type="number" dataKey="x" name={label(primaryMetric)}
                        tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false}
                        domain={[dataMin => Math.floor(dataMin * 0.95 * 10) / 10, dataMax => Math.ceil(dataMax * 1.05 * 10) / 10]}
                        label={{ value: label(primaryMetric), position: 'insideBottom', offset: -10, fill: '#64748b', fontSize: 10 }} />
                    <YAxis type="number" dataKey="y" name={label(secondaryMetric)}
                        tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false}
                        domain={[dataMin => Math.floor(dataMin * 0.95 * 100) / 100, dataMax => Math.ceil(dataMax * 1.05 * 100) / 100]}
                        label={{ value: label(secondaryMetric), angle: -90, position: 'insideLeft', fill: '#64748b', fontSize: 10 }} />
                    <ZAxis type="number" dataKey="z" range={[30, 200]} />
                    <Tooltip content={<CustomScatterTooltip />} />
                    <Scatter data={chartData}>
                        {chartData.map((entry, i) => (
                            <Cell key={i}
                                fill={top5Names.has(entry.player) ? '#818cf8' : 'rgba(148,163,184,0.25)'}
                                stroke={top5Names.has(entry.player) ? '#c7d2fe' : 'none'}
                                strokeWidth={2}
                            />
                        ))}
                    </Scatter>
                </ScatterChart>
            </ResponsiveContainer>
            {/* Top 5 legend */}
            <div className="flex flex-wrap gap-3 mt-3 justify-center">
                {[...data].sort((a, b) => (b[primaryMetric] || 0) - (a[primaryMetric] || 0)).slice(0, 5).map((r, i) => (
                    <div key={r.player} className="flex items-center gap-1.5 text-[10px]">
                        <div className="w-2 h-2 rounded-full bg-indigo-400" />
                        <span className="text-slate-300 font-semibold">{r.player}</span>
                    </div>
                ))}
            </div>
        </div>
    );
};

const DistributionChart = ({ data, primaryMetric }) => {
    const vals = data.map(r => r[primaryMetric] || 0).filter(v => v > 0).sort((a, b) => a - b);
    if (vals.length < 5) return <p className="text-slate-500 text-xs text-center py-8">Not enough data for distribution.</p>;

    // Build histogram bins
    const min = vals[0];
    const max = vals[vals.length - 1];
    const numBins = 20;
    const binSize = (max - min) / numBins || 1;
    const bins = Array.from({ length: numBins }, (_, i) => ({
        x: min + i * binSize,
        count: 0,
        label: (min + i * binSize).toFixed(2)
    }));
    vals.forEach(v => {
        const idx = Math.min(Math.floor((v - min) / binSize), numBins - 1);
        bins[idx].count++;
    });

    // Top 5 player positions
    const top5 = [...data].sort((a, b) => (b[primaryMetric] || 0) - (a[primaryMetric] || 0)).slice(0, 5);
    const p90 = vals[Math.floor(vals.length * 0.9)];
    const avg = vals.reduce((s, v) => s + v, 0) / vals.length;

    return (
        <div>
            <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-1">
                Distribution — {label(primaryMetric)} across all {data.length} players
            </p>
            <p className="text-[10px] text-slate-600 mb-4">Avg: {fmt(avg, primaryMetric)} · 90th pct: {fmt(p90, primaryMetric)}</p>
            <ResponsiveContainer width="100%" height={240}>
                <AreaChart data={bins} margin={{ top: 10, right: 20, bottom: 0, left: 10 }}>
                    <defs>
                        <linearGradient id="distGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#818cf8" stopOpacity={0.4} />
                            <stop offset="95%" stopColor="#818cf8" stopOpacity={0.02} />
                        </linearGradient>
                    </defs>
                    <XAxis dataKey="label" tick={{ fill: '#475569', fontSize: 9 }} axisLine={false} tickLine={false}
                        interval={Math.floor(numBins / 5)} />
                    <YAxis tick={{ fill: '#475569', fontSize: 9 }} axisLine={false} tickLine={false} />
                    <Area type="monotone" dataKey="count" stroke="#818cf8" strokeWidth={2} fill="url(#distGrad)" />
                    <ReferenceLine x={bins[Math.min(Math.floor((avg - min) / binSize), numBins - 1)]?.label}
                        stroke="#94a3b8" strokeDasharray="4 4"
                        label={{ value: 'Avg', position: 'top', fill: '#94a3b8', fontSize: 9 }} />
                </AreaChart>
            </ResponsiveContainer>

            {/* Top players callout strip */}
            <div className="mt-4 grid grid-cols-5 gap-2">
                {top5.map((r, i) => (
                    <div key={r.player} className="bg-white/3 border border-white/5 rounded-xl p-3 text-center">
                        <div className="text-[9px] text-slate-500 uppercase tracking-widest mb-1">#{i + 1}</div>
                        <div className="text-[11px] font-bold text-white leading-tight mb-1">{r.player.split(' ').slice(-1)[0]}</div>
                        <div className="text-sm font-bold text-indigo-400">{fmt(r[primaryMetric], primaryMetric)}</div>
                        <div className="text-[9px] text-slate-600 mt-0.5">{r.gp}G</div>
                    </div>
                ))}
            </div>
        </div>
    );
};

const RankingTable = ({ data, metrics }) => {
    const [sortKey, setSortKey] = useState(metrics[0] || 'gp');
    const [asc, setAsc] = useState(false);
    const sorted = [...data].sort((a, b) => asc ? (a[sortKey] || 0) - (b[sortKey] || 0) : (b[sortKey] || 0) - (a[sortKey] || 0));
    const maxVal = Math.max(...sorted.map(r => r[sortKey] || 0), 0.001);

    return (
        <div className="overflow-auto">
            <table className="w-full text-xs">
                <thead>
                    <tr className="border-b border-white/5">
                        <th className="text-left py-3 px-3 text-[10px] font-bold text-slate-500 uppercase tracking-widest w-8">#</th>
                        <th className="text-left py-3 px-3 text-[10px] font-bold text-slate-500 uppercase tracking-widest">Player</th>
                        <th className="py-3 px-3 text-[10px] font-bold text-slate-500 uppercase tracking-widest text-right">GP</th>
                        {metrics.slice(0, 6).map(m => (
                            <th key={m} onClick={() => sortKey === m ? setAsc(!asc) : (setSortKey(m), setAsc(false))}
                                className={`py-3 px-3 text-[10px] font-bold uppercase tracking-widest text-right cursor-pointer transition-colors whitespace-nowrap ${sortKey === m ? 'text-indigo-400' : 'text-slate-500 hover:text-slate-300'}`}>
                                {label(m)} {sortKey === m ? (asc ? '↑' : '↓') : ''}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {sorted.slice(0, 25).map((row, i) => (
                        <motion.tr key={row.player}
                            initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }}
                            transition={{ delay: i * 0.02 }}
                            className="border-b border-white/4 hover:bg-white/2 transition-colors"
                        >
                            <td className="py-2.5 px-3 text-slate-600 font-bold">{i + 1}</td>
                            <td className="py-2.5 px-3">
                                <div className="font-bold text-white text-[11px] leading-none mb-1">{row.player}</div>
                                <div className="h-0.5 rounded-full bg-gradient-to-r from-indigo-500 to-purple-500"
                                    style={{ width: `${((row[sortKey] || 0) / maxVal) * 80}px`, maxWidth: '80px' }} />
                            </td>
                            <td className="py-2.5 px-3 text-right text-slate-400">{row.gp}</td>
                            {metrics.slice(0, 6).map(m => (
                                <td key={m} className={`py-2.5 px-3 text-right font-semibold tabular-nums ${sortKey === m ? 'text-white' : 'text-slate-300'}`}>
                                    {fmt(row[m], m)}
                                </td>
                            ))}
                        </motion.tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
};

const SimilarityResults = ({ similarity, playersData, metrics }) => {
    if (!similarity?.length) return null;
    const playerMap = Object.fromEntries((playersData || []).map(p => [p.player, p]));
    const pair = similarity[0];

    return (
        <div className="space-y-6">
            <div className="space-y-3">
                <h3 className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Similarity Scores (Cosine)</h3>
                {similarity.slice(0, 8).map((s, i) => {
                    const color = s.similarity_score >= 80 ? '#22c55e' : s.similarity_score >= 60 ? '#f59e0b' : '#ef4444';
                    return (
                        <motion.div key={`${s.player_a}-${s.player_b}`}
                            initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
                            transition={{ delay: i * 0.05 }}
                            className="flex items-center gap-4 bg-white/3 border border-white/5 rounded-xl p-3"
                        >
                            <span className="text-xs font-bold text-white w-48 shrink-0">{s.player_a} <span className="text-slate-500 font-normal">vs</span> {s.player_b}</span>
                            <div className="flex-1 h-2 bg-white/5 rounded-full overflow-hidden">
                                <motion.div initial={{ width: 0 }} animate={{ width: `${s.similarity_score}%` }}
                                    transition={{ duration: 0.8, delay: i * 0.05 }}
                                    style={{ background: color }} className="h-full rounded-full" />
                            </div>
                            <span className="text-sm font-bold tabular-nums w-12 text-right" style={{ color }}>{s.similarity_score}%</span>
                        </motion.div>
                    );
                })}
            </div>

            {/* Head to head */}
            {pair && (
                <div className="bg-white/2 border border-white/5 rounded-2xl overflow-hidden">
                    <div className="flex border-b border-white/5 text-xs">
                        <div className="flex-1 text-center py-3 font-bold text-indigo-300">{pair.player_a}</div>
                        <div className="px-4 py-3 text-slate-600 text-[10px] uppercase tracking-widest flex items-center">stat</div>
                        <div className="flex-1 text-center py-3 font-bold text-purple-300">{pair.player_b}</div>
                    </div>
                    {metrics.slice(0, 8).map(m => {
                        const pA = playerMap[pair.player_a];
                        const pB = playerMap[pair.player_b];
                        if (!pA || !pB) return null;
                        const vA = pA[m] || 0; const vB = pB[m] || 0;
                        const max = Math.max(vA, vB, 0.001);
                        return (
                            <div key={m} className="px-4 py-3 border-b border-white/5 last:border-0 flex items-center gap-3">
                                <span className={`w-16 text-right text-xs font-bold tabular-nums ${vA >= vB ? 'text-indigo-300' : 'text-slate-500'}`}>{fmt(vA, m)}</span>
                                <div className="flex-1 flex items-center gap-1">
                                    <div className="flex-1 h-1.5 bg-white/5 rounded-full flex justify-end overflow-hidden">
                                        <div className="h-full bg-indigo-500 rounded-full transition-all" style={{ width: `${(vA / max) * 100}%` }} />
                                    </div>
                                    <span className="text-[9px] text-slate-600 uppercase tracking-wider px-1 w-20 text-center">{label(m)}</span>
                                    <div className="flex-1 h-1.5 bg-white/5 rounded-full overflow-hidden">
                                        <div className="h-full bg-purple-500 rounded-full transition-all" style={{ width: `${(vB / max) * 100}%` }} />
                                    </div>
                                </div>
                                <span className={`w-16 text-xs font-bold tabular-nums ${vB >= vA ? 'text-purple-300' : 'text-slate-500'}`}>{fmt(vB, m)}</span>
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
};

// ─── Shared stat label helpers for dispatch panel ────────────────────────────

const DISPATCH_CLEAN_LABEL = (stat) => {
    if (!stat) return '';
    const upper = stat.toUpperCase().replace('_PG', '').replace('_PER_36', '');
    const mapping = {
        'PTS': 'POINTS', 'AST': 'ASSISTS', 'TRB': 'REBOUNDS', 'STL': 'STEALS',
        'BLK': 'BLOCKS', 'TOV': 'TURNOVERS', 'PF': 'FOULS', 'MP': 'MINUTES',
        'GMSC': 'GAME SCORE', 'PLUS_MINUS': '+/-', 'TS_PCT': 'TRUE SHOOTING %',
        'USG_PCT': 'USAGE %', 'FG_PCT': 'FG %', 'FG3_PCT': '3P %', 'FT_PCT': 'FT %',
        'AST_PCT': 'ASSIST %', 'TRB_PCT': 'REBOUND %', 'STL_PCT': 'STEAL %',
        'BLK_PCT': 'BLOCK %', 'TOV_PCT': 'TURNOVER %', 'EFG_PCT': 'EFG %',
        'DARKO_LITE': 'DARKO', 'AST_TO_TOV': 'ASSIST TO TOV RATIO', 'STOCKS': 'STOCKS',
        'NET_RTG': 'NET RATING', 'PTS_PER_SHOT': 'PTS/SHOT', 'FT_RATE': 'FT RATE',
        'FG3A_RATE': '3PT RATE', 'FLOOR_PCT': 'FLOOR %', 'WIN_PCT': 'WIN %',
        'IMPACT_SHARE': 'IMPACT SHARE', 'FG3M': '3PM', 'FG3A': '3PA', 'ALL_STAT': 'ALL STAT',
        'MISSED_SHOTS': 'MISSED SHOTS', 'WINS': 'WINS'
    };
    return mapping[upper] || upper.replace(/_PCT/g, ' %').replace(/_/g, ' ');
};

const getCurrentStatsForMode = (mode) => {
    const suffix = mode === 'per_game' ? '_pg' : mode === 'per_36' ? '_per_36' : '';
    const counting = COUNTING_STATS.map(s => `${s}${suffix}`);
    return [...counting, ...RATE_STATS];
};

const applyPresetForMode = (presetStats, mode) => {
    const suffix = mode === 'per_game' ? '_pg' : mode === 'per_36' ? '_per_36' : '';
    return presetStats.map(stat => {
        if (COUNTING_STATS.includes(stat)) return `${stat}${suffix}`;
        return stat;
    });
};

// ─── Analysis Results (full viz suite reused from App.jsx) ────────────────────

const DispatchAnalysisResults = ({ analysisData, statDefinitions, aggregationMode }) => {
    const [selectedPlayers, setSelectedPlayers] = useState([]);
    const [selectedRadarStats, setSelectedRadarStats] = useState([]);
    const [showStatEditor, setShowStatEditor] = useState(false);
    const [activeBarChartTab, setActiveBarChartTab] = useState(null);
    const [resultTab, setResultTab] = useState('scatter');
    const [profileVizMode, setProfileVizMode] = useState('radial');
    const [pcaZoomState, setPcaZoomState] = useState(null);
    const [pinnedTooltipStats, setPinnedTooltipStats] = useState(['pts', 'trb']);

    useEffect(() => {
        if (analysisData?.loadings?.length > 0) {
            setSelectedRadarStats(analysisData.loadings.slice(0, 5).map(l => l.feature));
            setActiveBarChartTab(analysisData.loadings[0].feature);
        }
    }, [analysisData]);

    const availableStats = analysisData?.available_stats || getCurrentStatsForMode(aggregationMode);

    const cleanLabel = DISPATCH_CLEAN_LABEL;

    const handlePlayerSelect = (player) => {
        if (!player) { setSelectedPlayers([]); return; }
        setSelectedPlayers(prev => {
            const exists = prev.find(p => p.player === player.player);
            return exists ? prev.filter(p => p.player !== player.player) : [...prev, player];
        });
    };

    const toggleRadarStat = (stat) => {
        setSelectedRadarStats(prev => {
            if (prev.includes(stat)) {
                if (prev.length <= 3) return prev;
                return prev.filter(s => s !== stat);
            }
            return [...prev, stat];
        });
    };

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
                            ? 'bg-indigo-500 text-white shadow-lg shadow-indigo-500/25'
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
                        <motion.div key="scatter" initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.98 }}
                            className="h-[750px] bg-[#0f0f14] border border-white/5 rounded-3xl overflow-hidden flex flex-col"
                        >
                            <div className="px-8 py-5 border-b border-white/5 flex justify-between items-center bg-white/[0.02]">
                                <div>
                                    <h3 className="text-xs font-bold text-white uppercase tracking-wider">Archetype Clustering</h3>
                                    <p className="text-[10px] text-slate-500 font-medium uppercase tracking-widest mt-0.5">PCA Latent Space Analysis</p>
                                </div>
                                <div className="flex items-center gap-4">
                                    <div className="relative group">
                                        <button className="px-3 py-1.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[9px] text-amber-400 font-bold uppercase tracking-widest hover:bg-amber-500/20 transition-all flex items-center gap-2">
                                            📌 Pin Stats ({pinnedTooltipStats.length})
                                        </button>
                                        <div className="absolute right-0 top-full mt-2 w-72 bg-[#1a1a1e] border border-white/10 rounded-xl shadow-2xl hidden group-hover:block z-50 p-3">
                                            <div className="text-[9px] font-bold text-slate-500 uppercase tracking-widest mb-2">Always Show in Tooltips</div>
                                            <div className="flex flex-wrap gap-1.5 max-h-48 overflow-y-auto">
                                                {availableStats.map(stat => {
                                                    const baseKey = stat.replace('_pg', '').replace('_per_36', '');
                                                    const isPinned = pinnedTooltipStats.includes(baseKey);
                                                    return (
                                                        <button key={stat} onClick={() => {
                                                            if (isPinned) setPinnedTooltipStats(pinnedTooltipStats.filter(s => s !== baseKey));
                                                            else setPinnedTooltipStats([...pinnedTooltipStats, baseKey]);
                                                        }}
                                                            className={`px-2.5 py-1 rounded-lg text-[9px] font-bold uppercase tracking-tight transition-all ${isPinned ? 'bg-amber-500 text-black shadow-lg shadow-amber-500/20' : 'bg-white/5 text-slate-500 hover:bg-white/10 hover:text-slate-300'
                                                                }`}
                                                        >
                                                            {cleanLabel(stat)}
                                                        </button>
                                                    );
                                                })}
                                            </div>
                                            {pinnedTooltipStats.length > 0 && (
                                                <button onClick={() => setPinnedTooltipStats([])} className="mt-2 text-[9px] text-slate-500 hover:text-white uppercase font-bold transition-colors">Clear All Pins</button>
                                            )}
                                        </div>
                                    </div>
                                    <div className="px-3 py-1 rounded-full bg-indigo-500/10 border border-indigo-500/20 text-[9px] text-indigo-400 font-bold uppercase tracking-widest">
                                        {analysisData.players?.length} Players Analyzed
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
                        <motion.div key="profile" initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.98 }}
                            className="grid grid-cols-12 gap-6 h-[750px]"
                        >
                            <div className="col-span-12 lg:col-span-8 bg-[#0f0f14] border border-white/5 rounded-3xl overflow-hidden flex flex-col">
                                <div className="px-8 py-5 border-b border-white/5 flex justify-between items-center bg-white/[0.02]">
                                    <div className="flex items-center gap-6">
                                        <h3 className="text-xs font-bold text-white uppercase tracking-wider">Statistical Fingerprint</h3>
                                        <div className="flex gap-1 p-1 bg-black/20 rounded-xl border border-white/5">
                                            {[{ id: 'radial', icon: <Activity size={12} />, label: 'Radial' }, { id: 'heatmap', icon: <LayoutGrid size={12} />, label: 'Heatmap' }].map(mode => (
                                                <button key={mode.id} onClick={() => setProfileVizMode(mode.id)}
                                                    className={`px-3 py-1.5 rounded-lg text-[9px] font-bold uppercase tracking-tight flex items-center gap-2 transition-all ${profileVizMode === mode.id ? 'bg-indigo-500 text-white shadow-lg shadow-indigo-500/20' : 'text-slate-500 hover:text-slate-300'
                                                        }`}
                                                >{mode.icon} {mode.label}</button>
                                            ))}
                                        </div>
                                    </div>
                                    <div className="flex gap-2">
                                        <button onClick={() => setShowStatEditor(!showStatEditor)} className="p-2 rounded-lg hover:bg-white/10 text-slate-400 hover:text-white transition-all"><Settings size={18} /></button>
                                        <button onClick={() => setSelectedPlayers([])} className="p-2 rounded-lg hover:bg-rose-500/10 text-slate-400 hover:text-rose-400 transition-all"><Trash2 size={18} /></button>
                                    </div>
                                </div>
                                <div className="flex-1 p-8 relative flex items-center justify-center">
                                    {selectedPlayers.length > 0 ? (
                                        <div className="w-full h-full max-w-2xl max-h-2xl relative">
                                            {profileVizMode === 'radial' ? (
                                                <RadarStats players={selectedPlayers} selectedStats={selectedRadarStats} allPlayersData={analysisData.players} />
                                            ) : (
                                                <HeatmapStats players={selectedPlayers} selectedStats={selectedRadarStats} allPlayersData={analysisData.players} />
                                            )}
                                            <AnimatePresence>
                                                {showStatEditor && (
                                                    <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.95 }}
                                                        className="absolute inset-0 bg-[#0f0f12]/95 backdrop-blur-xl border border-white/20 rounded-2xl p-8 z-30 shadow-2xl flex flex-col"
                                                    >
                                                        <div className="flex justify-between items-center mb-8">
                                                            <div>
                                                                <h4 className="text-xs font-bold text-white uppercase tracking-wider mb-1">Radar Attributes</h4>
                                                                <p className="text-xs text-slate-500 tracking-tight">Enable/disable features for profile comparison</p>
                                                            </div>
                                                            <button onClick={() => setShowStatEditor(false)} className="p-2 hover:bg-white/10 rounded-lg transition-all text-slate-400 hover:text-white"><X size={20} /></button>
                                                        </div>
                                                        <div className="grid grid-cols-3 gap-3 overflow-y-auto pr-2 flex-1">
                                                            {(analysisData.loadings || []).map(l => (
                                                                <button key={l.feature} onClick={() => toggleRadarStat(l.feature)}
                                                                    className={`px-4 py-3 rounded-xl text-[10px] font-bold text-left flex items-center justify-between transition-all border ${selectedRadarStats.includes(l.feature) ? 'bg-indigo-500/20 border-indigo-500/50 text-white' : 'bg-white/5 border-white/5 text-slate-500 hover:border-white/10'
                                                                        }`}
                                                                >
                                                                    {cleanLabel(l.feature)}
                                                                    {selectedRadarStats.includes(l.feature) && <Check size={14} className="text-indigo-400" />}
                                                                </button>
                                                            ))}
                                                        </div>
                                                        <div className="mt-8 pt-6 border-t border-white/10 flex justify-between items-center">
                                                            <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">{selectedRadarStats.length} Attributes Active</p>
                                                            <button onClick={() => setSelectedRadarStats(analysisData.loadings.slice(0, 5).map(l => l.feature))} className="text-[10px] font-bold text-indigo-400 hover:text-indigo-300 uppercase tracking-widest">Reset Defaults</button>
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
                            <div className="col-span-12 lg:col-span-4 bg-[#0f0f14] border border-white/5 rounded-3xl overflow-hidden flex flex-col">
                                <div className="px-8 py-5 border-b border-white/5 bg-white/[0.02]">
                                    <h3 className="text-xs font-bold text-white uppercase tracking-wider">Active Group</h3>
                                </div>
                                <div className="flex-1 p-6 overflow-y-auto space-y-3">
                                    {selectedPlayers.map((player, index) => {
                                        const colors = ['#38bdf8', '#818cf8', '#f472b6', '#fbbf24', '#34d399'];
                                        const color = colors[index % colors.length];
                                        return (
                                            <div key={player.player} className="group flex items-center gap-4 p-4 rounded-2xl bg-white/[0.03] border border-white/5 hover:border-white/10 transition-all">
                                                <div className="w-1.5 h-10 rounded-full" style={{ backgroundColor: color }} />
                                                <div className="flex-1">
                                                    <div className="font-bold text-white text-sm">{player.player}</div>
                                                    <div className="text-[10px] text-slate-500 font-bold uppercase tracking-widest">{player.team}</div>
                                                </div>
                                                <button onClick={() => setSelectedPlayers(selectedPlayers.filter(p => p.player !== player.player))} className="opacity-0 group-hover:opacity-100 p-2 text-slate-500 hover:text-white transition-all">
                                                    <Trash2 size={16} />
                                                </button>
                                            </div>
                                        );
                                    })}
                                    <div className="relative mt-2">
                                        <PlayerAdder allPlayers={analysisData.players} selectedPlayers={selectedPlayers} onAdd={(p) => setSelectedPlayers([...selectedPlayers, p])} />
                                    </div>
                                    {selectedPlayers.length === 0 && (
                                        <p className="text-center text-slate-600 text-[10px] uppercase font-bold tracking-widest mt-10">Selection will appear here</p>
                                    )}
                                </div>
                            </div>
                        </motion.div>
                    )}

                    {resultTab === 'distribution' && (
                        <motion.div key="distribution" initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.98 }}
                            className="h-[750px] bg-[#0f0f14] border border-white/5 rounded-3xl overflow-hidden flex flex-col"
                        >
                            <div className="px-8 py-5 border-b border-white/5 flex justify-between items-center bg-white/[0.02]">
                                <h3 className="text-xs font-bold text-white uppercase tracking-wider">Attribute Distribution</h3>
                                <div className="text-[10px] text-slate-500 font-bold uppercase tracking-widest flex items-center gap-2">
                                    <TrendingUp size={12} /> Model Importance Ranking
                                </div>
                            </div>
                            <div className="flex overflow-x-auto border-b border-white/10 bg-white/[0.01] px-4">
                                {(analysisData.loadings || []).map(loading => (
                                    <button key={loading.feature} onClick={() => setActiveBarChartTab(loading.feature)}
                                        className={`px-5 py-4 text-[10px] font-bold uppercase tracking-widest whitespace-nowrap transition-all border-b-2 ${activeBarChartTab === loading.feature ? 'border-indigo-500 text-white bg-white/5' : 'border-transparent text-slate-500 hover:text-slate-300'
                                            }`}
                                    >
                                        {cleanLabel(loading.feature)}
                                    </button>
                                ))}
                            </div>
                            <div className="flex-1 p-8">
                                <BarChart data={analysisData.players} stat={activeBarChartTab} selectedPlayers={selectedPlayers} />
                            </div>
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>
        </div>
    );
};

// ─── Analysis Dispatch Panel ──────────────────────────────────────────────────

const AnalysisDispatchPanel = ({ dispatch, onNewQuery }) => {
    const { dispatch_mode, dispatch_params, interpreted_context } = dispatch;
    const params = dispatch_params || {};

    // Shared state
    const [selectedStats, setSelectedStats] = useState(params.suggested_stats || []);
    const [aggregationMode, setAggregationMode] = useState(params.aggregation_mode || (dispatch_mode === 'single_game' ? 'totals' : 'per_game'));
    const [minMinutesPct, setMinMinutesPct] = useState(params.min_minutes_pct ?? 100);
    const [loading, setLoading] = useState(false);
    const [analysisData, setAnalysisData] = useState(null);
    const [error, setError] = useState(null);
    const [statDefinitions, setStatDefinitions] = useState({});

    // Single game state
    const [date, setDate] = useState(params.game_date || '');
    const [games, setGames] = useState([]);
    const [selectedGameId, setSelectedGameId] = useState('');
    const [gamesLoading, setGamesLoading] = useState(false);

    // Date range state
    const [startDate, setStartDate] = useState(params.start_date || '');
    const [endDate, setEndDate] = useState(params.end_date || '');

    const isGame = dispatch_mode === 'single_game';
    const autoSubmittedRef = useRef(false);

    // Fetch stat definitions
    useEffect(() => {
        axios.get('/api/stat-definitions').then(r => setStatDefinitions(r.data)).catch(() => { });
    }, []);

    // For single_game: fetch games when date changes
    useEffect(() => {
        if (!isGame || !date) return;
        setGamesLoading(true);
        setSelectedGameId('');
        axios.get(`/api/games?date=${date}`)
            .then(r => {
                setGames(r.data);
                // Auto-select: try to match team names
                const teamA = (params.team_a || '').toLowerCase();
                const teamB = (params.team_b || '').toLowerCase();
                let matched = null;
                if (teamA || teamB) {
                    matched = r.data.find(g => {
                        const gStr = JSON.stringify(g).toLowerCase();
                        return (!teamA || gStr.includes(teamA)) && (!teamB || gStr.includes(teamB));
                    }) || r.data[0];
                } else {
                    matched = r.data[0];
                }
                if (matched) setSelectedGameId(matched.game_id);
            })
            .catch(() => setGames([]))
            .finally(() => setGamesLoading(false));
    }, [date, isGame]);

    // Auto-submit once the game is selected
    useEffect(() => {
        if (isGame && selectedGameId && !autoSubmittedRef.current && !analysisData) {
            autoSubmittedRef.current = true;
            handleSubmit();
        }
    }, [selectedGameId]);

    // For date range: auto-submit immediately
    useEffect(() => {
        if (!isGame && startDate && endDate && !autoSubmittedRef.current) {
            autoSubmittedRef.current = true;
            handleSubmit();
        }
    }, [startDate, endDate, isGame]);

    const statsForMode = getCurrentStatsForMode(aggregationMode);

    const toggleStat = (stat) => {
        setSelectedStats(prev =>
            prev.includes(stat) ? (prev.length <= 2 ? prev : prev.filter(s => s !== stat)) : [...prev, stat]
        );
    };

    const applyPreset = (presetName) => {
        const base = STAT_PRESETS[presetName] || [];
        setSelectedStats(applyPresetForMode(base, aggregationMode));
    };

    const handleSubmit = async () => {
        if (isGame && !selectedGameId) return;
        if (!isGame && (!startDate || !endDate)) return;
        setLoading(true);
        setError(null);
        setAnalysisData(null);
        try {
            const statsParam = selectedStats.join(',');
            let res;
            if (isGame) {
                res = await axios.get(`/api/analyze?game_id=${selectedGameId}&stats=${statsParam}&min_minutes_pct=${minMinutesPct}`);
            } else {
                res = await axios.get('/api/analyze', { params: { start_date: startDate, end_date: endDate, min_minutes_pct: minMinutesPct, stats: statsParam } });
            }
            if (res.data.error) {
                setError(res.data.error);
            } else {
                setAnalysisData(res.data);
            }
        } catch (e) {
            setError(e?.response?.data?.detail || 'Analysis failed. Please try again.');
        } finally {
            setLoading(false);
        }
    };

    const selectedGame = games.find(g => g.game_id === selectedGameId);
    const summary = interpreted_context?.summary || '';

    return (
        <div className="space-y-6">
            {/* AI Intent Banner */}
            <motion.div initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}
                className="flex items-start gap-4 p-4 rounded-2xl bg-indigo-500/8 border border-indigo-500/20"
            >
                <div className="p-2 rounded-xl bg-indigo-500/15 border border-indigo-500/20 shrink-0">
                    <Sparkles size={16} className="text-indigo-400" />
                </div>
                <div className="flex-1">
                    <p className="text-xs font-bold text-indigo-300 mb-0.5">
                        {isGame ? '🏀 Single Game Analysis Detected' : '📅 Date Range Analysis Detected'}
                    </p>
                    <p className="text-[11px] text-slate-400 leading-relaxed">
                        {summary || (isGame
                            ? `Game on ${params.game_date}${params.team_a ? ` — ${params.team_a} vs ${params.team_b}` : ''}`
                            : `Date range: ${params.start_date} → ${params.end_date}`
                        )}
                    </p>
                    <p className="text-[10px] text-slate-600 mt-1">Stats pre-selected below · Adjust and re-run anytime</p>
                </div>
            </motion.div>

            {/* Configuration Form */}
            <div className="bg-[#0f0f14] border border-white/5 rounded-2xl p-6 space-y-5">
                {/* Game Picker (single_game) */}
                {isGame && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                        <div className="space-y-2">
                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Date</label>
                            <input type="date" value={date} onChange={e => { setDate(e.target.value); autoSubmittedRef.current = false; }}
                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-indigo-500/50 transition-all text-white text-xs font-medium"
                            />
                        </div>
                        <div className="space-y-2">
                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">
                                Game {gamesLoading ? <span className="text-indigo-400">Loading...</span> : ''}
                            </label>
                            <select value={selectedGameId} onChange={e => { setSelectedGameId(e.target.value); autoSubmittedRef.current = false; }}
                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-indigo-500/50 transition-all text-white text-xs font-medium"
                            >
                                <option value="">Choose a game...</option>
                                {games.map(g => (
                                    <option key={g.game_id} value={g.game_id}>
                                        {new Date(g.date).toLocaleDateString()} — {g.visitor_team} {g.visitor_score}-{g.home_score} {g.home_team}
                                    </option>
                                ))}
                            </select>
                        </div>
                    </div>
                )}

                {/* Date Range Picker */}
                {!isGame && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                        <div className="space-y-2">
                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Start Date</label>
                            <input type="date" value={startDate} onChange={e => setStartDate(e.target.value)}
                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-indigo-500/50 transition-all text-white text-xs font-medium"
                            />
                        </div>
                        <div className="space-y-2">
                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">End Date</label>
                            <input type="date" value={endDate} onChange={e => setEndDate(e.target.value)}
                                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 outline-none focus:border-indigo-500/50 transition-all text-white text-xs font-medium"
                            />
                        </div>
                    </div>
                )}

                {/* Controls row: Aggregation + Stats + Minutes */}
                <div className="flex gap-6">
                    {/* Aggregation Mode */}
                    <div className="flex-[0.2] space-y-2">
                        <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Aggregation</label>
                        <select value={aggregationMode} onChange={e => { setAggregationMode(e.target.value); setSelectedStats([]); }}
                            className="w-full bg-white/5 border border-white/10 rounded-xl px-3 py-2.5 outline-none focus:border-indigo-500/50 transition-all text-white text-xs font-medium"
                        >
                            {isGame ? (
                                <>
                                    <option value="totals">Totals</option>
                                    <option value="per_36">Per 36 Min</option>
                                </>
                            ) : (
                                <>
                                    <option value="totals">Totals</option>
                                    <option value="per_game">Per Game</option>
                                    <option value="per_36">Per 36 Min</option>
                                </>
                            )}
                        </select>
                    </div>

                    {/* Stat Selector */}
                    <div className="flex-[0.6] space-y-2">
                        <div className="flex justify-between items-center">
                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Analysis Statistics</label>
                            <div className="flex gap-4">
                                <button onClick={() => setSelectedStats(statsForMode)} className="text-[10px] font-bold text-indigo-400 hover:text-indigo-300 transition-colors uppercase tracking-widest">Select All</button>
                                <button onClick={() => setSelectedStats([])} className="text-[10px] font-bold text-white/20 hover:text-white/40 transition-colors uppercase tracking-widest">Select None</button>
                            </div>
                        </div>
                        {/* Presets */}
                        <div className="flex flex-wrap gap-1.5 pb-2 border-b border-white/5">
                            {Object.entries(STAT_PRESETS).map(([name, stats]) => (
                                <button key={name} onClick={() => applyPreset(name)}
                                    className="px-2 py-1 bg-white/5 hover:bg-indigo-500/20 hover:text-indigo-400 border border-white/10 rounded-lg text-[9px] font-bold uppercase tracking-wider transition-all"
                                >
                                    {name}
                                </button>
                            ))}
                        </div>
                        {/* Stat Pills */}
                        <div className="flex flex-wrap gap-1.5">
                            {statsForMode.map(stat => {
                                const isSelected = selectedStats.includes(stat);
                                const isAiSuggested = params.suggested_stats?.includes(stat) && !isSelected;
                                return (
                                    <button key={stat} onClick={() => toggleStat(stat)}
                                        className={`px-3 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-tight transition-all relative ${isSelected
                                            ? 'bg-red-500 text-white shadow-lg shadow-red-500/20'
                                            : isAiSuggested
                                                ? 'bg-indigo-500/15 text-indigo-400 border border-indigo-500/30 hover:bg-indigo-500/25'
                                                : 'bg-white/5 text-slate-500 hover:bg-white/10 hover:text-slate-300'
                                            }`}
                                    >
                                        {DISPATCH_CLEAN_LABEL(stat)}
                                    </button>
                                );
                            })}
                        </div>
                    </div>

                    {/* Minutes Played */}
                    <div className="flex-[0.2] space-y-2">
                        <label className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Minutes Played</label>
                        <div className="px-1">
                            <input type="range" min="0" max="100" step="5" value={minMinutesPct} onChange={e => setMinMinutesPct(Number(e.target.value))} className="w-full" />
                            <div className="text-[10px] font-bold text-indigo-400 text-center uppercase tracking-widest mt-2">Top {minMinutesPct}%</div>
                        </div>
                    </div>
                </div>

                {/* Submit Button */}
                <button
                    onClick={() => { autoSubmittedRef.current = true; handleSubmit(); }}
                    disabled={loading || (isGame && !selectedGameId) || (!isGame && (!startDate || !endDate))}
                    className="w-full bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed px-8 py-3 rounded-xl text-white font-bold transition-all flex items-center justify-center gap-2 shadow-lg shadow-indigo-500/20 active:scale-[0.99]"
                >
                    {loading ? <><RefreshCw size={15} className="animate-spin" /> Running Analysis...</> : <><Zap size={15} /> Run Analysis</>}
                </button>
            </div>

            {/* Error */}
            {error && (
                <div className="bg-red-500/10 border border-red-500/20 rounded-2xl p-4 flex items-start gap-3">
                    <AlertCircle size={16} className="text-red-400 mt-0.5 shrink-0" />
                    <p className="text-sm text-red-300">{error}</p>
                </div>
            )}

            {/* Results */}
            {loading && (
                <div className="flex items-center justify-center py-20 gap-4">
                    <RefreshCw size={22} className="animate-spin text-indigo-400" />
                    <span className="text-slate-400 text-sm">Crunching the numbers...</span>
                </div>
            )}

            {analysisData && !loading && (
                <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}>
                    <DispatchAnalysisResults analysisData={analysisData} statDefinitions={statDefinitions} aggregationMode={aggregationMode} />
                </motion.div>
            )}
        </div>
    );
};
// ─── Main Component ───────────────────────────────────────────────────────────

const VIZ_TABS = [
    { id: 'insights', label: 'Insights', icon: Lightbulb },
    { id: 'ranking', label: 'Rankings', icon: TrendingUp },
    { id: 'scatter', label: 'Efficiency', icon: Activity },
    { id: 'distribution', label: 'Distribution', icon: BarChart3 },
    { id: 'table', label: 'Full Table', icon: LayoutGrid },
    { id: 'debug', label: 'Debug', icon: Bug },
];

// ─── Debug Panel ─────────────────────────────────────────────────────────────

const DebugPanel = ({ result }) => {
    const plan = result?.plan || {};
    const ctx = result?.interpreted_context || {};
    const data = result?.players_data || [];
    const primary = result?.metrics_used?.[0];

    // Recompute the same stats the backend sends to the LLM so we can verify
    const allVals = data.map(r => r[primary] || 0);
    const nonZero = allVals.filter(v => v > 0);
    const avg = allVals.length ? (allVals.reduce((a, b) => a + b, 0) / allVals.length).toFixed(3) : 'N/A';
    const avgNonZero = nonZero.length ? (nonZero.reduce((a, b) => a + b, 0) / nonZero.length).toFixed(3) : 'N/A';
    const sorted = [...allVals].sort((a, b) => a - b);
    const p90 = sorted.length ? sorted[Math.floor(sorted.length * 0.9)]?.toFixed(3) : 'N/A';
    const pctWithStat = allVals.length ? ((nonZero.length / allVals.length) * 100).toFixed(1) : 0;

    const StatRow = ({ label, value, highlight }) => (
        <div className={`flex justify-between items-center py-2 border-b border-white/5 text-xs ${highlight ? 'text-amber-300' : 'text-slate-300'
            }`}>
            <span className="text-slate-500">{label}</span>
            <span className="font-mono font-bold">{value}</span>
        </div>
    );

    return (
        <div className="space-y-6">
            {/* Stats sanity check */}
            <div>
                <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-3">
                    📊 Computed Stats — <span className="text-amber-400">{primary}</span>
                </p>
                <div className="bg-white/3 border border-white/5 rounded-xl p-4">
                    <StatRow label="Total players in dataset" value={data.length} />
                    <StatRow label="Players with stat > 0" value={`${nonZero.length} (${pctWithStat}%)`} />
                    <StatRow label="Avg across ALL players (incl. 0s)" value={avg} highlight />
                    <StatRow label="Avg across players with stat only" value={avgNonZero} highlight />
                    <StatRow label="90th percentile (all)" value={p90} />
                    <StatRow label="Min" value={sorted[0]?.toFixed(3)} />
                    <StatRow label="Max" value={sorted[sorted.length - 1]?.toFixed(3)} />
                </div>
                <p className="text-[10px] text-slate-600 mt-2 italic">
                    ⚠ The LLM receives the "Avg (incl. 0s)" figure — check this matches the AI's stated league average.
                </p>
            </div>

            {/* AI Interpreted Plan */}
            <div>
                <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-3">🤖 AI Interpreted Plan</p>
                <pre className="bg-[#0a0a10] border border-white/5 rounded-xl p-4 text-[11px] text-emerald-300 font-mono overflow-auto max-h-72 leading-relaxed">
                    {JSON.stringify(plan, null, 2)}
                </pre>
            </div>

            {/* Interpreted Context */}
            <div>
                <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-3">🔍 Interpreted Context (sent to UI)</p>
                <pre className="bg-[#0a0a10] border border-white/5 rounded-xl p-4 text-[11px] text-sky-300 font-mono overflow-auto max-h-48 leading-relaxed">
                    {JSON.stringify(ctx, null, 2)}
                </pre>
            </div>

            {/* Date range */}
            <div>
                <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-3">📅 Date Range &amp; Filters</p>
                <div className="bg-white/3 border border-white/5 rounded-xl p-4">
                    <StatRow label="start_date" value={result?.date_range?.start || 'none'} />
                    <StatRow label="end_date" value={result?.date_range?.end || 'none'} />
                    <StatRow label="analysis_type" value={result?.analysis_type} />
                    <StatRow label="metrics_used" value={(result?.metrics_used || []).join(', ')} />
                    <StatRow label="min_games (plan)" value={plan?.min_games ?? 'LLM default'} />
                    <StatRow label="min_minutes_pct (plan)" value={plan?.min_minutes_pct ?? 50} highlight />
                    <StatRow label="minutes_threshold (applied)" value={result?.filters_applied?.minutes_threshold != null ? `${result.filters_applied.minutes_threshold} min` : '—'} highlight />
                </div>
            </div>
        </div>
    );
};

// ─── Model Selector ───────────────────────────────────────────────────────────

const PROVIDER_META = {
    ollama: { label: 'Local (Ollama)', color: 'text-emerald-400', dot: 'bg-emerald-400', icon: '⚡' },
    gemini: { label: 'Google Gemini', color: 'text-blue-400', dot: 'bg-blue-400', icon: '✦' },
    nvidia: { label: 'NVIDIA NIM', color: 'text-green-400', dot: 'bg-green-400', icon: '◈' },
};

const SPEED_BADGE = {
    fastest: 'bg-emerald-500/20 text-emerald-300',
    fast: 'bg-sky-500/20 text-sky-300',
    medium: 'bg-amber-500/20 text-amber-300',
    slow: 'bg-red-500/20 text-red-300',
    local: 'bg-purple-500/20 text-purple-300',
};

// Static curated cloud model lists — always shown so the selector is always visible
const DEFAULT_PROVIDERS = {
    ollama: { available: false, models: [], error: 'Checking…' },
    gemini: {
        available: false,
        models: [
            { id: 'gemini-flash-latest', label: 'Gemini Flash (latest)', speed: 'fast' },
            { id: 'gemini-2.5-flash', label: 'Gemini 2.5 Flash', speed: 'fast' },
            { id: 'gemini-2.5-pro', label: 'Gemini 2.5 Pro', speed: 'slow' },
            { id: 'gemini-2.0-flash-lite', label: 'Gemini 2.0 Flash Lite', speed: 'fastest' },
            { id: 'gemini-2.0-flash-001', label: 'Gemini 2.0 Flash (001)', speed: 'fast' },
            { id: 'gemini-pro-latest', label: 'Gemini Pro (latest)', speed: 'slow' },
            { id: 'gemini-flash-lite-latest', label: 'Gemini Flash Lite (latest)', speed: 'fastest' },
        ],
    },
    nvidia: {
        available: false,
        models: [
            { id: 'meta/llama-3.3-70b-instruct', label: 'Llama 3.3 70B', speed: 'fast' },
            { id: 'meta/llama-3.1-405b-instruct', label: 'Llama 3.1 405B', speed: 'slow' },
            { id: 'meta/llama-3.1-70b-instruct', label: 'Llama 3.1 70B', speed: 'fast' },
            { id: 'mistralai/mixtral-8x22b-instruct-v0.1', label: 'Mixtral 8x22B', speed: 'medium' },
            { id: 'mistralai/mistral-large', label: 'Mistral Large', speed: 'medium' },
            { id: 'microsoft/phi-3-medium-128k-instruct', label: 'Phi-3 Medium 128k', speed: 'fast' },
            { id: 'nvidia/llama-3.1-nemotron-70b-instruct', label: 'Nemotron 70B', speed: 'fast' },
            { id: 'deepseek-ai/deepseek-r1', label: 'DeepSeek R1 (NVIDIA)', speed: 'slow' },
        ],
    },
};

const ModelSelector = ({ model, backend, onChange }) => {
    const [providers, setProviders] = useState(DEFAULT_PROVIDERS);
    const [saving, setSaving] = useState(false);
    const [open, setOpen] = useState(false);
    const ref = React.useRef(null);

    useEffect(() => {
        // Try unified endpoint first (requires backend restart after update)
        axios.get('/api/ai/models')
            .then(r => {
                if (r.data.providers) setProviders(r.data.providers);
            })
            .catch(() => {
                // Fallback: just fetch Ollama models and merge into defaults
                axios.get('/api/ai/ollama/models')
                    .then(r => {
                        const ollamaModels = (r.data.models || []).map(m => ({ id: m, label: m, speed: 'local' }));
                        setProviders(prev => ({
                            ...prev,
                            ollama: { available: ollamaModels.length > 0, models: ollamaModels }
                        }));
                    })
                    .catch(() => { });
            });
    }, []);

    // Close on outside click
    useEffect(() => {
        if (!open) return;
        const handler = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
        document.addEventListener('mousedown', handler);
        return () => document.removeEventListener('mousedown', handler);
    }, [open]);


    // ── API Key Panel state ───────────────────────────────────────────────
    const [showKeys, setShowKeys] = useState(false);
    const [googleKey, setGoogleKey] = useState('');
    const [nvidiaKey, setNvidiaKey] = useState('');
    const [showGoogleKey, setShowGoogleKey] = useState(false);
    const [showNvidiaKey, setShowNvidiaKey] = useState(false);
    const [keySaving, setKeySaving] = useState(false);
    const [keySaved, setKeySaved] = useState(false);
    const [keyError, setKeyError] = useState('');

    const handleSaveKeys = async () => {
        if (!googleKey && !nvidiaKey) {
            setKeyError('Enter at least one key to save.');
            return;
        }
        setKeySaving(true);
        setKeySaved(false);
        setKeyError('');
        try {
            // Read current settings so we can preserve keys the user didn't type
            const settingsRes = await axios.get('/api/ai/settings');
            const current = settingsRes.data;
            const res = await axios.post('/api/ai/settings', {
                backend: current.backend || 'ollama',
                model: current.model || model,
                // Only overwrite a key if the user typed something; otherwise send sentinel 'KEEP'
                google_api_key: googleKey || '__KEEP__',
                nvidia_api_key: nvidiaKey || '__KEEP__',
            });
            setKeySaved(true);
            setGoogleKey('');
            setNvidiaKey('');
            setTimeout(() => setKeySaved(false), 3000);
            // Re-fetch providers to update the locked/unlocked state
            axios.get('/api/ai/models')
                .then(r => { if (r.data.providers) setProviders(r.data.providers); })
                .catch(() => {
                    // Optimistically mark as available if we just saved a key
                    setProviders(prev => ({
                        ...prev,
                        ...(googleKey ? { gemini: { ...prev.gemini, available: true } } : {}),
                        ...(nvidiaKey ? { nvidia: { ...prev.nvidia, available: true } } : {}),
                    }));
                });
        } catch (e) {
            setKeyError(`Save failed: ${e.response?.data?.detail || e.message}`);
        } finally {
            setKeySaving(false);
        }
    };

    const handleSelect = async (providerId, modelId) => {
        setOpen(false);
        if (modelId === model && providerId === backend) return;
        setSaving(true);
        try {
            // Read existing settings first so we don't wipe saved API keys
            const settingsRes = await axios.get('/api/ai/settings');
            const current = settingsRes.data;
            await axios.post('/api/ai/settings', {
                backend: providerId,
                model: modelId,
                google_api_key: '__KEEP__',
                nvidia_api_key: '__KEEP__',
            });
            onChange(modelId, providerId);
        } catch (e) {
            console.error('Failed to save model', e);
        } finally {
            setSaving(false);
        }
    };

    const currentMeta = PROVIDER_META[backend] || PROVIDER_META.ollama;

    return (
        <div className="relative" ref={ref}>
            <button
                onClick={() => setOpen(o => !o)}
                className="flex items-center gap-2 px-3.5 py-2 rounded-xl bg-white/5 hover:bg-white/8 border border-white/10 hover:border-indigo-500/40 text-xs font-semibold text-slate-300 hover:text-white transition-all"
                title="Select AI model"
            >
                <span className={`text-[11px] ${currentMeta.color} shrink-0`}>{currentMeta.icon}</span>
                <span className="max-w-[160px] truncate">{saving ? 'Saving…' : (model || 'Select model')}</span>
                <span className={`text-[9px] text-slate-600 transition-transform duration-200 ${open ? 'rotate-180' : ''}`}>▾</span>
            </button>

            {open && (
                <div
                    className="absolute top-full mt-2 left-1/2 -translate-x-1/2 w-72 bg-[#13131a] border border-white/10 rounded-2xl shadow-2xl overflow-hidden z-[100]"
                    style={{ backdropFilter: 'blur(20px)' }}
                >
                    <div className="px-4 pt-3 pb-2 border-b border-white/5">
                        <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Select Model</p>
                    </div>
                    <div className="max-h-80 overflow-y-auto">
                        {Object.entries(PROVIDER_META).map(([providerId, meta]) => {
                            const pData = providers[providerId];
                            if (!pData) return null;
                            const { models = [], available } = pData;

                            return (
                                <div key={providerId}>
                                    {/* Provider header */}
                                    <div className="flex items-center gap-2 px-4 py-2 border-b border-white/4 bg-white/2">
                                        <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${available ? meta.dot : 'bg-slate-700'}`} />
                                        <span className={`text-[10px] font-bold uppercase tracking-widest ${available ? meta.color : 'text-slate-600'}`}>
                                            {meta.label}
                                        </span>
                                        {!available && (
                                            <span className="ml-auto text-[9px] text-slate-700 font-mono">no API key</span>
                                        )}
                                    </div>

                                    {/* Models */}
                                    {available ? (
                                        models.map(m => {
                                            const isActive = m.id === model && providerId === backend;
                                            return (
                                                <button
                                                    key={m.id}
                                                    onClick={() => handleSelect(providerId, m.id)}
                                                    className={`w-full text-left px-4 py-2.5 flex items-center gap-2.5 transition-colors group
                                                        ${isActive
                                                            ? 'bg-indigo-600/20 text-indigo-300'
                                                            : 'text-slate-300 hover:bg-white/5 hover:text-white'}`}
                                                >
                                                    <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${isActive ? 'bg-indigo-400' : 'bg-transparent'}`} />
                                                    <span className="flex-1 text-xs font-medium truncate">{m.label}</span>
                                                    <span className={`text-[9px] font-bold px-1.5 py-0.5 rounded-full shrink-0 ${SPEED_BADGE[m.speed] || SPEED_BADGE.medium}`}>
                                                        {m.speed}
                                                    </span>
                                                </button>
                                            );
                                        })
                                    ) : (
                                        <div className="px-4 py-3 text-[11px] text-slate-700 italic">
                                            Set {providerId === 'gemini' ? 'GOOGLE_API_KEY' : 'NVIDIA_API_KEY'} to unlock
                                        </div>
                                    )}
                                </div>
                            );
                        })}
                    </div>

                    {/* API Keys Panel */}
                    <div className="border-t border-white/5">
                        <button
                            onClick={() => setShowKeys(v => !v)}
                            className="w-full flex items-center gap-2 px-4 py-2.5 text-[10px] font-bold text-slate-600 hover:text-slate-400 uppercase tracking-widest transition-colors"
                        >
                            <Key size={10} />
                            API Keys
                            <ChevronDown size={9} className={`ml-auto transition-transform ${showKeys ? 'rotate-180' : ''}`} />
                        </button>

                        {showKeys && (
                            <div className="px-4 pb-4 space-y-3">
                                {/* Google */}
                                <div className="space-y-1">
                                    <label className="text-[10px] font-bold text-blue-400 uppercase tracking-widest flex items-center gap-1.5">
                                        <span>✦</span> Google API Key
                                        {providers.gemini?.available && <span className="text-emerald-500 text-[9px] normal-case tracking-normal">✓ active</span>}
                                    </label>
                                    <div className="flex gap-1.5">
                                        <div className="relative flex-1">
                                            <input
                                                type={showGoogleKey ? 'text' : 'password'}
                                                value={googleKey}
                                                onChange={e => setGoogleKey(e.target.value)}
                                                placeholder={providers.gemini?.available ? '••••••••••• (set)' : 'AIza...'}
                                                className="w-full bg-white/5 border border-white/8 rounded-lg px-3 py-1.5 text-[11px] text-slate-300 placeholder:text-slate-700 outline-none focus:border-blue-500/40 pr-7 font-mono"
                                            />
                                            <button onClick={() => setShowGoogleKey(v => !v)}
                                                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-600 hover:text-slate-400">
                                                {showGoogleKey ? <EyeOff size={11} /> : <Eye size={11} />}
                                            </button>
                                        </div>
                                    </div>
                                </div>

                                {/* NVIDIA */}
                                <div className="space-y-1">
                                    <label className="text-[10px] font-bold text-green-400 uppercase tracking-widest flex items-center gap-1.5">
                                        <span>◈</span> NVIDIA API Key
                                        {providers.nvidia?.available && <span className="text-emerald-500 text-[9px] normal-case tracking-normal">✓ active</span>}
                                    </label>
                                    <div className="relative">
                                        <input
                                            type={showNvidiaKey ? 'text' : 'password'}
                                            value={nvidiaKey}
                                            onChange={e => setNvidiaKey(e.target.value)}
                                            placeholder={providers.nvidia?.available ? '••••••••••• (set)' : 'nvapi-...'}
                                            className="w-full bg-white/5 border border-white/8 rounded-lg px-3 py-1.5 text-[11px] text-slate-300 placeholder:text-slate-700 outline-none focus:border-green-500/40 pr-7 font-mono"
                                        />
                                        <button onClick={() => setShowNvidiaKey(v => !v)}
                                            className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-600 hover:text-slate-400">
                                            {showNvidiaKey ? <EyeOff size={11} /> : <Eye size={11} />}
                                        </button>
                                    </div>
                                </div>

                                <button
                                    onClick={handleSaveKeys}
                                    disabled={keySaving}
                                    className={`w-full py-2 rounded-xl text-[11px] font-bold transition-all flex items-center justify-center gap-2 ${keySaved
                                        ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                                        : 'bg-indigo-600/30 hover:bg-indigo-600/50 text-indigo-300 border border-indigo-500/30 disabled:opacity-50 disabled:cursor-wait'
                                        }`}
                                >
                                    {keySaved ? <><Check size={12} /> Saved!</> : keySaving ? 'Saving…' : 'Save Keys'}
                                </button>
                                {keyError && (
                                    <p className="text-[10px] text-red-400 font-medium">{keyError}</p>
                                )}
                                <p className="text-[9px] text-slate-700 leading-snug">
                                    Keys are stored in ai_settings.json on the server (not sent to any third party).
                                </p>
                            </div>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
};


// ─── Main Component ───────────────────────────────────────────────────────────

export default function AskAI() {
    const [query, setQuery] = useState('');
    const [loading, setLoading] = useState(false);
    const [result, setResult] = useState(null);
    const [dispatchResult, setDispatchResult] = useState(null);
    const [error, setError] = useState(null);
    const [activeTab, setActiveTab] = useState('insights');
    const [insights, setInsights] = useState(null);
    const [insightsLoading, setInsightsLoading] = useState(false);
    const [currentModel, setCurrentModel] = useState('');
    const [currentBackend, setCurrentBackend] = useState('ollama');
    const [timing, setTiming] = useState(null);        // { responseMs, renderMs }
    const [rating, setRating] = useState(null);        // 1-10
    const [ratingSubmitted, setRatingSubmitted] = useState(false);
    const submitTimeRef = useRef(null);                // ms timestamp of last submit
    const lastLogPayloadRef = useRef(null);            // stored so rating can augment it

    // Load current model + backend from settings on mount
    useEffect(() => {
        axios.get('/api/ai/settings')
            .then(r => {
                setCurrentModel(r.data.model || '');
                setCurrentBackend(r.data.backend || 'ollama');
            })
            .catch(() => { });
    }, []);

    // Measure render time + auto-log after result appears
    useEffect(() => {
        if (!result || !submitTimeRef.current) return;
        const renderMs = Math.round(performance.now() - submitTimeRef.current);
        setTiming(prev => ({ ...prev, renderMs }));

        const payload = {
            query: result._query || '',
            model: currentModel,
            analysis_type: result.analysis_type,
            metrics_used: result.metrics_used || [],
            player_count: result.players_data?.length ?? null,
            response_time_ms: result._responseMs ?? null,
            render_time_ms: renderMs,
            rating: null,
        };
        lastLogPayloadRef.current = payload;
        axios.post('/api/ai/log', payload).catch(() => { });
    }, [result]); // eslint-disable-line react-hooks/exhaustive-deps

    const fetchInsights = async (res, originalQuery) => {
        setInsightsLoading(true);
        try {
            const top = res.ranking || [...(res.players_data || [])].sort(
                (a, b) => (b[res.metrics_used?.[0]] || 0) - (a[res.metrics_used?.[0]] || 0)
            ).slice(0, 15);

            const ins = await axios.post('/api/ai/insights', {
                original_query: originalQuery,
                analysis_type: res.analysis_type,
                metrics: res.metrics_used || [],
                top_players: top,
                players_data: (res.players_data || []).slice(0, 200), // cap to avoid huge payload
                date_range: res.date_range,
            });
            setInsights(ins.data);
        } catch (e) {
            console.error('Insights error', e);
        } finally {
            setInsightsLoading(false);
        }
    };

    const handleAnalyze = useCallback(async (q) => {
        const finalQuery = q || query;
        if (!finalQuery.trim()) return;

        submitTimeRef.current = performance.now();
        setLoading(true);
        setError(null);
        setResult(null);
        setDispatchResult(null);
        setInsights(null);
        setActiveTab('insights');
        setTiming(null);
        setRating(null);
        setRatingSubmitted(false);

        try {
            const res = await axios.post('/api/ai/analyze', { query: finalQuery });
            const responseMs = Math.round(performance.now() - submitTimeRef.current);
            const data = res.data;

            if (data.status === 'needs_clarification') {
                setError(data.message);
            } else if (data.status === 'dispatch') {
                setDispatchResult(data);
            } else {
                // Stash timing + query text on the result object for the log useEffect
                data._responseMs = responseMs;
                data._query = finalQuery;
                setTiming({ responseMs });
                setResult(data);
                fetchInsights(data, finalQuery);
            }
        } catch (err) {
            setError(err?.response?.data?.detail || 'An error occurred. Please try again.');
        } finally {
            setLoading(false);
        }
    }, [query]);

    const handleContextEdit = (updates) => {
        if (!result) return;
        const dateStr = updates.start_date && updates.end_date
            ? ` from ${updates.start_date} to ${updates.end_date}` : '';
        handleAnalyze(`${query}${dateStr}`);
    };

    const primaryMetric = result?.metrics_used?.[0];
    const isRanking = result?.analysis_type === 'ranking';
    const isComparison = result?.analysis_type !== 'ranking';
    const vizTabs = isRanking
        ? VIZ_TABS
        : VIZ_TABS.filter(t => ['insights', 'table'].includes(t.id))
            .concat({ id: 'similarity', label: 'Comparison', icon: Users })
            .concat({ id: 'debug', label: 'Debug', icon: Bug });


    return (
        <div className="space-y-8">
            {/* Hero Search */}
            <div className="text-center space-y-3">
                <div className="flex items-center justify-center gap-3">
                    <div className="p-2 rounded-xl bg-indigo-500/10 border border-indigo-500/20">
                        <Sparkles size={22} className="text-indigo-400" />
                    </div>
                    <h2 className="text-3xl font-bold text-white">Ask the AI</h2>
                </div>
                <p className="text-slate-400 text-sm max-w-xl mx-auto">
                    Ask any basketball question in plain English — the AI interprets it, runs the analysis, and builds the visualizations automatically.
                </p>
                <div className="flex justify-center pt-1">
                    <ModelSelector
                        model={currentModel}
                        backend={currentBackend}
                        onChange={(m, b) => { setCurrentModel(m); setCurrentBackend(b); }}
                    />
                </div>
            </div>

            {/* Search Input */}
            <div className="relative max-w-3xl mx-auto">
                <div className="absolute inset-0 bg-indigo-500/8 rounded-2xl blur-xl pointer-events-none" />
                <div className="relative flex items-center gap-3 bg-[#13131a] border border-white/10 focus-within:border-indigo-500/50 rounded-2xl px-5 py-4 transition-all shadow-2xl">
                    <Search size={18} className="text-slate-500 shrink-0" />
                    <input
                        type="text" value={query}
                        onChange={e => setQuery(e.target.value)}
                        onKeyDown={e => e.key === 'Enter' && handleAnalyze()}
                        placeholder="Who has the most 3 pointers per minute in the past 3 seasons?"
                        className="flex-1 bg-transparent text-white text-sm outline-none placeholder:text-slate-600"
                    />
                    <button onClick={() => handleAnalyze()} disabled={loading || !query.trim()}
                        className="px-5 py-2 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed text-white text-xs font-bold rounded-xl transition-all flex items-center gap-2 shrink-0"
                    >
                        {loading ? <RefreshCw size={14} className="animate-spin" /> : <Zap size={14} />}
                        {loading ? 'Analyzing...' : 'Analyze'}
                    </button>
                </div>
            </div>

            {/* Example Queries */}
            {!result && !dispatchResult && !loading && !error && (
                <div className="max-w-3xl mx-auto">
                    <p className="text-[10px] font-bold text-slate-600 uppercase tracking-widest mb-3 text-center">Try an example</p>
                    <div className="flex flex-wrap gap-2 justify-center">
                        {EXAMPLE_QUERIES.map(eq => (
                            <button key={eq} onClick={() => { setQuery(eq); handleAnalyze(eq); }}
                                className="px-4 py-2 bg-white/3 hover:bg-white/8 border border-white/8 hover:border-indigo-500/30 rounded-full text-xs text-slate-400 hover:text-slate-200 transition-all">
                                {eq}
                            </button>
                        ))}
                    </div>
                </div>
            )}

            {/* Error */}
            <AnimatePresence>
                {error && (
                    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                        className="max-w-3xl mx-auto bg-red-500/10 border border-red-500/20 rounded-2xl p-5 flex items-start gap-4"
                    >
                        <AlertCircle size={18} className="text-red-400 mt-0.5 shrink-0" />
                        <div>
                            <p className="text-sm font-bold text-red-300">Couldn't interpret query</p>
                            <p className="text-xs text-red-400/80 mt-1">{error}</p>
                        </div>
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Dispatch Panel */}
            <AnimatePresence>
                {dispatchResult && (
                    <motion.div key="dispatch" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="max-w-7xl mx-auto w-full">
                        <AnalysisDispatchPanel dispatch={dispatchResult} onNewQuery={handleAnalyze} />
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Results Dashboard */}
            <AnimatePresence>
                {result && (
                    <motion.div key="results" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-5">

                        {/* Banner */}
                        {result.interpreted_context && (
                            <InterpretedBanner ctx={result.interpreted_context} onEdit={handleContextEdit} />
                        )}

                        {/* Tab Bar */}
                        <div className="flex gap-1 bg-white/3 border border-white/5 rounded-2xl p-1.5 overflow-x-auto">
                            {vizTabs.map(tab => (
                                <button key={tab.id} onClick={() => setActiveTab(tab.id)}
                                    className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold transition-all whitespace-nowrap ${activeTab === tab.id
                                        ? 'bg-indigo-600 text-white shadow-lg shadow-indigo-500/20'
                                        : 'text-slate-400 hover:text-white hover:bg-white/5'
                                        }`}
                                >
                                    <tab.icon size={13} />
                                    {tab.label}
                                    {tab.id === 'insights' && insightsLoading && (
                                        <RefreshCw size={10} className="animate-spin text-indigo-300" />
                                    )}
                                </button>
                            ))}
                            <div className="ml-auto pl-3 flex items-center gap-3 text-[10px] text-slate-600 whitespace-nowrap">
                                {timing?.responseMs && (
                                    <span className="flex items-center gap-1 text-slate-500">
                                        <span className="inline-block w-1.5 h-1.5 rounded-full bg-emerald-500" />
                                        {(timing.responseMs / 1000).toFixed(1)}s
                                    </span>
                                )}
                                {result.players_data?.length} players · {result.date_range?.start && `${result.date_range.start} → ${result.date_range.end || 'today'}`}
                            </div>
                        </div>

                        {/* Rating Widget */}
                        <div className="flex items-center gap-3">
                            <span className="text-[10px] font-bold text-slate-600 uppercase tracking-widest shrink-0">Rate this answer</span>
                            <div className="flex gap-1">
                                {Array.from({ length: 10 }, (_, i) => i + 1).map(n => (
                                    <button
                                        key={n}
                                        disabled={ratingSubmitted}
                                        onClick={() => {
                                            setRating(n);
                                            setRatingSubmitted(true);
                                            const payload = {
                                                ...(lastLogPayloadRef.current || {}),
                                                rating: n,
                                            };
                                            axios.patch('/api/ai/log/rating', payload).catch(() => { });
                                        }}
                                        className={`w-7 h-7 rounded-lg text-[11px] font-bold transition-all ${ratingSubmitted && n === rating
                                            ? 'bg-indigo-500 text-white shadow-lg shadow-indigo-500/30'
                                            : ratingSubmitted
                                                ? 'bg-white/3 text-slate-700 cursor-not-allowed'
                                                : n <= (rating || 0)
                                                    ? 'bg-indigo-500/30 text-indigo-300 border border-indigo-500/40'
                                                    : 'bg-white/5 text-slate-500 hover:bg-indigo-500/20 hover:text-indigo-300 border border-white/8'
                                            }`}
                                    >
                                        {n}
                                    </button>
                                ))}
                            </div>
                            {ratingSubmitted && (
                                <span className="text-[11px] text-emerald-400 font-semibold">✓ Saved</span>
                            )}
                        </div>

                        {/* Tab Content */}
                        <AnimatePresence mode="wait">
                            <motion.div key={activeTab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                                exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.15 }}
                                className="bg-[#0f0f14] border border-white/5 rounded-2xl p-6"
                            >
                                {activeTab === 'insights' && (
                                    <div className="space-y-6">
                                        <InsightCard
                                            headline={insights?.headline}
                                            insights={insights?.insights}
                                            loading={insightsLoading}
                                        />
                                        {isRanking && primaryMetric && result.ranking && (
                                            <RankingBarChart data={result.ranking} primaryMetric={primaryMetric} />
                                        )}
                                        {isComparison && result.similarity && (
                                            <SimilarityResults similarity={result.similarity} playersData={result.players_data} metrics={result.metrics_used || []} />
                                        )}
                                    </div>
                                )}

                                {activeTab === 'ranking' && isRanking && primaryMetric && (
                                    <RankingBarChart data={result.players_data} primaryMetric={primaryMetric} />
                                )}

                                {activeTab === 'scatter' && isRanking && primaryMetric && (
                                    <EfficiencyScatter data={result.players_data} primaryMetric={primaryMetric} metrics={result.metrics_used || []} />
                                )}

                                {activeTab === 'distribution' && isRanking && primaryMetric && (
                                    <DistributionChart data={result.players_data} primaryMetric={primaryMetric} />
                                )}

                                {activeTab === 'similarity' && isComparison && (
                                    <SimilarityResults similarity={result.similarity} playersData={result.players_data} metrics={result.metrics_used || []} />
                                )}

                                {activeTab === 'table' && (
                                    <RankingTable
                                        data={isRanking ? (result.ranking || result.players_data) : result.players_data}
                                        metrics={result.metrics_used || []}
                                    />
                                )}

                                {activeTab === 'debug' && (
                                    <DebugPanel result={result} />
                                )}
                            </motion.div>
                        </AnimatePresence>
                    </motion.div>
                )}
            </AnimatePresence>
        </div>
    );
}
