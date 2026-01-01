import discord
from discord.ext import commands
import csv
import settings
import os
import pandas as pd
from datetime import datetime
import asyncio
import aiofiles
from iching import iching
import sys
from io import StringIO
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from pyngrok import ngrok
import json

botToken = settings.botToken
channelID = int(settings.channelID)
SPREADSHEET_KEY = settings.SPREADSHEET_KEY
ROLECOUNT_SHEET = settings.ROLECOUNT_SHEET

# Set up the intents
intents = discord.Intents.default()
intents.members = True  # member information
intents.message_content = True  # message content

# Set up the Google Sheets API
scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]

credentials = ServiceAccountCredentials.from_json_keyfile_name("secrets.json", scope)

gc = gspread.authorize(credentials)

workbook = gc.open_by_key(SPREADSHEET_KEY)

# Set up the bot
bot = commands.Bot(
    command_prefix="%",  # set the command prefix
    case_insensitive=True,  # wont be case sensitive
    intents=intents,  # enable the intents
)

ngrok_tunnel = None
user_join_time = {}


@bot.event
async def on_ready():
    print(f"{bot.user.name} has connected to Discord!")

    bot_start_time = datetime.now()
    load_user_join_time()

    for guild in bot.guilds:
        for vc in guild.voice_channels:
            for member in vc.members:
                if not member.bot and member.id not in user_join_time:
                    user_join_time[member.id] = bot_start_time

    global ngrok_tunnel
    if ngrok_tunnel is None:
        ngrok_tunnel = ngrok.connect(3000)  # Node.js server port
        print(f"Ngrok URL: {ngrok_tunnel.public_url}")
    print(
        f"Trying to access channel ID: {channelID}"
    )  # Debug: Show the channel ID being accessed
    try:
        if channel := bot.get_channel(channelID):
            print(f"Connected to channel: {channel.name}")
            await fetch_channel_history(channel)
            print("Channel history has been fetched.")
        else:
            print(f"Channel with ID {channelID} not found.")
    except Exception as e:
        print(f"An error occurred: {e}")


# Initialize CSV files
full_channel_csv = "full_channel_logs.csv"
user_summary_csv = "user_message_summary.csv"
memberlist_csv = "memberlist.csv"
nonbot_memberlist_csv = "nonbot_memberlist.csv"
vc_time_logs_csv = "vc_time_logs.csv"

