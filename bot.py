import os
import re
import sqlite3
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

TOKEN = os.getenv("DISCORD_TOKEN")
DB_PATH = os.getenv("DB_PATH", "olli_factory.sqlite3")
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("olli-factory")

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN 환경변수가 없습니다. Railway Variables에 봇 토큰을 등록하세요.")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            nickname TEXT NOT NULL,
            zepeto_id TEXT NOT NULL,
            profile_url TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            reviewer_id INTEGER,
            created_at TEXT NOT NULL
        )
        """)
        con.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            guild_id INTEGER PRIMARY KEY,
            verified_role_id INTEGER,
            review_channel_id INTEGER,
            apply_channel_id INTEGER,
            asset_category_id INTEGER
        )
        """)

def get_settings(guild_id):
    with db() as con:
        row = con.execute("SELECT * FROM settings WHERE guild_id=?", (guild_id,)).fetchone()
        return dict(row) if row else None

def save_settings(guild_id, **values):
    old = get_settings(guild_id) or {}
    merged = {
        "verified_role_id": values.get("verified_role_id", old.get("verified_role_id")),
        "review_channel_id": values.get("review_channel_id", old.get("review_channel_id")),
        "apply_channel_id": values.get("apply_channel_id", old.get("apply_channel_id")),
        "asset_category_id": values.get("asset_category_id", old.get("asset_category_id")),
    }
    with db() as con:
        con.execute("""
        INSERT INTO settings(guild_id, verified_role_id, review_channel_id, apply_channel_id, asset_category_id)
        VALUES(?,?,?,?,?)
        ON CONFLICT(guild_id) DO UPDATE SET
        verified_role_id=excluded.verified_role_id,
        review_channel_id=excluded.review_channel_id,
        apply_channel_id=excluded.apply_channel_id,
        asset_category_id=excluded.asset_category_id
        """, (guild_id, *merged.values()))

def is_admin(member):
    return isinstance(member, discord.Member) and (
        member.guild_permissions.administrator or member.guild_permissions.manage_guild
    )

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

def safe_channel_name(value):
    value = re.sub(r"[^a-zA-Z0-9가-힣_-]", "-", value.strip().lower())
    value = re.sub(r"-+", "-", value).strip("-")
    return value[:90] or "새-채널"

class ApplyModal(discord.ui.Modal, title="OLLI FACTORY 팔로우 인증 신청"):
    nickname = discord.ui.TextInput(label="팔로우한 제페토 계정 닉네임", max_length=50)
    zepeto_id = discord.ui.TextInput(label="제페토 ID", max_length=50)
    profile_url = discord.ui.TextInput(
        label="본인 제페토 프로필 링크",
        placeholder="https://zepeto.me/...",
        max_length=200
    )

    async def on_submit(self, interaction: discord.Interaction):
        settings = get_settings(interaction.guild_id)
        if not settings:
            return await interaction.response.send_message("서버 설정이 아직 완료되지 않았어요. 관리자에게 문의해 주세요.", ephemeral=True)

        with db() as con:
            existing = con.execute(
                "SELECT id FROM applications WHERE guild_id=? AND user_id=? AND status='pending'",
                (interaction.guild_id, interaction.user.id)
            ).fetchone()
            if existing:
                return await interaction.response.send_message("이미 검토 대기 중인 신청이 있어요. 잠시 기다려 주세요.", ephemeral=True)

            cur = con.execute("""
                INSERT INTO applications(guild_id,user_id,nickname,zepeto_id,profile_url,status,created_at)
                VALUES(?,?,?,?,?,'pending',?)
            """, (
                interaction.guild_id, interaction.user.id,
                str(self.nickname), str(self.zepeto_id), str(self.profile_url),
                datetime.now(timezone.utc).isoformat()
            ))
            app_id = cur.lastrowid

        review_channel = interaction.guild.get_channel(settings["review_channel_id"])
        if not isinstance(review_channel, discord.TextChannel):
            return await interaction.response.send_message("검토 채널을 찾을 수 없어요. 관리자에게 `/olli_setup` 재실행을 요청해 주세요.", ephemeral=True)

        embed = discord.Embed(title=f"팔로우 인증 신청 #{app_id}", color=0x8F9BA8)
        embed.add_field(name="신청자", value=f"{interaction.user.mention}\n`{interaction.user.id}`", inline=False)
        embed.add_field(name="팔로우한 계정 닉네임", value=str(self.nickname), inline=True)
        embed.add_field(name="제페토 ID", value=str(self.zepeto_id), inline=True)
        embed.add_field(name="본인 프로필 링크", value=str(self.profile_url), inline=False)
        embed.set_footer(text="관리자가 프로필을 확인한 뒤 승인 또는 거절해 주세요.")
        await review_channel.send(embed=embed, view=ReviewView(app_id))
        await interaction.response.send_message("신청이 접수됐어요! 관리자가 확인한 뒤 결과를 알려드릴게요.", ephemeral=True)

class ApplyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="팔로우 인증 신청", style=discord.ButtonStyle.primary, custom_id="olli:apply")
    async def apply(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ApplyModal())

class ReviewView(discord.ui.View):
    def __init__(self, app_id: int):
        super().__init__(timeout=None)
        self.app_id = app_id
        self.approve.custom_id = f"olli:approve:{app_id}"
        self.reject.custom_id = f"olli:reject:{app_id}"

    async def _review(self, interaction: discord.Interaction, approve: bool):
        if not is_admin(interaction.user):
            return await interaction.response.send_message("관리자만 처리할 수 있어요.", ephemeral=True)

        with db() as con:
            row = con.execute(
                "SELECT * FROM applications WHERE id=? AND guild_id=?",
                (self.app_id, interaction.guild_id)
            ).fetchone()
            if not row:
                return await interaction.response.send_message("신청 정보를 찾을 수 없어요.", ephemeral=True)
            if row["status"] != "pending":
                return await interaction.response.send_message("이미 처리된 신청이에요.", ephemeral=True)

        settings = get_settings(interaction.guild_id)
        role = interaction.guild.get_role(settings["verified_role_id"]) if settings else None
        member = interaction.guild.get_member(row["user_id"])
        if member is None:
            try:
                member = await interaction.guild.fetch_member(row["user_id"])
            except discord.NotFound:
                member = None

        if approve:
            if role is None:
                return await interaction.response.send_message("인증 역할이 없어요. `/olli_setup`을 다시 실행해 주세요.", ephemeral=True)
            if member is None:
                return await interaction.response.send_message("신청자가 서버에서 나가서 역할을 지급할 수 없어요.", ephemeral=True)
            try:
                await member.add_roles(role, reason=f"OLLI FACTORY 인증 신청 #{self.app_id} 승인")
            except discord.Forbidden:
                return await interaction.response.send_message("역할 지급 권한이 없어요. 봇 역할을 인증 역할보다 위로 올려 주세요.", ephemeral=True)
            status = "approved"
            notice = f"{member.mention} 인증 승인 완료! `{role.name}` 역할을 지급했어요."
            dm_text = "OLLI FACTORY 팔로우 인증이 승인됐어요. 에셋 배포 채널을 이용할 수 있어요."
            color = 0x43B581
        else:
            status = "rejected"
            notice = f"신청 #{self.app_id} 거절 처리 완료."
            dm_text = "OLLI FACTORY 팔로우 인증 신청이 거절됐어요. 정보가 잘못되었다면 다시 신청해 주세요."
            color = 0xE05B66

        with db() as con:
            con.execute(
                "UPDATE applications SET status=?, reviewer_id=? WHERE id=?",
                (status, interaction.user.id, self.app_id)
            )

        if member:
            try:
                await member.send(dm_text)
            except discord.Forbidden:
                pass

        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(notice, ephemeral=True)

    @discord.ui.button(label="승인", style=discord.ButtonStyle.success)
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._review(interaction, True)

    @discord.ui.button(label="거절", style=discord.ButtonStyle.danger)
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._review(interaction, False)

@bot.event
async def on_ready():
    init_db()
    # Re-register persistent controls so old application/review messages keep working after restart.
    bot.add_view(ApplyView())
    with db() as con:
        rows = con.execute("SELECT id FROM applications WHERE status='pending'").fetchall()
    for row in rows:
        bot.add_view(ReviewView(row["id"]))
    try:
        synced = await bot.tree.sync()
        log.info("Synced %s application commands", len(synced))
    except Exception:
        log.exception("Slash command sync failed")
    log.info("Logged in as %s", bot.user)

