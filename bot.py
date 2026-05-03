"""
Discord Admin Recruitment Bot
discord.py 2.x | Slash Commands | Modals | Buttons
"""

import discord
from discord.ext import commands
from discord import app_commands
import asyncio
import datetime
import os
from typing import Optional

# ─────────────────────────────────────────
#  НАСТРОЙКИ — заполните перед запуском
# ─────────────────────────────────────────
TOKEN            = "MTQ0NjgzMDQxNDc1NjA1NzEwOQ.GIckI3.5HIqK5qE8k8hkop2TtoKNR8HD9Tyd16K47GxkU"
GUILD_ID         = 1383328591575650324                 # ID вашего сервера
ADMIN_ROLE_ID    = 1500104917275119728                  # Роль, которую выдают при принятии
APPLICATIONS_CAT = "Заявки"          # Название категории для приватных каналов
LOG_CHANNEL_NAME = "📋・логи-заявок" # Название лог-канала
BAN_SECONDS      = 3 * 24 * 3600     # 3 дня в секундах
VOICE_CAT        = "Обзвоны"         # Категория для временных голосовых каналов

# Цвета embed'ов
COLOR_MAIN    = 0x5865F2   # Discord-синий
COLOR_SUCCESS = 0x57F287   # Зелёный
COLOR_DANGER  = 0xED4245   # Красный
COLOR_PENDING = 0xFEE75C   # Жёлтый
COLOR_INFO    = 0x2B2D31   # Тёмный

# ─────────────────────────────────────────
#  Хранилище состояний (in-memory)
# ─────────────────────────────────────────
# { user_id: channel_id }  — активные заявки
active_applications: dict[int, int] = {}

# { user_id: datetime } — блокировка после отказа
banned_users: dict[int, datetime.datetime] = {}

# ─────────────────────────────────────────
#  Интенты и бот
# ─────────────────────────────────────────
intents = discord.Intents.default()
intents.members = True
intents.guilds  = True

bot = commands.Bot(command_prefix="!", intents=intents)
tree = bot.tree


# ═══════════════════════════════════════════
#  ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ═══════════════════════════════════════════

def application_embed(user: discord.Member, data: dict) -> discord.Embed:
    """Красивый embed с анкетой."""
    embed = discord.Embed(
        title="📋  Новая заявка в администрацию",
        color=COLOR_MAIN,
        timestamp=datetime.datetime.utcnow(),
    )
    embed.set_author(name=f"{user}", icon_url=user.display_avatar.url)
    embed.set_thumbnail(url=user.display_avatar.url)

    embed.add_field(name="👤  Никнейм",                value=f"`{data['nickname']}`",      inline=True)
    embed.add_field(name="🎂  Возраст",                value=f"`{data['age']} лет`",        inline=True)
    embed.add_field(name="⏱️  Онлайн (часов/день)",   value=f"`{data['online']} ч.`",      inline=True)
    embed.add_field(name="🛡️  Опыт администрирования",value=f"{data['admin_exp']}",         inline=False)
    embed.add_field(name="🎙️  Микрофон",              value=f"`{data['mic']}`",             inline=True)
    embed.add_field(name="🌍  Часовой пояс",           value=f"`{data['timezone']}`",        inline=True)
    embed.add_field(name="🆔  ID пользователя",        value=f"`{user.id}`",                 inline=True)

    embed.set_footer(text="Система набора • используйте кнопки ниже")
    return embed


def status_embed(title: str, desc: str, color: int) -> discord.Embed:
    """Маленький статусный embed."""
    return discord.Embed(title=title, description=desc, color=color,
                         timestamp=datetime.datetime.utcnow())


async def get_log_channel(guild: discord.Guild) -> Optional[discord.TextChannel]:
    """Найти или создать лог-канал."""
    ch = discord.utils.get(guild.text_channels, name=LOG_CHANNEL_NAME.lstrip("📋・"))
    if ch is None:
        # Пробуем найти по фрагменту имени
        for c in guild.text_channels:
            if "лог" in c.name.lower():
                return c
    return ch


async def send_log(guild: discord.Guild, embed: discord.Embed) -> None:
    ch = await get_log_channel(guild)
    if ch:
        try:
            await ch.send(embed=embed)
        except discord.Forbidden:
            pass


# ═══════════════════════════════════════════
#  MODAL — форма заявки
# ═══════════════════════════════════════════

