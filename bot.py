import discord
from discord import app_commands
import os
import json
from pathlib import Path
from datetime import datetime, timezone

TOKEN = os.environ.get("DISCORD_BOT_TOKEN")
if not TOKEN:
    raise ValueError("DISCORD_BOT_TOKEN environment variable is not set")

CONFIG_PATH = Path(__file__).parent / "data" / "log-channels.json"


def load_config() -> dict:
    try:
        if CONFIG_PATH.exists():
            return json.loads(CONFIG_PATH.read_text())
    except Exception:
        pass
    return {}


def save_config(cfg: dict):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2))


log_channels: dict = load_config()

intents = discord.Intents.default()
intents.members = True
intents.presences = True
intents.message_content = True
intents.voice_states = True


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        for guild in self.guilds:
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)


bot = Bot()


def status_color(status: discord.Status) -> discord.Color:
    return {
        discord.Status.online: discord.Color.green(),
        discord.Status.idle: discord.Color.yellow(),
        discord.Status.dnd: discord.Color.red(),
    }.get(status, discord.Color.grayed_out())


def status_label(status: discord.Status) -> str:
    return {
        discord.Status.online: "🟢 Online",
        discord.Status.idle: "🌙 Idle",
        discord.Status.dnd: "🔴 Do Not Disturb",
    }.get(status, "⚫ Offline / Invisible")


def activity_label(member: discord.Member) -> str:
    if not member.activities:
        return "None"
    parts = []
    for a in member.activities:
        if isinstance(a, discord.Game):
            parts.append(f"🎮 Playing **{a.name}**")
        elif isinstance(a, discord.Streaming):
            parts.append(f"📺 Streaming **{a.name}**")
        elif isinstance(a, discord.Spotify):
            parts.append(f"🎵 Listening to **{a.title}** by {a.artist}")
        elif isinstance(a, discord.Activity):
            if a.type == discord.ActivityType.watching:
                parts.append(f"👁 Watching **{a.name}**")
            elif a.type == discord.ActivityType.competing:
                parts.append(f"🏆 Competing in **{a.name}**")
            elif a.type == discord.ActivityType.custom:
                parts.append(f"💬 {a.state or a.name}")
            else:
                parts.append(a.name)
    return "\n".join(parts) or "None"


def format_date(dt: datetime | None) -> str:
    if not dt:
        return "Unknown"
    ts = int(dt.timestamp())
    return f"<t:{ts}:F> (<t:{ts}:R>)"


def account_age(dt: datetime | None) -> str:
    if not dt:
        return "Unknown"
    days = (datetime.now(timezone.utc) - dt).days
    if days < 30:
        return f"{days} day{'s' if days != 1 else ''} old"
    months = days // 30
    if months < 12:
        return f"~{months} month{'s' if months != 1 else ''} old"
    years = months // 12
    return f"~{years} year{'s' if years != 1 else ''} old"


async def get_log_channel(guild: discord.Guild) -> discord.TextChannel | None:
    channel_id = log_channels.get(str(guild.id))
    if not channel_id:
        return None
    ch = guild.get_channel(int(channel_id))
    return ch if isinstance(ch, discord.TextChannel) else None


async def send_log(guild: discord.Guild, embed: discord.Embed):
    ch = await get_log_channel(guild)
    if ch:
        try:
            await ch.send(embed=embed)
        except Exception as e:
            print(f"Failed to send log: {e}")


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    for guild in bot.guilds:
        bot.tree.copy_global_to(guild=guild)
        await bot.tree.sync(guild=guild)
    print(f"Commands synced for {len(bot.guilds)} guild(s)")
    await bot.change_presence(
        activity=discord.Activity(type=discord.ActivityType.watching, name="the server")
    )


@bot.event
async def on_guild_join(guild: discord.Guild):
    bot.tree.copy_global_to(guild=guild)
    await bot.tree.sync(guild=guild)


@bot.event
async def on_member_join(member: discord.Member):
    embed = discord.Embed(
        title="📥 Member Joined",
        color=discord.Color.green(),
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="User", value=f"{member.mention} ({member.name})", inline=True)
    embed.add_field(name="ID", value=str(member.id), inline=True)
    embed.add_field(name="Account Created", value=format_date(member.created_at), inline=False)
    embed.add_field(name="Account Age", value=account_age(member.created_at), inline=True)
    embed.add_field(name="Bot?", value="Yes" if member.bot else "No", inline=True)
    embed.set_footer(text=f"Member #{member.guild.member_count}")
    await send_log(member.guild, embed)


