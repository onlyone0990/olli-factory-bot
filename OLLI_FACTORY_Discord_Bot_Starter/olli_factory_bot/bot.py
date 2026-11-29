import os
import re
import logging
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("DISCORD_TOKEN")
DB_PATH = os.getenv("DB_PATH", "/data/olli_factory.sqlite3")

intents = discord.Intents.default()
intents.members = True

class VerifyModal(discord.ui.Modal, title="OLLI FACTORY 팔로우 인증"):
    nickname = discord.ui.TextInput(
        label="팔로우한 제페토 계정 닉네임",
        placeholder="팔로우한 계정의 닉네임",
        max_length=80
    )
    zepeto_id = discord.ui.TextInput(
        label="제페토 ID",
        placeholder="제페토 ID를 입력해주세요",
        max_length=80
    )
    profile_url = discord.ui.TextInput(
        label="본인 제페토 프로필 링크",
        placeholder="https://...",
        max_length=300
    )

    async def on_submit(self, interaction: discord.Interaction):
        url = self.profile_url.value.strip()
        if not re.match(r"^https://\S+$", url, re.IGNORECASE):
            await interaction.response.send_message(
                "프로필 링크는 https://로 시작하는 주소를 입력해주세요.",
                ephemeral=True
            )
            return

        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT id FROM applications WHERE guild_id=? AND user_id=? AND status='pending'",
                (interaction.guild_id, interaction.user.id)
            ) as cur:
                existing = await cur.fetchone()
            if existing:
                await interaction.response.send_message(
                    "이미 승인 대기 중인 신청이 있어요. 관리자 확인을 기다려주세요.",
                    ephemeral=True
                )
                return

            cur = await db.execute(
                """INSERT INTO applications
                (guild_id, user_id, discord_name, nickname, zepeto_id, profile_url, status)
                VALUES (?, ?, ?, ?, ?, ?, 'pending')""",
                (interaction.guild_id, interaction.user.id, str(interaction.user),
                 self.nickname.value.strip(), self.zepeto_id.value.strip(), url)
            )
            app_id = cur.lastrowid
            await db.commit()

            async with db.execute(
                "SELECT review_channel_id FROM settings WHERE guild_id=?",
                (interaction.guild_id,)
            ) as cur:
                setting = await cur.fetchone()

        if not setting:
            await interaction.response.send_message(
                "서버 관리자가 먼저 `/olli_setup`을 설정해야 해요.",
                ephemeral=True
            )
            return

        channel = interaction.guild.get_channel(setting[0])
        if channel is None:
            await interaction.response.send_message(
                "인증 관리 채널을 찾을 수 없어요. 관리자에게 문의해주세요.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title=f"새 팔로우 인증 신청 #{app_id}",
            description="제페토 프로필을 확인한 뒤 승인 또는 거절해주세요.",
            color=discord.Color.from_rgb(190, 190, 190)
        )
        embed.add_field(name="디스코드 사용자", value=f"{interaction.user.mention}\n`{interaction.user.id}`", inline=False)
        embed.add_field(name="팔로우한 계정 닉네임", value=self.nickname.value, inline=True)
        embed.add_field(name="제페토 ID", value=self.zepeto_id.value, inline=True)
        embed.add_field(name="본인 프로필 링크", value=self.profile_url.value, inline=False)
        embed.set_footer(text="OLLI FACTORY · 관리자 전용 인증 검토")
        await channel.send(embed=embed, view=ReviewView(app_id))

        await interaction.response.send_message(
            "인증 신청이 접수됐어요. 관리자가 팔로우 여부를 확인한 뒤 결과를 알려드릴게요.",
            ephemeral=True
        )

class VerifyPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="팔로우 인증 신청하기",
        style=discord.ButtonStyle.primary,
        custom_id="olli:open_verify"
    )
    async def open_verify(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(VerifyModal())

class ReviewView(discord.ui.View):
    def __init__(self, application_id: int):
        super().__init__(timeout=None)
        self.application_id = application_id
        approve = discord.ui.Button(
            label="승인",
            style=discord.ButtonStyle.success,
            custom_id=f"olli:approve:{application_id}"
        )
        reject = discord.ui.Button(
            label="거절",
            style=discord.ButtonStyle.danger,
            custom_id=f"olli:reject:{application_id}"
        )
        approve.callback = self.approve
        reject.callback = self.reject
        self.add_item(approve)
        self.add_item(reject)

    async def _is_admin(self, interaction: discord.Interaction) -> bool:
        if interaction.user.guild_permissions.manage_guild or interaction.user.guild_permissions.administrator:
            return True
        await interaction.response.send_message("이 버튼은 서버 관리자만 사용할 수 있어요.", ephemeral=True)
        return False

    async def approve(self, interaction: discord.Interaction):
        if not await self._is_admin(interaction):
            return
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT guild_id, user_id, status FROM applications WHERE id=?",
                (self.application_id,)
            ) as cur:
                row = await cur.fetchone()
            async with db.execute(
                "SELECT verified_role_id FROM settings WHERE guild_id=?",
                (interaction.guild_id,)
            ) as cur:
                setting = await cur.fetchone()

        if not row or row[2] != "pending":
            await interaction.response.send_message("이 신청은 이미 처리됐거나 존재하지 않아요.", ephemeral=True)
            return
        if not setting:
            await interaction.response.send_message("먼저 `/olli_setup`을 설정해주세요.", ephemeral=True)
            return

        guild = interaction.guild
        member = guild.get_member(row[1])
        role = guild.get_role(setting[0])
        if role is None:
            await interaction.response.send_message("인증 역할을 찾을 수 없어요. 설정을 확인해주세요.", ephemeral=True)
            return
        if member is None:
            await interaction.response.send_message("신청자가 서버에 없어서 역할을 지급할 수 없어요.", ephemeral=True)
            return
        if role >= guild.me.top_role:
            await interaction.response.send_message(
                "봇 역할이 인증 역할보다 아래에 있어요. 서버 설정에서 봇 역할을 인증 역할보다 위로 올려주세요.",
                ephemeral=True
            )
            return

        try:
            await member.add_roles(role, reason=f"OLLI FACTORY 인증 신청 #{self.application_id} 승인")
        except discord.Forbidden:
            await interaction.response.send_message("역할 지급 권한이 없어요. 봇 권한과 역할 순서를 확인해주세요.", ephemeral=True)
            return

        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "UPDATE applications SET status='approved', reviewer_id=? WHERE id=? AND status='pending'",
                (interaction.user.id, self.application_id)
            )
            await db.commit()

        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(
            content=f"✅ 승인 완료 · {member.mention}에게 `{role.name}` 역할을 지급했습니다.",
            view=self
        )
        try:
            await member.send("OLLI FACTORY 제페토 팔로우 인증이 승인됐어요. 이제 에셋 배포 채널을 이용할 수 있어요.")
        except discord.Forbidden:
            pass

    async def reject(self, interaction: discord.Interaction):
        if not await self._is_admin(interaction):
            return
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute(
                "SELECT guild_id, user_id, status FROM applications WHERE id=?",
                (self.application_id,)
            ) as cur:
                row = await cur.fetchone()
            if not row or row[2] != "pending":
                await interaction.response.send_message("이 신청은 이미 처리됐거나 존재하지 않아요.", ephemeral=True)
                return
            await db.execute(
                "UPDATE applications SET status='rejected', reviewer_id=? WHERE id=? AND status='pending'",
                (interaction.user.id, self.application_id)
            )
            await db.commit()

        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(content="❌ 인증 신청이 거절 처리됐습니다.", view=self)
        member = interaction.guild.get_member(row[1])
        if member:
            try:
                await member.send("OLLI FACTORY 제페토 팔로우 인증이 승인되지 않았어요. 정보가 잘못되었다면 관리자에게 문의해주세요.")
            except discord.Forbidden:
                pass

