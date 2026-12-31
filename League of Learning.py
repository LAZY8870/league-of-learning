import discord
from discord.ext import commands
import asyncio
import json
import random
import os
from pathlib import Path
from dotenv import load_dotenv

from database import init_db, get_rank_title, record_match_and_update_lp, get_weekly_stats

init_db()

class FarmView(discord.ui.View):
    def __init__(self, author, timeout=60):
        super().__init__(timeout=timeout)
        self.author = author

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("❌ 這不是你的對局選單！", ephemeral=True)
            return False
        return True

    async def start_farming(self, interaction: discord.Interaction, minutes: int):
        # 1. 停用所有按鈕防重複點擊
        for item in self.children:
            item.disabled = True
        
        # 2. 累計專注分鐘數
        game_state["farm_minutes"] += minutes
        
        embed = discord.Embed(
            title=f"🌾 進入專注農兵期 ({minutes} 分鐘)...",
            description=f"屏除雜念，專心對線 {minutes} 分鐘！專注時間結束後將觸發換血碰撞。",
            color=discord.Color.blue()
        )
        await interaction.response.edit_message(embed=embed, view=self)

        # 3. 專注倒數時間設定：
        # 正式讀書使用：sleep_seconds = minutes * 60 (20分鐘 = 1200秒)
        # 若為快速測試，可暫時改為：sleep_seconds = 5
        sleep_seconds = minutes * 60
        await asyncio.sleep(sleep_seconds)
        
        # 4. 抽取題目並修正 JSON Key 名稱
        data = load_questions()
        if data and "questions" in data and data["questions"]:
            q = random.choice(data["questions"])
            game_state["current_question"] = q
            
            # 修正重點：對齊 JSON 結構欄位 question 與 level_name
            q_text = q.get("question", "未知題目內容")
            q_level = q.get("level_name", "LV1 例題")
            
            q_embed = discord.Embed(
                title=f"💥 換血碰撞觸發！ ({q_level})",
                description=f"**題目**：\n{q_text}\n\n👉 請輸入 `=ans <你的答案>` 進行操作對決！",
                color=discord.Color.orange()
            )
            
            # 若包含圖片題目則自動附加
            if "image_url" in q and q["image_url"]:
                q_embed.set_image(url=q["image_url"])

            await interaction.channel.send(content=self.author.mention, embed=q_embed)

    @discord.ui.button(label="20 分鐘", style=discord.ButtonStyle.primary, emoji="⏳")
    async def farm_20(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start_farming(interaction, 20)

    @discord.ui.button(label="30 分鐘", style=discord.ButtonStyle.success, emoji="⚔️")
    async def farm_30(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start_farming(interaction, 30)

    @discord.ui.button(label="50 分鐘", style=discord.ButtonStyle.danger, emoji="🔥")
    async def farm_50(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start_farming(interaction, 50)

load_dotenv()
Token = os.getenv("Token")

RESULT_CHANNEL_NAME = "戰績結算"
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='=', intents=intents)


# 玩家局內狀態（單局 MVP 數據）
game_state = {
    "is_in_game": False,
    "farm_minutes": 0,
    "kills": 0,
    "deaths": 0,
    "current_question": None,
    "wrong_questions": []
}
Questions_PATH = Path(__file__).resolve().parent / "questions.json"
# 載入題庫
def load_questions():
    try:
        with open(Questions_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"題庫載入失敗: {e}")
        return None


@bot.event
async def on_ready():
    print('=================================')
    print(f' League of Learning 引擎連線成功！')
    print(f' 目前登入身份：{bot.user}')
    print('=================================')


@bot.command()
async def start(ctx):
    """/start_match：發起對線"""
    data = load_questions()
    if not data:
        await ctx.send("❌ 找不到題庫檔案 `questions.json`，請檢查路徑。")
        return
   
    game_state["is_in_game"] = True
    game_state["farm_minutes"] = 0
    game_state["kills"] = 0
    game_state["deaths"] = 0
    game_state["current_question"] = None
    game_state["wrong_questions"] = []


    embed = discord.Embed(
        title="⚔️ 排位賽對線開始！",
        description=f"**當前戰場**：{data['chapter']}\n輸入 `=farm <分鐘>` 開始專注農兵！",
        color=discord.Color.blue()
    )
    await ctx.send(embed=embed)


@bot.command()
async def farm(ctx, minutes: int):
    """!farm <分鐘>：農兵專注期"""
    if not game_state["is_in_game"]:
        await ctx.send("⚠️ 尚未開局！請先輸入 `!start` 發起對線。")
        return


    game_state["farm_minutes"] += minutes
    await ctx.send(f"🌾 進入專注對線期 ({minutes} 分鐘)... 屏除雜念，準備好好念書了！")
   
    # 測試階段：1 分鐘倒數以 5 秒模擬，大於 1 分鐘正常倒數
    sleep_time = 5 if minutes == 1 else minutes * 60
    await asyncio.sleep(sleep_time)


    # 隨機抽取一題測驗
    data = load_questions()
    q = random.choice(data["questions"])
    game_state["current_question"] = q


    embed = discord.Embed(
        title=f"💥 換血碰撞觸發！ ({q['level_name']})",
        description=f"**題目**：\n{q['question']}\n\n👉 請輸入 `=ans <你的答案>` 進行操作對決！",
        color=discord.Color.gold()
    )
    await ctx.send(f"{ctx.author.mention}", embed=embed)


@bot.command()
async def ans(ctx, *, user_answer: str):
    """=ans <答案>：回答題目驗證操作"""
    q = game_state.get("current_question")
    if not q:
        await ctx.send("⚠️ 當前沒有待回答的碰撞題目！請先進行 `=farm`。")
        return

    correct_ans = str(q["answer"]).replace(" ", "").lower()
    # 修正：將 user_answer 同步使用 replace(" ", "") 消除中途空格
    given_ans = user_answer.replace(" ", "").lower()

    if given_ans == correct_ans:
        game_state["kills"] += 1
        embed = discord.Embed(
            title="🎯 完成單殺！ (SOLO KILL)",
            description="**完美操作！**\n獲取裝備經驗與戰力加成。\n\n👇 請選擇下一波對線農兵時間：",
            color=discord.Color.green()
        )
    else:
        game_state["deaths"] += 1
        # 防呆修復：使用 setdefault 確保 key 一定存在
        game_state.setdefault("wrong_questions", []).append(q)
        
        embed = discord.Embed(
            title="☠️ 遭到單殺 (DEATH)",
            description=f"**正確答案**：`{q['answer']}`\n\n🔍 **死亡回放 (Death Replay)**：\n{q.get('death_replay', '無額外觀念解析')}\n\n👇 請選擇下一波對線農兵時間：",
            color=discord.Color.red()
        )

    game_state["current_question"] = None
    # 發送嵌入卡片並附加 FarmView 按鈕
    await ctx.send(embed=embed, view=FarmView(ctx.author))
  
@bot.command(name="ggfkingez", aliases=["gg"])
async def ggfkingez(ctx):
    """!gg / !ggfkingez：分流發送簡版戰績與詳細錯題報告，並自動同步 SQLite 資料庫"""
    if not game_state.get("is_in_game"):
        await ctx.send("⚠️ 目前沒有進行中的對局。")
        return

    total_time = game_state.get("farm_minutes", 0)
    kills = game_state.get("kills", 0)
    deaths = game_state.get("deaths", 0)
    wrong_list = game_state.get("wrong_questions", [])

    # 🔑 關鍵修正：精確判定「提早結束」與勝敗邊框評語
    if kills == 0 and deaths == 0:
        title_eval = "提早結束 ⏱️"
        is_win = None  # 提早結束不加扣分 (+0 LP)
        border_color = discord.Color.light_grey()
    elif kills > deaths and deaths == 0:
        title_eval = "MVP 完美宰制 👑"
        is_win = True
        border_color = discord.Color.gold()
    elif kills >= deaths:
        title_eval = "極限 Carry ⚡"
        is_win = True
        border_color = discord.Color.green()
    else:
        title_eval = "盡力局 🩹"
        is_win = False
        border_color = discord.Color.purple()

    new_lp, lp_change = record_match_and_update_lp(
        user_id=ctx.author.id,
        user_name=str(ctx.author),
        kills=kills,
        deaths=deaths,
        is_win=is_win
    )
    rank_title = get_rank_title(new_lp)
    
    # 格式化分數顯示
    if lp_change > 0:
        lp_text = f"+{lp_change} LP"
    elif lp_change < 0:
        lp_text = f"{lp_change} LP"
    else:
        lp_text = "0 LP"

    # 1. 製作「原頻道簡短版 Embed」
    brief_embed = discord.Embed(
        title="⚔️ 對局結束",
        description=f"**戰績**：{kills} Kills / {deaths} Deaths\n**對局評價**：`{title_eval}` (`{lp_text}`)",
        color=border_color
    )
    brief_embed.add_field(name="🥇 當前段位", value=f"**{rank_title}**", inline=False)

    # 2. 製作「戰績結算頻道詳細版 Embed」
    detailed_embed = discord.Embed(
        title="📊 MATCH RESULTS - 詳細戰績報告",
        description=f"**玩家**：{ctx.author.mention}\n**對局評價**：`{title_eval}` (`{lp_text}`)",
        color=border_color
    )
    detailed_embed.add_field(name="🥇 當前段位", value=f"**{rank_title}**", inline=False)
    detailed_embed.add_field(name="⏱️ 總對線時長", value=f"{total_time} 分鐘", inline=True)
    detailed_embed.add_field(name="⚔️ K / D 戰績", value=f"**{kills}** Kills / **{deaths}** Deaths", inline=True)

    # 錯題檢討區塊
    if wrong_list:
        wrong_text = ""
        for idx, q in enumerate(wrong_list, 1):
            wrong_text += f"**{idx}. {q['question']}**\n"
            wrong_text += f"👉 正確答案：`{q['answer']}`\n"
            wrong_text += f"💡 觀念解析：{q.get('death_replay', '無解析')}\n\n"
       
        if len(wrong_text) > 1024:
            wrong_text = wrong_text[:1000] + "...\n*(錯題過多已折疊)*"
           
        detailed_embed.add_field(name="☠️ 死亡回放與錯題檢討", value=wrong_text, inline=False)
    else:
        detailed_embed.add_field(name="🎯 錯題檢討", value="✨ **無錯題！** 本局零失誤完美對線！", inline=False)

    detailed_embed.set_footer(text="League of Learning • 數據庫已同步")

    # 搜尋頻道與發送邏輯
    RECORD_CHANNEL_ID = 1553145167857586242
    Match_History = ctx.guild.get_channel(RECORD_CHANNEL_ID)
   
    if not Match_History:
        for ch in ctx.guild.text_channels:
            if "戰績結算" in ch.name:
                Match_History = ch
                break

    if Match_History:
        brief_embed.add_field(name="🔍 詳細檢討報告", value=f"完整錯題分析已發送至：{Match_History.mention}", inline=False)
        await ctx.send(embed=brief_embed)
        await Match_History.send(content=f"📢 **{ctx.author.mention} 的對局戰績數據已生成：**", embed=detailed_embed)
    else:
        await ctx.send(content="⚠️ 未找到 `#戰績結算` 頻道，直接於此發送完整戰績：", embed=detailed_embed)

    game_state["is_in_game"] = False

from datetime import datetime

# 1. 必須放在 rank_board 指令上方定義（大寫 RankView）
class RankView(discord.ui.View):
    def __init__(self, target_user):
        super().__init__(timeout=None)
        self.target_user = target_user

    @discord.ui.button(label="⚡ 刷新 RANK 數據", style=discord.ButtonStyle.primary, emoji="🔄")
    async def refresh_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        lp, total_games, wins, losses, win_rate, avg_kda = get_weekly_stats(self.target_user.id)
        rank_title = get_rank_title(lp)

        embed = discord.Embed(
            title=f"🏆 RANK 天梯戰績看板 — {self.target_user.display_name}",
            color=discord.Color.gold()
        )
        if self.target_user.display_avatar:
            embed.set_thumbnail(url=self.target_user.display_avatar.url)

        embed.add_field(name="🥇 當前段位與勝點 (LP)", value=f"**{rank_title}**", inline=False)
        embed.add_field(name="⚔️ 近 7 天戰績", value=f"**{total_games}** 場 (**{wins}** 勝 / **{losses}** 敗)", inline=True)
        embed.add_field(name="📊 7天勝率", value=f"**{win_rate}%**", inline=True)
        embed.add_field(name="📈 平均 KDA", value=f"**{avg_kda}**", inline=True)
        
        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        embed.set_footer(text=f"League of Learning • RANK 數據庫已同步 • 上次刷新：{current_time}")

        await interaction.response.edit_message(embed=embed, view=self)


# 2. RANK 天梯看板指令 (=rank / =opgg / =profile)
@bot.command(name="rank", aliases=["opgg", "profile"])
async def rank_board(ctx, member: discord.Member = None):
    """=rank：生成附帶刷新按鈕的長期 RANK 天梯戰績看板（限定 #profile 頻道）"""
    
    # 🔒 頻道權限檢查：限制只能在頻道名稱為 "profile" 的頻道執行
    if ctx.channel.name != "玩家資料":
        warning_msg = await ctx.send("❌ `=rank` 看板只能在 `#profile` 頻道中使用！")
        await asyncio.sleep(5)
        try:
            await warning_msg.delete()
            await ctx.message.delete()
        except (discord.NotFound, discord.Forbidden):
            pass
        return

    target = member or ctx.author
    lp, total_games, wins, losses, win_rate, avg_kda = get_weekly_stats(target.id)
    rank_title = get_rank_title(lp)

    embed = discord.Embed(
        title=f"🏆 RANK 天梯戰績看板 — {target.display_name}",
        color=discord.Color.gold()
    )
    if target.display_avatar:
        embed.set_thumbnail(url=target.display_avatar.url)

    embed.add_field(name="🥇 當前段位與勝點 (LP)", value=f"**{rank_title}**", inline=False)
    embed.add_field(name="⚔️ 近 7 天戰績", value=f"**{total_games}** 場 (**{wins}** 勝 / **{losses}** 敗)", inline=True)
    embed.add_field(name="📊 7天勝率", value=f"**{win_rate}%**", inline=True)
    embed.add_field(name="📈 平均 KDA", value=f"**{avg_kda}**", inline=True)
    
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    embed.set_footer(text=f"League of Learning • RANK 數據庫已同步 • 上次刷新：{current_time}")

    # 注意此處調用名稱大寫為 RankView
    view = RankView(target_user=target)
    await ctx.send(embed=embed, view=view)

bot.run(Token)

