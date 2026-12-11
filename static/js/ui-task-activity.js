/* Created-task counts stay stacked by volume, never normalized to a 100% bar height. */
(() => {
    'use strict';
    const interval = document.getElementById('taskInterval');
    if (!interval) return;
    interval.addEventListener('change', () => interval.form.requestSubmit());
    const canvas = document.getElementById('taskActivityChart');
    if (!canvas) return;
    let chart;
    let chartConfig;
    function applyTheme() {
        const theme = getComputedStyle(document.documentElement);
        const pixel = document.createElement('canvas');
        pixel.width = pixel.height = 1;
        const context = pixel.getContext('2d', {willReadFrequently: true});
        function color(key) {
            context.clearRect(0, 0, 1, 1);
            context.fillStyle = theme.getPropertyValue(key).trim();
            context.fillRect(0, 0, 1, 1);
            const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
            return `rgb(${r}, ${g}, ${b})`;
        }
        chartConfig.data.datasets[0].backgroundColor = color('--sb-ui-hva-rail');
        chartConfig.data.datasets[1].backgroundColor = color('--sb-ui-task-rail');
        chartConfig.options.plugins.legend.labels.color = color('--sb-ui-ink');
        for (const scale of Object.values(chartConfig.options.scales)) {
            scale.ticks.color = color('--sb-ui-muted');
            scale.ticks.font = {
                family: theme.getPropertyValue('--sb-ui-font').trim(), size: 11,
            };
            scale.grid.color = color('--sb-ui-line');
            scale.title.color = color('--sb-ui-muted');
        }
        if (chart) chart.destroy();
        chart = new window.Chart(canvas, chartConfig);
    }
    try {
        const buckets = JSON.parse(document.getElementById('taskActivityData').textContent);
        if (!Array.isArray(buckets) || buckets.some(bucket =>
            !/^\d{4}-\d{2}-\d{2}$/.test(bucket.start) ||
            ![bucket.hva, bucket.non_hva, bucket.total].every(value =>
                Number.isInteger(value) && value >= 0) ||
            ![bucket.hva_percent, bucket.non_hva_percent].every(value =>
                Number.isFinite(value) && value >= 0 && value <= 100) ||
            bucket.hva + bucket.non_hva !== bucket.total)) {
            throw new Error('Invalid task creation histogram.');
        }
        if (typeof window.Chart !== 'function') {
            throw new Error('The task chart library could not load.');
        }
        const plot = document.getElementById('taskChartPlot');
        plot.style.width = `${Math.min(16000, Math.max(640, buckets.length * 10))}px`;
        chartConfig = {
            type: 'bar',
            data: {
                labels: buckets.map(bucket => bucket.start),
                datasets: [
                    {label: 'HVAs', data: buckets.map(bucket => bucket.hva)},
                    {label: 'Non-HVAs', data: buckets.map(bucket => bucket.non_hva)},
                ],
            },
            options: {
                responsive: true, maintainAspectRatio: false, animation: false,
                interaction: {mode: 'index', intersect: false},
                plugins: {
                    colors: {enabled: false},
                    legend: {position: 'top', align: 'start', onClick: null,
                        labels: {boxWidth: 12, boxHeight: 12}},
                    tooltip: {callbacks: {
                        title: items => `${interval.value === 'weekly' ? 'Week starting ' :
                            interval.value === 'monthly' ? 'Month starting ' : ''}` +
                            `${buckets[items[0].dataIndex].start} (UTC)`,
                        label: item => {
                            const bucket = buckets[item.dataIndex];
                            const count = item.datasetIndex === 0 ? bucket.hva : bucket.non_hva;
                            const percentage = item.datasetIndex === 0 ?
                                bucket.hva_percent : bucket.non_hva_percent;
                            return `${item.dataset.label}: ${count} (${percentage.toFixed(1)}%)`;
                        },
                        footer: items => `Total tasks: ${buckets[items[0].dataIndex].total}`,
                    }},
                },
                scales: {
                    x: {stacked: true, grid: {display: false},
                        ticks: {maxRotation: 45, autoSkip: true},
                        title: {display: true, text: 'Creation period (UTC)'}},
                    y: {stacked: true, beginAtZero: true, grid: {},
                        ticks: {precision: 0},
                        title: {display: true, text: 'Tasks created'}},
                },
            },
        };
        applyTheme();
        plot.parentElement.scrollLeft = plot.parentElement.scrollWidth;
        new MutationObserver(applyTheme).observe(document.documentElement, {
            attributes: true, attributeFilter: ['data-sb-mode', 'data-sb-family'],
        });
    } catch (error) {
        console.error('Task creation chart failed:', error);
        const notice = document.getElementById('taskChartError');
        notice.hidden = false;
        notice.textContent = 'The creation chart could not load. Exact counts remain available in Activity data.';
    }
})();