class OlliBot(commands.Bot):
    async def setup_hook(self):
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    guild_id INTEGER PRIMARY KEY,
                    review_channel_id INTEGER NOT NULL,
                    verified_role_id INTEGER NOT NULL
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    discord_name TEXT NOT NULL,
                    nickname TEXT NOT NULL,
                    zepeto_id TEXT NOT NULL,
                    profile_url TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reviewer_id INTEGER
                )
            """)
            await db.commit()

            async with db.execute("SELECT id FROM applications WHERE status='pending'") as cur:
                pending = await cur.fetchall()

        self.add_view(VerifyPanelView())
        for (app_id,) in pending:
            self.add_view(ReviewView(app_id))
        await self.tree.sync()

bot = OlliBot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    logging.info("OLLI FACTORY BOT online as %s", bot.user)

@bot.tree.command(name="olli_setup", description="OLLI FACTORY 인증 역할과 관리자 검토 채널을 설정합니다.")
@app_commands.describe(verified_role="승인된 사용자에게 지급할 역할", review_channel="인증 신청이 전달될 관리자 전용 채널")
@app_commands.checks.has_permissions(administrator=True)
async def olli_setup(interaction: discord.Interaction, verified_role: discord.Role, review_channel: discord.TextChannel):
    if verified_role >= interaction.guild.me.top_role:
        await interaction.response.send_message(
            "봇 역할을 서버 역할 목록에서 인증 역할보다 위로 올린 뒤 다시 설정해주세요.",
            ephemeral=True
        )
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO settings (guild_id, review_channel_id, verified_role_id)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            review_channel_id=excluded.review_channel_id,
            verified_role_id=excluded.verified_role_id""",
            (interaction.guild_id, review_channel.id, verified_role.id)
        )
        await db.commit()
    await interaction.response.send_message(
        f"설정 완료!\n인증 역할: {verified_role.mention}\n검토 채널: {review_channel.mention}",
        ephemeral=True
    )

@bot.tree.command(name="olli_panel", description="선택한 채널에 팔로우 인증 신청 패널을 게시합니다.")
@app_commands.describe(channel="인증 신청 패널을 게시할 채널")
@app_commands.checks.has_permissions(administrator=True)
async def olli_panel(interaction: discord.Interaction, channel: discord.TextChannel):
    embed = discord.Embed(
        title="OLLI FACTORY · FOLLOW VERIFY",
        description=(
            "에셋 배포 채널 이용을 위해 제페토 팔로우 인증을 진행해주세요.\n\n"
            "아래 버튼을 눌러 팔로우한 계정 닉네임, 제페토 ID, 본인 프로필 링크를 제출해주세요.\n"
            "관리자가 팔로우 여부를 확인한 뒤 승인하면 인증 역할이 자동으로 지급됩니다."
        ),
        color=discord.Color.from_rgb(190, 190, 190)
    )
    embed.set_footer(text="OLLI FACTORY · Follow verification")
    await channel.send(embed=embed, view=VerifyPanelView())
    await interaction.response.send_message(f"{channel.mention}에 인증 패널을 게시했어요.", ephemeral=True)

@bot.tree.command(name="olli_status", description="내 인증 신청 상태를 확인합니다.")
async def olli_status(interaction: discord.Interaction):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT status FROM applications WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 1",
            (interaction.guild_id, interaction.user.id)
        ) as cur:
            row = await cur.fetchone()
    labels = {"pending": "관리자 확인 대기", "approved": "인증 승인", "rejected": "인증 거절"}
    status = labels.get(row[0], "신청 내역 없음") if row else "신청 내역 없음"
    await interaction.response.send_message(f"현재 인증 상태: **{status}**", ephemeral=True)

@olli_setup.error
@olli_panel.error
async def admin_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    msg = "이 명령어는 서버 관리자만 사용할 수 있어요." if isinstance(error, app_commands.MissingPermissions) else "설정 중 오류가 발생했어요. 봇 권한과 채널 설정을 확인해주세요."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN 환경변수를 설정해주세요.")

bot.run(TOKEN)
