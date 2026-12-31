import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

# 資料庫本地儲存路徑；相對於專案根目錄，方便在其他電腦執行。
DB_PATH = Path(__file__).resolve().parent / "league_data.db"

def init_db():
    """初始化 SQLite 資料庫與資料表（已移除 assists 欄位）"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            user_name TEXT,
            kills INTEGER,
            deaths INTEGER,
            is_win INTEGER,
            timestamp DATETIME
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_ranks (
            user_id INTEGER PRIMARY KEY,
            user_name TEXT,
            lp INTEGER DEFAULT 0
        )
    ''')
    conn.commit()
    conn.close()

def get_rank_title(lp: int) -> str:
    """根據 LP 勝點換算天梯階級"""
    if lp >= 2000: return f"👑 大師 / 挑戰者 ({lp} LP)"
    if lp >= 1500: return f"💎 鑽石 ({lp} LP)"
    if lp >= 1000: return f"🟢 翡翠 ({lp} LP)"
    if lp >= 600:  return f"🥇 金牌 ({lp} LP)"
    if lp >= 300:  return f"🥈 銀牌 ({lp} LP)"
    if lp >= 100:  return f"🥉 銅牌 ({lp} LP)"
    return f"⚙️ 鐵牌 ({lp} LP)"

def record_match_and_update_lp(user_id: int, user_name: str, kills: int, deaths: int, is_win: bool,):
    """將單局戰績寫入 matches 並更新 user_ranks 勝點（支援 optional assists）"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute('''
        INSERT INTO matches (user_id, user_name, kills, deaths, is_win, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (user_id, user_name, kills, deaths, 1 if is_win else 0, now_str))

    cursor.execute("SELECT lp FROM user_ranks WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    current_lp = row[0] if row else 0

    lp_change = 25 if is_win else -15
    new_lp = max(0, current_lp + lp_change)

    cursor.execute('''
        INSERT INTO user_ranks (user_id, user_name, lp)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET lp = ?, user_name = ?
    ''', (user_id, user_name, new_lp, new_lp, user_name))

    conn.commit()
    conn.close()
    return new_lp, lp_change
 

def get_weekly_stats(user_id: int):
    """讀取近 7 天歷史對局並計算統計數據"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("SELECT lp FROM user_ranks WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    lp = row[0] if row else 0

    seven_days_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute('''
        SELECT kills, deaths, is_win FROM matches
        WHERE user_id = ? AND timestamp >= ?
    ''', (user_id, seven_days_ago))
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return lp, 0, 0, 0, 0.0, 0.0

    total_games = len(rows)
    wins = sum(1 for r in rows if r[2] == 1)
    losses = total_games - wins
    win_rate = round((wins / total_games) * 100, 1)

    total_k = sum(r[0] for r in rows)
    total_d = sum(r[1] for r in rows)
    avg_kda = round(total_k / max(1, total_d), 2)

    return lp, total_games, wins, losses, win_rate, avg_kda