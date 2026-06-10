import React, { useMemo, useRef, useEffect, useState } from 'react';
import * as d3 from 'd3';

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
        'WIN_PCT': 'WIN %',
        'IMPACT_SHARE': 'IMPACT SHARE'
    };

    return mapping[upper] || upper.replace('_PCT', ' %').replace('_', ' ');
};

const formatStatValue = (key, val) => {
    if (val === undefined || val === null) return '0';
    const k = key.toLowerCase();

    // decimal-based percentages (0.59 -> 59.6%)
    const decimalStats = ['ts_pct', 'fg_pct', 'fg3_pct', 'ft_pct', 'efg_pct', 'win_pct', 'impact_share'];
    if (decimalStats.some(s => k.includes(s))) {
        return `${(val * 100).toFixed(1)}%`;
    }

    // index-based percentages (16.1 -> 16.1%)
    if (k.endsWith('pct')) {
        return `${val.toFixed(1)}%`;
    }

    return val.toFixed(1).replace('.0', '');
};

const HeatmapStats = ({ players, selectedStats, allPlayersData }) => {
    const svgRef = useRef();
    const containerRef = useRef();
    const [dimensions, setDimensions] = useState({ width: 0, height: 0 });
    const [sortBy, setSortBy] = useState(null);
    const [sortDir, setSortDir] = useState('desc');
    const [hoveredCell, setHoveredCell] = useState(null);

    useEffect(() => {
        const updateDimensions = () => {
            if (containerRef.current) {
                setDimensions({
                    width: containerRef.current.clientWidth,
                    height: containerRef.current.clientHeight
                });
            }
        };

        window.addEventListener('resize', updateDimensions);
        updateDimensions();

        return () => window.removeEventListener('resize', updateDimensions);
    }, []);

    // Calculate percentiles/ranks for each player relative to the whole dataset
    const processedData = useMemo(() => {
        if (!players || !selectedStats || !allPlayersData) return [];

        // Pre-calculate distributions for each stat to avoid redundant sorting
        const distributions = {};
        selectedStats.forEach(stat => {
            distributions[stat] = allPlayersData
                .map(p => p[stat] !== undefined ? p[stat] : (p[stat.replace('_pg', '')] || 0))
                .sort((a, b) => a - b);
        });

        let data = players.map(player => {
            const playerStats = { name: player.player, originalPlayer: player };
            selectedStats.forEach(stat => {
                const val = player[stat] !== undefined ? player[stat] : (player[stat.replace('_pg', '')] || 0);

                // Use pre-calculated sorted distribution
                const allVals = distributions[stat];
                const idx = d3.bisectLeft(allVals, val);
                const percentile = idx / allVals.length;

                playerStats[stat] = {
                    val: val,
                    percentile: percentile
                };
            });
            return playerStats;
        });

        // Apply sorting
        if (sortBy) {
            data.sort((a, b) => {
                const aVal = a[sortBy]?.val || 0;
                const bVal = b[sortBy]?.val || 0;
                return sortDir === 'desc' ? bVal - aVal : aVal - bVal;
            });
        }

        return data;
    }, [players, selectedStats, allPlayersData, sortBy, sortDir]);

    useEffect(() => {
        if (!processedData.length || dimensions.width === 0 || dimensions.height === 0) return;

        const svg = d3.select(svgRef.current);
        svg.selectAll("*").remove();

        const margin = { top: 120, right: 40, bottom: 60, left: 160 };
        const width = Math.max(dimensions.width - margin.left - margin.right, selectedStats.length * 60);
        const height = Math.max(dimensions.height - margin.top - margin.bottom, processedData.length * 40);

        svg.attr("width", width + margin.left + margin.right)
            .attr("height", height + margin.top + margin.bottom);

        const g = svg.append("g")
            .attr("transform", `translate(${margin.left},${margin.top})`);

        // Scales
        const xScale = d3.scaleBand()
            .domain(selectedStats)
            .range([0, width])
            .padding(0.05);

        const yScale = d3.scaleBand()
            .domain(processedData.map(p => p.name))
            .range([0, height])
            .padding(0.05);

        // Diverging Color scale
        const colorScale = d3.scaleSequential()
            .domain([0, 1])
            .interpolator(d3.interpolateRdYlGn);

        const isBadStat = (stat) => {
            const s = stat.toLowerCase();
            if (s.includes('ast_to_tov')) return false; // Higher is better
            return s.includes('tov') || s.includes('pf') || s.includes('missed') || s.includes('drtg');
        };

        // Draw cells
        processedData.forEach((playerData) => {
            selectedStats.forEach(stat => {
                const cell = g.append("g")
                    .attr("class", "cell-group")
                    .style("cursor", "pointer")
                    .on("mouseenter", (event) => {
                        setHoveredCell({
                            player: playerData.name,
                            stat: stat,
                            val: playerData[stat].val,
                            percentile: playerData[stat].percentile,
                            x: event.pageX,
                            y: event.pageY
                        });
                    })
                    .on("mousemove", (event) => {
                        setHoveredCell(prev => prev ? { ...prev, x: event.pageX, y: event.pageY } : null);
                    })
                    .on("mouseleave", () => {
                        setHoveredCell(null);
                    });

                const p = playerData[stat].percentile;
                const displayPercentile = isBadStat(stat) ? 1 - p : p;

                cell.append("rect")
                    .attr("x", xScale(stat))
                    .attr("y", yScale(playerData.name))
                    .attr("width", xScale.bandwidth())
                    .attr("height", yScale.bandwidth())
                    .attr("rx", 6)
                    .attr("ry", 6)
                    .attr("fill", colorScale(displayPercentile))
                    .attr("fill-opacity", 0.9)
                    .attr("stroke", "rgba(255,255,255,0.1)")
                    .attr("stroke-width", 1);

                cell.append("text")
                    .attr("x", xScale(stat) + xScale.bandwidth() / 2)
                    .attr("y", yScale(playerData.name) + yScale.bandwidth() / 2)
                    .attr("dy", ".35em")
                    .attr("text-anchor", "middle")
                    .attr("fill", displayPercentile > 0.4 && displayPercentile < 0.6 ? "#000" : (displayPercentile < 0.3 || displayPercentile > 0.7 ? "#fff" : "#000"))
                    .style("font-size", "10px")
                    .style("font-weight", "800")
                    .style("pointer-events", "none")
                    .text(formatStatValue(stat, playerData[stat].val));
            });
        });

        // X-Axis Labels (Stats) - Sortable
        const xLabels = g.append("g")
            .attr("class", "x-axis")
            .selectAll(".x-label")
            .data(selectedStats)
            .enter()
            .append("g")
            .attr("transform", d => `translate(${xScale(d) + xScale.bandwidth() / 2}, -20)`)
            .style("cursor", "pointer")
            .on("click", (event, d) => {
                if (sortBy === d) {
                    setSortDir(sortDir === 'desc' ? 'asc' : 'desc');
                } else {
                    setSortBy(d);
                    setSortDir('desc');
                }
            });

        xLabels.append("text")
            .attr("transform", "rotate(-45)")
            .attr("text-anchor", "start")
            .attr("fill", d => sortBy === d ? "#fff" : "rgba(255,255,255,0.6)")
            .style("font-size", "10px")
            .style("font-weight", "700")
            .style("text-transform", "uppercase")
            .style("letter-spacing", "0.05em")
            .text(d => cleanLabel(d));

        // Add sort indicators
        xLabels.filter(d => sortBy === d)
            .append("text")
            .attr("x", 10)
            .attr("y", 10)
            .attr("fill", "white")
            .style("font-size", "10px")
            .text(sortDir === 'desc' ? "↓" : "↑");

        // Y-Axis Labels (Players)
        const radarColors = ["#38bdf8", "#818cf8", "#f472b6", "#fbbf24", "#34d399"];

        const yLabels = g.append("g")
            .attr("class", "y-axis")
            .selectAll(".y-label-group")
            .data(processedData)
            .enter()
            .append("g")
            .attr("transform", d => `translate(0, ${yScale(d.name) + yScale.bandwidth() / 2})`);

        // Color Indicator - Enhanced glow and size
        yLabels.append("circle")
            .attr("cx", -140)
            .attr("cy", 0)
            .attr("r", 5)
            .attr("fill", (d, i) => {
                const originalIndex = players.findIndex(p => p.player === d.name);
                return radarColors[originalIndex % radarColors.length];
            })
            .style("filter", "drop-shadow(0 0 6px currentColor)")
            .style("opacity", 0.9);

        // Player Name - Better Typography
        yLabels.append("text")
            .attr("x", -20)
            .attr("y", 0)
            .attr("dy", ".35em")
            .attr("text-anchor", "end")
            .attr("fill", "white")
            .style("font-size", "11px")
            .style("font-weight", "700")
            .style("letter-spacing", "0.02em")
            .style("text-shadow", "0 2px 4px rgba(0,0,0,0.5)")
            .text(d => d.name);

    }, [processedData, dimensions, selectedStats, sortBy, sortDir]);

    return (
        <div ref={containerRef} className="w-full h-full relative overflow-auto custom-scrollbar bg-[#0f1115] rounded-xl">
            <svg ref={svgRef} />

            {/* Tooltip */}
            {hoveredCell && (
                <div
                    className="fixed pointer-events-none z-[100] bg-black/90 backdrop-blur-md border border-white/20 p-3 rounded-lg shadow-2xl transition-opacity duration-200"
                    style={{
                        left: hoveredCell.x + 15,
                        top: hoveredCell.y - 40,
                    }}
                >
                    <div className="text-[10px] font-bold text-slate-400 uppercase tracking-tighter mb-1">
                        {hoveredCell.player} • {cleanLabel(hoveredCell.stat)}
                    </div>
                    <div className="flex items-end gap-2">
                        <span className="text-xl font-black text-white leading-none">
                            {formatStatValue(hoveredCell.stat, hoveredCell.val)}
                        </span>
                        <div className="flex flex-col">
                            <span className={`text-[9px] font-bold ${(hoveredCell.percentile > 0.5) ? 'text-emerald-400' : 'text-rose-400'}`}>
                                {(hoveredCell.percentile * 100).toFixed(0)}th Percentile
                            </span>
                        </div>
                    </div>
                </div>
            )}

            {/* Legend Overlay */}
            <div className="sticky bottom-6 left-1/2 -translate-x-1/2 flex items-center gap-6 bg-[#1a1c21]/80 backdrop-blur-xl px-8 py-4 rounded-full border border-white/10 shadow-2xl z-50">
                <div className="flex flex-col gap-1 items-center">
                    <span className="text-[8px] text-rose-500 font-black uppercase tracking-[0.2em]">Weakness</span>
                    <div className="w-48 h-2 rounded-full bg-gradient-to-r from-rose-500 via-yellow-500 to-emerald-500" />
                    <span className="text-[8px] text-emerald-500 font-black uppercase tracking-[0.2em]">Strength</span>
                </div>
                <div className="w-px h-8 bg-white/10" />
                <div className="text-[10px] text-slate-400 max-w-[120px] leading-tight font-medium italic">
                    Click stat labels to sort players
                </div>
            </div>
        </div>
    );
};

export default HeatmapStats;
