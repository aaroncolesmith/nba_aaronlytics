import React, { useMemo } from 'react';
import { Radar, RadarChart, PolarGrid, PolarAngleAxis, PolarRadiusAxis, ResponsiveContainer, Tooltip } from 'recharts';
import { cleanLabel, formatStatValue, playerKey } from '../utils/statDisplay';

const CustomTooltip = ({ active, payload, label }) => {
    if (active && payload && payload.length) {
        return (
            <div className="glass p-3 rounded-xl border border-white/10 shadow-2xl">
                <p className="text-white font-bold mb-2 text-sm">{label}</p>
                <div className="space-y-1">
                    {payload.map((entry, index) => {
                        // Get raw value from payload using entry.dataKey
                        const rawVal = entry.payload[`${entry.dataKey}_raw`];
                        const fullKey = entry.payload.fullKey || '';

                        return (
                            <div key={index} className="flex justify-between items-center gap-4">
                                <span style={{ color: entry.color }} className="text-[11px] font-medium">
                                    {entry.name}:
                                </span>
                                <span className="text-white font-mono text-[11px]">
                                    {formatStatValue(fullKey, rawVal !== undefined ? rawVal : (entry.value || 0))}
                                </span>
                            </div>
                        );
                    })}
                </div>
            </div>
        );
    }
    return null;
};

const RadarStats = ({ players, selectedStats, allPlayersData }) => {
    // Calculate dynamic maxes for each stat to normalize properly. Hooks must run on every
    // render, so this sits above the early return below.
    const dynamicMaxes = useMemo(() => {
        if (!allPlayersData || allPlayersData.length === 0 || !selectedStats) return {};
        const maxes = {};
        selectedStats.forEach(stat => {
            const values = allPlayersData.map(p => {
                const val = p[stat] !== undefined ? p[stat] : (p[stat.replace('_pg', '')] || 0);
                return val;
            });
            maxes[stat] = Math.max(...values, 0.1); // Avoid 0
        });
        return maxes;
    }, [allPlayersData, selectedStats]);

    if (!players || players.length === 0 || !selectedStats || selectedStats.length === 0) return null;

    const statsToShow = selectedStats.map(key => ({
        key,
        label: cleanLabel(key)
    }));

    // Helper to normalize data for radar (0 to 100)
    const getRadarData = () => {
        return statsToShow.map(stat => {
            const point = {
                subject: stat.label,
                fullKey: stat.key
            };
            players.forEach((player, i) => {
                // Try both per-game and raw key
                const rawKey = stat.key.replace('_pg', '');
                const val = player[stat.key] !== undefined ? player[stat.key] : (player[rawKey] !== undefined ? player[rawKey] : 0);
                const max = dynamicMaxes[stat.key] || 1;

                // Use a stable slug for the dataKey to avoid issues with spaces/special characters
                const playerSlug = `p_${i}`;
                point[playerSlug] = Math.min(100, (val / max) * 100);
                point[`${playerSlug}_raw`] = val;
            });
            return point;
        });
    };

    const data = getRadarData();
    const colors = ["#38bdf8", "#818cf8", "#f472b6", "#fbbf24", "#34d399"];

    return (
        <ResponsiveContainer width="100%" height="100%">
            <RadarChart cx="50%" cy="50%" outerRadius="75%" data={data}>
                <PolarGrid
                    stroke="rgba(255,255,255,0.15)"
                    strokeWidth={1}
                />
                <PolarAngleAxis
                    dataKey="subject"
                    tick={{
                        fill: 'rgba(255,255,255,0.6)',
                        fontSize: 11,
                        fontWeight: 600
                    }}
                />
                <PolarRadiusAxis
                    angle={90}
                    domain={[0, 100]}
                    tick={false}
                    axisLine={false}
                />
                {players.map((player, i) => (
                    <Radar
                        key={playerKey(player)}
                        name={playerKey(player)}
                        dataKey={`p_${i}`}
                        stroke={colors[i % colors.length]}
                        fill={colors[i % colors.length]}
                        fillOpacity={0.15}
                        strokeWidth={2.5}
                        animationDuration={400}
                    />
                ))}
                <Tooltip content={<CustomTooltip />} />
            </RadarChart>
        </ResponsiveContainer>
    );
};

export default RadarStats;
