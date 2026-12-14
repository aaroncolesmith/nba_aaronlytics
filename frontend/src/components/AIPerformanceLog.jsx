import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { apiErrorMessage } from '../utils/apiError';
import {
    RefreshCw, TrendingUp, Clock, Star, MessageSquare,
    ChevronUp, ChevronDown, BarChart3, Award, Zap, Filter, Trash2
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

// ─── Helpers ──────────────────────────────────────────────────────────────────

const fmtMs = (ms) => {
    if (ms == null) return '—';
    if (ms < 1000) return `${ms}ms`;
    return `${(ms / 1000).toFixed(1)}s`;
};

const fmtTime = (iso) => {
    if (!iso) return '—';
    const d = new Date(iso);
    return d.toLocaleString('en-US', {
        month: 'short', day: 'numeric',
        hour: '2-digit', minute: '2-digit',
    });
};

const speedColor = (ms) => {
    if (ms == null) return 'text-slate-600';
    if (ms < 5000) return 'text-emerald-400';
    if (ms < 15000) return 'text-amber-400';
    return 'text-red-400';
};

const ratingColor = (r) => {
    if (r == null) return 'text-slate-600';
    if (r >= 8) return 'text-emerald-400';
    if (r >= 5) return 'text-amber-400';
    return 'text-red-400';
};

const RatingBadge = ({ rating }) => {
    if (rating == null) return <span className="text-slate-700 text-[10px]">—</span>;
    return (
        <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold
            ${rating >= 8 ? 'bg-emerald-500/15 text-emerald-300' :
                rating >= 5 ? 'bg-amber-500/15 text-amber-300' :
                    'bg-red-500/15 text-red-300'}`}>
            <Star size={9} className="fill-current" />
            {rating}/10
        </span>
    );
};

// ─── Summary Cards ─────────────────────────────────────────────────────────────

const SummaryCard = ({ label, value, sub, icon: Icon, color }) => (
    <div className={`bg-white/3 border border-white/6 rounded-2xl p-5 flex gap-4 items-start`}>
        <div className={`p-2.5 rounded-xl ${color} shrink-0`}>
            <Icon size={16} />
        </div>
        <div>
            <p className="text-2xl font-bold text-white tabular-nums">{value ?? '—'}</p>
            <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest mt-0.5">{label}</p>
            {sub && <p className="text-[11px] text-slate-600 mt-1">{sub}</p>}
        </div>
    </div>
);

// ─── Model Leaderboard ────────────────────────────────────────────────────────

const ModelLeaderboard = ({ summary }) => {
    const models = Object.entries(summary.by_model || {}).sort(
        ([, a], [, b]) => (b.avg_rating ?? 0) - (a.avg_rating ?? 0)
    );
    if (!models.length) return null;

    return (
        <div className="bg-white/3 border border-white/6 rounded-2xl overflow-hidden">
            <div className="px-6 py-4 border-b border-white/5 flex items-center gap-2">
                <Award size={14} className="text-amber-400" />
                <h3 className="text-xs font-bold text-white uppercase tracking-widest">Model Leaderboard</h3>
            </div>
            <div className="divide-y divide-white/5">
                {models.map(([model, stats], i) => {
                    const maxMs = Math.max(...models.map(([, s]) => s.avg_response_ms || 0), 1);
                    const barPct = ((stats.avg_response_ms || 0) / maxMs) * 100;
                    return (
                        <div key={model} className="px-6 py-4 flex items-center gap-4">
                            <span className={`text-lg font-bold w-6 tabular-nums ${i === 0 ? 'text-amber-400' : i === 1 ? 'text-slate-400' : i === 2 ? 'text-amber-700' : 'text-slate-600'}`}>
                                {i + 1}
                            </span>
                            <div className="flex-1 min-w-0">
                                <p className="text-sm font-bold text-white truncate">{model}</p>
                                <div className="flex items-center gap-3 mt-1.5">
                                    <div className="flex-1 h-1.5 bg-white/5 rounded-full overflow-hidden">
                                        <div className={`h-full rounded-full transition-all ${barPct < 40 ? 'bg-emerald-500' : barPct < 70 ? 'bg-amber-500' : 'bg-red-500'}`}
                                            style={{ width: `${barPct}%` }} />
                                    </div>
                                    <span className={`text-[11px] font-mono font-bold shrink-0 ${speedColor(stats.avg_response_ms)}`}>
                                        {fmtMs(stats.avg_response_ms)} avg
                                    </span>
                                </div>
                            </div>
                            <div className="text-right shrink-0 space-y-0.5">
                                {stats.avg_rating != null ? (
                                    <p className={`text-sm font-bold tabular-nums ${ratingColor(stats.avg_rating)}`}>
                                        ★ {stats.avg_rating.toFixed(1)}
                                    </p>
                                ) : (
                                    <p className="text-[11px] text-slate-700">no ratings</p>
                                )}
                                <p className="text-[10px] text-slate-600">{stats.query_count} queries · {stats.rated_count} rated</p>
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
};

// ─── Main Table ───────────────────────────────────────────────────────────────

const COLUMNS = [
    { key: 'timestamp', label: 'Time', sortable: true },
    { key: 'model', label: 'Model', sortable: true },
    { key: 'query', label: 'Question', sortable: false },
    { key: 'analysis_type', label: 'Type', sortable: true },
    { key: 'player_count', label: 'Players', sortable: true },
    { key: 'response_time_ms', label: 'Response', sortable: true },
    { key: 'render_time_ms', label: 'Render', sortable: true },
    { key: 'rating', label: 'Rating', sortable: true },
];

const SortIcon = ({ active, asc }) => (
    <span className="inline-flex flex-col ml-1 opacity-50">
        <ChevronUp size={8} className={active && asc ? 'opacity-100 text-indigo-400' : ''} />
        <ChevronDown size={8} className={active && !asc ? 'opacity-100 text-indigo-400' : ''} />
    </span>
);

export default function AIPerformanceLog() {
    const [entries, setEntries] = useState([]);
    const [summary, setSummary] = useState(null);
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState(null);
    const [sortKey, setSortKey] = useState('timestamp');
    const [sortAsc, setSortAsc] = useState(false);
    const [filterModel, setFilterModel] = useState('all');
    const [filterRated, setFilterRated] = useState(false);
    const [page, setPage] = useState(0);
    const PAGE_SIZE = 20;

    const load = useCallback(async () => {
        setLoading(true);
        setLoadError(null);
        try {
            const [entryRes, sumRes] = await Promise.all([
                axios.get('/api/ai/log?limit=200'),
                axios.get('/api/ai/log/summary'),
            ]);
            setEntries(entryRes.data.entries || []);
            setSummary(sumRes.data);
        } catch (e) {
            console.error('Failed to load AI log', e);
            setLoadError(apiErrorMessage(e, "Couldn't load the query log."));
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => { load(); }, [load]);

    // Derived
    const allModels = [...new Set(entries.map(e => e.model).filter(Boolean))];

    const filtered = entries
        .filter(e => filterModel === 'all' || e.model === filterModel)
        .filter(e => !filterRated || e.rating != null);

    const sorted = [...filtered].sort((a, b) => {
        const va = a[sortKey] ?? '';
        const vb = b[sortKey] ?? '';
        if (va < vb) return sortAsc ? -1 : 1;
        if (va > vb) return sortAsc ? 1 : -1;
        return 0;
    });

    const paginated = sorted.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
    const totalPages = Math.ceil(sorted.length / PAGE_SIZE);

    const handleSort = (key) => {
        if (sortKey === key) setSortAsc(a => !a);
        else { setSortKey(key); setSortAsc(false); }
        setPage(0);
    };

    // Summary stats
    const ratedEntries = entries.filter(e => e.rating != null);
    const avgRating = ratedEntries.length ? (ratedEntries.reduce((s, e) => s + e.rating, 0) / ratedEntries.length).toFixed(1) : null;
    const timedEntries = entries.filter(e => e.response_time_ms != null);
    const avgResponseMs = timedEntries.length ? Math.round(timedEntries.reduce((s, e) => s + e.response_time_ms, 0) / timedEntries.length) : null;
    const bestEntry = ratedEntries.length ? ratedEntries.reduce((b, e) => e.rating > b.rating ? e : b, ratedEntries[0]) : null;

    return (
        <div className="space-y-8">
            {/* Header */}
            <div className="flex items-center justify-between">
                <div>
                    <h2 className="text-3xl font-bold text-white">AI Performance Log</h2>
                    <p className="text-slate-500 text-sm mt-1">Track response times and ratings across models to find the best one.</p>
                </div>
                <button onClick={load} disabled={loading}
                    className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white/5 hover:bg-white/8 border border-white/8 text-slate-400 hover:text-white text-xs font-bold transition-all">
                    <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
                    Refresh
                </button>
            </div>

            {loadError && (
                <div role="alert" className="bg-red-500/10 border border-red-500/20 rounded-2xl p-4 text-sm text-red-300">
                    {loadError}
                </div>
            )}

            {loading && !summary ? (
                <div className="flex items-center justify-center h-32">
                    <RefreshCw size={20} className="text-indigo-400 animate-spin" />
                </div>
            ) : (
                <>
                    {/* Summary Cards */}
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                        <SummaryCard label="Total Queries" value={entries.length}
                            sub={`${ratedEntries.length} rated`}
                            icon={MessageSquare} color="bg-indigo-500/15 text-indigo-400" />
                        <SummaryCard label="Avg Rating" value={avgRating ? `★ ${avgRating}` : '—'}
                            sub={`from ${ratedEntries.length} ratings`}
                            icon={Star} color="bg-amber-500/15 text-amber-400" />
                        <SummaryCard label="Avg Response" value={fmtMs(avgResponseMs)}
                            sub={`${timedEntries.length} timed queries`}
                            icon={Clock} color="bg-emerald-500/15 text-emerald-400" />
                        <SummaryCard label="Models Tested" value={allModels.length}
                            sub={bestEntry ? `Best: ${bestEntry.model?.split(':')[0]}` : 'Rate queries to compare'}
                            icon={BarChart3} color="bg-purple-500/15 text-purple-400" />
                    </div>

                    {/* Leaderboard */}
                    {summary && Object.keys(summary.by_model || {}).length > 0 && (
                        <ModelLeaderboard summary={summary} />
                    )}

                    {/* Filters + Table */}
                    <div className="bg-[#0f0f14] border border-white/5 rounded-2xl overflow-hidden">
                        {/* Filter bar */}
                        <div className="px-6 py-3 border-b border-white/5 flex items-center gap-3 flex-wrap">
                            <Filter size={12} className="text-slate-600" />
                            <select value={filterModel} onChange={e => { setFilterModel(e.target.value); setPage(0); }}
                                className="bg-white/5 border border-white/8 rounded-lg px-3 py-1.5 text-xs text-slate-300 outline-none">
                                <option value="all">All Models</option>
                                {allModels.map(m => <option key={m} value={m}>{m}</option>)}
                            </select>
                            <label className="flex items-center gap-2 text-xs text-slate-500 cursor-pointer">
                                <input type="checkbox" checked={filterRated} onChange={e => { setFilterRated(e.target.checked); setPage(0); }}
                                    className="rounded" />
                                Rated only
                            </label>
                            <span className="ml-auto text-[10px] text-slate-700">{sorted.length} entries</span>
                        </div>

                        {/* Table */}
                        <div className="overflow-x-auto">
                            <table className="w-full text-xs">
                                <thead>
                                    <tr className="border-b border-white/5">
                                        {COLUMNS.map(col => (
                                            <th key={col.key}
                                                onClick={() => col.sortable && handleSort(col.key)}
                                                className={`px-4 py-3 text-left text-[10px] font-bold text-slate-500 uppercase tracking-widest whitespace-nowrap
                                                    ${col.sortable ? 'cursor-pointer hover:text-slate-300' : ''}`}>
                                                {col.label}
                                                {col.sortable && <SortIcon active={sortKey === col.key} asc={sortAsc} />}
                                            </th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    <AnimatePresence>
                                        {paginated.length === 0 ? (
                                            <tr>
                                                <td colSpan={COLUMNS.length} className="px-4 py-12 text-center text-slate-700">
                                                    No entries yet — run some queries in Ask AI!
                                                </td>
                                            </tr>
                                        ) : paginated.map((entry, i) => (
                                            <motion.tr key={`${entry.timestamp}-${i}`}
                                                initial={{ opacity: 0 }}
                                                animate={{ opacity: 1 }}
                                                transition={{ delay: i * 0.02 }}
                                                className="border-b border-white/4 hover:bg-white/2 transition-colors">
                                                {/* Time */}
                                                <td className="px-4 py-3 text-slate-600 whitespace-nowrap font-mono">
                                                    {fmtTime(entry.timestamp)}
                                                </td>
                                                {/* Model */}
                                                <td className="px-4 py-3 whitespace-nowrap">
                                                    <span className="px-2 py-1 bg-indigo-500/10 border border-indigo-500/20 rounded-lg text-indigo-300 text-[10px] font-bold">
                                                        {entry.model || '—'}
                                                    </span>
                                                </td>
                                                {/* Query */}
                                                <td className="px-4 py-3 max-w-xs">
                                                    <p className="text-slate-200 leading-snug truncate" title={entry.query}>
                                                        {entry.query || '—'}
                                                    </p>
                                                    {entry.metrics_used?.length > 0 && (
                                                        <p className="text-[10px] text-slate-600 mt-0.5 truncate">
                                                            {entry.metrics_used.slice(0, 3).join(', ')}
                                                        </p>
                                                    )}
                                                </td>
                                                {/* Type */}
                                                <td className="px-4 py-3 whitespace-nowrap">
                                                    {entry.analysis_type ? (
                                                        <span className={`text-[10px] font-bold capitalize px-2 py-0.5 rounded-full ${entry.analysis_type === 'ranking' ? 'bg-violet-500/15 text-violet-300' :
                                                                'bg-sky-500/15 text-sky-300'}`}>
                                                            {entry.analysis_type}
                                                        </span>
                                                    ) : <span className="text-slate-700">—</span>}
                                                </td>
                                                {/* Players */}
                                                <td className="px-4 py-3 text-right text-slate-500 tabular-nums">
                                                    {entry.player_count ?? '—'}
                                                </td>
                                                {/* Response */}
                                                <td className={`px-4 py-3 text-right font-mono font-bold tabular-nums ${speedColor(entry.response_time_ms)}`}>
                                                    {fmtMs(entry.response_time_ms)}
                                                </td>
                                                {/* Render */}
                                                <td className={`px-4 py-3 text-right font-mono tabular-nums ${speedColor(entry.render_time_ms)}`}>
                                                    {fmtMs(entry.render_time_ms)}
                                                </td>
                                                {/* Rating */}
                                                <td className="px-4 py-3">
                                                    <RatingBadge rating={entry.rating} />
                                                </td>
                                            </motion.tr>
                                        ))}
                                    </AnimatePresence>
                                </tbody>
                            </table>
                        </div>

                        {/* Pagination */}
                        {totalPages > 1 && (
                            <div className="px-6 py-3 border-t border-white/5 flex items-center justify-between">
                                <span className="text-[10px] text-slate-700">
                                    Page {page + 1} of {totalPages} · {sorted.length} entries
                                </span>
                                <div className="flex gap-2">
                                    <button disabled={page === 0} onClick={() => setPage(p => p - 1)}
                                        className="px-3 py-1.5 rounded-lg bg-white/5 text-xs text-slate-400 hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-all">
                                        ← Prev
                                    </button>
                                    <button disabled={page >= totalPages - 1} onClick={() => setPage(p => p + 1)}
                                        className="px-3 py-1.5 rounded-lg bg-white/5 text-xs text-slate-400 hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-all">
                                        Next →
                                    </button>
                                </div>
                            </div>
                        )}
                    </div>
                </>
            )}
        </div>
    );
}