@bot.event
async def on_member_remove(member: discord.Member):
    roles = (
        ", ".join(r.name for r in member.roles if r != member.guild.default_role) or "None"
    )
    embed = discord.Embed(
        title="📤 Member Left",
        color=discord.Color.red(),
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="User", value=f"{member.mention} ({member.name})", inline=True)
    embed.add_field(name="ID", value=str(member.id), inline=True)
    embed.add_field(name="Joined", value=format_date(member.joined_at), inline=False)
    embed.add_field(name="Roles Had", value=roles, inline=False)
    await send_log(member.guild, embed)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    changes = []

    if before.nick != after.nick:
        changes.append(
            ("🏷️ Nickname Changed", f"**Before:** {before.nick or 'None'}\n**After:** {after.nick or 'None'}", False)
        )

    added = [r for r in after.roles if r not in before.roles and r != after.guild.default_role]
    removed = [r for r in before.roles if r not in after.roles and r != before.guild.default_role]

    if added:
        changes.append(("✅ Roles Added", ", ".join(r.mention for r in added), False))
    if removed:
        changes.append(("❌ Roles Removed", ", ".join(r.mention for r in removed), False))

    if not changes:
        return

    embed = discord.Embed(
        title="✏️ Member Updated",
        color=discord.Color.yellow(),
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_thumbnail(url=after.display_avatar.url)
    embed.description = f"{after.mention} ({after.name})"
    for name, value, inline in changes:
        embed.add_field(name=name, value=value, inline=inline)
    await send_log(after.guild, embed)


@bot.event
async def on_presence_update(before: discord.Member, after: discord.Member):
    if after.bot:
        return
    old_s, new_s = before.status, after.status
    if old_s == new_s:
        return
    significant = (old_s == discord.Status.offline) != (new_s == discord.Status.offline)
    if not significant:
        return

    embed = discord.Embed(
        title="📶 Status Changed",
        color=status_color(new_s),
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_thumbnail(url=after.display_avatar.url)
    embed.description = f"{after.mention} ({after.name})"
    embed.add_field(name="Before", value=status_label(old_s), inline=True)
    embed.add_field(name="After", value=status_label(new_s), inline=True)
    embed.add_field(name="Activity", value=activity_label(after), inline=False)
    await send_log(after.guild, embed)


@bot.event
async def on_voice_state_update(
    member: discord.Member,
    before: discord.VoiceState,
    after: discord.VoiceState,
):
    if member.bot:
        return
    embed = None
    if not before.channel and after.channel:
        embed = discord.Embed(title="🔊 Joined Voice", color=discord.Color.green(), timestamp=datetime.now(timezone.utc))
        embed.description = f"{member.mention} joined **{after.channel.name}**"
    elif before.channel and not after.channel:
        embed = discord.Embed(title="🔇 Left Voice", color=discord.Color.red(), timestamp=datetime.now(timezone.utc))
        embed.description = f"{member.mention} left **{before.channel.name}**"
    elif before.channel and after.channel and before.channel != after.channel:
        embed = discord.Embed(title="🔀 Switched Voice Channel", color=discord.Color.yellow(), timestamp=datetime.now(timezone.utc))
        embed.description = f"{member.mention} moved from **{before.channel.name}** → **{after.channel.name}**"
    if embed:
        embed.set_thumbnail(url=member.display_avatar.url)
        await send_log(member.guild, embed)


@bot.tree.command(name="setup", description="Set the channel for live member update notifications")
@app_commands.default_permissions(manage_guild=True)
@app_commands.describe(channel="The text channel to post live updates in")
async def setup(interaction: discord.Interaction, channel: discord.TextChannel):
    log_channels[str(interaction.guild_id)] = str(channel.id)
    save_config(log_channels)
    embed = discord.Embed(
        title="✅ Live Updates Configured",
        color=discord.Color.green(),
        timestamp=datetime.now(timezone.utc),
    )
    embed.description = (
        f"Live member updates will now be posted in {channel.mention}.\n\n"
        "**What will be logged:**\n"
        "📥 Member joins\n📤 Member leaves\n✏️ Nickname & role changes\n"
        "📶 Status changes (online ↔ offline)\n🔊 Voice channel joins/leaves/moves"
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="userinfo", description="Shows detailed information about a server member")
@app_commands.describe(user="The user to look up (defaults to yourself)")
async def userinfo(interaction: discord.Interaction, user: discord.Member = None):
    await interaction.response.defer()
    member = user or interaction.guild.get_member(interaction.user.id)
    if not member:
        await interaction.followup.send("Could not fetch that member.")
        return

    roles = [
        r.mention
        for r in sorted(member.roles, key=lambda r: -r.position)
        if r != interaction.guild.default_role
    ]
    embed = discord.Embed(
        title=member.display_name,
        color=status_color(member.status),
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="👤 Username", value=member.name, inline=True)
    embed.add_field(name="🆔 User ID", value=str(member.id), inline=True)
    embed.add_field(name="🤖 Bot?", value="Yes" if member.bot else "No", inline=True)
    embed.add_field(name="📶 Status", value=status_label(member.status), inline=True)
    embed.add_field(name="🎯 Activity", value=activity_label(member), inline=False)
    embed.add_field(name="📅 Account Created", value=format_date(member.created_at), inline=False)
    embed.add_field(name="📥 Joined Server", value=format_date(member.joined_at), inline=False)
    embed.add_field(name="🎂 Account Age", value=account_age(member.created_at), inline=True)
    embed.add_field(name="🏷️ Nickname", value=member.nick or "None", inline=True)
    embed.add_field(
        name=f"🎭 Roles ({len(roles)})",
        value=", ".join(roles[:20]) or "No roles",
        inline=False,
    )
    embed.set_footer(text=f"Requested by {interaction.user.name}")
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="members", description="Lists all members in the server with basic info")
async def members_cmd(interaction: discord.Interaction):
    await interaction.response.defer()
    await interaction.guild.chunk()
    humans = [m for m in interaction.guild.members if not m.bot]
    bots = len(interaction.guild.members) - len(humans)
    sorted_members = sorted(humans, key=lambda m: m.joined_at or datetime.now(timezone.utc))

    status_counts = {"online": 0, "idle": 0, "dnd": 0, "offline": 0}
    for m in interaction.guild.members:
        s = str(m.status)
        if s in status_counts:
            status_counts[s] += 1

    lines = []
    for i, m in enumerate(sorted_members[:20], 1):
        dot = status_label(m.status).split(" ")[0]
        joined = f"<t:{int(m.joined_at.timestamp())}:R>" if m.joined_at else "unknown"
        lines.append(f"{i}. {dot} **{m.display_name}** — joined {joined}")

    embed = discord.Embed(
        title=f"👥 Members of {interaction.guild.name}",
        color=discord.Color.blurple(),
        timestamp=datetime.now(timezone.utc),
    )
    embed.description = "\n".join(lines) or "No members found."
    embed.add_field(name="Total Members", value=str(interaction.guild.member_count), inline=True)
    embed.add_field(name="Humans", value=str(len(humans)), inline=True)
    embed.add_field(name="Bots", value=str(bots), inline=True)
    embed.add_field(
        name="Status Breakdown",
        value=f"🟢 {status_counts['online']} online  🌙 {status_counts['idle']} idle  🔴 {status_counts['dnd']} DND  ⚫ {status_counts['offline']} offline",
        inline=False,
    )
    footer = (
        f"Showing first 20 of {len(humans)} humans"
        if len(humans) > 20
        else f"All {len(humans)} humans, sorted by join date"
    )
    embed.set_footer(text=footer)
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="serverinfo", description="Shows information about this server")
async def serverinfo(interaction: discord.Interaction):
    await interaction.response.defer()
    guild = interaction.guild
    online = sum(1 for m in guild.members if m.status == discord.Status.online)
    roles_count = len([r for r in guild.roles if r != guild.default_role])
    log_ch_id = log_channels.get(str(guild.id))
    log_ch_str = f"<#{log_ch_id}>" if log_ch_id else "Not configured — use /setup"

    embed = discord.Embed(
        title=f"🏰 {guild.name}",
        color=discord.Color.blurple(),
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.add_field(name="🆔 Server ID", value=str(guild.id), inline=True)
    embed.add_field(name="👑 Owner", value=f"<@{guild.owner_id}>", inline=True)
    embed.add_field(name="📅 Created", value=format_date(guild.created_at), inline=False)
    embed.add_field(name="👥 Members", value=f"{guild.member_count} total / {online} online", inline=True)
    embed.add_field(name="📢 Channels", value=str(len(guild.channels)), inline=True)
    embed.add_field(name="🎭 Roles", value=str(roles_count), inline=True)
    embed.add_field(name="😀 Emojis", value=str(len(guild.emojis)), inline=True)
    embed.add_field(name="✅ Verification Level", value=str(guild.verification_level), inline=True)
    embed.add_field(
        name="🚀 Boost Level",
        value=f"Tier {guild.premium_tier} ({guild.premium_subscription_count or 0} boosts)",
        inline=True,
    )
    embed.add_field(name="📋 Live Updates Channel", value=log_ch_str, inline=False)
    embed.set_footer(text=f"Requested by {interaction.user.name}")
    if guild.banner:
        embed.set_image(url=guild.banner.url)
    await interaction.followup.send(embed=embed)


bot.run(TOKEN)
