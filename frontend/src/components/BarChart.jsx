import React, { useEffect, useRef } from 'react';
import * as d3 from 'd3';
import { cleanLabel, formatStatValue, formatAxisTick, isBadStat, playerKey } from '../utils/statDisplay';

const BarChart = ({ data, stat, selectedPlayers = [] }) => {
    const svgRef = useRef();
    const containerRef = useRef();
    const tooltipRef = useRef();

    useEffect(() => {
        if (!data || !stat || data.length === 0) return;

        // Clear previous chart
        d3.select(svgRef.current).selectAll("*").remove();

        // Get container dimensions
        const container = containerRef.current;
        const containerWidth = container.clientWidth;
        const height = 500;
        const margin = { top: 40, right: 40, bottom: 120, left: 60 };

        // Filter and sort data by the stat
        // Remove the small slice to show more points as requested
        const sortedData = [...data]
            .filter(d => d[stat] !== undefined && d[stat] !== null)
            .sort((a, b) => (b[stat] || 0) - (a[stat] || 0));

        if (sortedData.length === 0) return;

        // Calculate Z-scores for the current stat across all players
        const values = sortedData.map(d => d[stat]);
        const mean = d3.mean(values);
        const std = d3.deviation(values) || 1;

        // Calculate dynamic width based on number of players
        // Ensure bars have a minimum width for readability
        const minBarWidth = 25;
        const totalContentWidth = Math.max(containerWidth - margin.left - margin.right, sortedData.length * minBarWidth);
        const width = totalContentWidth + margin.left + margin.right;

        // Create SVG
        const svg = d3.select(svgRef.current)
            .attr("width", width)
            .attr("height", height);

        const g = svg.append("g")
            .attr("transform", `translate(${margin.left},${margin.top})`);

        const chartWidth = totalContentWidth;
        const chartHeight = height - margin.top - margin.bottom;

        // Tooltip
        let tooltip = d3.select("body").select(".bar-chart-tooltip");
        if (tooltip.empty()) {
            tooltip = d3.select("body").append("div")
                .attr("class", "bar-chart-tooltip absolute hidden glass p-3 rounded-xl text-xs pointer-events-none z-50 text-white min-w-[180px] border border-white/10 shadow-2xl");
        }

        // Scales — use player_label (e.g. "Cameron Boozer '26") if present for display
        const xScale = d3.scaleBand()
            .domain(sortedData.map(playerKey))
            .range([0, chartWidth])
            .padding(0.3);

        const yScale = d3.scaleLinear()
            .domain([Math.min(0, d3.min(values)), d3.max(values) * 1.1])
            .range([chartHeight, 0]);

        const selectedNames = (selectedPlayers || []).map(playerKey);

        // Bars
        g.selectAll(".bar")
            .data(sortedData)
            .enter()
            .append("rect")
            .attr("class", "bar cursor-pointer transition-all duration-300")
            .attr("x", d => xScale(playerKey(d)))
            .attr("y", d => d[stat] >= 0 ? yScale(d[stat]) : yScale(0))
            .attr("width", xScale.bandwidth())
            .attr("height", d => Math.abs(yScale(0) - yScale(d[stat])))
            .attr("fill", d => selectedNames.includes(playerKey(d)) ? "#38bdf8" : "#818cf8")
            .attr("opacity", d => selectedNames.includes(playerKey(d)) ? 1 : 0.6)
            .attr("rx", 4)
            .on("mouseover", (event, d) => {
                const z = (d[stat] - mean) / std;
                const absZ = Math.abs(z);

                const isBad = isBadStat(stat);
                const effectiveZ = isBad ? -z : z;

                let badge = "";
                let color = "text-slate-400";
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
                    color = "text-slate-400";
                    arrows = "";
                } else if (effectiveZ >= -1.5) {
                    badge = "Low";
                    color = "text-rose-400";
                    arrows = "↓";
                } else if (effectiveZ >= -2.0) {
                    badge = "Very Low";
                    color = "text-rose-400";
                    arrows = "↓↓";
                } else {
                    badge = "Terrible";
                    color = "text-rose-400";
                    arrows = "↓↓↓";
                }

                const displayBadge = arrows ? `${arrows} ${badge}` : badge;

                d3.select(event.currentTarget)
                    .attr("opacity", 1)
                    .attr("stroke", "#fff")
                    .attr("stroke-width", 2);

                tooltip.classed("hidden", false)
                    .html(`
                        <div class="mb-2 border-b border-white/10 pb-2">
                            <div class="font-bold text-sm text-white">${d.player_label || d.player}</div>
                            <div class="text-[10px] text-slate-400 font-medium mt-0.5">${d.team || ''}</div>
                        </div>
                        <div class="flex justify-between items-center gap-4">
                            <span class="text-slate-400 uppercase text-[9px] font-bold tracking-wider">${cleanLabel(stat)}</span>
                            <span class="font-mono font-bold text-primary-400 text-xs">${formatStatValue(stat, d[stat])}</span>
                        </div>
                        <div class="mt-2 pt-2 border-t border-white/5 flex justify-between items-center">
                            <span class="text-[9px] text-slate-500 font-bold uppercase tracking-widest">Z-RATING</span>
                            <span class="${color} text-[10px] font-bold">${displayBadge}</span>
                        </div>
                    `);

                const tooltipNode = tooltip.node();
                const tooltipRect = tooltipNode.getBoundingClientRect();
                let x = event.pageX + 15;
                if (x + tooltipRect.width > window.innerWidth - 20) x = event.pageX - tooltipRect.width - 15;

                tooltip.style("left", x + "px")
                    .style("top", (event.pageY - 15) + "px");
            })
            .on("mouseout", (event, d) => {
                d3.select(event.currentTarget)
                    .attr("opacity", selectedNames.includes(playerKey(d)) ? 1 : 0.6)
                    .attr("stroke", "none");
                tooltip.classed("hidden", true);
            });

        // X Axis
        const xAxis = g.append("g")
            .attr("transform", `translate(0,${chartHeight})`) // Move to bottom
            .call(d3.axisBottom(xScale));

        xAxis.selectAll("text")
            .attr("transform", "rotate(-45)")
            .style("text-anchor", "end")
            .style("font-size", "9px")
            .style("font-weight", d => selectedNames.includes(d) ? "700" : "500")
            .style("fill", d => selectedNames.includes(d) ? "#fff" : "#64748b");

        // Y Axis
        const yAxisScale = d3.axisLeft(yScale)
            .ticks(8)
            .tickFormat(d => formatAxisTick(stat, d));

        g.append("g")
            .call(yAxisScale)
            .selectAll("text")
            .style("font-size", "10px")
            .style("fill", "#64748b");

        // Axis lines
        g.selectAll(".domain, .tick line")
            .style("stroke", "rgba(255,255,255,0.1)");

        // Add a prominent zero line if there are negative values
        if (d3.min(values) < 0) {
            g.append("line")
                .attr("x1", 0)
                .attr("x2", chartWidth)
                .attr("y1", yScale(0))
                .attr("y2", yScale(0))
                .attr("stroke", "rgba(255,255,255,0.4)")
                .attr("stroke-width", 1.5)
                .attr("stroke-dasharray", "4,4");
        }

    }, [data, stat, selectedPlayers]);

    return (
        <div ref={containerRef} className="w-full h-full overflow-x-auto custom-scrollbar-h">
            <svg ref={svgRef} className="min-w-full"></svg>
        </div>
    );
};

export default BarChart;