class ApplicationModal(discord.ui.Modal, title="📋 Заявка в администрацию"):
    nickname = discord.ui.TextInput(
        label="Ваш никнейм",
        placeholder="Введите ваш никнейм на сервере",
        max_length=32,
    )
    age = discord.ui.TextInput(
        label="Ваш возраст",
        placeholder="Например: 17",
        max_length=3,
    )
    online = discord.ui.TextInput(
        label="Онлайн (часов в день)",
        placeholder="Например: 4",
        max_length=3,
    )
    admin_exp = discord.ui.TextInput(
        label="Опыт администрирования",
        placeholder="Опишите ваш опыт (серверы, роли, ситуации...)",
        style=discord.TextStyle.paragraph,
        max_length=500,
    )
    mic_and_tz = discord.ui.TextInput(
        label="Микрофон (да/нет) | Часовой пояс",
        placeholder="Например: Да | UTC+3",
        max_length=30,
    )

    async def on_submit(self, interaction: discord.Interaction):
        user = interaction.user
        guild = interaction.guild

        # ── Парсинг последнего поля ──
        raw = self.mic_and_tz.value
        parts = [p.strip() for p in raw.split("|")]
        mic_val = parts[0] if len(parts) >= 1 else "—"
        tz_val  = parts[1] if len(parts) >= 2 else "—"

        # ── Валидация возраста ──
        try:
            age_int = int(self.age.value.strip())
        except ValueError:
            await interaction.response.send_message(
                embed=status_embed("❌ Ошибка", "Возраст должен быть числом.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        if age_int < 13:
            await interaction.response.send_message(
                embed=status_embed("❌ Отказано", "Минимальный возраст — **13 лет**.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        # ── Валидация онлайна ──
        try:
            online_int = int(self.online.value.strip())
        except ValueError:
            await interaction.response.send_message(
                embed=status_embed("❌ Ошибка", "Онлайн должен быть числом часов.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        if online_int < 2:
            await interaction.response.send_message(
                embed=status_embed("❌ Отказано", "Требуется минимум **2 часа онлайна** в день.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        # ── Валидация микрофона ──
        if mic_val.lower() not in ("да", "yes", "есть", "+", "true", "1"):
            await interaction.response.send_message(
                embed=status_embed("❌ Отказано", "**Микрофон обязателен** для администраторов.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        # ── Проверка спама ──
        if user.id in active_applications:
            ch_id = active_applications[user.id]
            ch = guild.get_channel(ch_id)
            mention = ch.mention if ch else "уже существующем канале"
            await interaction.response.send_message(
                embed=status_embed("⚠️ Уже подана", f"У вас уже есть активная заявка: {mention}", COLOR_PENDING),
                ephemeral=True,
            )
            return

        # ── Проверка бана ──
        if user.id in banned_users:
            unban_at = banned_users[user.id]
            if datetime.datetime.utcnow() < unban_at:
                delta = unban_at - datetime.datetime.utcnow()
                hours = int(delta.total_seconds() // 3600)
                await interaction.response.send_message(
                    embed=status_embed(
                        "🚫 Временный запрет",
                        f"Вы можете подать заявку снова через **{hours} ч.**",
                        COLOR_DANGER,
                    ),
                    ephemeral=True,
                )
                return
            else:
                del banned_users[user.id]

        # ── Defer ──
        await interaction.response.defer(ephemeral=True)

        # ── Создать приватный канал ──
        category = discord.utils.get(guild.categories, name=APPLICATIONS_CAT)
        if category is None:
            try:
                category = await guild.create_category(APPLICATIONS_CAT)
            except discord.Forbidden:
                await interaction.followup.send(
                    embed=status_embed("❌ Ошибка", "Нет прав на создание категории.", COLOR_DANGER),
                    ephemeral=True,
                )
                return

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(view_channel=True, send_messages=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }

        # Добавляем доступ для роли администратора, если задана
        if ADMIN_ROLE_ID:
            admin_role = guild.get_role(ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)

        safe_name = "".join(c for c in user.display_name if c.isalnum() or c in ("-", "_"))[:20] or "user"
        channel_name = f"заявка-{safe_name}-{user.id % 10000}"

        try:
            app_channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                topic=f"Заявка от {user} ({user.id})",
            )
        except discord.Forbidden:
            await interaction.followup.send(
                embed=status_embed("❌ Ошибка", "Нет прав на создание канала.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        # ── Сохранить активную заявку ──
        active_applications[user.id] = app_channel.id

        # ── Подготовить данные ──
        data = {
            "nickname":  self.nickname.value,
            "age":       age_int,
            "online":    online_int,
            "admin_exp": self.admin_exp.value,
            "mic":       mic_val.capitalize(),
            "timezone":  tz_val,
        }

        # ── Отправить анкету в канал ──
        embed = application_embed(user, data)
        view  = ReviewView(applicant_id=user.id, channel=app_channel)
        await app_channel.send(
            content=f"**Новая заявка** от {user.mention}",
            embed=embed,
            view=view,
        )

        # ── Уведомление пользователю ──
        await interaction.followup.send(
            embed=status_embed(
                "✅ Заявка подана!",
                f"Ваша анкета отправлена! Ожидайте ответа в {app_channel.mention}.",
                COLOR_SUCCESS,
            ),
            ephemeral=True,
        )

        # ── Лог ──
        log_embed = discord.Embed(
            title="📥 Новая заявка",
            description=f"{user.mention} подал(а) заявку → {app_channel.mention}",
            color=COLOR_INFO,
            timestamp=datetime.datetime.utcnow(),
        )
        log_embed.set_footer(text=f"ID: {user.id}")
        await send_log(guild, log_embed)


# ═══════════════════════════════════════════
#  ГОЛОСОВОЙ КАНАЛ — обзвон
# ═══════════════════════════════════════════

async def create_call_channel(
    guild: discord.Guild,
    curator: discord.Member,
    applicant: discord.Member,
) -> discord.VoiceChannel:
    """Создаёт временный голосовой канал и возвращает его."""
    category = discord.utils.get(guild.categories, name=VOICE_CAT)
    if category is None:
        category = await guild.create_category(VOICE_CAT)

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False, connect=False),
        applicant:          discord.PermissionOverwrite(view_channel=True,  connect=True),
        curator:            discord.PermissionOverwrite(view_channel=True,  connect=True, manage_channels=True),
        guild.me:           discord.PermissionOverwrite(view_channel=True,  connect=True, manage_channels=True),
    }

    safe = "".join(c for c in applicant.display_name if c.isalnum() or c in ("-", "_"))[:16] or "user"
    vc = await guild.create_voice_channel(
        name=f"📞・обзвон-{safe}",
        category=category,
        overwrites=overwrites,
        user_limit=10,
    )
    return vc


# ═══════════════════════════════════════════
#  VIEW — кнопки рассмотрения
# ═══════════════════════════════════════════

class ReviewView(discord.ui.View):
    def __init__(self, applicant_id: int, channel: discord.TextChannel):
        super().__init__(timeout=None)
        self.applicant_id = applicant_id
        self.channel = channel

    # ── ✅ Принять ──────────────────────────
    @discord.ui.button(label="Принять", style=discord.ButtonStyle.success, emoji="✅", custom_id="review_accept")
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = guild.get_member(self.applicant_id)

        await interaction.response.defer()

        # Выдать роль
        if ADMIN_ROLE_ID and member:
            role = guild.get_role(ADMIN_ROLE_ID)
            if role:
                try:
                    await member.add_roles(role, reason="Принят в администрацию")
                except discord.Forbidden:
                    pass

        # ЛС пользователю
        if member:
            try:
                dm_embed = discord.Embed(
                    title="🎉 Поздравляем!",
                    description=(
                        f"Ваша заявка на сервере **{guild.name}** была **принята**!\n\n"
                        "Добро пожаловать в команду администраторов. "
                        "Ознакомьтесь с правилами команды и ожидайте дальнейших инструкций."
                    ),
                    color=COLOR_SUCCESS,
                    timestamp=datetime.datetime.utcnow(),
                )
                dm_embed.set_thumbnail(url=guild.icon.url if guild.icon else None)
                await member.send(embed=dm_embed)
            except discord.Forbidden:
                pass

        # Обновить канал
        result_embed = status_embed(
            "✅ Заявка принята",
            f"Рассмотрел: {interaction.user.mention}\n"
            f"Кандидат: {member.mention if member else f'<@{self.applicant_id}>'}",
            COLOR_SUCCESS,
        )
        await interaction.message.edit(view=None)
        await self.channel.send(embed=result_embed)

        # Лог
        log = discord.Embed(
            title="✅ Заявка принята",
            description=f"<@{self.applicant_id}> принят(а) администратором {interaction.user.mention}",
            color=COLOR_SUCCESS,
            timestamp=datetime.datetime.utcnow(),
        )
        await send_log(guild, log)

        # Удалить активную заявку
        active_applications.pop(self.applicant_id, None)

        # Закрыть канал через 10 секунд
        await asyncio.sleep(10)
        try:
            await self.channel.delete(reason="Заявка принята — канал закрыт")
        except discord.NotFound:
            pass

    # ── ❌ Отказать ─────────────────────────
    @discord.ui.button(label="Отказать", style=discord.ButtonStyle.danger, emoji="❌", custom_id="review_deny")
    async def deny(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild  = interaction.guild
        member = guild.get_member(self.applicant_id)

        await interaction.response.defer()

        # Установить бан
        unban_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=BAN_SECONDS)
        banned_users[self.applicant_id] = unban_at

        # ЛС
        if member:
            try:
                dm_embed = discord.Embed(
                    title="❌ Заявка отклонена",
                    description=(
                        f"К сожалению, ваша заявка на сервере **{guild.name}** была **отклонена**.\n\n"
                        "Вы сможете подать новую заявку через **3 дня**.\n"
                        "Не расстраивайтесь — продолжайте развиваться!"
                    ),
                    color=COLOR_DANGER,
                    timestamp=datetime.datetime.utcnow(),
                )
                await member.send(embed=dm_embed)
            except discord.Forbidden:
                pass

        result_embed = status_embed(
            "❌ Заявка отклонена",
            f"Рассмотрел: {interaction.user.mention}\n"
            f"Повторная подача через **3 дня**.",
            COLOR_DANGER,
        )
        await interaction.message.edit(view=None)
        await self.channel.send(embed=result_embed)

        log = discord.Embed(
            title="❌ Заявка отклонена",
            description=f"<@{self.applicant_id}> отклонён(а) администратором {interaction.user.mention}",
            color=COLOR_DANGER,
            timestamp=datetime.datetime.utcnow(),
        )
        await send_log(guild, log)

        active_applications.pop(self.applicant_id, None)

        await asyncio.sleep(10)
        try:
            await self.channel.delete(reason="Заявка отклонена — канал закрыт")
        except discord.NotFound:
            pass

    # ── ⌛ Ожидание ─────────────────────────
    @discord.ui.button(label="Ожидание", style=discord.ButtonStyle.secondary, emoji="⌛", custom_id="review_pending")
    async def pending(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()

        # Изменить тему канала
        try:
            await self.channel.edit(topic=f"⌛ На рассмотрении | Проверяет: {interaction.user}")
        except discord.Forbidden:
            pass

        pend_embed = status_embed(
            "⌛ На рассмотрении",
            f"Заявка взята на рассмотрение: {interaction.user.mention}\n"
            f"Кандидату следует ожидать решения.",
            COLOR_PENDING,
        )
        await self.channel.send(embed=pend_embed)

        log = discord.Embed(
            title="⌛ Заявка на рассмотрении",
            description=f"<@{self.applicant_id}> — заявку проверяет {interaction.user.mention}",
            color=COLOR_PENDING,
            timestamp=datetime.datetime.utcnow(),
        )
        await send_log(interaction.guild, log)

    # ── 📞 Обзвон ──────────────────────────
    @discord.ui.button(label="Обзвон", style=discord.ButtonStyle.primary, emoji="📞", custom_id="review_call")
    async def call(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild    = interaction.guild
        curator  = interaction.user
        applicant = guild.get_member(self.applicant_id)

        await interaction.response.defer(ephemeral=True)

        if applicant is None:
            await interaction.followup.send(
                embed=status_embed("❌ Ошибка", "Пользователь не найден на сервере.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        # Создать голосовой канал
        try:
            vc = await create_call_channel(guild, curator, applicant)
        except discord.Forbidden:
            await interaction.followup.send(
                embed=status_embed("❌ Ошибка", "Нет прав на создание голосового канала.", COLOR_DANGER),
                ephemeral=True,
            )
            return

        invite = await vc.create_invite(max_age=3600, max_uses=5, unique=True)

        # ── ЛС пользователю от имени бота ──
        dm_embed = discord.Embed(
            title="📞  Приглашение на обзвон",
            description=(
                f"Здравствуйте, **{applicant.display_name}**!\n\n"
                f"Куратор **{curator.display_name}** приглашает вас на собеседование "
                f"по вашей заявке в администрацию сервера **{guild.name}**.\n\n"
                f"🔗 **Ссылка на голосовой канал:**\n{invite.url}\n\n"
                "_Ссылка действительна **1 час**. Присоединяйтесь как можно скорее._"
            ),
            color=COLOR_MAIN,
            timestamp=datetime.datetime.utcnow(),
        )
        dm_embed.set_thumbnail(url=guild.icon.url if guild.icon else None)
        dm_embed.set_footer(text=f"{guild.name} • Система набора")

        dm_sent = True
        try:
            await applicant.send(embed=dm_embed)
        except discord.Forbidden:
            dm_sent = False

        # ── Сообщение в канал заявки ──
        call_embed = discord.Embed(
            title="📞  Обзвон инициирован",
            description=(
                f"Куратор: {curator.mention}\n"
                f"Кандидат: {applicant.mention}\n"
                f"Канал: {vc.mention}\n"
                f"Ссылка: {invite.url}\n\n"
                + ("✅ Приглашение отправлено в ЛС" if dm_sent else "⚠️ ЛС закрыты — ссылка только здесь")
            ),
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        await self.channel.send(embed=call_embed)

        # ── Уведомление куратору ──
        await interaction.followup.send(
            embed=status_embed(
                "✅ Обзвон создан",
                f"Голосовой канал: {vc.mention}\nСсылка: {invite.url}",
                COLOR_SUCCESS,
            ),
            ephemeral=True,
        )

        # ── Лог ──
        log = discord.Embed(
            title="📞 Обзвон",
            description=(
                f"Куратор {curator.mention} пригласил {applicant.mention} на обзвон\n"
                f"Канал: {vc.mention}"
            ),
            color=COLOR_MAIN,
            timestamp=datetime.datetime.utcnow(),
        )
        await send_log(guild, log)

        # ── Автоудаление голосового канала через 1 час ──
        async def auto_delete_vc():
            await asyncio.sleep(3600)
            try:
                await vc.delete(reason="Обзвон завершён — канал удалён автоматически")
            except discord.NotFound:
                pass

        asyncio.create_task(auto_delete_vc())


# ═══════════════════════════════════════════
#  VIEW — кнопка "Подать заявку"
# ═══════════════════════════════════════════

class ApplyButtonView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Подать заявку", style=discord.ButtonStyle.primary,
                       emoji="📝", custom_id="open_apply_modal")
    async def open_modal(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ApplicationModal())


# ═══════════════════════════════════════════
#  SLASH COMMANDS
# ═══════════════════════════════════════════

@tree.command(name="apply", description="Подать заявку в администрацию сервера")
@app_commands.guilds(discord.Object(id=GUILD_ID))
async def apply_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🛡️  Стань частью команды",
        description=(
            "Мы ищем ответственных, активных и справедливых людей,\n"
            "готовых помогать развитию сервера.\n\n"
            "**Требования:**\n"
            "— Возраст **13+**\n"
            "— Онлайн **от 2 часов** в день\n"
            "— Наличие **микрофона**\n\n"
            "Нажмите кнопку ниже, чтобы заполнить анкету."
        ),
        color=COLOR_MAIN,
    )
    embed.set_footer(text="Заявки рассматриваются в течение 24–72 часов")
    if interaction.guild.icon:
        embed.set_thumbnail(url=interaction.guild.icon.url)

    await interaction.response.send_message(embed=embed, view=ApplyButtonView())


@tree.command(name="applications", description="Показать статистику заявок [только для модераторов]")
@app_commands.guilds(discord.Object(id=GUILD_ID))
@app_commands.default_permissions(manage_guild=True)
async def applications_stats(interaction: discord.Interaction):
    embed = discord.Embed(
        title="📊 Статистика заявок",
        color=COLOR_INFO,
        timestamp=datetime.datetime.utcnow(),
    )
    embed.add_field(name="🟢 Активных заявок", value=str(len(active_applications)), inline=True)
    embed.add_field(name="🚫 Заблокировано",   value=str(len(banned_users)),         inline=True)
    await interaction.response.send_message(embed=embed, ephemeral=True)


# ═══════════════════════════════════════════
#  СОБЫТИЯ БОТА
# ═══════════════════════════════════════════

@bot.event
async def on_ready():
    # Регистрируем persistent views (переживают перезапуск)
    bot.add_view(ApplyButtonView())

    print(f"✅  Бот запущен как {bot.user} (ID: {bot.user.id})")
    print(f"📡  Синхронизация команд для гильдии {GUILD_ID}...")
    try:
        guild_obj = discord.Object(id=GUILD_ID)
        synced = await tree.sync(guild=guild_obj)
        print(f"✅  Синхронизировано {len(synced)} команд(ы)")
    except Exception as e:
        print(f"❌  Ошибка синхронизации: {e}")

    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="заявки в администрацию",
        )
    )


# ═══════════════════════════════════════════
#  ЗАПУСК
# ═══════════════════════════════════════════

if __name__ == "__main__":
    if TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("⚠️  Укажите TOKEN в начале файла bot.py!")
    elif GUILD_ID == 0:
        print("⚠️  Укажите GUILD_ID в начале файла bot.py!")
    else:
        bot.run(TOKEN)
