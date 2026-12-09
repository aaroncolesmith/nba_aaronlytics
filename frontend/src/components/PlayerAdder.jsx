import React, { useState, useMemo, useEffect } from 'react';
import { Plus, Search, Check } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

const PlayerAdder = ({ allPlayers, selectedPlayers, onAdd }) => {
    const [isOpen, setIsOpen] = useState(false);
    const [searchTerm, setSearchTerm] = useState('');

    const suggestions = useMemo(() => {
        if (!allPlayers) return [];

        // 1. Exclude already selected (keyed by player_label so e.g. "Michael Jordan
        // 1995-96" and "Michael Jordan 1997-98" are independently addable entries)
        const selectedNames = new Set(selectedPlayers.map(p => p.player_label || p.player));
        let candidates = allPlayers.filter(p => !selectedNames.has(p.player_label || p.player));

        // 2. Filter by Search
        if (searchTerm.length > 0) {
            candidates = candidates.filter(p =>
                (p.player_label || p.player).toLowerCase().includes(searchTerm.toLowerCase())
            );
            // Sort by simple string match length/index (rudimentary relevance)
            candidates.sort((a, b) => {
                const aKey = (a.player_label || a.player).toLowerCase();
                const bKey = (b.player_label || b.player).toLowerCase();
                const aIdx = aKey.indexOf(searchTerm.toLowerCase());
                const bIdx = bKey.indexOf(searchTerm.toLowerCase());
                if (aIdx !== bIdx) return aIdx - bIdx;
                return aKey.localeCompare(bKey);
            });
            return candidates.slice(0, 8);
        }

        // 3. Smart Relevance (Euclidean Distance in PCA Space) if no search term
        // Calculate centroid of selected players
        if (selectedPlayers.length > 0) {
            const centroid = selectedPlayers.reduce((acc, p) => {
                acc.x += (p.pca_x || 0);
                acc.y += (p.pca_y || 0);
                return acc;
            }, { x: 0, y: 0 });

            centroid.x /= selectedPlayers.length;
            centroid.y /= selectedPlayers.length;

            // Sort remaining candidates by distance to centroid
            candidates.sort((a, b) => {
                const distA = Math.pow((a.pca_x || 0) - centroid.x, 2) + Math.pow((a.pca_y || 0) - centroid.y, 2);
                const distB = Math.pow((b.pca_x || 0) - centroid.x, 2) + Math.pow((b.pca_y || 0) - centroid.y, 2);
                return distA - distB;
            });

            return candidates.slice(0, 8);
        }

        // Fallback: Just return top by some metric (stats?) or alphabetical
        // Let's assume alphabetical if empty selection
        return candidates.slice(0, 8);

    }, [allPlayers, selectedPlayers, searchTerm]);

    return (
        <div className="relative">
            {!isOpen ? (
                <button
                    onClick={() => setIsOpen(true)}
                    className="w-full flex items-center justify-center gap-2 p-3 rounded-2xl border border-dashed border-white/10 hover:border-white/20 hover:bg-white/5 transition-all group"
                >
                    <div className="w-5 h-5 rounded-full bg-white/10 flex items-center justify-center group-hover:bg-primary-500 group-hover:text-white transition-colors text-slate-400">
                        <Plus size={12} />
                    </div>
                    <span className="text-[10px] font-bold text-slate-500 uppercase tracking-widest group-hover:text-white transition-colors">Add Comparison</span>
                </button>
            ) : (
                <motion.div
                    initial={{ opacity: 0, y: -10 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="bg-[#121215] border border-white/10 rounded-2xl shadow-2xl p-3 z-50 absolute top-0 left-0 right-0"
                >
                    <div className="flex items-center gap-2 mb-3 px-1 border-b border-white/10 pb-2">
                        <Search size={14} className="text-slate-500" />
                        <input
                            autoFocus
                            type="text"
                            placeholder="Search player..."
                            value={searchTerm}
                            onChange={(e) => setSearchTerm(e.target.value)}
                            className="bg-transparent outline-none text-white text-xs font-bold w-full placeholder:text-slate-700 placeholder:font-medium"
                        />
                        <button onClick={() => { setIsOpen(false); setSearchTerm(''); }} className="text-slate-500 hover:text-white">
                            <Plus size={14} className="rotate-45" />
                        </button>
                    </div>

                    <div className="space-y-1">
                        {/* Header for "Smart Suggestions" */}
                        {searchTerm.length === 0 && selectedPlayers.length > 0 && (
                            <div className="px-2 py-1 mb-1">
                                <span className="text-[9px] text-primary-400 font-bold uppercase tracking-widest">
                                    Closest Matches
                                </span>
                            </div>
                        )}

                        {suggestions.map((p) => (
                            <button
                                key={p.player_label || p.player}
                                onClick={() => {
                                    onAdd(p);
                                    setIsOpen(false);
                                    setSearchTerm('');
                                }}
                                className="w-full text-left px-3 py-2 rounded-lg hover:bg-white/10 flex justify-between items-center group transition-colors"
                            >
                                <div>
                                    <div className="text-xs font-bold text-slate-300 group-hover:text-white">{p.player_label || p.player}</div>
                                    <div className="text-[9px] text-slate-600 font-bold uppercase tracking-widest">{p.team}</div>
                                </div>
                                <Plus size={12} className="opacity-0 group-hover:opacity-100 text-primary-400" />
                            </button>
                        ))}

                        {suggestions.length === 0 && (
                            <div className="text-center py-4 text-[10px] text-slate-600 font-medium">
                                No matching players found
                            </div>
                        )}
                    </div>
                </motion.div>
            )}
        </div>
    );
};

export default PlayerAdder;
