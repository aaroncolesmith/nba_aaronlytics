import React, { useEffect, useRef, useState, useMemo } from 'react';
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

const PCAPlot = ({
    data,
    loadings,
    globalTopDriver,
    onPlayerSelect,
    selectedPlayerNames = [],
    comparisonMode = false,
    targetPlayer = null,
    comparisonPlayers = [],
    zoomState = null,
    onZoomChange = null,
    pinnedStats = []  // Stats that always show in tooltips for every player
}) => {
    const svgRef = useRef();
    const [dimensions, setDimensions] = useState({ width: 0, height: 0 });
    const [showStatLabels, setShowStatLabels] = useState(true);
    const [showPlayerLabels, setShowPlayerLabels] = useState(true);
    const containerRef = useRef();

    // Player search state
    const [searchQuery, setSearchQuery] = useState('');
    const [searchedPlayers, setSearchedPlayers] = useState([]);
    const [showSearchDropdown, setShowSearchDropdown] = useState(false);
    const searchInputRef = useRef();

    // Initialize with stored state if available
    const zoomTransformRef = useRef(zoomState || d3.zoomIdentity);

    const selectedPlayerNamesArr = Array.isArray(selectedPlayerNames) ? selectedPlayerNames : (selectedPlayerNames ? [selectedPlayerNames] : []);

    // Filter players for search autocomplete
    const searchSuggestions = useMemo(() => {
        if (!searchQuery || searchQuery.length < 2 || !data) return [];
        const query = searchQuery.toLowerCase();
        return data
            .filter(d => d.player && d.player.toLowerCase().includes(query))
            .filter(d => !searchedPlayers.includes(d.player))
            .slice(0, 8);
    }, [searchQuery, data, searchedPlayers]);

    // Add a player to searched list
    const addSearchedPlayer = (playerName) => {
        if (!searchedPlayers.includes(playerName)) {
            setSearchedPlayers([...searchedPlayers, playerName]);
        }
        setSearchQuery('');
        setShowSearchDropdown(false);
    };

    // Remove a player from searched list
    const removeSearchedPlayer = (playerName) => {
        setSearchedPlayers(searchedPlayers.filter(p => p !== playerName));
    };

    // Clear all searched players
    const clearSearchedPlayers = () => {
        setSearchedPlayers([]);
        setSearchQuery('');
    };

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

    // Close dropdown when clicking outside
    useEffect(() => {
        const handleClickOutside = (event) => {
            if (searchInputRef.current && !searchInputRef.current.contains(event.target)) {
                setShowSearchDropdown(false);
            }
        };
        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, []);

    useEffect(() => {
        if (!data || !svgRef.current || dimensions.width === 0 || dimensions.height === 0) return;

        const svg = d3.select(svgRef.current);
        svg.selectAll("*").remove();

        const margin = { top: 60, right: 80, bottom: 60, left: 60 };
        const width = dimensions.width - margin.left - margin.right;
        const height = dimensions.height - margin.top - margin.bottom;

        // Scales
        const xExtent = d3.extent(data, d => d.pca_x || 0);
        const yExtent = d3.extent(data, d => d.pca_y || 0);
        const xPadding = (xExtent[1] - xExtent[0]) * 0.1 || 1;
        const yPadding = (yExtent[1] - yExtent[0]) * 0.1 || 1;

        const xBase = d3.scaleLinear()
            .domain([xExtent[0] - xPadding, xExtent[1] + xPadding])
            .range([0, width]);

        const yBase = d3.scaleLinear()
            .domain([yExtent[0] - yPadding, yExtent[1] + yPadding])
            .range([height, 0]);

        // Container
        const chartWrapper = svg.append("g")
            .attr("transform", `translate(${margin.left},${margin.top})`);

        // Clip path to keep points inside axes
        const defs = svg.append("defs");
        defs.append("clipPath")
            .attr("id", "clip")
            .append("rect")
            .attr("width", width)
            .attr("height", height);

        // Add pulsing glow filter for searched players
        const glowFilter = defs.append("filter")
            .attr("id", "searchGlow")
            .attr("x", "-100%")
            .attr("y", "-100%")
            .attr("width", "300%")
            .attr("height", "300%");

        glowFilter.append("feGaussianBlur")
            .attr("stdDeviation", "3")
            .attr("result", "coloredBlur");

        const feMerge = glowFilter.append("feMerge");
        feMerge.append("feMergeNode").attr("in", "coloredBlur");
        feMerge.append("feMergeNode").attr("in", "SourceGraphic");

        const mainGroup = chartWrapper.append("g")
            .attr("clip-path", "url(#clip)");

        // Layers
        const gridG = mainGroup.append("g").attr("class", "grid-layer");
        const loadingG = mainGroup.append("g").attr("class", "loadings-layer");
        const labelG = mainGroup.append("g").attr("class", "labels-layer");
        const searchLabelG = mainGroup.append("g").attr("class", "search-labels-layer"); // New layer for searched player labels
        const pointG = mainGroup.append("g").attr("class", "points-layer");
        const searchHighlightG = mainGroup.append("g").attr("class", "search-highlight-layer"); // Top layer for search highlights

        // Tooltip
        d3.selectAll(".pca-tooltip").remove();
        const tooltip = d3.select("body").append("div")
            .attr("class", "pca-tooltip absolute hidden glass p-3 rounded-xl text-xs pointer-events-none z-50 text-white min-w-[200px] border border-white/10 shadow-2xl");

        const colorScale = d3.scaleOrdinal()
            .domain([0, 1, 2, 3, 4])
            .range(["#38bdf8", "#818cf8", "#f472b6", "#fbbf24", "#34d399"]);

        // Create Quadtree for density and interaction
        const updatePlot = (transform) => {
            const newX = transform.rescaleX(xBase);
            const newY = transform.rescaleY(yBase);

            // Grid
            gridG.selectAll("*").remove();
            gridG.append("g")
                .attr("class", "opacity-10")
                .attr("transform", `translate(0,${height})`)
                .call(d3.axisBottom(newX).ticks(5).tickSize(-height).tickFormat(""));
            gridG.append("g")
                .attr("class", "opacity-10")
                .call(d3.axisLeft(newY).ticks(5).tickSize(-width).tickFormat(""));

            // Zero Lines
            gridG.append("line")
                .attr("x1", newX(0)).attr("x2", newX(0))
                .attr("y1", 0).attr("y2", height)
                .attr("stroke", "rgba(255,255,255,0.1)").attr("stroke-dasharray", "4,4");
            gridG.append("line")
                .attr("x1", 0).attr("x2", width)
                .attr("y1", newY(0)).attr("y2", newY(0))
                .attr("stroke", "rgba(255,255,255,0.1)").attr("stroke-dasharray", "4,4");

            // Loadings
            if (showStatLabels && loadings) {
                loadingG.selectAll("*").remove();
                const arrowScale = Math.min(width, height) / 4;
                loadings.forEach(l => {
                    const lx = l.x * arrowScale;
                    const ly = -l.y * arrowScale;
                    const tx = newX(0) + lx;
                    const ty = newY(0) + ly;

                    loadingG.append("text")
                        .attr("x", tx).attr("y", ty)
                        .text(l.feature.toUpperCase().replace("_PG", ""))
                        .attr("font-size", "10px").attr("font-weight", "700")
                        .attr("fill", "rgba(255,255,255,0.2)").attr("text-anchor", "middle");
                });
            }

            // Labels with density (excluding searched players - they get their own layer)
            labelG.selectAll("*").remove();
            if (showPlayerLabels) {
                const searchRadius = 30;
                const tree = d3.quadtree().x(d => newX(d.pca_x)).y(d => newY(d.pca_y)).addAll(data);

                const playersToLabel = comparisonMode
                    ? data.filter(d => d.player === targetPlayer || comparisonPlayers.includes(d.player))
                    : data.filter(d => !searchedPlayers.includes(d.player)); // Exclude searched players from density-based labels

                labelG.selectAll(".plabel")
                    .data(playersToLabel)
                    .enter()
                    .append("text")
                    .attr("x", d => newX(d.pca_x))
                    .attr("y", d => newY(d.pca_y) - 10)
                    .text(d => d.player)
                    .attr("font-size", "10px")
                    .attr("text-anchor", "middle")
                    .attr("fill", d => {
                        let count = 0;
                        const x = newX(d.pca_x), y = newY(d.pca_y);
                        tree.visit((node, x1, y1, x2, y2) => {
                            if (!node.length) {
                                do {
                                    const d2 = node.data;
                                    const dx = newX(d2.pca_x) - x, dy = newY(d2.pca_y) - y;
                                    if (dx * dx + dy * dy < searchRadius * searchRadius) count++;
                                } while (node = node.next);
                            }
                            return x1 > x + searchRadius || x2 < x - searchRadius || y1 > y + searchRadius || y2 < y - searchRadius;
                        });
                        const isPrimary = (selectedPlayerNamesArr || []).includes(d.player) || d.player === targetPlayer;
                        return isPrimary ? "rgba(255,255,255,1)" : `rgba(255,255,255,${Math.max(0.1, 0.9 - (count - 1) * 0.15)})`;
                    })
                    .attr("font-weight", d => ((selectedPlayerNamesArr || []).includes(d.player) || d.player === targetPlayer) ? "700" : "400");
            }

            // Searched player labels - always visible with special styling
            searchLabelG.selectAll("*").remove();
            const searchedPlayerData = data.filter(d => searchedPlayers.includes(d.player));

            searchLabelG.selectAll(".search-label")
                .data(searchedPlayerData)
                .enter()
                .append("text")
                .attr("class", "search-label")
                .attr("x", d => newX(d.pca_x))
                .attr("y", d => newY(d.pca_y) - 14)
                .text(d => d.player)
                .attr("font-size", "11px")
                .attr("font-weight", "700")
                .attr("text-anchor", "middle")
                .attr("fill", "#fbbf24")
                .style("text-shadow", "0 0 8px rgba(251, 191, 36, 0.8), 0 0 16px rgba(251, 191, 36, 0.4)");

            // Points
            pointG.selectAll(".dot").remove();
            pointG.selectAll(".dot")
                .data(data)
                .enter()
                .append("circle")
                .attr("class", "dot cursor-pointer transition-colors")
                .attr("cx", d => newX(d.pca_x || 0))
                .attr("cy", d => newY(d.pca_y || 0))
                .attr("r", d => {
                    const isSelected = (selectedPlayerNamesArr || []).includes(d.player) || d.player === targetPlayer;
                    const isSearched = searchedPlayers.includes(d.player);
                    return isSearched ? 7 : (isSelected ? 6 : 4.5);
                })
                .attr("fill", d => colorScale(d.cluster))
                .attr("stroke", d => {
                    const isSearched = searchedPlayers.includes(d.player);
                    if (isSearched) return "#fbbf24";
                    return ((selectedPlayerNamesArr || []).includes(d.player) || d.player === targetPlayer) ? "#fff" : "rgba(0,0,0,0.3)";
                })
                .attr("stroke-width", d => {
                    const isSearched = searchedPlayers.includes(d.player);
                    if (isSearched) return 3;
                    return ((selectedPlayerNamesArr || []).includes(d.player) || d.player === targetPlayer) ? 2 : 1;
                })
                .attr("fill-opacity", d => {
                    const isSearched = searchedPlayers.includes(d.player);
                    if (isSearched) return 1;
                    if (comparisonMode) {
                        return (d.player === targetPlayer || comparisonPlayers.includes(d.player)) ? 0.9 : 0.35;
                    }
                    // Dim other players when we have searched players
                    if (searchedPlayers.length > 0 && !searchedPlayers.includes(d.player)) {
                        return 0.25;
                    }
                    return (selectedPlayerNamesArr.length > 0 && !selectedPlayerNamesArr.includes(d.player)) ? 0.2 : 0.7;
                })
                .on("mouseover", (event, d) => {
                    const impactStats = d.top_impact_stats || [];

                    // Helper to get the best value for a stat key
                    const getStatValue = (key) => {
                        // Try _pg, _per_36, or base key
                        if (d[`${key}_pg`] !== undefined) return d[`${key}_pg`];
                        if (d[`${key}_per_36`] !== undefined) return d[`${key}_per_36`];
                        return d[key] || 0;
                    };

                    // Build pinned stats list (always shown first)
                    const pinnedStatsData = pinnedStats.map(key => {
                        const baseKey = key.replace('_pg', '').replace('_per_36', '');
                        const val = getStatValue(baseKey);

                        // Calculate Z-score relative to current data for consistency
                        const allValues = data.map(p => {
                            if (p[`${baseKey}_pg`] !== undefined) return p[`${baseKey}_pg`];
                            if (p[`${baseKey}_per_36`] !== undefined) return p[`${baseKey}_per_36`];
                            return p[baseKey] || 0;
                        });
                        const mean = d3.mean(allValues);
                        const std = d3.deviation(allValues) || 1;
                        const z = (val - mean) / std;

                        return {
                            feature: key,
                            value: val,
                            z_score: z,
                            isPinned: true
                        };
                    });

                    // Get player-specific impact stats
                    let playerSpecificStats = [];
                    if (impactStats.length > 0) {
                        // Filter out any stats that are already pinned
                        const pinnedBaseKeys = pinnedStats.map(k => k.replace('_pg', '').replace('_per_36', ''));
                        playerSpecificStats = impactStats
                            .filter(s => !pinnedBaseKeys.includes(s.feature.replace('_pg', '').replace('_per_36', '')))
                            .slice(0, 5)
                            .map(s => ({
                                ...s,
                                isPinned: false
                            }));
                    } else {
                        // Fallback: Show core stats from raw data
                        const coreKeys = ['pts', 'trb', 'ast', 'stl', 'blk'];
                        const pinnedBaseKeys = pinnedStats.map(k => k.replace('_pg', '').replace('_per_36', ''));
                        playerSpecificStats = coreKeys
                            .filter(k => !pinnedBaseKeys.includes(k))
                            .map(k => ({
                                feature: k,
                                value: getStatValue(k),
                                isPinned: false
                            }));
                    }

                    // Combine: pinned stats first, then player-specific
                    const statsToShow = [...pinnedStatsData, ...playerSpecificStats];

                    // Helper to render z-score indicator
                    const renderZScoreIndicator = (stat) => {
                        if (stat.z_score === undefined) return '';
                        const z = stat.z_score;

                        const isBadStat = (s) => {
                            const l = s.toLowerCase();
                            if (l.includes('ast_to_tov')) return false;
                            return l.includes('tov') || l.includes('pf') || l.includes('missed') || l.includes('drtg');
                        };

                        const isBad = isBadStat(stat.feature);
                        const effectiveZ = isBad ? -z : z;

                        let badge = "";
                        let color = "";
                        let arrows = "";

                        if (effectiveZ > 2.0) {
                            badge = "Elite";
                            color = "text-emerald-400";
                            arrows = "↑↑";
                        } else if (effectiveZ > 1.5) {
                            badge = "Very High";
                            color = "text-emerald-400";
                            arrows = "↑";
                        } else if (effectiveZ > 1.0) {
                            badge = "High";
                            color = "text-emerald-400";
                            arrows = "↑";
                        } else if (effectiveZ >= -1.0) {
                            badge = "Average";
                            color = "text-slate-500";
                            arrows = "";
                        } else if (effectiveZ >= -1.5) {
                            badge = "Below Average";
                            color = "text-rose-400";
                            arrows = "↓";
                        } else if (effectiveZ >= -2.0) {
                            badge = "Low";
                            color = "text-rose-400";
                            arrows = "↓";
                        } else {
                            badge = "Terrible";
                            color = "text-rose-400";
                            arrows = "↓↓";
                        }

                        const display = arrows ? `${arrows} ${badge}` : badge;
                        return `<span class="${color} text-[8px] ml-1 font-bold">${display}</span>`;
                    };

                    tooltip.classed("hidden", false)
                        .html(`
                            <div class="mb-2 border-b border-white/10 pb-2">
                                <div class="font-bold text-sm text-white">${d.player}</div>
                                <div class="text-[10px] text-slate-400 font-medium mt-0.5">
                                    <span class="text-white">${d.team || ''}</span>
                                    ${d.year ? `<span class="mx-1.5 opacity-50">•</span><span>${d.year}</span>` : ''}
                                </div>
                            </div>
                            ${pinnedStatsData.length > 0 ? `
                                <div class="mb-2 pb-2 border-b border-amber-500/20">
                                    <div class="text-[8px] text-amber-500 font-bold uppercase tracking-widest mb-1">📌 Pinned</div>
                                    <div class="space-y-1">
                                        ${pinnedStatsData.map(s => `
                                             <div class="flex justify-between gap-6 items-center">
                                                 <span class="text-amber-400/80 capitalize text-[10px] font-bold tracking-wider flex items-center">
                                                    ${cleanLabel(s.feature)}${renderZScoreIndicator(s)}
                                                 </span>
                                                 <span class="font-mono font-bold text-amber-400 text-xs">${formatStatValue(s.feature, s.value)}</span>
                                             </div>
                                         `).join('')}
                                    </div>
                                </div>
                            ` : ''}
                            <div class="space-y-1">
                                ${playerSpecificStats.length > 0 ? `
                                    <div class="text-[8px] text-slate-500 font-bold uppercase tracking-widest mb-1">🎯 Standout Stats</div>
                                ` : ''}
                                ${playerSpecificStats.map(s => `
                                     <div class="flex justify-between gap-4 items-center">
                                         <span class="text-slate-400 capitalize text-[10px] font-bold tracking-wider flex items-center">
                                            ${cleanLabel(s.feature)}${renderZScoreIndicator(s)}
                                         </span>
                                         <span class="font-mono font-bold text-primary-400 text-xs">${formatStatValue(s.feature, s.value)}</span>
                                     </div>
                                 `).join('')}
                            </div>
                        `);

                    // Smart tooltip positioning to avoid cutting off at screen edges
                    const tooltipNode = tooltip.node();
                    const tooltipRect = tooltipNode.getBoundingClientRect();
                    const viewportWidth = window.innerWidth;
                    const viewportHeight = window.innerHeight;

                    let tooltipX = event.pageX + 15;
                    let tooltipY = event.pageY - 15;

                    // Check if tooltip goes off the right edge
                    if (tooltipX + tooltipRect.width > viewportWidth - 10) {
                        tooltipX = event.pageX - tooltipRect.width - 15;
                    }

                    // Check if tooltip goes off the bottom edge (most common issue)
                    if (tooltipY + tooltipRect.height > viewportHeight - 10) {
                        // Position above the cursor
                        tooltipY = event.pageY - tooltipRect.height - 15;
                    }

                    // Check if tooltip goes off the top edge (rare, but possible when positioned above)
                    if (tooltipY < 10) {
                        tooltipY = 10;
                    }

                    // Check if tooltip goes off the left edge
                    if (tooltipX < 10) {
                        tooltipX = 10;
                    }

                    tooltip
                        .style("left", tooltipX + "px")
                        .style("top", tooltipY + "px");

                    // Highlight dot
                    d3.select(event.currentTarget)
                        .attr("r", 8)
                        .attr("stroke", "#fff")
                        .attr("stroke-width", 2)
                        .attr("fill-opacity", 1);
                })
                .on("mousemove", (event) => {
                    const tooltipNode = tooltip.node();
                    const tooltipRect = tooltipNode.getBoundingClientRect();
                    const viewportWidth = window.innerWidth;
                    const viewportHeight = window.innerHeight;

                    let tooltipX = event.pageX + 15;
                    let tooltipY = event.pageY - 15;

                    if (tooltipX + tooltipRect.width > viewportWidth - 10) {
                        tooltipX = event.pageX - tooltipRect.width - 15;
                    }
                    if (tooltipY + tooltipRect.height > viewportHeight - 10) {
                        tooltipY = event.pageY - tooltipRect.height - 15;
                    }
                    if (tooltipY < 10) tooltipY = 10;
                    if (tooltipX < 10) tooltipX = 10;

                    tooltip
                        .style("left", tooltipX + "px")
                        .style("top", tooltipY + "px");
                })
                .on("mouseout", (event, d) => {
                    tooltip.classed("hidden", true);
                    const isSelected = (selectedPlayerNamesArr || []).includes(d.player) || d.player === targetPlayer;
                    const isSearched = searchedPlayers.includes(d.player);
                    d3.select(event.currentTarget)
                        .attr("r", isSearched ? 7 : (isSelected ? 6 : 4.5))
                        .attr("stroke", isSearched ? "#fbbf24" : (isSelected ? "#fff" : "rgba(0,0,0,0.3)"))
                        .attr("stroke-width", isSearched ? 3 : (isSelected ? 2 : 1))
                        .attr("fill-opacity", d => {
                            if (searchedPlayers.includes(d.player)) return 1;
                            if (comparisonMode) return (d.player === targetPlayer || comparisonPlayers.includes(d.player)) ? 0.9 : 0.35;
                            if (searchedPlayers.length > 0 && !searchedPlayers.includes(d.player)) return 0.25;
                            return (selectedPlayerNamesArr.length > 0 && !selectedPlayerNamesArr.includes(d.player)) ? 0.2 : 0.7;
                        });
                })
                .on("click", (event, d) => onPlayerSelect(d));

            // Search highlight rings (pulsing effect)
            searchHighlightG.selectAll("*").remove();
            searchHighlightG.selectAll(".search-ring")
                .data(searchedPlayerData)
                .enter()
                .append("circle")
                .attr("class", "search-ring")
                .attr("cx", d => newX(d.pca_x || 0))
                .attr("cy", d => newY(d.pca_y || 0))
                .attr("r", 12)
                .attr("fill", "none")
                .attr("stroke", "#fbbf24")
                .attr("stroke-width", 2)
                .attr("stroke-opacity", 0.6)
                .attr("filter", "url(#searchGlow)")
                .style("animation", "pulse 2s ease-in-out infinite");
        };

        // Zoom Logic
        const zoom = d3.zoom()
            .scaleExtent([0.5, 20])
            .on("zoom", (event) => {
                zoomTransformRef.current = event.transform;
                updatePlot(event.transform);
            })
            .on("end", (event) => {
                // Update parent state only on interaction end to avoid performance issues
                if (onZoomChange) {
                    onZoomChange(event.transform);
                }
            });

        svg.call(zoom);

        // Apply saved transform on mount
        if (zoomTransformRef.current !== d3.zoomIdentity) {
            svg.call(zoom.transform, zoomTransformRef.current);
        } else {
            updatePlot(d3.zoomIdentity);
        }

        // Double click reset
        svg.on("dblclick.zoom", () => {
            const identity = d3.zoomIdentity;
            svg.transition().duration(750)
                .call(zoom.transform, identity)
                .on("end", () => {
                    zoomTransformRef.current = identity;
                    if (onZoomChange) onZoomChange(identity);
                });
        });

        return () => {
            d3.selectAll(".pca-tooltip").remove();
        };
    }, [data, loadings, dimensions, selectedPlayerNamesArr, showStatLabels, showPlayerLabels, comparisonMode, targetPlayer, comparisonPlayers, searchedPlayers]); // Added searchedPlayers

    return (
        <div ref={containerRef} className="w-full h-full relative bg-[#0f1115] overflow-hidden">
            {/* CSS for pulse animation */}
            <style>{`
                @keyframes pulse {
                    0%, 100% { opacity: 0.6; transform: scale(1); }
                    50% { opacity: 0.3; transform: scale(1.3); }
                }
                .search-ring {
                    transform-origin: center;
                    transform-box: fill-box;
                }
            `}</style>

            {/* Player Search - Top Left */}
            <div className="absolute top-4 left-6 z-20" ref={searchInputRef}>
                <div className="flex flex-col gap-2">
                    {/* Search Input */}
                    <div className="relative">
                        <input
                            type="text"
                            value={searchQuery}
                            onChange={(e) => {
                                setSearchQuery(e.target.value);
                                setShowSearchDropdown(true);
                            }}
                            onFocus={() => setShowSearchDropdown(true)}
                            placeholder="Search players..."
                            className="w-56 bg-black/60 backdrop-blur-md border border-white/20 rounded-lg px-3 py-2 text-xs text-white placeholder-slate-500 outline-none focus:border-amber-500/50 transition-all"
                        />
                        <svg className="absolute right-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                        </svg>

                        {/* Search Dropdown */}
                        {showSearchDropdown && searchSuggestions.length > 0 && (
                            <div className="absolute top-full left-0 right-0 mt-1 bg-[#1a1a1f] border border-white/10 rounded-xl shadow-2xl max-h-64 overflow-y-auto z-50">
                                {searchSuggestions.map((player, idx) => (
                                    <button
                                        key={idx}
                                        onClick={() => addSearchedPlayer(player.player)}
                                        className="w-full px-3 py-2.5 text-left hover:bg-amber-500/10 transition-all border-b border-white/5 last:border-0 flex items-center justify-between group"
                                    >
                                        <div>
                                            <div className="font-bold text-white text-xs">{player.player}</div>
                                            <div className="text-[9px] text-slate-500">{player.team} {player.year && `• ${player.year}`}</div>
                                        </div>
                                        <span className="text-amber-500 text-[9px] font-bold uppercase opacity-0 group-hover:opacity-100 transition-opacity">
                                            Find
                                        </span>
                                    </button>
                                ))}
                            </div>
                        )}
                    </div>

                    {/* Searched Player Tags */}
                    {searchedPlayers.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 max-w-72">
                            {searchedPlayers.map((playerName) => (
                                <div
                                    key={playerName}
                                    className="flex items-center gap-1.5 bg-amber-500/20 border border-amber-500/40 rounded-lg px-2 py-1 group"
                                >
                                    <span className="text-amber-400 text-[10px] font-bold">{playerName}</span>
                                    <button
                                        onClick={() => removeSearchedPlayer(playerName)}
                                        className="text-amber-500/60 hover:text-amber-300 transition-colors"
                                    >
                                        <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                                        </svg>
                                    </button>
                                </div>
                            ))}
                            {searchedPlayers.length > 1 && (
                                <button
                                    onClick={clearSearchedPlayers}
                                    className="text-[9px] text-slate-500 hover:text-white uppercase font-bold px-2 py-1 transition-colors"
                                >
                                    Clear All
                                </button>
                            )}
                        </div>
                    )}
                </div>
            </div>

            {/* Controls Layer - Right side */}
            <div className="absolute top-4 right-6 z-20 flex gap-2">
                <button
                    onClick={() => setShowPlayerLabels(!showPlayerLabels)}
                    className={`px-3 py-1.5 rounded-lg text-[9px] font-bold uppercase tracking-widest transition-all ${showPlayerLabels
                        ? 'bg-primary-500/20 border border-primary-500/50 text-primary-400 hover:bg-primary-500/30'
                        : 'bg-white/5 border border-white/10 text-slate-500 hover:bg-white/10'
                        }`}
                >
                    {showPlayerLabels ? 'Hide Names' : 'Show Names'}
                </button>
                <button
                    onClick={() => setShowStatLabels(!showStatLabels)}
                    className={`px-3 py-1.5 rounded-lg text-[9px] font-bold uppercase tracking-widest transition-all ${showStatLabels
                        ? 'bg-primary-500/20 border border-primary-500/50 text-primary-400 hover:bg-primary-500/30'
                        : 'bg-white/5 border border-white/10 text-slate-500 hover:bg-white/10'
                        }`}
                >
                    {showStatLabels ? 'Hide Stats' : 'Show Stats'}
                </button>
            </div>

            <svg ref={svgRef} className="w-full h-full" viewBox={`0 0 ${dimensions.width} ${dimensions.height}`} />

            {/* Legend */}
            <div className="absolute bottom-4 right-4 flex items-center gap-3 bg-black/40 backdrop-blur-md p-2 px-4 rounded-xl border border-white/5 shadow-xl z-20">
                <div className="flex items-center gap-1.5">
                    <div className="w-2 h-2 rounded-full bg-white shadow-[0_0_8px_rgba(255,255,255,0.5)]" />
                    <span className="text-[9px] text-white font-bold uppercase tracking-widest">Active Target</span>
                </div>
                <div className="flex items-center gap-1.5 border-l border-white/10 pl-3">
                    <div className="w-2 h-2 rounded-full bg-pink-500 shadow-[0_0_8px_rgba(244,114,182,0.5)]" />
                    <span className="text-[9px] text-pink-400 font-bold uppercase tracking-widest">Similar Match</span>
                </div>
                {searchedPlayers.length > 0 && (
                    <div className="flex items-center gap-1.5 border-l border-white/10 pl-3">
                        <div className="w-2 h-2 rounded-full bg-amber-500 shadow-[0_0_8px_rgba(251,191,36,0.5)]" />
                        <span className="text-[9px] text-amber-400 font-bold uppercase tracking-widest">Search Result</span>
                    </div>
                )}
            </div>
        </div>
    );
};

export default PCAPlot;