# Set up the CSV file paths
csv_file_paths = [
    full_channel_csv,
    memberlist_csv,
    nonbot_memberlist_csv,
    user_summary_csv,    
]
for csv_file_path in csv_file_paths:
    if not os.path.exists(csv_file_path):
        with open(csv_file_path, "w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["Membername", "Member ID", "Message", "Timestamp"])


# Function to save the member list to a CSV file
async def save_members_to_csv(guild):
    member_list = [["Membername", "Member ID"]]
    for member in guild.members:
        member_list.append([member.name, member.id])

    with open("memberlist.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerows(member_list)
    print("csv saved")


@bot.command()
async def members(ctx):
    if not ctx.author.guild_permissions.administrator:
        await ctx.send("You do not have permission to execute this command.")
        return

    await save_members_to_csv(ctx.guild)
    await ctx.send("Member list has been saved to 'memberlist.csv'.")

    # Upload the member list to Google Sheets
    df = pd.read_csv("memberlist.csv")
    worksheet = workbook.worksheet("members")
    worksheet.clear()
    rows = [df.columns.values.tolist()] + df.values.tolist()
    worksheet.update("A1", rows)

    await ctx.send("Member list has been uploaded to Google Sheets.")


# Function to save non-bot members to a CSV file
async def save_nonbot_members_to_csv(guild):
    member_list = [["Membername", "Member ID"]]  # CSV header

    # Create a list of members excluding bots
    for member in guild.members:
        if not member.bot:  # Add only members who are not bots
            member_list.append([member.name, member.id])

    # Write the member list to a CSV file
    with open(nonbot_memberlist_csv, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerows(member_list)  # Write all member data to CSV
    print("Non-bot member list has been saved to 'nonbot_memberlist.csv'.")


# BOT command to save non-bot members to CSV
@bot.command()
async def nonbot_members(ctx):
    await save_nonbot_members_to_csv(
        ctx.guild
    )  # Save the server's non-bot member list to CSV
    await ctx.send(
        "Non-bot member list exported to CSV.",
        file=discord.File(nonbot_memberlist_csv),
    )


@bot.event
async def fetch_channel_history(channel):
    # Fetch the channel history and save it to a CSV file

    message_count = 0  # Initialize message count

    async with aiofiles.open(
        full_channel_csv, "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.writer(file)
        await writer.writerow(["Membername", "Member ID", "Message", "Timestamp"])
        # Get the channel history
        start_time = datetime.now()  # Record the start time
        async for message in channel.history(limit=None):
            await writer.writerow(
                [
                    str(message.author),
                    message.author.id,
                    message.content,
                    message.created_at,
                ]
            )
            message_count += 1

            # Updatr the bot's status every 50 messages
            if message_count % 50 == 0:
                await bot.change_presence(
                    activity=discord.Game(
                        name=f"Processing {message_count} messages..."
                    )
                )
                await asyncio.sleep(
                    0.01
                )  # Show the status update for a very short time

    #
    await bot.change_presence(activity=None)

    end_time = datetime.now()  # Record the end time
    elapsed_time = end_time - start_time  # Calculate elapsed time
    print(f"Processing completed in {elapsed_time.total_seconds()} seconds.")


@bot.event
async def on_message(message):
    # Get the channel name from the message object
    channel_name = message.channel.name

    """print(
        f"Received message from {message.author}: {message.content} in channel {channel_name}"
    )
    """
    if message.author.bot:
        return  # botのメッセージは除外
    
    exception_list = {
        740555132533735595,  # command チャンネル
        984445964196663328   # moderator only チャンネル
    }

    # -----------------------------------------------
    # 例外チャンネル → ログをスキップしてコマンドだけ処理
    # -----------------------------------------------
    if message.channel.id in exception_list:
        await bot.process_commands(message) 
        return                                 

    if message.channel.id == channelID:
        print(f"Writing to CSV in channel {channel_name}...")
        try:
            with open(full_channel_csv, "a", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(
                    [
                        str(message.author),
                        message.author.id,
                        message.content,
                        message.created_at,
                    ]
                )
                print("CSV written!")
        except Exception as e:
            print(f"Error writing to CSV: {e}")
    else:
        """
        # チャンネルIDが異なる場合、チャンネル名とともに警告を出力
        print(
            f"Message received in incorrect channel: {channel_name} (ID: {message.channel.id})"
        )
        """

    log_entry = {
        "Date": message.created_at.date().isoformat(),
        "Channel ID": message.channel.id,
        "Channel Name": message.channel.name,
        "Author ID": message.author.id,
        "Author Name": str(message.author),
    }

    with open("channel_activity_log.csv", "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=log_entry.keys())
        if f.tell() == 0:
            writer.writeheader()
        writer.writerow(log_entry)

    await bot.process_commands(message)  # コマンド処理を忘れずに

@bot.command()
async def achannels(ctx):
    try:
        df = pd.read_csv("channel_activity_log.csv")
        summary = (
            df.groupby(["Date", "Channel Name"])
            .size()
            .reset_index(name="Message Count")
            .sort_values(["Date", "Message Count"], ascending=[False, False])
        )

        filename = "channel_activity_summary.csv"
        summary.to_csv(filename, index=False)

        await ctx.send("Channel activity summary generated.", file=discord.File(filename))

        # スプシにアップロード
        
        try:
            worksheet = workbook.worksheet("achannels")
        except gspread.exceptions.WorksheetNotFound:
            worksheet = workbook.add_worksheet(title="achannels",
                                               rows=str(len(summary) + 10),
                                               cols="5")

        worksheet.clear()

        rows = [summary.columns.values.tolist()] + summary.values.tolist()
        # gspread v5 以降: values を先、range を後
        worksheet.update(rows, "A1")           # ← DeprecationWarning 回避

        await ctx.send("Uploaded to Google Sheets - achannels ✅")

    except Exception as e:
        await ctx.send(f"Error: {str(e)}")

def summarize_user_messages():

    # Load the full channel CSV file using pandas
    df = pd.read_csv(full_channel_csv)
    df["Message"] = df["Message"].astype(str)  # Convert "Message" column to string
    # Convert "Timestamp" column to datetime
    summary = (
        df.groupby("Member ID")
        .agg(
            {
                "Membername": "first",  # Get the first occurrence of the member name
                "Message": "".join,  # Concatenate all messages
                "Timestamp": "max",  # Get the latest timestamp
            }
        )
        .reset_index()
    )
    # Save the summary to a new CSV file
    summary.to_csv(user_summary_csv, index=False)


def remove_absent_members():
    # Load the member list and user summary lists
    summary_df = pd.read_csv(user_summary_csv)
    memberlist_df = pd.read_csv(nonbot_memberlist_csv)

    # Filter out members who are not in the member list
    filtered_df = summary_df[summary_df["Member ID"].isin(memberlist_df["Member ID"])]

    # Save the filtered DataFrame to a new CSV file
    filtered_df.to_csv(user_summary_csv, index=False)


@bot.command()
async def agg(ctx):
    summarize_user_messages()
    remove_absent_members()
    await ctx.send(
        "User message summary has been updated!", file=discord.File(user_summary_csv)
    )
    # Save the summary to CSV


# Calculate the join rate of active members
@bot.command()
async def joinrate(ctx):
    try:
        # Load the member lists and user summary lists
        member_df = pd.read_csv(nonbot_memberlist_csv)
        summary_df = pd.read_csv(user_summary_csv)

        # Ensure the DataFrame headers are correctly named
        if (
            "Member ID" not in member_df.columns
            or "Member ID" not in summary_df.columns
        ):
            await ctx.send(
                "Error: 'Member ID' column not found in one of the CSV files."
            )
            return

        # Exclude the bot's ID from the calculations
        bot_id = bot.user.id
        member_ids = set(member_df["Member ID"]) - {bot_id}
        active_member_ids = set(summary_df["Member ID"]) - {bot_id}

        

        # Calculate the join rate
        if member_ids:
            join_rate = (len(active_member_ids) / len(member_ids)) * 100
            response = f"Active member participation rate: {join_rate:.2f}% ({len(active_member_ids)} active out of {len(member_ids)} total members)"
            await ctx.send(response)
        else:
            await ctx.send("No members found in the list.")

        # Upload the member list to Google Sheets
        
        worksheet = workbook.worksheet("joinrate")
        timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        worksheet.append_row([timestamp_str, f"{join_rate:.2f}%"])

    except pd.errors.ParserError as e:
        await ctx.send(f"Failed to parse CSV: {str(e)}")
    except Exception as e:
        await ctx.send(f"An error occurred: {str(e)}")


"""Block for voive channel time logging"""

# Initialize the VC time logs CSV file
if not os.path.exists(vc_time_logs_csv):
    with open(vc_time_logs_csv, "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["Date","Member ID", "Membername", "Duration (seconds)"])

# Initialize the VC time logs dictionary
JOIN_TIME_FILE = "user_join_time.json"

# On joining the voice channel, save the join time
async def save_user_join_time():
    with open(JOIN_TIME_FILE, "w", encoding="utf-8") as f:
        json.dump({str(k): v.isoformat() for k, v in user_join_time.items()}, f)

# Load when the BOT starts
def load_user_join_time():
    if os.path.exists(JOIN_TIME_FILE):
        with open(JOIN_TIME_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            for k, v in data.items():
                user_join_time[int(k)] = datetime.fromisoformat(v)


@bot.event
async def on_voice_state_update(member, before, after):

    # Dismissing the bot's own events
    if member == bot.user:
        return

    if before.channel is None and after.channel is not None:
        user_join_time[member.id] = datetime.now()
        # When the user joins the VC
        await save_user_join_time()

    elif (
        before.channel is not None
        and after.channel is None
        and member.id in user_join_time
    ):
        # When the user leaves the VC
        if join_time := user_join_time.pop(member.id, None):
            duration = (datetime.now() - join_time).total_seconds()
            with open(vc_time_logs_csv, "a", newline="") as file:
                writer = csv.writer(file)
                today_str = datetime.now().strftime("%Y-%m-%d")
                writer.writerow([today_str, member.id, member.display_name, duration])

# BOT command to export VC time logs
@bot.command()
async def vctime(ctx):
    try:
        df = pd.read_csv(vc_time_logs_csv)
        total_time_df = (
            df.groupby("Member ID")
            .agg({"Membername": max, "Duration (seconds)": "sum"})
            .reset_index()
        )
        total_time_df.to_csv("vc_time.csv", index=False)
        await ctx.send(
            "VC time summary has been updated!", file=discord.File("vc_time.csv")
        )
    except pd.errors.ParserError:
        await ctx.send(
            "Error parsing CSV file. Please check the file for incorrect data."
        )
    except pd.errors.EmptyDataError:
        await ctx.send("No VC time data available.")

@bot.command()
async def vctime_daily(ctx):
    try:
        df = pd.read_csv(vc_time_logs_csv)

        # Check if the required columns exist
        if "Date" not in df.columns:
            await ctx.send("Log file doesn't contain 'Date' column.")
            return

        # Filter the DataFrame for today's date
        df["Duration (seconds)"] = pd.to_numeric(df["Duration (seconds)"], errors="coerce")
        grouped = df.groupby(["Date", "Member ID", "Membername"]).agg({"Duration (seconds)": "sum"}).reset_index()

        # Save the grouped DataFrame to a CSV file
        grouped.to_csv("vc_time_daily.csv", index=False)

        # Upload the CSV file to server
        await ctx.send("Daily VC time summary exported!", file=discord.File("vc_time_daily.csv"))

    except Exception as e:
        await ctx.send(f"An error occurred: {str(e)}")

@bot.command()
async def vctime_day(ctx, date_str: str):
    """
    指定された日付 (YYYY-MM-DD) の VC滞在時間を集計してランキング表示
    """
    try:
        # 日付の形式チェック
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            await ctx.send("日付の形式が正しくありません。例: `%vctime_day 2024-04-29`")
            return

        df = pd.read_csv(vc_time_logs_csv)

        if "Date" not in df.columns:
            await ctx.send("ログファイルに 'Date' 列が存在しません。")
            return

        # 日付列を文字列→日付に変換
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce").dt.date

        # 指定日でフィルタ
        filtered_df = df[df["Date"] == target_date]

        if filtered_df.empty:
            await ctx.send(f"{date_str} のログは見つかりませんでした。")
            return

        # データ型の安全な変換
        filtered_df["Duration (seconds)"] = pd.to_numeric(filtered_df["Duration (seconds)"], errors="coerce").fillna(0)

        # 集計＆ソート（ランキング）
        summary = (
            filtered_df.groupby(["Member ID", "Membername"])
            .agg({"Duration (seconds)": "sum"})
            .reset_index()
            .sort_values("Duration (seconds)", ascending=False)
        )

        # 上位5名のみ表示（CSVは全体）
        top5 = summary.head(5)
        ranking_message = f"📊 **{date_str} のVC滞在時間ランキング（上位5名）**\n"
        for i, row in top5.iterrows():
            minutes = row["Duration (seconds)"] // 60
            ranking_message += f"**{i+1}.** {row['Membername']} - {minutes:.0f}分\n"

        # 保存して送信
        output_csv = f"vc_time_{date_str}.csv"
        summary.to_csv(output_csv, index=False)

        await ctx.send(ranking_message)
        await ctx.send(file=discord.File(output_csv))

    except Exception as e:
        await ctx.send(f"An error occurred: {str(e)}")


"""END of voice channel time logging"""

# Remove the default 'help' command
bot.remove_command("help")

@bot.command()
async def help(ctx):
    embed = discord.Embed(
        title="Bot Commands List",
        description="Available commands for this bot. Please use the prefix `%` before each command.",
        color=0x55A7F7,
    )

    # --- General Section ---
    embed.add_field(
        name="🛠️ General",
        value=(
            "`%ping` - Checks if the bot is responsive.\n"
            "`%info` - Displays current bot settings and monitored channels.\n"
            "`%sendchart` - Provides the URL for the activity chart."
        ),
        inline=False
    )

    # --- Analytics & Members Section ---
    embed.add_field(
        name="📊 Analytics & Members",
        value=(
            "`%members` - Exports all members to CSV and Google Sheets (Admin only).\n"
            "`%nonbot_members` - Exports a list of human members to CSV.\n"
            "`%achannels` - Summarizes message activity across all channels.\n"
            "`%rolecount` - Counts members per role and syncs with Google Sheets.\n"
            "`%agg` - Aggregates user messages (Required before %joinrate).\n"
            "`%joinrate` - Calculates the active participation rate of members."
        ),
        inline=False
    )

    # --- Voice Channel Section ---
    embed.add_field(
        name="🔊 Voice Channel Logs",
        value=(
            "`%vctime` - Exports total voice chat duration per user.\n"
            "`%vctime_daily` - Exports daily voice chat logs.\n"
            "`%vctime_day <YYYY-MM-DD>` - Shows VC ranking for a specific date."
        ),
        inline=False
    )

    # --- Administration Section ---
    embed.add_field(
        name="⚙️ Administration",
        value=(
            "`%deletemsg <channelID> <amount>` - Purges messages from a specific channel.\n"
            "`%restriction <channelID>` - Limits bot commands to a single channel."
        ),
        inline=False
    )

    # Footer for extra info
    embed.set_footer(text="Note: Some commands require Administrator permissions.")

    await ctx.send(embed=embed)

@bot.command()
async def deletemsg(ctx, channel_id: int, num_messages: int):
    channel = bot.get_channel(channel_id)
    if not channel:
        await ctx.send(f"No channel found with ID: {channel_id}")
        return

    await ctx.send(
        f"Are you sure you want to delete {num_messages} messages from channel: {channel.name}? Type 'yes' to confirm."
    )

    def check(m):
        return (
            m.content == "yes" and m.channel == ctx.channel and m.author == ctx.author
        )

    try:
        confirmation = await bot.wait_for("message", timeout=15.0, check=check)
    except asyncio.TimeoutError:
        await ctx.send("Confirmation timed out.")
    else:
        await channel.purge(limit=num_messages)
        await ctx.send(f"Deleted {num_messages} messages from channel: {channel.name}")


# 三義占卦を行うコマンド
@bot.command(hidden=True)
async def trigram(ctx, birthdate: str):
    try:
        # 日付を20020604のような形式で受け取る
        birthdate_int = int(datetime.strptime(birthdate, "%Y%m%d").strftime("%Y%m%d"))
    except ValueError:
        await ctx.send("Invalid birthdate format. Please use the format YYYYMMDD.")
        return

    # 現在の日付を取得取得
    prediction_date_int = int(datetime.now().strftime("%Y%m%d"))

    # 日付と時刻を連結した形で ichingDate に渡す
    combined_date = int(f"{birthdate_int}{prediction_date_int}")
    iching.ichingDate(combined_date)

    # ichingDate と ichingText を使用して予測を取得
    fixPred, changePred = iching.getPredict()
    prediction = iching.ichingText(fixPred)
    # predictionを140文字に制限して送信
    shortened_prediction = (
        (prediction[:537] + "...") if len(prediction) > 140 else prediction
    )
    await ctx.send(f" ``` \n{shortened_prediction}``` ")


# Counts the number of members for each role and exports it to a CSV file and uploads it to Google Sheets
@bot.command()
async def rolecount(ctx):
    try:
        # 1. CSVの作成
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        # サーバー名を含め、Node.jsが見つけやすい名前に
        csv_filename = f"role_counts_{ctx.guild.name.replace(' ', '_')}_{timestamp}.csv"

        role_counts = []
        for role in ctx.guild.roles:
            if role.name != "@everyone":
                member_count = sum(1 for member in ctx.guild.members if role in member.roles)
                role_counts.append([role.name, member_count])

        # CSV保存（これがダッシュボードのデータ源になります）
        with open(csv_filename, "w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(["Role Name", "Member Count"])
            writer.writerows(role_counts)

        # 2. Discordへファイルを送信
        await ctx.send(
            f"Here is the member count for each role in {ctx.guild.name}:",
            file=discord.File(csv_filename),
        )

        # 3. Google Sheetsへのアップロード処理
        worksheet = workbook.worksheet(ROLECOUNT_SHEET)
        
        # 現在のスプレッドシートの状態を取得
        existing_data = worksheet.get_all_values()
        # ヘッダー（1行目）から現在の最大列数を確認
        current_headers = existing_data[0] if existing_data else []
        new_column_index = len(current_headers) + 1

        # --- 列が足りない場合の自動拡張 ---
        if new_column_index > worksheet.col_count:
            worksheet.add_cols(5) # 5列分余裕を持って追加

        # 日付をヘッダーに書き込み
        timestamp_str = datetime.now().strftime("%y%m%d")
        worksheet.update_cell(1, new_column_index, timestamp_str)

        # 既存のロールリストを取得（A列）
        sheet_roles = worksheet.col_values(1)[1:] # ヘッダー除外
        role_to_count = {r[0]: r[1] for r in role_counts}

        # 新しいロールがあれば行を追加
        for role_name in role_to_count.keys():
            if role_name not in sheet_roles:
                worksheet.append_row([role_name])
                sheet_roles.append(role_name) # リストも更新

        # --- 書き込みデータの準備（一括更新用） ---
        # セルを一つずつ更新すると遅いので、列データをまとめて作成
        update_values = []
        for role in sheet_roles:
            count = role_to_count.get(role, 0)
            update_values.append([count]) # [[val1], [val2], ...] の形式

        # 一括更新（例: B2:B20 のように特定の範囲を一度に更新）
        range_label = f"{gspread.utils.rowcol_to_a1(2, new_column_index)}:{gspread.utils.rowcol_to_a1(len(sheet_roles)+1, new_column_index)}"
        worksheet.update(range_label, update_values)

        print(f"Successfully updated Google Sheets and saved {csv_filename}")

        # ※ os.remove(csv_filename) は実行しない（ダッシュボード用）

    except Exception as e:
        print(f"Error in rolecount: {e}")
        await ctx.send(f"An error occurred: {e}")

# Bot command to send the ngrok URL
@bot.command()
async def sendchart(ctx):
    await ctx.send(f"Here is the chart:{ngrok_tunnel.public_url}")


# Initialize the restricted channel ID
restricted_channel_id = None


# BOT command to restrict commands to a specific channel
@bot.command()
@commands.has_permissions(administrator=True)
async def restriction(ctx, channel_id: int):
    global restricted_channel_id
    restricted_channel_id = channel_id
    if channel := bot.get_channel(channel_id):
        await ctx.send(f"Commands have been restricted in {channel.name}.")
    else:
        await ctx.send("Invalid channel ID.")


# Check if the command is being used in the restricted channel
@bot.check
async def globally_block_dms(ctx):
    if restricted_channel_id is None:
        return True  # No restriction set, allow all commands
    return ctx.channel.id == restricted_channel_id


# botの設定を行うコマンド
@bot.command()
async def info(ctx):
    data_collection_channel = bot.get_channel(channelID)
    restricted_channel = bot.get_channel(restricted_channel_id)

    embed = discord.Embed(title="Bot Information", color=0x55A7F7)
    if data_collection_channel:
        embed.add_field(
            name="Data Collection Channel",
            value=f"{data_collection_channel.name} (ID: {data_collection_channel.id})",
            inline=False,
        )
    else:
        embed.add_field(name="Data Collection Channel", value="Not found", inline=False)

    if restricted_channel:
        embed.add_field(
            name="Restricted Channel",
            value=f"{restricted_channel.name} (ID: {restricted_channel.id})",
            inline=False,
        )
    else:
        embed.add_field(name="Restricted Channel", value="Not found", inline=False)

    await ctx.send(embed=embed)


# Simple ping command to check if the bot is responsive
@bot.command()
async def ping(ctx):
    await ctx.send("pong!")


# Error handling
@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(
            "Error: Missing required argument. Please provide all required arguments."
        )

    """elif isinstance(error, commands.CommandInvokeError):
        await ctx.send('Error: An error occurred while invoking the command.')
    else:
        await ctx.send('An unknown error occurred.')
    """


bot.run(botToken)
