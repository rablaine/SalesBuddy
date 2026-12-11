const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = fs.readFileSync(
    path.join(__dirname, '../../static/js/ui-task-activity.js'), 'utf8');

function harness({buckets, library = true, canvas = true, interval = 'weekly'} = {}) {
    const state = {submitted: 0, errors: [], chart: null, observer: null, destroyed: 0,
        colors: {'--sb-ui-task-rail': [152, 208, 255], '--sb-ui-muted': [179, 187, 193],
            '--sb-ui-hva-rail': [227, 210, 147],
            '--sb-ui-ink': [210, 220, 230], '--sb-ui-line': [76, 87, 98]}};
    const select = {value: interval, form: {requestSubmit() { state.submitted++; }},
        addEventListener(name, callback) { state[name] = callback; }};
    const notice = {hidden: true, textContent: ''};
    const plot = {style: {}, parentElement: {scrollWidth: 2000, scrollLeft: 0}};
    const records = buckets || [
        {start: '2026-11-01', hva: 2, non_hva: 3, total: 5,
            hva_percent: 40, non_hva_percent: 60},
        {start: '2026-11-08', hva: 0, non_hva: 0, total: 0,
            hva_percent: 0, non_hva_percent: 0},
    ];
    const elements = {taskInterval: select, taskActivityChart: canvas ? {} : null,
        taskActivityData: {textContent: JSON.stringify(records)},
        taskChartError: notice, taskChartPlot: plot};
    const window = {};
    if (library) window.Chart = class {
        constructor(canvas, config) {
            state.config = config;
            state.chart = this;
            state.initialBackgrounds = Array.from(config.data.datasets, d => d.backgroundColor);
            this.data = config.data;
            this.options = config.options;
        }
        destroy() { state.destroyed++; }
    };
    vm.runInNewContext(source, {
        window, document: {documentElement: {}, getElementById: id => elements[id],
            createElement: () => ({getContext: () => ({
                clearRect() {}, fillRect() {},
                getImageData() { return {data: state.colors[this.fillStyle]}; },
            })})},
        getComputedStyle: () => ({getPropertyValue: key => key}),
        MutationObserver: class {
            constructor(callback) { state.observer = callback; }
            observe() {}
        },
        console: {error: (...args) => state.errors.push(args)},
    });
    return {state, notice, plot};
}

test('stacked bar heights are raw totals, with percentages and totals in the tooltip', () => {
    const {state, notice, plot} = harness();
    const {data, options, type} = state.config;
    assert.equal(type, 'bar');
    assert.deepEqual(Array.from(data.datasets[0].data), [2, 0]);
    assert.deepEqual(Array.from(data.datasets[1].data), [3, 0]);
    assert.equal(data.datasets[0].data[0] + data.datasets[1].data[0], 5);
    assert.equal(options.scales.x.stacked, true);
    assert.equal(options.scales.y.stacked, true);
    assert.equal(options.scales.y.beginAtZero, true);
    assert.equal(options.scales.y.ticks.precision, 0);
    assert.equal(options.plugins.legend.onClick, null, 'neither segment can hide its volume');
    assert.equal(options.plugins.colors.enabled, false, 'the legend and bars use theme colors');
    const callbacks = options.plugins.tooltip.callbacks;
    assert.equal(callbacks.title([{dataIndex: 0}]), 'Week starting 2026-11-01 (UTC)');
    assert.equal(callbacks.label({
        dataIndex: 0, datasetIndex: 0, dataset: data.datasets[0],
    }), 'HVAs: 2 (40.0%)');
    assert.equal(callbacks.label({
        dataIndex: 0, datasetIndex: 1, dataset: data.datasets[1],
    }), 'Non-HVAs: 3 (60.0%)');
    assert.equal(callbacks.footer([{dataIndex: 0}]), 'Total tasks: 5');
    assert.match(callbacks.label({
        dataIndex: 1, datasetIndex: 0, dataset: data.datasets[0],
    }), /0 \(0.0%\)/);
    assert.equal(notice.hidden, true);
    assert.notEqual(data.datasets[0].backgroundColor, data.datasets[1].backgroundColor);
    assert.deepEqual(state.initialBackgrounds, ['rgb(227, 210, 147)', 'rgb(152, 208, 255)']);
    assert.equal(plot.parentElement.scrollLeft, 2000, 'long charts initially show recent activity');
    state.colors['--sb-ui-hva-rail'] = [8, 9, 10];
    state.observer();
    assert.equal(state.destroyed, 1);
    assert.equal(state.config.data.datasets[0].backgroundColor, 'rgb(8, 9, 10)');
});

test('tooltip percentages use the same rounding as the report data table', () => {
    const {state} = harness({buckets: [{
        start: '2026-11-01', hva: 1, non_hva: 15, total: 16,
        hva_percent: 6.2, non_hva_percent: 93.8,
    }]});
    assert.equal(state.config.options.plugins.tooltip.callbacks.label({
        dataIndex: 0, datasetIndex: 0, dataset: state.config.data.datasets[0],
    }), 'HVAs: 1 (6.2%)');
});

test('changing grouping submits the existing filters, even with no chart records', () => {
    for (const canvas of [true, false]) {
        const {state} = harness({canvas, buckets: []});
        state.change();
        assert.equal(state.submitted, 1);
    }
});

test('invalid histogram or missing chart library is logged and leaves exact data discoverable', () => {
    for (const options of [
        {library: false},
        {buckets: [{start: '2026-11-01', hva: 2, non_hva: 3, total: 100}]},
    ]) {
        const {state, notice} = harness(options);
        assert.equal(state.errors.length, 1);
        assert.equal(notice.hidden, false);
        assert.match(notice.textContent, /Exact counts.*Activity data/);
    }
});

test('other pages are untouched', () => {
    vm.runInNewContext(source, {document: {getElementById: () => null}});
});
