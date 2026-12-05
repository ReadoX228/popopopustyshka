import os
import json
import discord
from discord.ext import commands, tasks

TOKEN = os.getenv("DISCORD_TOKEN") or os.getenv("BOT_TOKEN")
AFK_CHANNEL_ID = int(os.getenv("AFK_CHANNEL_ID", "0"))
CUSTOM_STATUS_TEXT = os.getenv("CUSTOM_STATUS_TEXT", "Перенаправляю в 🎙️AFK🎙️")
AUTO_DELETE_SECONDS = 180  # 3 минуты

DATA_DIR = os.getenv("DATA_DIR", "data")
DATA_FILE = os.path.join(DATA_DIR, "afk_muted_users.json")

intents = discord.Intents.default()
intents.voice_states = True
intents.guilds = True
intents.members = True
intents.message_content = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents,
    heartbeat_timeout=150.0,
    help_command=None
)


def load_afk_users() -> set[int]:
    os.makedirs(DATA_DIR, exist_ok=True)
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return set(int(uid) for uid in data.get("muted_users", []))
        except Exception as e:
            print(f"[ПРЕДУПРЕЖДЕНИЕ] Не удалось прочитать {DATA_FILE}: {e}")
    return set()


def save_afk_users(users_set: set[int]):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump({"muted_users": list(users_set)}, f, indent=4)


afk_muted_users = load_afk_users()


@bot.before_invoke
async def schedule_user_message_delete(ctx):
    if ctx.guild is not None:
        try:
            await ctx.message.delete(delay=AUTO_DELETE_SECONDS)
        except (discord.Forbidden, discord.HTTPException):
            pass


@tasks.loop(minutes=5)
async def keep_presence():
    if bot.is_ready():
        await bot.change_presence(
            status=discord.Status.online,
            activity=discord.CustomActivity(name=CUSTOM_STATUS_TEXT)
        )


@bot.event
async def on_ready():
    print(f"[OK] AFK-бот успешно запущен как {bot.user}!")
    await bot.change_presence(
        status=discord.Status.online,
        activity=discord.CustomActivity(name=CUSTOM_STATUS_TEXT)
    )
    if not keep_presence.is_running():
        keep_presence.start()


@bot.command(name="afk")
async def afk_command(ctx):
    if not ctx.guild:
        return

    if not AFK_CHANNEL_ID:
        await ctx.send(
            "❌ Не задана переменная окружения `AFK_CHANNEL_ID`!",
            delete_after=AUTO_DELETE_SECONDS
        )
        return

    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send(
            "❌ Сначала зайди в любой голосовой канал, чтобы я мог перенаправить тебя в AFK!",
            delete_after=AUTO_DELETE_SECONDS
        )
        return

    afk_channel = ctx.guild.get_channel(AFK_CHANNEL_ID)
    if not afk_channel or not isinstance(afk_channel, (discord.VoiceChannel, discord.StageChannel)):
        await ctx.send(
            "❌ Голосовой канал AFK не найден на сервере! Проверь `AFK_CHANNEL_ID`.",
            delete_after=AUTO_DELETE_SECONDS
        )
        return

    await ctx.send(
        "Сейчас перенаправлю вас в войс 🎙️AFK🎙️",
        delete_after=AUTO_DELETE_SECONDS
    )

    try:
        afk_muted_users.add(ctx.author.id)
        save_afk_users(afk_muted_users)

        await ctx.author.move_to(afk_channel, reason="Перенаправление по команде !afk")
        await ctx.author.edit(mute=True, deafen=True, reason="Режим AFK")
        print(f"[AFK] {ctx.author} перемещён в {afk_channel.name} и заглушен.")
    except discord.Forbidden:
        afk_muted_users.discard(ctx.author.id)
        save_afk_users(afk_muted_users)
        await ctx.send(
            "❌ У бота не хватает прав («Перемещать участников», «Отключать микрофон», «Отключать звук»).",
            delete_after=AUTO_DELETE_SECONDS
        )
    except discord.HTTPException as e:
        afk_muted_users.discard(ctx.author.id)
        save_afk_users(afk_muted_users)
        print(f"[ОШИБКА AFK] {e}")


@bot.event
async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    if member.bot or member.id not in afk_muted_users:
        return

    left_afk_channel = (
        before.channel is not None
        and before.channel.id == AFK_CHANNEL_ID
        and (after.channel is None or after.channel.id != AFK_CHANNEL_ID)
    )

    rejoined_other_channel = (
        before.channel is None
        and after.channel is not None
        and after.channel.id != AFK_CHANNEL_ID
    )

    if left_afk_channel or rejoined_other_channel:
        if after.channel is not None:
            try:
                await member.edit(mute=False, deafen=False, reason="Выход из режима AFK")
                afk_muted_users.discard(member.id)
                save_afk_users(afk_muted_users)
                print(f"[AFK ВЫХОД] Снят мут и возвращён звук пользователю {member}.")
            except discord.Forbidden:
                print(f"[ОШИБКА] Нет прав на снятие мута с {member}.")
            except discord.HTTPException as e:
                print(f"[ОШИБКА API] {e}")


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("Не задан DISCORD_TOKEN в переменных окружения!")
    bot.run(TOKEN, reconnect=True)