@bot.tree.command(name="olli_setup", description="인증 역할과 인증/검토/에셋 채널을 자동으로 만들어요.")
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def olli_setup(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True, thinking=True)
    guild = interaction.guild
    me = guild.me or guild.get_member(bot.user.id)

    # Create or reuse the verified role.
    role = discord.utils.get(guild.roles, name="제페토 인증")
    if role is None:
        role = await guild.create_role(name="제페토 인증", color=discord.Color.from_rgb(145, 160, 175), reason="OLLI FACTORY 자동 설정")

    # Put bot role above the verified role if Discord permits; otherwise explain in response.
    bot_top = me.top_role if me else None
    hierarchy_ok = bool(bot_top and bot_top > role)

    everyone = guild.default_role
    admin_overwrites = {
        everyone: discord.PermissionOverwrite(view_channel=False),
    }
    for m in guild.members:
        if m.guild_permissions.administrator:
            admin_overwrites[m] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

    # Categories are created at the server root. Reuse exact names on rerun.
    auth_cat = discord.utils.get(guild.categories, name="OLLI FACTORY · 인증")
    if auth_cat is None:
        auth_cat = await guild.create_category("OLLI FACTORY · 인증")

    apply_channel = discord.utils.get(auth_cat.text_channels, name="인증-신청")
    if apply_channel is None:
        apply_channel = await guild.create_text_channel("인증-신청", category=auth_cat)

    review_channel = discord.utils.get(auth_cat.text_channels, name="인증-검토")
    if review_channel is None:
        review_channel = await guild.create_text_channel("인증-검토", category=auth_cat)

    # Review channel is private to administrators and the bot.
    await review_channel.set_permissions(everyone, view_channel=False)
    await review_channel.set_permissions(guild.me, view_channel=True, send_messages=True, embed_links=True, read_message_history=True)
    for m in guild.members:
        if m.guild_permissions.administrator:
            await review_channel.set_permissions(m, view_channel=True, send_messages=True, read_message_history=True)

    # Asset category and channel: only verified members + admins + bot can view.
    asset_cat = discord.utils.get(guild.categories, name="OLLI FACTORY · 에셋")
    if asset_cat is None:
        asset_cat = await guild.create_category("OLLI FACTORY · 에셋")
    await asset_cat.set_permissions(everyone, view_channel=False)
    await asset_cat.set_permissions(role, view_channel=True, send_messages=False, read_message_history=True)
    await asset_cat.set_permissions(guild.me, view_channel=True, send_messages=True, embed_links=True, read_message_history=True)
    for m in guild.members:
        if m.guild_permissions.administrator:
            await asset_cat.set_permissions(m, view_channel=True, send_messages=True, read_message_history=True)

    asset_channel = discord.utils.get(asset_cat.text_channels, name="에셋-배포")
    if asset_channel is None:
        asset_channel = await guild.create_text_channel("에셋-배포", category=asset_cat)
    await asset_channel.set_permissions(everyone, view_channel=False)
    await asset_channel.set_permissions(role, view_channel=True, send_messages=False, read_message_history=True)
    await asset_channel.set_permissions(guild.me, view_channel=True, send_messages=True, embed_links=True, read_message_history=True)
    for m in guild.members:
        if m.guild_permissions.administrator:
            await asset_channel.set_permissions(m, view_channel=True, send_messages=True, read_message_history=True)

    save_settings(
        guild.id,
        verified_role_id=role.id,
        review_channel_id=review_channel.id,
        apply_channel_id=apply_channel.id,
        asset_category_id=asset_cat.id
    )

    # Post or reuse the application panel.
    panel = discord.Embed(
        title="OLLI FACTORY | 제페토 팔로우 인증",
        description=(
            "아래 버튼을 눌러 인증을 신청해 주세요.\n\n"
            "필요한 정보:\n"
            "• 팔로우한 제페토 계정 닉네임\n"
            "• 제페토 ID\n"
            "• 본인 제페토 프로필 링크\n\n"
            "관리자가 프로필을 확인한 뒤 승인하면 에셋 배포 채널이 열립니다."
        ),
        color=0x9AA8B5
    )
    await apply_channel.send(embed=panel, view=ApplyView())

    msg = (
        "서버 기본 구성을 만들었어요!\n"
        f"• 인증 역할: {role.mention}\n"
        f"• 신청 채널: {apply_channel.mention}\n"
        f"• 관리자 검토 채널: {review_channel.mention}\n"
        f"• 인증 전용 에셋 채널: {asset_channel.mention}\n\n"
    )
    if not hierarchy_ok:
        msg += "⚠️ 봇 역할을 서버 설정 → 역할에서 `제페토 인증` 역할보다 위로 올려야 승인 시 역할을 지급할 수 있어요."
    await interaction.followup.send(msg, ephemeral=True)

