require('dotenv').config(); // 【重要】これを一番上に書くことで .env が読み込まれます

const express = require('express');
const cors = require('cors');
const fs = require('fs');
const { parse } = require('csv-parse/sync');
const path = require('path');
const { GoogleSpreadsheet } = require('google-spreadsheet'); // v3.3.0 用

const app = express();
app.use(cors());
app.use(express.static('.'));

// --- .env から設定を読み込む ---
const PORT = process.env.PORT || 3000;
const SERVICE_ACCOUNT_FILE = process.env.SERVICE_ACCOUNT_FILE;
const SPREADSHEET_ID = process.env.SPREADSHEET_KEY; 

// デバッグ用：読み込めているか確認
console.log("--- Checking .env ... ---");
console.log("SERVICE_ACCOUNT_FILE:", SERVICE_ACCOUNT_FILE);
console.log("SPREADSHEET_ID:", SPREADSHEET_ID);
console.log("----------------------------");

if (!SERVICE_ACCOUNT_FILE || !SPREADSHEET_ID) {
    console.error("❌ Error: Could not find SERVICE_ACCOUNT_FILE or SPREADSHEET_KEY in .env");
    process.exit(1);
}

// スプレッドシートの初期化 (v3.3.0 の書き方)
const doc = new GoogleSpreadsheet(SPREADSHEET_ID);

async function accessSpreadsheet() {
    try {
        const creds = JSON.parse(fs.readFileSync(path.join(__dirname, SERVICE_ACCOUNT_FILE)));
        await doc.useServiceAccountAuth(creds);
        await doc.loadInfo();
        console.log(`✅ Connected to Spreadsheet: ${doc.title}`);
    } catch (e) {
        console.error("❌ Google Sheets 接続エラー:", e);
    }
}

accessSpreadsheet();

// --- ヘルパー関数: CSV読み込み ---
function readCSV(filename) {
    try {
        const filePath = path.join(__dirname, filename);
        if (!fs.existsSync(filePath)) return [];
        const content = fs.readFileSync(filePath, 'utf-8');
        return parse(content, { skip_empty_lines: true });
    } catch (e) {
        console.error(`Error reading ${filename}:`, e);
        return [];
    }
}

// 1. ロール別割合 (円グラフ用)
app.get('/api/data', async (req, res) => {
    try {
        const sheet = doc.sheetsByTitle["role_counts_eSports_20240611132425"];
        const rows = await sheet.getRows();
        const headers = sheet.headerValues;
        const latestColKey = headers[headers.length - 1];

        const data = rows.map(row => ({
            role: row[headers[0]], // v3では row['列名'] で取得
            count: parseInt(row[latestColKey]) || 0
        }));
        res.json(data);
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// 2. ロール推移 (ラインチャート用)
app.get('/api/role_trends', async (req, res) => {
    try {
        const sheet = doc.sheetsByTitle["role_counts_eSports_20240611132425"];
        const rows = await sheet.getRows();
        const headers = sheet.headerValues;
        const dates = headers.slice(1);

        const series = rows.map(row => ({
            name: row[headers[0]],
            data: dates.map(date => parseInt(row[date]) || 0)
        }));

        res.json({ dates, series });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// 3. 参加率
app.get('/api/joinrate', async (req, res) => {
    try {
        const sheet = doc.sheetsByTitle["joinrate"];
        const rows = await sheet.getRows();
        res.json(rows.map(row => [row.timestamp, row.joinrate]));
    } catch (e) {
        res.json([]);
    }
});

// 4. ヒートマップ & 5. メンバーリスト (CSV)
app.get('/api/achannels', (req, res) => res.json(readCSV('channel_activity_summary.csv').slice(1)));
app.get('/api/members', (req, res) => res.json(readCSV('nonbot_memberlist.csv').slice(1)));

app.listen(PORT, () => {
    console.log(`Node Server running at http://localhost:${PORT}`);
});