// 設定
const API_BASE = '/api';

/* ---------- 1. ロールカウント & 円グラフ ---------- */
let roleChart;
async function updateRoleData() {
    try {
        const response = await fetch(`${API_BASE}/data`);
        const data = await response.json();
        
        // 【修正ポイント】ここでは合計を計算せず、円グラフの表示だけに専念する
        const labels = data.map(item => item.role);
        const counts = data.map(item => item.count);
        
        const ctx = document.getElementById('roleChart').getContext('2d');
        if (!roleChart) {
            roleChart = new Chart(ctx, {
                type: 'pie',
                data: {
                    labels: labels,
                    datasets: [{ data: counts, backgroundColor: ['#88c0d0', '#81a1c1', '#5e81ac', '#4c566a', '#bf616a', '#d08770', '#ebcb8b', '#a3be8c'] }]
                },
                options: { responsive: true, maintainAspectRatio: false, plugins: { title: { display: true, text: '現在のロール別内訳' } } }
            });
        } else {
            roleChart.data.labels = labels;
            roleChart.data.datasets[0].data = counts;
            roleChart.update();
        }
    } catch (e) { console.error("Role data fetch error:", e); }
}

/* ---------- 2. ロール推移（ラインチャート） ---------- */
let lineChart;
async function fetchLineChartData() {
    try {
        // server.js側でスプレッドシートの行列を変換して返してもらう
        const response = await fetch(`${API_BASE}/role_trends`);
        const data = await response.json(); 
        // 期待する形式: { dates: ["240611", ...], series: [{ name: "Valorant", data: [84, 82, ...] }, ...] }

        const colorPalette = ['#8fbcbb','#88c0d0','#81a1c1','#5e81ac','#bf616a','#d08770','#ebcb8b','#a3be8c','#b48ead'];

        const datasets = data.series.map((item, index) => ({
            label: item.name,
            data: item.data,
            fill: false,
            borderColor: colorPalette[index % colorPalette.length],
            tension: 0.2,
            pointRadius: 2
        }));

        const lineCtx = document.getElementById('lineChart').getContext('2d');
        if (!lineChart) {
            lineChart = new Chart(lineCtx, {
                type: 'line',
                data: { labels: data.dates, datasets: datasets },
                options: { 
                    responsive: true, 
                    maintainAspectRatio: false, 
                    scales: {
                        y: { beginAtZero: true }
                    },
                    plugins: { 
                        title: { display: true, text: 'ロール数推移（全期間）' },
                        legend: { display: true, position: 'bottom', labels: { boxWidth: 10, font: { size: 10 } } }
                    } 
                }
            });
        } else {
            lineChart.data.labels = data.dates;
            lineChart.data.datasets = datasets;
            lineChart.update();
        }
    } catch (e) { console.error("Line chart fetch error:", e); }
}

/* ---------- 3. チャンネル活動ヒートマップ ---------- */
// (変更なし：以前のCSV読み込みロジックを維持。もしこれもスプレッドシートなら同様の変更が必要)
let rawRows = [];
let months = [];
let currentMonthIdx = 0;
let heatmapChart = null;

async function initHeatmap() {
    try {
        const res = await fetch(`${API_BASE}/achannels`);
        rawRows = await res.json();
        months = [...new Set(rawRows.map(r => r[0].substring(0, 7)))].sort();
        if (!months.length) { showNoData(); return; }
        renderMonth(months.length - 1);
    } catch (err) { console.error('Heatmap load error:', err); showNoData(); }
}

function renderMonth(idx) {
    currentMonthIdx = idx;
    const monthStr = months[idx];
    document.getElementById('title').textContent = monthStr;
    document.getElementById('prevBtn').disabled = (idx === 0);
    document.getElementById('nextBtn').disabled = (idx === months.length - 1);

    const filteredRows = rawRows.filter(r => r[0].startsWith(monthStr));
    const channels = [...new Set(filteredRows.map(r => r[1]))].sort();
    const daysInMonth = new Date(monthStr.split('-')[0], monthStr.split('-')[1], 0).getDate();

    const matrixData = filteredRows.map(r => ({
        x: new Date(r[0]).getDate() - 1,
        y: channels.indexOf(r[1]),
        v: Number(r[2])
    }));

    const maxV = Math.max(...matrixData.map(m => m.v), 1);
    const bgColor = v => {
        if (v === 0) return 'rgba(236, 239, 244, 0.5)';
        const alpha = Math.sqrt(v) / Math.sqrt(maxV);
        return `rgba(94, 129, 172, ${alpha})`;
    };

    if (heatmapChart) heatmapChart.destroy();
    const ctx = document.getElementById('heatmap').getContext('2d');
    heatmapChart = new Chart(ctx, {
        type: 'matrix',
        data: {
            datasets: [{
                label: 'Messages',
                data: matrixData,
                backgroundColor: c => bgColor(c.raw.v),
                width: ({chart}) => (chart.chartArea || {}).width / daysInMonth - 1,
                height: ({chart}) => (chart.chartArea || {}).height / channels.length - 1,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: { type: 'linear', position: 'bottom', ticks: { stepSize: 1, callback: v => v + 1 }, grid: { display: false }, min: -0.5, max: daysInMonth - 0.5 },
                y: { type: 'linear', ticks: { callback: v => channels[v] || '' }, grid: { display: false }, min: -0.5, max: channels.length - 0.5 }
            },
            plugins: {
                legend: false,
                tooltip: {
                    callbacks: {
                        title: (items) => `${monthStr}-${String(items[0].raw.x + 1).padStart(2, '0')}`,
                        label: (item) => `${channels[item.raw.y]}: ${item.raw.v} messages`
                    }
                }
            }
        }
    });
}

function showNoData() {
    document.getElementById('heatmap').style.display = 'none';
    document.getElementById('noData').style.display = 'block';
}

document.getElementById('prevBtn').onclick = () => currentMonthIdx > 0 && renderMonth(currentMonthIdx - 1);
document.getElementById('nextBtn').onclick = () => currentMonthIdx < months.length - 1 && renderMonth(currentMonthIdx + 1);

/* ---------- 4. テーブル系データ & 合計人数カウント ---------- */
async function fetchTableData(endpoint, tableId) {
    try {
        const response = await fetch(`${API_BASE}/${endpoint}`);
        const data = await response.json();
        
        // 【修正ポイント】メンバーリストの場合、その長さが本当の合計人数
        if (endpoint === 'members') {
            const realTotal = data.length;
            document.getElementById('rolecount').innerHTML = `<h3>合計メンバー数: ${realTotal} 名</h3>`;
        }

        const tbody = document.querySelector(`#${tableId} tbody`);
        tbody.innerHTML = '';
        data.forEach(row => {
            const tr = document.createElement('tr');
            row.forEach(cell => {
                const td = document.createElement('td');
                td.textContent = cell;
                tr.appendChild(td);
            });
            tbody.appendChild(tr);
        });
    } catch (e) { console.error(`${tableId} fetch error:`, e); }
}

// 初期実行
updateRoleData();
fetchLineChartData();
initHeatmap();
fetchTableData('members', 'memberTable');
fetchTableData('joinrate', 'joinrateTable'); // joinrate エンドポイントを叩く

setInterval(updateRoleData, 30000); // ロールデータは30秒おき程度に