@bot.tree.command(name="olli_create_channel", description="에셋 카테고리에 채널을 추가해요.")
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(
    channel_name="만들 채널 이름",
    access="채널을 볼 수 있는 사람"
)
@app_commands.choices(access=[
    app_commands.Choice(name="인증된 멤버만", value="verified"),
    app_commands.Choice(name="모든 서버 멤버", value="everyone"),
    app_commands.Choice(name="관리자만", value="admins"),
])
async def olli_create_channel(interaction: discord.Interaction, channel_name: str, access: app_commands.Choice[str]):
    settings = get_settings(interaction.guild_id)
    if not settings or not settings["verified_role_id"]:
        return await interaction.response.send_message("먼저 `/olli_setup`을 실행해 주세요.", ephemeral=True)
    guild = interaction.guild
    category = guild.get_channel(settings["asset_category_id"])
    role = guild.get_role(settings["verified_role_id"])
    if not isinstance(category, discord.CategoryChannel) or role is None:
        return await interaction.response.send_message("에셋 카테고리 또는 인증 역할을 찾을 수 없어요. `/olli_setup`을 다시 실행해 주세요.", ephemeral=True)

    name = safe_channel_name(channel_name)
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True, read_message_history=True),
    }
    for m in guild.members:
        if m.guild_permissions.administrator:
            overwrites[m] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
    if access.value == "verified":
        overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=False, read_message_history=True)
    elif access.value == "everyone":
        overwrites[guild.default_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
    channel = await guild.create_text_channel(name, category=category, overwrites=overwrites)
    await interaction.response.send_message(f"채널을 만들었어요: {channel.mention}\n공개 범위: **{access.name}**", ephemeral=True)

@bot.tree.command(name="olli_panel", description="인증 신청 패널을 다시 게시해요.")
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def olli_panel(interaction: discord.Interaction):
    settings = get_settings(interaction.guild_id)
    channel = interaction.guild.get_channel(settings["apply_channel_id"]) if settings else None
    if not isinstance(channel, discord.TextChannel):
        return await interaction.response.send_message("먼저 `/olli_setup`을 실행해 주세요.", ephemeral=True)
    embed = discord.Embed(
        title="OLLI FACTORY | 제페토 팔로우 인증",
        description="아래 버튼을 눌러 팔로우 인증을 신청해 주세요.",
        color=0x9AA8B5
    )
    await channel.send(embed=embed, view=ApplyView())
    await interaction.response.send_message(f"{channel.mention}에 신청 패널을 다시 게시했어요.", ephemeral=True)

@bot.tree.command(name="olli_status", description="내 팔로우 인증 신청 상태를 확인해요.")
@app_commands.guild_only()
async def olli_status(interaction: discord.Interaction):
    with db() as con:
        row = con.execute(
            "SELECT status, created_at FROM applications WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 1",
            (interaction.guild_id, interaction.user.id)
        ).fetchone()
    if not row:
        return await interaction.response.send_message("아직 신청 내역이 없어요.", ephemeral=True)
    labels = {"pending": "검토 대기", "approved": "인증 완료", "rejected": "거절"}
    await interaction.response.send_message(f"최근 신청 상태: **{labels.get(row['status'], row['status'])}**", ephemeral=True)

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        message = "이 명령어는 서버 관리자만 사용할 수 있어요."
    else:
        log.exception("Application command error", exc_info=error)
        message = "명령 실행 중 오류가 발생했어요. Railway 로그를 확인해 주세요."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        pass

bot.run(TOKEN)
